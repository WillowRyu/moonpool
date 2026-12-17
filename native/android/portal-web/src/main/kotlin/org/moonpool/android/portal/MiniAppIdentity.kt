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
        private const val ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"

        fun isValidId(id: String): Boolean = ID.matches(id)

        /** @throws IllegalArgumentException if [id] is not a SPEC §7 mini app id. */
        fun of(id: String): MiniAppIdentity {
            require(isValidId(id)) { "not a SPEC §7 mini app id" }
            val digest = MessageDigest.getInstance("SHA-256").digest(id.toByteArray(Charsets.US_ASCII))
            return MiniAppIdentity(id, base32(digest))
        }

        private fun base32(bytes: ByteArray): String = buildString {
            var buffer = 0
            var bits = 0
            for (byte in bytes) {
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
    }
}
