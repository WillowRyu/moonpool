package org.moonpool.android.http

import java.time.DateTimeException
import java.time.LocalDateTime
import java.time.ZoneOffset

private val MONTHS = arrayOf("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")

/**
 * The date of an `Expires` attribute (RFC 6265 §5.1.1, C04 rule D5) in epoch seconds, or null if it is none.
 *
 * A response can have a hundred thousand tokens in its dates. So nothing is made of a token that is no part of one.
 */
internal fun parseCookieDate(text: String): Long? {
    var time: IntArray? = null
    var day: Int? = null
    var month: Int? = null
    var year: Int? = null
    var end = 0
    while (true) {
        var start = end
        while (start < text.length && !text[start].isOfToken()) start += 1
        if (start == text.length) break
        end = start
        while (end < text.length && text[end].isOfToken()) end += 1
        // Each part of the date is the first token that has its form and is not taken by a part before it.
        if (time == null) {
            time = text.timeAt(start, end)
            if (time != null) continue
        }
        if (day == null) {
            day = text.numberAt(start, end, 1, 2)
            if (day != null) continue
        }
        if (month == null) {
            val index = MONTHS.indexOfFirst { text.startsWith(it, start, ignoreCase = true) }
            if (index >= 0) {
                month = index + 1
                continue
            }
        }
        if (year == null) year = text.numberAt(start, end, 2, 4)
    }
    if (time == null || day == null || month == null || year == null) return null

    val fullYear = when (year) {
        in 0..69 -> year + 2000
        in 70..99 -> year + 1900
        else -> year
    }
    if (fullYear < 1601) return null
    return try {
        LocalDateTime.of(fullYear, month, day, time[0], time[1], time[2]).toEpochSecond(ZoneOffset.UTC)
    } catch (_: DateTimeException) {
        null // No such day or time.
    }
}

private fun Char.isOfToken() = this in '0'..'9' || this in 'A'..'Z' || this in 'a'..'z' || this == ':'

/** Behind the digits at [start]. */
private fun String.endOfNumber(start: Int, end: Int): Int {
    var next = start
    while (next < end && this[next] in '0'..'9') next += 1
    return next
}

/** The number at [start], if it has from [least] to [most] digits. Anything else may follow before the [end]. */
private fun String.numberAt(start: Int, end: Int, least: Int, most: Int): Int? {
    val next = endOfNumber(start, end)
    return if (next - start in least..most) substring(start, next).toInt() else null
}

/** The hour, the minute and the second in a token such as `10:18:14`. */
private fun String.timeAt(start: Int, end: Int): IntArray? {
    val hour = endOfNumber(start, end)
    if (hour == end || this[hour] != ':') return null
    val minute = endOfNumber(hour + 1, end)
    if (minute == end || this[minute] != ':') return null
    return intArrayOf(
        numberAt(start, end, 1, 2) ?: return null,
        numberAt(hour + 1, end, 1, 2) ?: return null,
        numberAt(minute + 1, end, 1, 2) ?: return null,
    )
}
