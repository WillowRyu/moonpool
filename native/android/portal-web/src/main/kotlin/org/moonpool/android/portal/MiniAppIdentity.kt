package org.moonpool.android.portal

import java.security.MessageDigest

/**
 * SPEC §8: the Android origin and guest WebView Profile of one exact manifest id.
 *
 * `key` is the SHA-256 digest of the id's ASCII bytes as lowercase RFC 4648
 * base32 without padding. The mapping needs no stored state, so it is stable
 * across reloads, restarts and app updates, and distinct ids cannot share it.
 */
class MiniAppIdentity private constructor(val id: String, val key: String) {
    /** The page origin's host: a reserved `.invalid` name that never reaches DNS. */
    val host: String = "mp-$key.invalid"

    /** The serialized origin, `https://mp-<key>.invalid`, on the default port. */
    val origin: String = "https://$host"

    /** SPEC §8.2: the named WebView Profile holding this app's guest data. */
    val profileName: String = "moonpool-v1-$key"

    override fun equals(other: Any?) = other is MiniAppIdentity && other.id == id

    override fun hashCode() = id.hashCode()

    override fun toString() = "MiniAppIdentity($id)"

    companion object {
        /** SPEC §7's exact expression; `matches` requires the whole string. */
        private val ID = Regex("[a-z0-9]+(\\.[a-z0-9-]+)+")

        fun isValidId(id: String): Boolean = ID.matches(id)

        /** @throws IllegalArgumentException if [id] is not a SPEC §7 mini app id. */
        fun of(id: String): MiniAppIdentity {
            require(isValidId(id)) { "not a SPEC §7 mini app id" }
            return MiniAppIdentity(id, digest(id))
        }
    }
}

/**
 * For whom the host app opens a mini app (SPEC §8.2). Only [key], a digest, is recorded and passed on, and the
 * mini app never learns of it. The host app must not give one name to two people, also not one after the other.
 */
class HostAccount private constructor(val key: String) {
    override fun equals(other: Any?) = other is HostAccount && other.key == key

    override fun hashCode() = key.hashCode()

    override fun toString() = "HostAccount($key)"

    companion object {
        /** The host app has no accounts. */
        val NONE = HostAccount("none")

        /**
         * The account with a name that stays the same as long as the account exists, such as its user id.
         *
         * @throws IllegalArgumentException if [name] is empty, or is not well-formed and so has no UTF-8 form.
         */
        fun named(name: String): HostAccount {
            require(name.isNotEmpty() && Charsets.UTF_8.newEncoder().canEncode(name)) { "not the name of an account" }
            return HostAccount(digest(name))
        }
    }
}

private const val ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"

/** SHA-256 over the UTF-8 bytes, as lowercase base32. */
private fun digest(text: String): String = buildString {
    var buffer = 0
    var bits = 0
    for (byte in MessageDigest.getInstance("SHA-256").digest(text.toByteArray())) {
        // At most 12 pending bits remain significant; keep the buffer small.
        buffer = ((buffer shl 8) or (byte.toInt() and 0xff)) and 0xffff
        bits += 8
        while (bits >= 5) {
            bits -= 5
            append(ALPHABET[(buffer shr bits) and 31])
        }
    }
    if (bits > 0) append(ALPHABET[(buffer shl (5 - bits)) and 31])
}
