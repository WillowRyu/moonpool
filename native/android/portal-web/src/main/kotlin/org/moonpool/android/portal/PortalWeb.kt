package org.moonpool.android.portal

import android.annotation.SuppressLint
import android.content.Context
import android.net.Uri
import android.os.Looper
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.Profile
import androidx.webkit.WebSettingsCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.CharBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import org.moonpool.android.http.ServiceOrigins

/**
 * Trusted host registration: an exact app id, the asset directory holding its package, and its remote images.
 *
 * @param services the HTTPS origins the app may reach with `http.request` (SPEC §8.6 and §8.7), such as
 *   `https://api.example.com`, in their canonical spelling. Portals of one app share one session with them.
 */
class MiniAppRegistration(
    val id: String,
    val packageRoot: String,
    val images: RemoteImageRegistration = RemoteImageRegistration(),
    val services: List<String> = emptyList(),
)

/**
 * A registered package that passed every check that needs no store. It holds no
 * state of any Portal, so several may open it.
 */
class InspectedPackage internal constructor(
    val identity: MiniAppIdentity,
    /** The exact text of the package's `moonpool.json`. */
    val manifest: String,
    /** The service origins of the registration, all of them valid. */
    val services: List<String>,
    internal val entryUrl: String,
    internal val registration: MiniAppRegistration,
)

/** The result of [PortalWeb.inspect]. */
sealed interface Inspection {
    class Accepted(val app: InspectedPackage) : Inspection

    class Refused(val refusal: Refusal) : Inspection
}

/** The result of [PortalWeb.open]. */
sealed interface PortalOpening {
    class Opened(val portal: Portal) : PortalOpening

    /**
     * The WebView stays the caller's and holds no guest content. It may already
     * be bound to the app's Profile, which cannot be undone, so the caller must
     * destroy it and never reuse it for other content.
     */
    class Refused(val refusal: Refusal) : PortalOpening
}

/**
 * The channel between one Portal's guest and its host (SPEC §3.1 and §9.1).
 * Called on the UI thread.
 */
interface PortalBridge {
    /**
     * Prepares the Portal's WebView, which has its store and has loaded nothing.
     * Throwing refuses the Portal.
     */
    fun install(portal: Portal)

    /** Ends the bridge for good. The Portal is already inactive and still has its WebView. */
    fun retire()
}

/**
 * Answers every request for a Moonpool origin from the Portal's [loader]
 * (SPEC §8.3 and §8.5) and keeps the WebView on the app's own documents (§9.2). Each
 * Portal has a client of its own, for as long as its WebView lives. Hosts may subclass it
 * to observe requests; an override must ask this method and keep every answer it gives.
 */
open class PortalWebViewClient(val loader: PackageLoader) : WebViewClient() {
    /** Set before the client gets its WebView. */
    @Volatile
    internal var guard: NavigationGuard? = null

    final override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean =
        guard?.cancels(request) ?: true

    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
        checkNotNull(guard) { "PortalWeb.open installs this client" }.answer(request)

    /**
     * Ends the Portal, whose page is gone. WebView asks each view that the lost process
     * served, and ends the host app unless all of them answer true.
     */
    final override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
        guard?.rendererGone()
        return true
    }
}

/** Until a Portal has the WebView, or its owner has destroyed it: a lost process must not end the host app. */
private object UnopenedClient : WebViewClient() {
    override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail) = true
}

/**
 * Admits registered mini apps into fresh WebViews: [inspect] the package,
 * [prepareStore], then [open], which binds the WebView to the app's store, passes
 * the store gate and loads the entry (SPEC §8.2–§8.4).
 *
 * The library writes no cookies and hands out no Profile or cookie manager.
 * Host code must not reach a `moonpool-v1-*` Profile any other way, or the
 * gate can no longer account for every writer.
 *
 * @param cookies may wrap the store's cookie operations, for tests; it never
 *   sees the Profile or its cookie manager.
 * @param links opens the links that the user taps and that lead out of a mini app.
 *   Without it they end the Portal.
 * @param listener hears of each Portal admitted here that ends without
 *   [Portal.close], also when another instance's admission was refused.
 */
