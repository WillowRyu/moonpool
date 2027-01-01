package org.moonpool.android.portal

import android.annotation.SuppressLint
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.view.ViewGroup
import android.webkit.WebView
import android.webkit.WebViewRenderProcess
import androidx.webkit.Profile

/**
 * The cookie operations admission needs on one app's Profile (SPEC §8.2.2).
 * There is deliberately no operation that writes a cookie. Called on the UI
 * thread; any exception counts as a failed step.
 */
interface StoreCookies {
    /** Whether the Profile accepts cookies at all. */
    fun accepts(): Boolean

    /** Stops the Profile from accepting, sending or storing cookies. */
    fun deny()

    fun acceptsThirdParty(webView: WebView): Boolean

    fun denyThirdParty(webView: WebView)

    /** Whether any cookie is stored anywhere in the Profile, for any domain. */
    fun hasCookies(): Boolean
}

/** The platform [StoreCookies]: the Profile's own cookie manager, never handed out. */
@SuppressLint("RequiresFeature") // A Profile exists only where MULTI_PROFILE is supported.
internal class ProfileCookies(profile: Profile) : StoreCookies {
    private val manager = profile.cookieManager

    override fun accepts() = manager.acceptCookie()

    override fun deny() = manager.setAcceptCookie(false)

    override fun acceptsThirdParty(webView: WebView) = manager.acceptThirdPartyCookies(webView)

    override fun denyThirdParty(webView: WebView) = manager.setAcceptThirdPartyCookies(webView, false)

    override fun hasCookies() = manager.hasCookies()
}

/** Hears about each Portal that ends without [Portal.close], before its WebView is cleaned up. */
fun interface PortalRetirementListener {
    fun retiring(portal: Portal, refusal: Refusal)
}

/**
 * One admitted mini app document in its WebView. The Portal owns the WebView
 * from admission on. Once inactive it never becomes active again; a new
 * admission makes a new Portal. The host calls [close] when it no longer shows
 * the Portal, at the latest when its Activity is destroyed, because the store's
 * gate keeps every live Portal for retirement.
 */
