package org.moonpool.android.host

import android.content.Context
import java.io.IOException
import java.security.MessageDigest

/**
 * A01: the two scripts a Portal runtime may evaluate. Both come from this
 * library's own assets and must match the hashes compiled into the library.
 */
internal class HostScripts private constructor(
    val adapter: String,
    val bundle: String,
) {
    companion object {
        private const val ADAPTER_ASSET = "moonpool/host-adapter.js"
        private const val BUNDLE_ASSET = "moonpool/host.js"

        /** Returns null when either asset is missing or differs from its build. */
        fun load(context: Context): HostScripts? {
            val adapter = readPackagedScript(context, ADAPTER_ASSET, BuildConfig.HOST_ADAPTER_SHA256) ?: return null
            val bundle = readPackagedScript(context, BUNDLE_ASSET, BuildConfig.HOST_BUNDLE_SHA256) ?: return null
            return HostScripts(adapter, bundle)
        }
    }
}

/**
 * The text of a script a Moonpool library packages as the asset [name], or null
 * when it is missing or its SHA-256 is not the one compiled into that library.
 */
fun readPackagedScript(context: Context, name: String, expectedSha256: String): String? {
    val bytes = try {
        context.assets.open(name).use { it.readBytes() }
    } catch (_: IOException) {
        return null
    }
    return if (sha256Hex(bytes) == expectedSha256) bytes.toString(Charsets.UTF_8) else null
}

internal fun sha256Hex(bytes: ByteArray): String = buildString(64) {
    for (byte in MessageDigest.getInstance("SHA-256").digest(bytes)) {
        appendHex(byte.toInt(), 2)
    }
}
