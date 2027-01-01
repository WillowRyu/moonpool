package org.moonpool.android.host

import java.io.OutputStream

private const val HEX = "0123456789abcdef"

/**
 * The script that calls [function] of the adapter with [arguments] as string
 * literals. The evaluated strings have exactly the code units of [arguments].
 *
 * A mini app chooses how long some of them are, and every copy counts for the
 * memory of the host app. So the script is never there as a whole: [writeTo]
 * makes one piece after the other. Letters stay as they are, in any language.
 */
internal class AdapterCall(function: String, private vararg val arguments: String) {
    private val start = "__moonpoolAndroidHost.$function("

    /** How many octets [writeTo] writes. The engine has to know that before it reads them. */
    val length: Long

    init {
        var count = 0L
        octets { count += 1 }
        length = count
    }

    fun writeTo(stream: OutputStream) {
        val piece = ByteArray(PIECE)
        var filled = 0
        octets { octet ->
            if (filled == PIECE) {
                stream.write(piece)
                filled = 0
            }
            piece[filled++] = octet.toByte()
        }
        stream.write(piece, 0, filled)
    }

    /** The script in UTF-8, one octet after the other. */
    private inline fun octets(next: (Int) -> Unit) {
        start.forEach { next(it.code) }
        for (text in arguments) {
            next('"'.code)
            var index = 0
            while (index < text.length) {
                // Half of a surrogate pair is a code point of its own here.
                val point = text.codePointAt(index)
                index += Character.charCount(point)
                when {
                    point == '"'.code || point == '\\'.code -> {
                        next('\\'.code)
                        next(point)
                    }
                    // A line break would end the literal, and the other control characters are escaped to be safe.
                    // UTF-8 has no form for half of a pair.
                    Character.isISOControl(point) || point in 0xD800..0xDFFF -> {
                        next('\\'.code)
                        next('u'.code)
                        for (shift in 12 downTo 0 step 4) next(HEX[(point shr shift) and 0xF].code)
                    }
                    point < 0x80 -> next(point)
                    point < 0x800 -> {
                        next(0xC0 or (point shr 6))
                        next(following(point))
                    }
                    point < 0x10000 -> {
                        next(0xE0 or (point shr 12))
                        next(following(point shr 6))
                        next(following(point))
                    }
                    else -> {
                        next(0xF0 or (point shr 18))
                        next(following(point shr 12))
                        next(following(point shr 6))
                        next(following(point))
                    }
                }
            }
            next('"'.code)
            next(','.code)
        }
        next(')'.code)
    }

    /** An octet of UTF-8 after the first one of its letter. */
    private fun following(bits: Int) = 0x80 or (bits and 0x3F)

    private companion object {
        /** A pipe holds four of them. */
        const val PIECE = 16 * 1024
    }
}
