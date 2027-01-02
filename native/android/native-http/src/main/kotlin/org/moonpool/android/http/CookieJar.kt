package org.moonpool.android.http

/** Where a request goes, as the client addresses it. Every service URL is HTTPS (SPEC §6.5). */
class CookieTarget(host: String, private val encodedPath: String) {
    internal val isAddress = ':' in host || host.all { it in '0'..'9' || it == '.' }

    /** An IPv6 host has its brackets here, as in a URL. */
    val host = if (':' in host) "[$host]" else host

    /** Rule D4: the encoded path up to its last slash. It can be long, so all cookies of a response share this one text. */
    internal val defaultPath = encodedPath.substringBeforeLast('/').ifEmpty { "/" }

    /** An IP address is below no domain. */
    internal fun isBelow(domain: String) = !isAddress && host.endsWith(".$domain")

    /** Whether a request to this target carries [cookie]. */
    fun matches(cookie: CookieIdentity) =
        (host == cookie.domain || !cookie.hostOnly && isBelow(cookie.domain)) &&
            encodedPath.startsWith(cookie.path) &&
            (cookie.path.endsWith('/') || encodedPath.getOrElse(cookie.path.length) { '/' } == '/')
}

enum class SameSite { DEFAULT, STRICT, LAX, NONE }

/** Rule D3: two cookies are the same one if these four agree. */
data class CookieIdentity(val name: String, val domain: String, val path: String, val hostOnly: Boolean)

/** @param expiresAt in epoch seconds, or null for a cookie that lasts as long as the session. */
data class Cookie(
    val identity: CookieIdentity,
    val value: String,
    val httpOnly: Boolean = false,
    val secure: Boolean = false,
    val sameSite: SameSite = SameSite.DEFAULT,
    val expiresAt: Long? = null,
)

/** How [CookieJar.set] ends: the cookie would replace a protected one, or only protected ones could make room for it. */
enum class CookieChange { DONE, PROTECTED, FULL }

/**
 * The cookies of one mini app under the profile c04-3 (docs/native-cookie-c04-profile.md, whose rule
 * names appear below). It decides which service gets a session cookie and what a mini app can read or plant
 * (SPEC §9.4). It has no clock, no I/O and no lock: its owner makes one call after the other.
 *
 * @param mostForDomain with [mostInAll] the limits of rule D10. Only tests pass others.
 */
