package org.moonpool.android.loader

import android.app.Activity
import android.content.Context
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.webkit.WebView
import android.widget.LinearLayout
import android.widget.TextView
import java.io.File
import java.util.Locale
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONObject
import org.json.JSONTokener
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.InspectedPackage
import org.moonpool.android.portal.Inspection
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.PortalWebViewClient
import org.moonpool.android.portal.ProfileDirectory
import org.moonpool.android.portal.Refusal
import org.moonpool.android.portal.RegistrationStore
import org.moonpool.android.portal.WebViewProfiles

/** What the scenarios need from their activity: its context, UI thread, layout and page reads. */
internal interface Harness {
    val context: Context

    fun <T> onUi(block: () -> T): T

    /** UI thread: shows [webView] in the Portal area. */
    fun attach(webView: WebView)

    /** Driver thread: waits for the page's `window.__t38` result. */
    fun awaitPage(webView: WebView): Any

    /** Driver thread: the JSON value of [script], which must return a JSON string. */
    fun evaluate(webView: WebView, script: String): Any?
}

/** Driver thread: prepares the app's store as every host does before it opens a Portal. Null if it may be opened. */
internal fun Harness.prepare(web: PortalWeb, registration: MiniAppRegistration): Refusal? {
    val inspection = onUi { web.inspect(context, registration) }
    if (inspection is Inspection.Refused) return inspection.refusal
    val answer = CompletableFuture<Refusal?>()
    onUi {
        val reservation = web.reserve((inspection as Inspection.Accepted).app, HostAccount.NONE)
        web.prepareStore(reservation) {
            reservation.close()
            answer.complete(it)
        }
    }
    return answer.get(WAIT_SECONDS, TimeUnit.SECONDS)
}

/** UI thread: opens the app in a host without accounts, like this one. */
internal fun PortalWeb.open(
    webView: WebView,
    registration: MiniAppRegistration,
    client: (PackageLoader) -> PortalWebViewClient = ::PortalWebViewClient,
) = open(webView, registration, HostAccount.NONE, client)

/** The registry of a host app that keeps its records in [store]. */
internal fun Context.registry(
    store: RegistrationStore,
    profiles: ProfileDirectory = WebViewProfiles,
    limitMs: Long = 10_000,
) = PortalRegistry(store, NativeSessions.shared(this), profiles, limitMs)

internal const val WAIT_SECONDS = 20L

/** A screen with a status line and an area for Portals, for scenarios on a driver thread that end in a report. */
internal abstract class ScenarioActivity : Activity(), Harness {
    private lateinit var status: TextView
    private lateinit var portals: LinearLayout
    private val main = Handler(Looper.getMainLooper())

    override val context: Context get() = this

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        status = TextView(this).apply {
            textSize = 17f
            setPadding(20, 80, 20, 20)
        }
        portals = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        setContentView(
            LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                addView(status)
                addView(portals, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f))
            },
        )
    }

    protected fun show(text: String) = runOnUiThread { status.text = text }

    override fun <T> onUi(block: () -> T): T {
        val result = CompletableFuture<T>()
        main.post {
            try {
                result.complete(block())
            } catch (failure: Throwable) {
                result.completeExceptionally(failure)
            }
        }
        return result.get(WAIT_SECONDS, TimeUnit.SECONDS)
    }

    override fun attach(webView: WebView) {
        portals.addView(webView, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f))
    }

    override fun evaluate(webView: WebView, script: String): Any? {
        val value = CompletableFuture<String>()
        main.post { webView.evaluateJavascript(script) { value.complete(it) } }
        // The callback receives the JSON form of the returned string.
        val text = JSONTokener(value.get(WAIT_SECONDS, TimeUnit.SECONDS)).nextValue()
        return if (text is String) JSONTokener(text).nextValue() else null
    }

    /** Polls the page's `window.__t38` until the page reports a result. */
    override fun awaitPage(webView: WebView): Any {
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(PAGE_SECONDS)
        while (System.nanoTime() < deadline) {
            val state = evaluate(webView, "JSON.stringify(window.__t38 || null)")
            if (state is JSONObject && state.optBoolean("done")) return state.get("result")
            Thread.sleep(POLL_MS)
        }
        return "timeout"
    }

    /** Puts a finished report into place at once, so that the collector never reads half of it. */
    protected fun write(name: String, report: JSONObject) {
        val temporary = File(filesDir, "$name.tmp")
        temporary.writeText(asciiJson(report.put("complete", true).toString(2)))
        temporary.renameTo(File(filesDir, name))
    }

    /** Escapes every non-ASCII code unit, so writing the report cannot replace one. */
    private fun asciiJson(json: String) = buildString(json.length) {
        for (unit in json) {
            if (unit.code < 0x7f) append(unit) else append(String.format(Locale.ROOT, "\\u%04x", unit.code))
        }
    }

    private companion object {
        const val PAGE_SECONDS = 150L
        const val POLL_MS = 250L
    }
}
