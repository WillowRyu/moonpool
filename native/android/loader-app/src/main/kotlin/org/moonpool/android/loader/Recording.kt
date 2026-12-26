package org.moonpool.android.loader

import android.content.Context
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import java.io.ByteArrayInputStream
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.PortalWebViewClient
import org.moonpool.android.portal.StoreCookies

/** A WebView that records whether it was destroyed, so retirement and close can be observed. */
internal class TrackedWebView(context: Context) : WebView(context) {
    var destroyed = false
        private set

    override fun destroy() {
        destroyed = true
        super.destroy()
    }
}

/** Test-only sink: a request nothing else answers stops here instead of reaching the network. */
internal fun sinkResponse() = WebResourceResponse(
    "text/plain", "utf-8", 404, "Not Found", emptyMap(), ByteArrayInputStream(ByteArray(0)),
)

/** Records every request a Portal's WebView makes and how it was answered. */
internal class RecordingClient(loader: PackageLoader) : PortalWebViewClient(loader) {
    val requests = JSONArray()
    val errors = JSONArray()

    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse =
        record(request, super.shouldInterceptRequest(view, request))

    /** Without the library's guard, only the loader's own answer. */
    fun unguarded(request: WebResourceRequest): WebResourceResponse =
        record(request, loader.respond(request.method, request.url)?.toWebResourceResponse())

    private fun record(request: WebResourceRequest, answer: WebResourceResponse?): WebResourceResponse {
        synchronized(requests) {
            requests.put(
                JSONObject()
                    .put("url", request.url.toString())
                    .put("method", request.method)
                    .put("mainFrame", request.isForMainFrame)
                    .put("handled", answer != null)
                    .put("status", answer?.statusCode ?: JSONObject.NULL),
            )
        }
        return answer ?: sinkResponse()
    }

    override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
        synchronized(errors) {
            errors.put(
                JSONObject()
                    .put("url", request.url.toString())
                    .put("code", error.errorCode)
                    .put("description", error.description.toString())
                    .put("mainFrame", request.isForMainFrame),
            )
        }
    }
}

/**
 * For L06 to L11, where one page tries everything that the loader's policy forbids. In a Portal
 * the first frame or form that leaves the app ends it (T44), so this view asks the loader itself.
 */
internal class UnguardedWebView(context: Context) : WebView(context) {
    override fun setWebViewClient(client: WebViewClient) {
        val recorder = client as? RecordingClient ?: return super.setWebViewClient(client)
        super.setWebViewClient(object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) = recorder.unguarded(request)

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) =
                recorder.onReceivedError(view, request, error)
        })
    }
}

/**
 * Installed before `PortalWeb.open`: it stays only on a refused WebView, where
 * it records any request at all and answers it locally.
 */
internal class SinkClient : WebViewClient() {
    val requests = JSONArray()

    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
        synchronized(requests) {
            requests.put(JSONObject().put("url", request.url.toString()).put("mainFrame", request.isForMainFrame))
        }
        return sinkResponse()
    }
}

/**
 * Wraps the real [StoreCookies] and records each call in order. [Mode]
 * simulates the two failures the device cannot produce on demand.
 */
internal class RecordingCookies(private val real: StoreCookies, private val mode: Mode) : StoreCookies {
    enum class Mode { REAL, CHECK_FAILS, DENY_IGNORED }

    val events = JSONArray()

    override fun accepts() = real.accepts().also { events.put("accepts=$it") }

    override fun deny() {
        if (mode == Mode.DENY_IGNORED) {
            events.put("deny-ignored")
            return
        }
        real.deny()
        events.put("deny")
    }

    override fun acceptsThirdParty(webView: WebView) =
        real.acceptsThirdParty(webView).also { events.put("acceptsThirdParty=$it") }

    override fun denyThirdParty(webView: WebView) {
        real.denyThirdParty(webView)
        events.put("denyThirdParty")
    }

    override fun hasCookies(): Boolean {
        if (mode == Mode.CHECK_FAILS) {
            events.put("hasCookies!")
            throw IllegalStateException("simulated presence failure")
        }
        return real.hasCookies().also { events.put("hasCookies=$it") }
    }
}
