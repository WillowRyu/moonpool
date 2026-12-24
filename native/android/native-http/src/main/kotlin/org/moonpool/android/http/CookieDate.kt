package org.moonpool.android.http

import java.time.DateTimeException
import java.time.LocalDateTime
import java.time.ZoneOffset

private val TOKEN = Regex("[0-9A-Za-z:]+")
private val TIME = Regex("([0-9]{1,2}):([0-9]{1,2}):([0-9]{1,2})(?:[^0-9].*)?")
private val DAY = Regex("([0-9]{1,2})(?:[^0-9].*)?")
private val YEAR = Regex("([0-9]{2,4})(?:[^0-9].*)?")
private val MONTHS = listOf("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")

/** The date of an `Expires` attribute (RFC 6265 §5.1.1, C04 rule D5) in epoch seconds, or null if it is none. */
internal fun parseCookieDate(text: String): Long? {
    var time: List<Int>? = null
    var day: Int? = null
    var month: Int? = null
    var year: Int? = null
    // Each part of the date is the first token that has its form and is not taken by a part before it.
    for (match in TOKEN.findAll(text)) {
        val token = match.value
        if (time == null) {
            time = TIME.matchEntire(token)?.groupValues?.drop(1)?.map { it.toInt() }
            if (time != null) continue
        }
        if (day == null) {
            day = DAY.matchEntire(token)?.groupValues?.get(1)?.toInt()
            if (day != null) continue
        }
        if (month == null) {
            month = (MONTHS.indexOf(token.take(3).lowercase()) + 1).takeIf { it > 0 }
            if (month != null) continue
        }
        if (year == null) year = YEAR.matchEntire(token)?.groupValues?.get(1)?.toInt()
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
