package org.moonpool.android.guest

import android.content.Context
import org.moonpool.android.host.readPackagedScript

/**
 * G01: the script WebView runs at the start of every guest document. Both parts
 * are this library's own assets and must match the hashes compiled into it.
 */
object GuestScripts {
    /** Returns null when either part is missing or differs from its build. */
    fun load(context: Context): String? {
        val client = readPackagedScript(context, "moonpool/client.js", BuildConfig.CLIENT_BUNDLE_SHA256)
        val adapter = readPackagedScript(context, "moonpool/guest-adapter.js", BuildConfig.GUEST_ADAPTER_SHA256)
        if (client == null || adapter == null) return null
        // One function around both keeps the bundle's variable off the page's window. It is strict, because the page can
        // change the built-in functions that both call. From the call stack such a function could get the caller, and
        // the object on which that was called: the channel. A strict caller gives it neither.
        return "(() => {\n'use strict';\n$client\n$adapter\n})();"
    }
}
