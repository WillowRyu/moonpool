package org.moonpool.android.http

import java.io.IOException
import java.nio.ByteBuffer
import java.nio.CharBuffer
import java.nio.charset.CoderResult
import okhttp3.MediaType
import okhttp3.RequestBody
import okio.BufferedSink
import okio.BufferedSource
import okio.utf8Size

// Bodies can be long, and a mini app can have several at a time. So no second copy of one is made on the way.

/** Units of a text that are encoded or decoded at a time. */
internal const val PIECE = 8 * 1024

/** So many octets of a response are read before its text gets a room. */
internal const val AHEAD = 256 * 1024

/** SPEC §4.8.1, in units of UTF-16. */
internal const val LONGEST_TEXT = 4_194_304

/** The body of a request with a text in UTF-8. */
internal class TextBody(private var text: CharSequence) : RequestBody() {
    private val octets: Long

    init {
        var count = 0L
        pieces { count += it.utf8Size() }
        octets = count
    }

    /** The request has ended, so nobody needs the text any more. */
    fun forget() {
        text = ""
    }

    override fun contentType(): MediaType? = null

    override fun contentLength() = octets

    override fun writeTo(sink: BufferedSink) = pieces { sink.writeUtf8(it) }

    private inline fun pieces(use: (String) -> Unit) {
        var start = 0
        while (start < text.length) {
            var end = minOf(start + PIECE, text.length)
            // A letter of two units stays together.
            if (end < text.length && text[end].isLowSurrogate()) end += 1
            use(text.substring(start, end))
            start = end
        }
    }
}

/**
 * Reads [source], which has [most] octets at most, to its end. The text goes into a [room] for so many units, as it comes.
 * Fails with an IOException if the octets are not UTF-8, and if the text alone makes the result of a request longer than a
 * text may be (SPEC §4.8.1). The kernel would find that too, but only after all of it had gone through the memory of this
 * app and its own.
 */
internal fun readText(source: BufferedSource, most: Int, room: (units: Int) -> CharBuffer): CharSequence {
    // No letter has more units than octets. Most responses are short, and get no more room than they need.
    val text = room(if (source.request(AHEAD.toLong())) most else source.buffer.size.toInt())
    val decoder = Charsets.UTF_8.newDecoder()
    val octets = ByteBuffer.allocate(PIECE)
    val piece = CharBuffer.allocate(PIECE)
    var unitsInJson = "\"\"".length
    fun toEnd(step: () -> CoderResult) {
        do {
            piece.clear()
            val result = step()
            if (result.isError) result.throwException()
            piece.flip()
            unitsInJson += unitsInJson(piece)
            if (unitsInJson > LONGEST_TEXT) throw IOException("the response is too long")
            // Many units at once. One by one they would take several times as long.
            text.put(piece.array(), 0, piece.length)
        } while (result.isOverflow)
    }
    do {
        val ended = source.read(octets) == -1
        octets.flip()
        toEnd { decoder.decode(octets, piece, ended) }
        octets.compact()
    } while (!ended)
    // On Android only this tells of a letter that the end cuts off.
    toEnd { decoder.flush(piece) }
    text.flip()
    return text
}

/** How many units `JSON.stringify` writes for [text], without the quotes around it. Strict UTF-8 has no half of a surrogate pair. */
internal fun unitsInJson(text: CharSequence): Int {
    var units = 0
    for (unit in text) {
        units += when (unit) {
            '"', '\\', '\b', '\t', '\n', '\u000c', '\r' -> 2
            in '\u0000'..'\u001f' -> 6
            else -> 1
        }
    }
    return units
}