class Portal internal constructor(
    val identity: MiniAppIdentity,
    val account: HostAccount,
    val webView: WebView,
    val entryUrl: String,
    val loader: PackageLoader,
    /**
     * True if this process made the app's store. It does not say that the store
     * is empty now: an earlier Portal of this process may have used it.
     */
    val created: Boolean,
    private val gate: StoreGate,
    /** The listener of the [PortalWeb] that admitted this Portal. */
    internal val listener: PortalRetirementListener?,
    private val bridge: PortalBridge?,
) {
    /** Set before the Portal loads anything. */
    internal var guard: NavigationGuard? = null

    var isActive = true
        private set

    /** Why this Portal ended without [close]; null while active or after [close]. */
    var retiredBy: Refusal? = null
        private set

    /** Ends this Portal alone and keeps its store. Call on the UI thread; repeat calls do nothing. */
    fun close() {
        check(Looper.myLooper() == Looper.getMainLooper()) { "Portal.close runs on the UI thread" }
        if (!isActive) return
        isActive = false
        gate.live.remove(this)
        OpenPortals.ended(this)
        endReach()
        cleanUp()
    }

    /**
     * Ends this Portal alone, because something only it depends on has failed,
     * and tells its listener. Call on the UI thread; after the end it does nothing.
     */
    fun fail(refusal: Refusal) {
        check(Looper.myLooper() == Looper.getMainLooper()) { "Portal.fail runs on the UI thread" }
        if (isActive) gate.retire(listOf(this), refusal)
    }

    /**
     * Whether anybody can see this Portal. A hidden page goes on and keeps its calls, but it knows
     * that it is hidden, and WebView slows its timers and stops its animations. WebView finds out by
     * itself only when the whole app is hidden, or the view is detached. A hidden Portal can end to make room
     * ([OpenPortals]), and that not before this call has returned. Call on the UI thread;
     * after the end it does nothing.
     */
    fun setShown(shown: Boolean) {
        check(Looper.myLooper() == Looper.getMainLooper()) { "Portal.setShown runs on the UI thread" }
        if (!isActive) return
        if (shown) webView.onResume() else webView.onPause()
        OpenPortals.shown(this, shown)
    }

    /** [told] runs on the UI thread, perhaps never. */
    internal fun tellHidden(told: () -> Unit) {
        if (bridge == null) told() else attempt { bridge.tellHidden(told) }
    }

    /**
     * SPEC §9.2: whether [ticket] is that of a main document which this Portal's loader has
     * served. Each is good once: a [PortalBridge] admits no document without it.
     */
    fun redeem(ticket: String): Boolean {
        val good = isActive && guard?.redeem(ticket) == true
        // The host app may destroy the WebView before this Portal ends, and then nobody can tell any more.
        if (good) gate.pageRuns(webView)
        return good
    }

    /** Installs the bridge. If that fails, this Portal ends before it has loaded anything. */
    internal fun connect(): Boolean = try {
        bridge?.install(this)
        true
    } catch (failure: Exception) {
        isActive = false
        endReach()
        false
    }

    internal fun invalidate(refusal: Refusal) {
        isActive = false
        retiredBy = refusal
        OpenPortals.ended(this)
    }

    /** Ends what the guest could reach beyond its own package. The Portal is already inactive. */
    internal fun endReach() {
        attempt { bridge?.retire() }
        attempt { loader.endImages() }
    }

    /** Attempts every step even if an earlier one fails. */
    internal fun cleanUp() {
        attempt { webView.stopLoading() }
        attempt { (webView.parent as? ViewGroup)?.removeView(webView) }
        gate.pageEnds(webView)
        attempt { webView.destroy() }
    }
}

/**
 * The right to open one Portal of an app for one account, from [PortalWeb.reserve] on. As long as it or its Portal
 * is there, the app does not open for another account. Every reservation ends with [PortalWeb.open] or
 * [close]. UI thread only.
 */
class PortalReservation internal constructor(
    val app: InspectedPackage,
    val account: HostAccount,
    internal val gate: StoreGate,
    private val onEnded: (Refusal) -> Unit,
) {
    /** Why this cannot be opened any more, or null. */
    var refusal: Refusal? = null
        private set

    /** Gives the reservation up. Repeat calls do nothing, and neither do those after [PortalWeb.open]. */
    fun close() {
        gate.reservations.remove(this)
    }

    /** Refuses it from the beginning. */
    internal fun refuse(refusal: Refusal) {
        this.refusal = refusal
    }

    internal fun end(refusal: Refusal) {
        refuse(refusal)
        try {
            onEnded(refusal)
        } catch (failure: Exception) {
            Log.e("Moonpool", "the listener of a reservation failed", failure)
        }
    }
}

/**
 * The admission state of one store in this process, UI thread only. Profiles
 * belong to the process, so there is one gate per Profile name however many
 * [PortalWeb] instances use it.
 */
internal class StoreGate private constructor() {
    val live = ArrayList<Portal>()

    /** The Portals that are being prepared, or wait to be opened. */
    val reservations = ArrayList<PortalReservation>()

    /** The processes that run the pages of this store, or have run them. */
    private val processes = LinkedHashSet<WebViewRenderProcess>()

    /** When the last of these pages ended, in the time of [SystemClock.uptimeMillis]. */
    private var lastEnd: Long? = null

    /** Whether this process installed deny on the Profile and has seen it hold since. */
    private var denyInstalled = false

