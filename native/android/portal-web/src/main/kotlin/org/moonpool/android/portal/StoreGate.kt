package org.moonpool.android.portal

import android.annotation.SuppressLint
import android.os.Looper
import android.util.Log
import android.view.ViewGroup
import android.webkit.WebView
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
     * itself only when the whole app is hidden, or the view is detached. Call on the UI thread;
     * after the end it does nothing.
     */
    fun setShown(shown: Boolean) {
        check(Looper.myLooper() == Looper.getMainLooper()) { "Portal.setShown runs on the UI thread" }
        if (!isActive) return
        if (shown) webView.onResume() else webView.onPause()
    }

    /**
     * SPEC §9.2: whether [ticket] is that of a main document which this Portal's loader has
     * served. Each is good once: a [PortalBridge] admits no document without it.
     */
    fun redeem(ticket: String): Boolean = isActive && guard?.redeem(ticket) == true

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
        attempt { webView.destroy() }
    }
}

/**
 * The admission state of one store in this process, UI thread only. Profiles
 * belong to the process, so there is one gate per Profile name however many
 * [PortalWeb] instances use it.
 */
internal class StoreGate private constructor() {
    val live = ArrayList<Portal>()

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
        private val gates = HashMap<String, StoreGate>()

        fun forProfile(name: String): StoreGate = gates.getOrPut(name) { StoreGate() }
    }
}

private inline fun attempt(step: () -> Unit) {
    try {
        step()
    } catch (ignored: Exception) {
        // Also a checked one of the host's Kotlin code. Cleanup continues; the Portal is already inactive.
    }
}
