package org.moonpool.android.bridge

import android.content.Context
import android.net.Uri
import android.os.SystemClock
import android.view.InputDevice
import android.view.MotionEvent
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.ProfileStore
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import java.io.ByteArrayInputStream
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.GuestChannel
import org.moonpool.android.guest.GuestHost
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.InspectedPackage
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.Portal
import org.moonpool.android.portal.PortalBridge
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.PortalWebViewClient
import org.moonpool.android.portal.Refusal
import org.moonpool.android.portal.RemoteImageRegistration

/** What the scenarios need from the activity: its context, UI thread, layout and page reads. */
internal interface Harness {
    val context: Context

    fun <T> onUi(block: () -> T): T

    /** UI thread: shows [webView] in the Portal area. */
    fun attach(webView: WebView)

    /**
     * Driver thread: the JSON value of [script], which must return a JSON
     * string; null for a JSON null or if the document went away first.
     */
    fun evaluate(webView: WebView, script: String): Any?

    /** Driver thread: the whole app goes to the background, like after a press of Home. */
    fun leave()

    /** Driver thread: the app is shown again. */
    fun comeBack()

    /** Driver thread: the script that runs the scenarios does what an app cannot, and puts what it sees into the report. */
    fun ask(what: String)
}

internal fun registration(
    app: String,
    images: RemoteImageRegistration = RemoteImageRegistration(),
    services: List<String> = emptyList(),
) = MiniAppRegistration(app, "moonpool-apps/$app", images, services)

/** Driver thread: makes or verifies the app's store, which [PortalWeb.open] needs. */
internal fun Harness.prepareStore(web: PortalWeb, app: InspectedPackage) {
    val answer = CompletableFuture<Refusal?>()
    onUi {
        val reservation = web.reserve(app, HostAccount.NONE)
        web.prepareStore(reservation) {
            reservation.close()
            answer.complete(it)
        }
    }
    check(answer.get(60, TimeUnit.SECONDS) == null) { "no store for ${app.identity.id}" }
}

/** UI thread: opens [app] in a host without accounts, after [prepareStore]. */
internal fun PortalWeb.open(
    webView: WebView,
    app: InspectedPackage,
    bridge: PortalBridge?,
    client: (PackageLoader) -> PortalWebViewClient = ::PortalWebViewClient,
) = open(webView, reserve(app, HostAccount.NONE), bridge, client)

/** Driver thread: waits until [read] gives a value. */
internal fun <T : Any> poll(what: String, read: () -> T?): T {
    val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(60)
    while (System.nanoTime() < deadline) {
        read()?.let { return it }
        Thread.sleep(50)
    }
    error("no $what")
}

/** Replaces a page with a main document that has its URL and origin, but that the package loader did not serve. */
internal const val TO_SCRIPTED = "location.href = \"javascript:'<!doctype html><title>Made by script</title>'\""

/** Long enough for a text that must not arrive to have arrived. */
internal fun settle() = Thread.sleep(400)

/** UI thread: a finger in the middle of the page. */
internal fun WebView.tap() {
    val now = SystemClock.uptimeMillis()
    for ((at, action) in listOf(now to MotionEvent.ACTION_DOWN, now + 60 to MotionEvent.ACTION_UP)) {
        val event = MotionEvent.obtain(now, at, action, width / 2f, height / 2f, 0)
        event.source = InputDevice.SOURCE_TOUCHSCREEN
        dispatchTouchEvent(event)
        event.recycle()
    }
}

/** A WebView that records whether it was destroyed. */
internal class TrackedWebView(context: Context) : WebView(context) {
    var destroyed = false
        private set

    override fun destroy() {
        destroyed = true
        super.destroy()
    }
}

/** A request as WebView makes one for a main document, after a tap of the user or without one. */
internal class MainRequest(private val url: String, private val tapped: Boolean = false) : WebResourceRequest {
    override fun getUrl(): Uri = Uri.parse(url)
    override fun isForMainFrame() = true
    override fun isRedirect() = false
    override fun hasGesture() = tapped
    override fun getMethod() = "GET"
    override fun getRequestHeaders() = emptyMap<String, String>()
}

/** The library's client. What the loader leaves to the network gets a small foreign page, so nothing reaches it. */
internal class LocalClient(loader: PackageLoader) : PortalWebViewClient(loader) {
    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse =
        super.shouldInterceptRequest(view, request)
            ?: WebResourceResponse("text/html", "utf-8", ByteArrayInputStream("<!doctype html><title>Elsewhere</title>".toByteArray()))
}

/** The documents of one WebView, as `t40-hook.js` lets the driver thread see them. */
internal class Page(private val harness: Harness, val webView: WebView) {
    /** Which document the last [awaitDocument] found. */
    var id = ""
        private set
    private var runs = 0

