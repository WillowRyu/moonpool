package org.moonpool.android.portal

import android.annotation.SuppressLint
import android.net.Uri
import android.os.Looper
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.WebViewCompat
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.CharBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction

/** Trusted host registration: an exact app id and the asset directory holding its package. */
class MiniAppRegistration(val id: String, val packageRoot: String)

/** The result of [PortalWeb.open]. */
sealed interface PortalOpening {
    class Opened(val identity: MiniAppIdentity, val created: Boolean, val entryUrl: String, val loader: PackageLoader) :
        PortalOpening

    class Refused(val refusal: Refusal) : PortalOpening
}

/**
 * Answers every request for a Moonpool origin from the Portal's [loader]
 * (SPEC §8.3). Hosts may subclass it to observe requests; an override must
 * keep the loader's answer for every request the loader handles.
 */
open class PortalWebViewClient(val loader: PackageLoader) : WebViewClient() {
    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
        loader.respond(request.method, request.url)?.toWebResourceResponse()
}

/**
 * T38 part 1: binds a fresh guest WebView to its registered app and loads the
 * entry. Part 2 adds cookie admission (SPEC §8.2.2) and store eligibility
 * (SPEC §8.4) before the load; until then this is not a conforming admission.
 */
object PortalWeb {
    /**
     * Call on the UI thread with a WebView that has not been used. Each step
     * must succeed before the next starts, and only the final step loads guest
     * content, so a refusal leaves the WebView empty.
     */
    // The registry refuses UNSUPPORTED without MULTI_PROFILE before the Profile calls.
    // JavaScript is the mini app's runtime; the policy and loader bound what it reaches.
    @SuppressLint("RequiresFeature", "SetJavaScriptEnabled")
    fun open(
        webView: WebView,
        registration: MiniAppRegistration,
        registry: PortalRegistry,
        client: (PackageLoader) -> PortalWebViewClient = ::PortalWebViewClient,
    ): PortalOpening {
        check(Looper.myLooper() == Looper.getMainLooper()) { "PortalWeb.open runs on the UI thread" }
        if (!MiniAppIdentity.isValidId(registration.id)) return PortalOpening.Refused(Refusal.INVALID_ID)
        if (!PackageLoader.isValidRoot(registration.packageRoot)) {
            return PortalOpening.Refused(Refusal.INVALID_PACKAGE_ROOT)
        }
        val identity = MiniAppIdentity.of(registration.id)
        val loader = PackageLoader(webView.context.assets, identity, registration.packageRoot)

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

        val created = when (val outcome = registry.bind(identity)) {
            is PortalRegistry.Outcome.Refused -> return PortalOpening.Refused(outcome.refusal)
            is PortalRegistry.Outcome.Bound -> outcome.created
        }

        // SPEC §8.2: select the app's Profile before the WebView is used.
        WebViewCompat.setProfile(webView, identity.profileName)
        if (WebViewCompat.getProfile(webView).name != identity.profileName) {
            return PortalOpening.Refused(Refusal.PROFILE_NOT_APPLIED)
        }
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
        }
        webView.webViewClient = client(loader)
        webView.loadUrl(entryUrl)
        return PortalOpening.Opened(identity, created, entryUrl, loader)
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
