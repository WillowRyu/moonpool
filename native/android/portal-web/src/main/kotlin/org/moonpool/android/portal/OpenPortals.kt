package org.moonpool.android.portal

import android.content.ComponentCallbacks2
import android.content.Context
import android.content.res.Configuration
import android.os.Handler
import android.os.Looper

/**
 * The open Portals of this process, those of all mini apps together (ADR 0060).
 *
 * Each of them costs memory, also when nobody sees it. So at most [limit] stay open, unless more are visible: opening
 * one more ends the one that has been hidden longest, as [Refusal.EVICTED]. A memory warning of the system ends every
 * hidden one. If none is visible, the one that was seen last stays, because an app that goes to the background hides
 * that one too. A visible Portal never ends for another, and opening never fails for the number.
 *
 * The host says with [Portal.setShown] what is hidden. Without that nothing counts as hidden and nothing ends here.
 */
object OpenPortals {
    /** For the whole process. Set it on the UI thread; a smaller number takes effect at once. */
    var limit = 3
        set(value) {
            check(Looper.myLooper() == Looper.getMainLooper()) { "OpenPortals.limit is set on the UI thread" }
            require(value >= 1) { "one Portal at least can be open" }
            field = value
            makeRoom()
        }

    private val main = Handler(Looper.getMainLooper())
    private val open = LinkedHashSet<Portal>()

    /** The one that has been hidden longest comes first. */
    private val hidden = LinkedHashSet<Portal>()

    /** Those that end as soon as their document knows that it is hidden. The value is the one attempt that may end it. */
    private val leaving = HashMap<Portal, Any>()
    private var listens = false

    internal fun opened(portal: Portal) {
        open += portal
        if (!listens) portal.webView.context.applicationContext.registerComponentCallbacks(Warnings)
        listens = true
        makeRoom()
    }

    internal fun shown(portal: Portal, shown: Boolean) {
        if (shown) {
            hidden -= portal
            leaving -= portal
        } else {
            hidden += portal
        }
        makeRoom()
    }

    internal fun ended(portal: Portal) {
        open -= portal
        hidden -= portal
        leaving -= portal
    }

    private fun makeRoom() {
        while (open.size - leaving.size > limit) leave(hidden.firstOrNull { it !in leaving } ?: return)
    }

    private fun warned() {
        val seenLast = if (hidden.size == open.size) hidden.lastOrNull() else null
        hidden.filter { it !== seenLast && it !in leaving }.forEach(::leave)
    }

    /** SPEC §4.9: a planned end. The host hears of it later and never while it opens or hides a Portal. */
    private fun leave(portal: Portal) {
        val attempt = Any()
        leaving[portal] = attempt
        val end = Runnable { if (leaving[portal] === attempt) portal.fail(Refusal.EVICTED) }
        portal.tellHidden { main.post(end) }
        // The mini app may keep its runtime busy, and then it does not hear of its end.
        main.postDelayed(end, LONGEST_WAIT_MS)
    }

    private object Warnings : ComponentCallbacks2 {
        override fun onTrimMemory(level: Int) {
            if (level in SHORTAGES) warned()
        }

        override fun onConfigurationChanged(newConfig: Configuration) = Unit

        @Deprecated("Android calls onTrimMemory too, and that earlier")
        override fun onLowMemory() = Unit
    }

    private const val LONGEST_WAIT_MS = 1_000L

    /** The other levels say only that the user has left the app, or that nothing needs to be done yet. */
    @Suppress("DEPRECATION") // Android 14 to 17 send none of these.
    private val SHORTAGES = setOf(
        ComponentCallbacks2.TRIM_MEMORY_RUNNING_LOW, ComponentCallbacks2.TRIM_MEMORY_RUNNING_CRITICAL,
        ComponentCallbacks2.TRIM_MEMORY_MODERATE, ComponentCallbacks2.TRIM_MEMORY_COMPLETE,
    )
}