    /** Waits until a document other than the last one has loaded. */
    fun awaitDocument(): Page {
        id = poll("new document") {
            val shown = read("document.readyState === 'complete' ? (window.__t40?.id ?? null) : null")
            (shown as? String)?.takeIf { it != id }
        }
        return this
    }

    /** Runs [code], the body of an async function, and returns its `value` or `error`. */
    fun run(code: String): JSONObject {
        val name = start(code)
        return poll("outcome of $code") { outcome(name) }
    }

    /** Starts [code] and returns the name of its later [outcome]. */
    fun start(code: String): String {
        val name = "run${runs++}"
        read("(__t40.start('$name', async () => { $code }), null)")
        return name
    }

    fun outcome(name: String): JSONObject? = read("__t40.outcomes.$name ?? null") as? JSONObject

    /** Runs [code] as its own task and waits for the document that replaces this one. */
    fun leave(code: String): Page {
        read("(setTimeout(() => { $code }), null)")
        return awaitDocument()
    }

    /** Waits until this document has received [count] host texts. */
    fun received(count: Int): Page {
        poll("$count host texts") { (read("__t40.log.length") as? Int)?.takeIf { it >= count } }
        return this
    }

    /** Every host text this document has received, once there are [count]. */
    fun log(count: Int): JSONArray {
        received(count)
        return poll("the host texts") { read("__t40.log") as? JSONArray }
    }

    fun describe(): JSONObject = read("__t40.describe()") as JSONObject

    fun read(expression: String): Any? = harness.evaluate(webView, "JSON.stringify($expression)")
}

/** SHA-256 over the UTF-16LE code units, like `__t40.digest`. */
internal fun sha256(text: String): String {
    val bytes = ByteArray(2 * text.length) { (text[it / 2].code shr 8 * (it % 2)).toByte() }
    return MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
}

/** Stands in for a breach: something changes the cookie policy of the app's store. UI thread. */
internal fun breakPolicy(app: String) =
    ProfileStore.getInstance().getProfile(MiniAppIdentity.of(app).profileName)!!.cookieManager.setAcceptCookie(true)

/**
 * Stands in for the host runtime behind a real channel. It records each call
 * and never answers a text. UI thread only.
 */
internal class RecordingHost : GuestHost {
    val calls = ArrayList<String>()
    val texts = ArrayList<String>()

    /** The host side has ended, and its Portal does not know yet. */
    var ended = false
    private var admissions = 0

    override fun admitDocument(): String? {
        if (ended) return null
        admissions += 1
        calls += "admit $admissions"
        return "$admissions"
    }

    override fun endDocument() {
        calls += "end"
    }

    override fun deliver(documentGeneration: String, text: String, taken: () -> Unit): Boolean {
        texts += text
        taken()
        return true
    }

    override fun tellHidden(documentGeneration: String, told: () -> Unit) {
        calls += "tell $documentGeneration"
        told()
    }

    /** Always fails, with a checked exception, so every scenario shows that the channel finishes its own end all the same. */
    override fun retire() {
        calls += "retire"
        throw IOException("host failure after recording")
    }
}

/** One callback as WebView made it, so that a scenario can repeat it with one detail changed. */
internal data class Received(
    val view: WebView,
    val message: WebMessageCompat,
    val origin: Uri,
    val mainFrame: Boolean,
    val reply: JavaScriptReplyProxy,
)

/**
 * Installs the real [channel], then puts itself between WebView and the
 * channel's listener, passing every callback on unchanged. A second object,
 * `__t40Other`, gives the page's documents another real reply object.
 */
@android.annotation.SuppressLint("RequiresFeature") // The channel's installation needs the same feature.
internal class Relay(private val channel: GuestChannel) : PortalBridge {
    val received = ArrayList<Received>()
    var other: JavaScriptReplyProxy? = null

    override fun install(portal: Portal) {
        channel.install(portal)
        val origin = setOf(portal.identity.origin)
        WebViewCompat.removeWebMessageListener(portal.webView, CHANNEL)
        WebViewCompat.addWebMessageListener(portal.webView, CHANNEL, origin) { view, message, source, mainFrame, reply ->
            received += Received(view, message, source, mainFrame, reply)
            channel.onPostMessage(view, message, source, mainFrame, reply)
        }
        WebViewCompat.addWebMessageListener(portal.webView, "__t40Other", origin) { _, _, _, _, reply -> other = reply }
    }

    override fun tellHidden(told: () -> Unit) = channel.tellHidden(told)

    override fun retire() = channel.retire()

    companion object {
        /** As in GuestChannel.kt, which keeps them private. */
        const val CHANNEL = "__moonpoolAndroidGuest"
        const val STARTED = "moonpool:document-started:"
    }
}