class CookieJar(
    private val publicSuffixes: Lazy<PublicSuffixList>,
    private val mostForDomain: Int = 180,
    private val mostInAll: Int = 1_000,
) {
    /** In order of creation. Replacing a cookie keeps its place (rule D8). */
    private val cookies = LinkedHashMap<CookieIdentity, Cookie>()

    /** Some of them in the order of their last use. There are never more than [most], and the first one goes first (rule D10). */
    private class Group(val most: Int) {
        val byUse = LinkedHashSet<CookieIdentity>()
    }

    private val all = Group(mostInAll)
    private val domains = HashMap<String, Group>()

    /** Those that a cookie counts in. The domain makes room first. */
    private fun groups(identity: CookieIdentity) = listOf(domains.getOrPut(identity.domain) { Group(mostForDomain) }, all)

    /** All of them in order of creation, also those that have expired and that no call has removed yet. */
    fun entries() = cookies.values.toList()

    /** Fills an empty jar with what [entries] once gave. Every cookie to come is used later than these. */
    internal fun restore(entries: List<Cookie>) = entries.forEach { put(it) }

    /**
     * The cookies in the `Set-Cookie` fields of one response, in their order, each time those of up to a thousand lines. A
     * line that breaks a rule is left out. This does not look at the jar, so other calls can go on meanwhile.
     */
    fun read(fields: List<String>, target: CookieTarget, now: Long): Sequence<List<Cookie>> =
        // iOS gets the fields joined, so both platforms join them and split them again in the same way (ADR 0027).
        fields.joinToString(", ").splitToSequence(BEFORE_COOKIE).chunked(1_000) { lines -> lines.mapNotNull { parse(it, target, now) } }

    /** Takes the cookies that [read] has found. */
    fun receive(cookies: List<Cookie>, now: Long) {
        removeExpired(now)
        cookies.forEach { store(it, now) }
    }

    /** The `Cookie` field of a request to [target], or an empty text without one. */
    fun header(target: CookieTarget, now: Long): String {
        val field = StringBuilder(headerLength(target))
        for ((identity, value) in select(target, now) { true }) {
            if (field.isNotEmpty()) field.append("; ")
            field.append(identity.name).append('=').append(value)
        }
        return field.toString()
    }

    /** How long that field is at most. */
    internal fun headerLength(target: CookieTarget) =
        cookies.values.sumOf { (identity, value) -> if (target.matches(identity)) identity.name.length + value.length + 3 else 0 }

    /** What the mini app may read. */
    fun readable(target: CookieTarget, now: Long) = select(target, now) { !it.httpOnly }

    /** Stores a cookie of the mini app, whose fields the kernel has checked (SPEC §6.5), if no protected one is in its way. */
    fun set(target: CookieTarget, name: String, value: String, path: String, maxAge: Long?, now: Long): CookieChange {
        removeExpired(now)
        val identity = CookieIdentity(name, target.host, path, hostOnly = true)
        if (cookies[identity]?.httpOnly == true) return CookieChange.PROTECTED
        val cookie = Cookie(identity, value, expiresAt = maxAge?.let { now + it.coerceIn(0, LONGEST_SECONDS) })
        return if (store(cookie, now, byScript = true)) CookieChange.DONE else CookieChange.FULL
    }

    /** Deletes a cookie for the mini app. False if it is protected, and true if there is none. */
    fun delete(identity: CookieIdentity, now: Long): Boolean {
        removeExpired(now)
        if (cookies[identity]?.httpOnly == true) return false
        remove(identity)
        return true
    }

    fun clear() = entries().forEach { remove(it.identity) }

    /** Rule D8: the longer path first, then the older cookie. The sort keeps the order of equal paths. */
    private fun select(target: CookieTarget, now: Long, wanted: (Cookie) -> Boolean): List<Cookie> {
        removeExpired(now)
        val selected = cookies.values.filter { target.matches(it.identity) && wanted(it) }
        // They are used at the same moment, so the older cookie goes first (rule D10).
        selected.forEach { use(it.identity) }
        return selected.sortedByDescending { it.identity.path.length }
    }

    /** Rule D5: an expiry that is not in the future deletes. */
    private fun store(cookie: Cookie, now: Long, byScript: Boolean = false): Boolean {
        if (!cookie.isExpired(now)) return put(cookie, byScript)
        remove(cookie.identity)
        return true
    }

    /**
     * For a new cookie another one may have to go (rule D10). A script must not remove a protected one (SPEC §9.4): if
     * there is no other, the result is false and nothing has changed.
     */
    private fun put(cookie: Cookie, byScript: Boolean = false): Boolean {
        // Once a full domain has made room, there is room in the jar too.
        val full = groups(cookie.identity).firstOrNull { cookie.identity !in it.byUse && it.byUse.size >= it.most }
        if (full != null) {
            val first = full.byUse.firstOrNull { !byScript || !cookies.getValue(it).httpOnly } ?: return false
            remove(first)
        }
        cookies[cookie.identity] = cookie
        use(cookie.identity)
        return true
    }

    private fun use(identity: CookieIdentity) = groups(identity).forEach {
        it.byUse.remove(identity)
        it.byUse.add(identity)
    }

    private fun remove(identity: CookieIdentity) {
        if (cookies.remove(identity) != null) groups(identity).forEach { it.byUse.remove(identity) }
    }

    private fun removeExpired(now: Long) = cookies.values.filter { it.isExpired(now) }.forEach { remove(it.identity) }

    private fun Cookie.isExpired(now: Long) = expiresAt != null && expiresAt <= now

    /** One line of a response (RFC 6265 §5.2 under rules D1, D2 and D5 to D7), or null if it stores nothing. */
    private fun parse(line: String, target: CookieTarget, now: Long): Cookie? {
        if (!line.all { it in ' '..'~' || it == '\t' }) return null
        val pair = line.substringBefore(';')
        if ('=' !in pair) return null
        val name = pair.substringBefore('=').trimSpace()
        val value = pair.substringAfter('=').trimSpace()
        if (name.isEmpty() || name.length + value.length > MAX_OCTETS) return null

        var domain = ""
        var namesDomain = false
        var path: String? = null
        var expires: Long? = null
        var maxAge: Long? = null
        var secure = false
        var httpOnly = false
        var sameSite = SameSite.DEFAULT
        // Of several equal attributes the last one counts, and for the expiry the last one that is valid.
        var end = pair.length
        while (end < line.length) {
            val start = end + 1
            end = line.indexOf(';', start)
            if (end < 0) end = line.length
            val attribute = line.substring(start, end)
            val key = attribute.substringBefore('=').trimSpace().lowercase()
            val content = attribute.substringAfter('=', "").trimSpace()
            // Also a domain that is too long to be read counts as one that was named (rule D6).
            if (key == "domain") namesDomain = true
            if (content.length > MAX_ATTRIBUTE_OCTETS) continue
            when (key) {
                "domain" -> domain = content.ifEmpty { domain }
                "path" -> path = content.takeIf { it.startsWith('/') }
                "expires" -> expires = parseCookieDate(content) ?: expires
                "max-age" -> maxAge = parseSeconds(content) ?: maxAge
                "secure" -> secure = true
                "httponly" -> httpOnly = true
                "samesite" -> sameSite = SAME_SITE[content.lowercase()] ?: SameSite.DEFAULT
            }
        }

        val prefix = name.lowercase()
        if (!secure && (sameSite == SameSite.NONE || prefix.startsWith("__secure-") || prefix.startsWith("__host-"))) {
            return null
        }
        if (prefix.startsWith("__host-") && (namesDomain || path != "/")) return null

        // Rule D2: a name that is not below the public suffix of the host would reach the services of strangers.
        val shared = domain.removePrefix(".").lowercase()
        val hostOnly = shared.isEmpty() || target.isAddress ||
            shared.length <= publicSuffixes.value.suffixOf(target.host).length
        if (shared.isNotEmpty() && shared != target.host && (hostOnly || !target.isBelow(shared))) return null

        return Cookie(
            CookieIdentity(name, if (hostOnly) target.host else shared, path ?: target.defaultPath, hostOnly),
            value, httpOnly, secure, sameSite,
            expiresAt = maxAge?.let { now + it } ?: expires?.coerceAtMost(now + LONGEST_SECONDS),
        )
    }

    /** Rule D5: ASCII digits with an optional `-`, from 0 to the longest lifetime. */
    private fun parseSeconds(text: String): Long? {
        val digits = text.removePrefix("-")
        if (digits.isEmpty() || !digits.all { it in '0'..'9' }) return null
        if (digits != text) return 0
        // More digits than a Long holds are more than the longest lifetime too.
        return (digits.toLongOrNull() ?: LONGEST_SECONDS).coerceAtMost(LONGEST_SECONDS)
    }

    private fun String.trimSpace() = trim { it == ' ' || it == '\t' }

    private companion object {
        /** Rule D5: no cookie outlives 400 days. */
        const val LONGEST_SECONDS = 400L * 24 * 60 * 60

        /** Rule D1: for the name and the value together, and for the value of one attribute. */
        const val MAX_OCTETS = 4096
        const val MAX_ATTRIBUTE_OCTETS = 1024

        /** ADR 0027: a comma that is followed by `name=`. ICU's `\s` knows more spaces than iOS or Java, so they are listed. */
        val BEFORE_COOKIE = " \\t\\n\\u000b\\f\\r".let { Regex(",[$it]*(?=[^;,=$it]+=)") }

        val SAME_SITE = mapOf("strict" to SameSite.STRICT, "lax" to SameSite.LAX, "none" to SameSite.NONE)
    }
}