    /**
     * SPEC §8.2.2: install and read back the policy, then check the whole store.
     * Returns the refusal, or null when the store may be admitted now.
     */
    fun admit(open: () -> StoreCookies, webView: WebView): Refusal? {
        // Until the policy reads back again, the store counts as not denied.
        val installedBefore = denyInstalled
        denyInstalled = false
        val cookies: StoreCookies
        try {
            cookies = open()
            if (installedBefore && cookies.accepts()) return Refusal.POLICY_LOST
            cookies.deny()
            if (cookies.accepts()) return Refusal.POLICY_UNVERIFIED
            cookies.denyThirdParty(webView)
            if (cookies.acceptsThirdParty(webView)) return Refusal.POLICY_UNVERIFIED
            denyInstalled = true
        } catch (failure: RuntimeException) {
            return Refusal.POLICY_UNVERIFIED
        }
        val present = try {
            cookies.hasCookies()
        } catch (failure: RuntimeException) {
            return Refusal.COOKIE_CHECK_FAILED
        }
        return if (present) Refusal.COOKIES_PRESENT else null
    }

    fun isTakenByOtherThan(account: HostAccount) =
        live.any { it.account != account } || reservations.any { it.account != account }

    /** SPEC §8.2: ends everything that uses this store or is about to. */
    fun end(refusal: Refusal) {
        val waiting = reservations.toList()
        reservations.clear()
        waiting.forEach { it.end(refusal) }
        retire(refusal)
    }

    fun pageRuns(webView: WebView) = attempt { webView.webViewRenderProcess?.let(processes::add) }

    /** [webView] is about to be destroyed. */
    fun pageEnds(webView: WebView) {
        pageRuns(webView)
        lastEnd = SystemClock.uptimeMillis()
    }

    /**
     * Runs [then] once none of the pages that have ended here can write into the store any more. Their process goes with
     * the last of them, but not at once, and not while a request of theirs goes on. What it has sent may still be on
     * its way after that (ADR 0055).
     */
    fun whenPagesAreGone(then: () -> Unit) {
        val now = SystemClock.uptimeMillis()
        // It answers whether there was still a process to end.
        if (processes.count { it.terminate() } > 0) lastEnd = now else processes.clear()
        val wait = (lastEnd ?: (now - AFTERLIFE_MS)) + AFTERLIFE_MS - now
        if (wait <= 0) then() else Handler(Looper.getMainLooper()).postDelayed({ whenPagesAreGone(then) }, wait)
    }

    /** SPEC §8.2.2: retires every live Portal on this store. */
    fun retire(refusal: Refusal) = retire(live.toList(), refusal)

    /**
     * Retires [portals]: all become inactive before the bridge or WebView of any
     * is cleaned up, and a failing step does not stop the others.
     */
    fun retire(portals: List<Portal>, refusal: Refusal) {
        live.removeAll(portals)
        portals.forEach { it.invalidate(refusal) }
        portals.forEach { it.endReach() }
        for (portal in portals) {
            // Each Portal's own host hears of it, whichever PortalWeb was refused.
            try {
                portal.listener?.retiring(portal, refusal)
            } catch (failure: Exception) {
                Log.e("Moonpool", "the host's listener failed", failure)
            }
            portal.cleanUp()
        }
    }

    companion object {
        /** Ten times the longest that was measured on a busy device. */
        private const val AFTERLIFE_MS = 500L

        private val gates = HashMap<String, StoreGate>()

        fun forProfile(name: String): StoreGate = gates.getOrPut(name) { StoreGate() }

        /** Ends everything that is open for the account with this [HostAccount.key] or is about to be. */
        fun endAccount(key: String, refusal: Refusal) {
            // A store is there for one account at a time.
            gates.values.filter { gate -> gate.live.any { it.account.key == key } || gate.reservations.any { it.account.key == key } }
                .forEach { it.end(refusal) }
        }
    }
}

private inline fun attempt(step: () -> Unit) {
    try {
        step()
    } catch (ignored: Exception) {
        // Also a checked one of the host's Kotlin code. Cleanup continues; the Portal is already inactive.
    }
}
