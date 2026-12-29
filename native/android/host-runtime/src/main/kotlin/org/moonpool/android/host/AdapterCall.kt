package org.moonpool.android.host

private const val HEX = "0123456789abcdef"

internal fun StringBuilder.appendHex(value: Int, digits: Int) {
    for (index in digits - 1 downTo 0) {
        append(HEX[(value shr (index * 4)) and 0xf])
    }
}

/**
 * The script that calls [function] of the adapter with [arguments] as string
 * literals. The evaluated strings have exactly the code units of [arguments].
 *
 * A mini app chooses how long some of them are, and every copy counts for the
 * memory of the host app. So letters stay as they are, in any language, and the
 * length is known before the script is built.
 */
internal fun adapterCall(function: String, vararg arguments: String): String {
    val name = "__moonpoolAndroidHost.$function("
    val length = name.length + 1 + arguments.sumOf { text -> 3 + text.indices.sumOf(text::literalLength) }
    return buildString(length) {
        append(name)
        for (text in arguments) {
            append('"')
            for (index in text.indices) appendLiteral(text, index)
            append("\",")
        }
        append(')')
    }
}

private fun StringBuilder.appendLiteral(text: String, index: Int) {
    val unit = text[index]
    when (text.literalLength(index)) {
        1 -> append(unit)
        2 -> append('\\').append(unit)
        else -> append("\\u").appendHex(unit.code, 4)
    }
}

/** How many characters the literal needs for the code unit at [index]. */
private fun String.literalLength(index: Int): Int {
    val unit = this[index]
    return when {
        unit == '"' || unit == '\\' -> 2
        // A line break would end the literal. The other control characters are escaped to be safe.
        unit.isISOControl() -> 6
        // The engine gets the script as UTF-8, which has no form for half of a pair.
        unit.isHighSurrogate() -> if (index + 1 < length && this[index + 1].isLowSurrogate()) 1 else 6
        unit.isLowSurrogate() -> if (index > 0 && this[index - 1].isHighSurrogate()) 1 else 6
        else -> 1
    }
}
