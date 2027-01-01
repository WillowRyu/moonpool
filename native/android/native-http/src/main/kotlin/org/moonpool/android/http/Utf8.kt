package org.moonpool.android.http

import okhttp3.MediaType
import okhttp3.RequestBody
import okio.BufferedSink
import okio.utf8Size
import java.nio.ByteBuffer
import java.nio.CharBuffer
import java.nio.charset.CoderResult

// Bodies can be long, and a mini app can have several at a time. So no second copy of one is made on the way.

/** Units of a text that are encoded or decoded at a time. */
internal const val PIECE = 8 * 1024

/** The body of a request with a text in UTF-8. */
internal class TextBody(private var text: String) : RequestBody() {
    private val octets = text.utf8Size()

    /** The request has ended, so nobody needs the text any more. */
    fun forget() {
        text = ""
    }

    override fun contentType(): MediaType? = null

    override fun contentLength() = octets

    override fun writeTo(sink: BufferedSink) {
        var start = 0
        while (start < text.length) {
            var end = minOf(start + PIECE, text.length)
            // A letter of two units stays together.
            if (end < text.length && text[end].isLowSurrogate()) end += 1
            sink.writeUtf8(text, start, end)
            start = end
        }
    }
}

/**
 * The text that [octets] are in UTF-8. Fails with an IOException if they are not. A String replaces what is wrong, so a
 * decoder goes through them first. What it writes is not used: a buffer for all of it would be larger than the text.
 */
internal fun strictUtf8(octets: ByteArray): String {
    val decoder = Charsets.UTF_8.newDecoder()
    val left = ByteBuffer.wrap(octets)
    val piece = CharBuffer.allocate(PIECE)
    fun toEnd(step: () -> CoderResult) {
        do {
            piece.clear()
            val result = step()
            if (result.isError) result.throwException()
        } while (result.isOverflow)
    }
    toEnd { decoder.decode(left, piece, true) }
    // On Android only this tells of a letter that the end cuts off.
    toEnd { decoder.flush(piece) }
    return String(octets, Charsets.UTF_8)
}
