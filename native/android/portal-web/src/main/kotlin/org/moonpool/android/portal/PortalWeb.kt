package org.moonpool.android.portal

import android.annotation.SuppressLint
import android.net.Uri
import android.os.Looper
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.Profile
import androidx.webkit.WebViewCompat
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.CharBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction

/** Trusted host registration: an exact app id, the asset directory holding its package, and its remote images. */
class MiniAppRegistration(
    val id: String,
    val packageRoot: String,
    val images: RemoteImageRegistration = RemoteImageRegistration(),
)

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
 * Answers every request for a Moonpool origin from the Portal's [loader]
 * (SPEC §8.3 and §8.5). Hosts may subclass it to observe requests; an override must
 * keep the loader's answer for every request the loader handles.
 */
open class PortalWebViewClient(val loader: PackageLoader) : WebViewClient() {
    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
        loader.respond(request.method, request.url)?.toWebResourceResponse()
}

/**
 * Admits registered mini apps into fresh WebViews: binds each to its app's
 * store, passes the store gate and loads the entry (SPEC §8.2–§8.4).
 *
 * The library writes no cookies and hands out no Profile or cookie manager.
 * Host code must not reach a `moonpool-v1-*` Profile any other way, or the
 * gate can no longer account for every writer.
 *
 * @param cookies may wrap the store's cookie operations, for tests; it never
 *   sees the Profile or its cookie manager.
 * @param listener hears of each Portal admitted here that a store refusal
 *   retires, whichever instance's admission was refused.
 */
class PortalWeb(
    private val registry: PortalRegistry,
    private val cookies: (StoreCookies) -> StoreCookies = { it },
    private val listener: PortalRetirementListener? = null,
) {
    /**
     * Call on the UI thread with a WebView that has not been used. Each step
     * must succeed before the next starts, and only the final step loads guest
     * content, so a refusal leaves the WebView empty. The whole sequence runs in
     * one call, so no other admission or store operation of this library can
     * come between the gate and the load.
     */
    // The registry refuses UNSUPPORTED without MULTI_PROFILE before the Profile calls.
    // JavaScript is the mini app's runtime; the policy and loader bound what it reaches.
    @SuppressLint("RequiresFeature", "SetJavaScriptEnabled")
    fun open(
        webView: WebView,
        registration: MiniAppRegistration,
        client: (PackageLoader) -> PortalWebViewClient = ::PortalWebViewClient,
    ): PortalOpening {
        check(Looper.myLooper() == Looper.getMainLooper()) { "PortalWeb.open runs on the UI thread" }
        if (!MiniAppIdentity.isValidId(registration.id)) return PortalOpening.Refused(Refusal.INVALID_ID)
        if (!PackageLoader.isValidRoot(registration.packageRoot)) {
            return PortalOpening.Refused(Refusal.INVALID_PACKAGE_ROOT)
        }
        val identity = MiniAppIdentity.of(registration.id)
        if (RemoteImages.of(registration.images) == null) {
            return PortalOpening.Refused(Refusal.INVALID_IMAGE_REGISTRATION)
        }
        val loader = try {
            PackageLoader(webView.context.assets, identity, registration.packageRoot, registration.images)
        } catch (conflict: PackageLoader.ImageConflictException) {
            return PortalOpening.Refused(Refusal.IMAGE_ROUTE_CONFLICT)
        }

        val text = readManifest(webView, registration.packageRoot)
            ?: return PortalOpening.Refused(Refusal.MANIFEST_UNREADABLE)
        val manifest = try {
            PackageManifest.parse(text)
        } catch (invalid: PackageManifest.InvalidManifestException) {
            return PortalOpening.Refused(Refusal.MANIFEST_INVALID)
        }
        if (manifest.id != identity.id) return PortalOpening.Refused(Refusal.MANIFEST_MISMATCH)
        val entryUrl = entryUrl(identity, manifest.entrySegments)
            ?: return PortalOpening.Refused(Refusal.ENTRY_UNREPRESENTABLE)
        // The package lacks its entry, or the loader would have refused this path.
        if (loader.isRemoteImage(manifest.entrySegments.joinToString("/"))) {
            return PortalOpening.Refused(Refusal.IMAGE_ROUTE_CONFLICT)
        }

        val gate = StoreGate.forProfile(identity.profileName)
        val created = when (val outcome = registry.bind(identity)) {
            is PortalRegistry.Outcome.Refused -> return refuse(gate, outcome.refusal)
            is PortalRegistry.Outcome.Bound -> outcome.created
        }

        // SPEC §8.2: select the app's Profile before the WebView is used.
        WebViewCompat.setProfile(webView, identity.profileName)
        val profile = WebViewCompat.getProfile(webView)
        if (profile.name != identity.profileName) return PortalOpening.Refused(Refusal.PROFILE_NOT_APPLIED)
        gate.admit({ cookies(ProfileCookies(profile)) }, webView)?.let { return refuse(gate, it) }

        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
        }
        webView.webViewClient = client(loader)
        val portal = Portal(identity, webView, entryUrl, loader, created, gate, listener)
        webView.loadUrl(entryUrl)
        gate.live.add(portal)
        return PortalOpening.Opened(portal)
    }

    /** A store refusal also retires the store's live Portals (SPEC §8.2.2). */
    private fun refuse(gate: StoreGate, refusal: Refusal): PortalOpening.Refused {
        if (refusal.retiresStore) gate.retire(refusal)
        return PortalOpening.Refused(refusal)
    }

    private fun readManifest(webView: WebView, packageRoot: String): String? = try {
        val bytes = webView.context.assets.open("$packageRoot/moonpool.json").use { it.readBytes() }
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
}
