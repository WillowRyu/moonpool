package org.moonpool.android.http

import java.security.MessageDigest

/**
 * The Public Suffix List of the cookie profile c04-2 (rule D2): the domains under which strangers register names.
 * A cookie for one of them would reach the services of others, so this data is a part of SPEC §9.4.
 */
class PublicSuffixList private constructor(private val rules: Set<String>, private val exceptions: Set<String>) {

    /** The part of [host] that nobody owns alone, such as `co.uk` of `shop.co.uk`. The host is in canonical form. */
    fun suffixOf(host: String): String {
        // The rules have no dot at the end.
        var name = host.removeSuffix(".")
        // The longest rule counts, and without any the last label.
        while ('.' in name && name !in rules && "*." + name.substringAfter('.') !in rules) {
            name = name.substringAfter('.')
        }
        // An exception takes one name out of a rule with `*`.
        if (name in exceptions) name = name.substringAfter('.')
        return if (host.endsWith('.')) "$name." else name
    }

    companion object {
        /** docs/native-cookie-c04-profile.md names the revision. A new one needs a new profile version. */
        private const val SHA256 = "22dd3a3a2bca93a9542e65998b301c751339af72681d5f47378eb355face16bc"
        const val ASSET = "moonpool/public_suffix_list.dat"

        /** Reads the pinned file, its ICANN and its PRIVATE rules, and no other one. */
        fun of(file: ByteArray): PublicSuffixList {
            val digest = MessageDigest.getInstance("SHA-256").digest(file).joinToString("") { "%02x".format(it) }
            require(digest == SHA256) { "not the Public Suffix List of the cookie profile" }
            // This file has one rule in a line, without spaces or capital letters.
            val (exceptions, rules) = file.decodeToString().lines()
                .filterNot { it.isEmpty() || it.startsWith("//") }
                .partition { it.startsWith("!") }
            return PublicSuffixList(rules.mapTo(HashSet(), ::asciiName), exceptions.mapTo(HashSet()) { asciiName(it.substring(1)) })
        }

        private fun asciiName(name: String) = name.split('.').joinToString(".", transform = ::asciiLabel)
    }
}

/**
 * [label] in the ASCII form that hosts have. Written out instead of `java.net.IDN`, because iOS has none and both
 * platforms have to read the same rules from the same list. The list's labels are already normalized.
 */
private fun asciiLabel(label: String): String {
    if (label.all { it <= '~' }) return label
    // RFC 3492 §6.3. The names are those of the RFC.
    val input = label.codePoints().toArray()
    val output = StringBuilder().apply { input.filter { it < 0x80 }.forEach(::appendCodePoint) }
    val basic = output.length
    if (basic > 0) output.append('-')
    var n = 0x80
    var delta = 0
    var bias = 72
    var handled = basic
    while (handled < input.size) {
        val next = input.filter { it >= n }.min()
        delta += (next - n) * (handled + 1)
        n = next
        for (point in input) {
            if (point < n) delta++
            if (point != n) continue
            var q = delta
            var k = 36
            while (true) {
                val t = (k - bias).coerceIn(1, 26)
                if (q < t) break
                output.append(digit(t + (q - t) % (36 - t)))
                q = (q - t) / (36 - t)
                k += 36
            }
            output.append(digit(q))
            bias = adapt(delta, handled + 1, first = handled == basic)
            delta = 0
            handled++
        }
        delta++
        n++
    }
    return "xn--$output"
}

private fun adapt(previous: Int, points: Int, first: Boolean): Int {
    var delta = previous / if (first) 700 else 2
    delta += delta / points
    var k = 0
    while (delta > 455) {
        delta /= 35
        k += 36
    }
    return k + 36 * delta / (delta + 38)
}

private fun digit(value: Int) = if (value < 26) 'a' + value else '0' + (value - 26)