class PortalWeb(
    private val registry: PortalRegistry,
    private val cookies: (StoreCookies) -> StoreCookies = { it },
    private val links: ExternalLinks? = null,
    private val listener: PortalRetirementListener? = null,
) {
    /**
     * The checks that need no store: the registration, the package's manifest
     * and its entry (SPEC §5.2, §7, §8.3, §8.5 and §8.6). They change nothing.
     */
    fun inspect(context: Context, registration: MiniAppRegistration): Inspection {
        if (!MiniAppIdentity.isValidId(registration.id)) return Inspection.Refused(Refusal.INVALID_ID)
        if (!PackageLoader.isValidRoot(registration.packageRoot)) {
            return Inspection.Refused(Refusal.INVALID_PACKAGE_ROOT)
        }
        val identity = MiniAppIdentity.of(registration.id)
        if (RemoteImages.of(registration.images) == null) {
            return Inspection.Refused(Refusal.INVALID_IMAGE_REGISTRATION)
        }
        if (ServiceOrigins.of(registration.services) == null) {
            return Inspection.Refused(Refusal.INVALID_SERVICE_REGISTRATION)
        }
        val loader = try {
            loader(context, identity, registration)
        } catch (conflict: PackageLoader.ImageConflictException) {
            return Inspection.Refused(Refusal.IMAGE_ROUTE_CONFLICT)
        }

        val text = readManifest(context, registration.packageRoot)
            ?: return Inspection.Refused(Refusal.MANIFEST_UNREADABLE)
        val manifest = try {
            PackageManifest.parse(text)
        } catch (invalid: PackageManifest.InvalidManifestException) {
            return Inspection.Refused(Refusal.MANIFEST_INVALID)
        }
        if (manifest.id != identity.id) return Inspection.Refused(Refusal.MANIFEST_MISMATCH)
        if (manifest.protocolVersion != PROTOCOL_VERSION) return Inspection.Refused(Refusal.PROTOCOL_UNSUPPORTED)
        val entryUrl = entryUrl(identity, manifest.entrySegments)
            ?: return Inspection.Refused(Refusal.ENTRY_UNREPRESENTABLE)
        // The package lacks its entry, or the loader would have refused this path.
        if (loader.isRemoteImage(manifest.entrySegments.joinToString("/"))) {
            return Inspection.Refused(Refusal.IMAGE_ROUTE_CONFLICT)
        }
        return Inspection.Accepted(InspectedPackage(identity, text, registration.services.toList(), entryUrl, registration))
    }

    /**
     * Makes the app's store if this is its first start, and otherwise verifies
     * it (SPEC §8.2). Every opening needs this first, because emptying a new store
     * takes a moment. Call on the UI thread. [result] runs there exactly once,
     * after this call has returned; null means that [open] may follow.
     */
    fun prepareStore(app: InspectedPackage, result: (Refusal?) -> Unit) {
        check(Looper.myLooper() == Looper.getMainLooper()) { "PortalWeb.prepareStore runs on the UI thread" }
        registry.prepare(app.identity) { outcome ->
            val refusal = (outcome as? PortalRegistry.Outcome.Refused)?.refusal
            refusal?.let { refuse(StoreGate.forProfile(app.identity.profileName), it) }
            result(refusal)
        }
    }

    /**
     * [inspect]s the registered package and opens it without a bridge. An app
     * whose store has not been through [prepareStore] is refused here too.
     */
    fun open(
        webView: WebView,
        registration: MiniAppRegistration,
        client: (PackageLoader) -> PortalWebViewClient = ::PortalWebViewClient,
    ): PortalOpening = when (val inspection = inspect(webView.context, registration)) {
        is Inspection.Refused -> PortalOpening.Refused(inspection.refusal)
        is Inspection.Accepted -> open(webView, inspection.app, null, client)
    }

    /**
     * Call on the UI thread, after [prepareStore], with a WebView that has not been used. Each step
     * must succeed before the next starts, and only the final step loads guest
     * content, so a refusal leaves the WebView empty. The whole sequence runs in
     * one call, so no other admission or store operation of this library can
     * come between the gate and the load.
     */
    // The registry refuses UNSUPPORTED without MULTI_PROFILE before the Profile calls.
    // JavaScript is the mini app's runtime; the policy and loader bound what it reaches.
    // The switch of the back/forward cache is experimental in androidx.webkit 1.14.
    @SuppressLint("RequiresFeature", "SetJavaScriptEnabled", "UnsafeOptInUsageError")
    fun open(
        webView: WebView,
        app: InspectedPackage,
        bridge: PortalBridge?,
        client: (PackageLoader) -> PortalWebViewClient = ::PortalWebViewClient,
    ): PortalOpening {
        check(Looper.myLooper() == Looper.getMainLooper()) { "PortalWeb.open runs on the UI thread" }
        val identity = app.identity
        val loader = loader(webView.context, identity, app.registration)
        val gate = StoreGate.forProfile(identity.profileName)
        val created = when (val outcome = registry.bind(identity)) {
            is PortalRegistry.Outcome.Refused -> return refuse(gate, outcome.refusal)
            is PortalRegistry.Outcome.Bound -> outcome.created
        }

        // SPEC §8.2: select the app's Profile before the WebView is used.
        WebViewCompat.setProfile(webView, identity.profileName)
        webView.webViewClient = UnopenedClient
        val profile = WebViewCompat.getProfile(webView)
        if (profile.name != identity.profileName) return PortalOpening.Refused(Refusal.PROFILE_NOT_APPLIED)
        gate.admit({ cookies(ProfileCookies(profile)) }, webView)?.let { return refuse(gate, it) }

        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            // SPEC §9.2: a new window would be a navigation of this one, and the guard is asked.
            setSupportMultipleWindows(false)
            javaScriptCanOpenWindowsAutomatically = false
            // Otherwise WebView opens the addresses that a device's administrator lists in other apps,
            // without a tap and without asking the guard.
            if (WebViewFeature.isFeatureSupported(WebViewFeature.ENTERPRISE_AUTHENTICATION_APP_LINK_POLICY)) {
                WebSettingsCompat.setEnterpriseAuthenticationAppLinkPolicyEnabled(this, false)
            }
            // SPEC §5.2: a document from this cache comes back without a start that could be admitted.
            if (WebViewFeature.isFeatureSupported(WebViewFeature.BACK_FORWARD_CACHE)) {
                WebSettingsCompat.setBackForwardCacheEnabled(this, false)
            }
        }
        val portal = Portal(identity, webView, app.entryUrl, loader, created, gate, listener, bridge)
        val guard = NavigationGuard(portal, links)
        portal.guard = guard
        webView.webViewClient = client(loader).also {
            check(it.guard == null) { "a client serves one Portal" }
            it.guard = guard
        }
        if (!portal.connect()) return PortalOpening.Refused(Refusal.BRIDGE_UNSUPPORTED)
        webView.loadUrl(app.entryUrl)
        gate.live.add(portal)
        return PortalOpening.Opened(portal)
    }

    /** Each Portal has its own loader, because ending a Portal ends its loader's image requests. */
    private fun loader(context: Context, identity: MiniAppIdentity, registration: MiniAppRegistration) =
        PackageLoader(context.assets, identity, registration.packageRoot, registration.images)

    /** A store refusal also retires the store's live Portals (SPEC §8.2.2). */
    private fun refuse(gate: StoreGate, refusal: Refusal): PortalOpening.Refused {
        if (refusal.retiresStore) gate.retire(refusal)
        return PortalOpening.Refused(refusal)
    }

    private fun readManifest(context: Context, packageRoot: String): String? = try {
        val bytes = context.assets.open("$packageRoot/moonpool.json").use { it.readBytes() }
        Charsets.UTF_8.newDecoder()
            .onMalformedInput(CodingErrorAction.REPORT)
            .onUnmappableCharacter(CodingErrorAction.REPORT)
            .decode(ByteBuffer.wrap(bytes))
            .toString()
    } catch (unreadable: IOException) {
        null
    } catch (notUtf8: CharacterCodingException) {
        null
    }

    /** The entry's URL; null if a segment is not well-formed UTF-16 and so has no UTF-8 form. */
    private fun entryUrl(identity: MiniAppIdentity, segments: List<String>): String? {
        val encoder = Charsets.UTF_8.newEncoder()
            .onMalformedInput(CodingErrorAction.REPORT)
            .onUnmappableCharacter(CodingErrorAction.REPORT)
        for (segment in segments) {
            try {
                encoder.encode(CharBuffer.wrap(segment))
            } catch (invalid: CharacterCodingException) {
                return null
            }
        }
        return identity.origin + "/" + segments.joinToString("/") { Uri.encode(it) }
    }

    private companion object {
        /** SPEC §5.2: the one protocol profile a native host serves. */
        const val PROTOCOL_VERSION = "0.2"
    }
}
