package org.moonpool.android.bridge

import android.app.Activity
import android.content.Context
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.ViewGroup
import android.webkit.WebView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import java.io.File
import java.util.Locale
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException
import org.json.JSONObject
import org.json.JSONTokener
import org.moonpool.android.guest.GuestScripts
import org.moonpool.android.host.MoonpoolHostEngine

/**
 * T40 reference scenarios. A driver thread opens bridged Portals in real
 * WebViews and writes `files/t40-report.json`; `verify_t40.py` checks the
 * criteria. Nothing here reaches the network.
 */
class BridgeActivity : Activity() {
    private lateinit var status: TextView
    private lateinit var portals: LinearLayout
    private val main = Handler(Looper.getMainLooper())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val run = intent.getStringExtra("run")
        require(run == "first" || run == "repeat") { "unknown run" }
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
        File(filesDir, REPORT).delete()
        Thread({ execute(run) }, "MoonpoolT40Driver").start()
    }

    private val harness = object : Harness {
        override val context: Context get() = this@BridgeActivity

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
            // WebView does not answer if the document is replaced first.
            val answer = try {
                value.get(EVALUATE_SECONDS, TimeUnit.SECONDS)
            } catch (gone: TimeoutException) {
                return null
            }
            // The callback receives the JSON form of the returned string.
            val text = JSONTokener(answer).nextValue() as? String ?: return null
            return JSONTokener(text).nextValue().takeUnless { it == JSONObject.NULL }
        }
    }

    private fun execute(run: String) {
        val report = JSONObject().put("run", run)
        var stage = "device"
        try {
            fun section(name: String, scenario: () -> JSONObject) {
                stage = name
                show("T40 / $run / $name")
                report.put(name, scenario())
            }
            section("device") { device() }
            section("features") { features() }
            stage = "engine"
            val hook = assets.open("t40-hook.js").use { it.readBytes() }.decodeToString()
            val script = checkNotNull(GuestScripts.load(this)) { "the packaged guest scripts are not the build's" }
            val channel = ChannelScenarios(harness, script, hook)
            val kernel = KernelScenarios(harness, connect(), hook)
            section("refusals") { kernel.refusals() }
            section("page") { kernel.page() }
            section("strangers") { channel.strangers() }
            section("exact") { channel.exact() }
            section("vectors") { kernel.vectors() }
            section("order") { kernel.order() }
            section("sender") { channel.sender() }
            section("frames") { channel.frames() }
            section("documents") { kernel.documents() }
            section("unpackaged") { channel.unpackaged() }
            section("pending") { channel.pending() }
            section("outside") { kernel.outside() }
            section("late") { channel.late() }
            section("several") { kernel.several() }
            section("closed") { channel.closed() }
            section("ending") { channel.ending() }
            section("leftovers") { kernel.leftovers() }
            section("hostEnded") { channel.hostEnded() }
            section("notifications") { kernel.notifications() }
            section("runtimeLoss") { kernel.runtimeLoss() }
        } catch (failure: Throwable) {
            report.put(
                "error",
                JSONObject().put("stage", stage).put("type", failure.javaClass.name)
                    .put("message", failure.message ?: JSONObject.NULL),
            )
        }
        report.put("complete", true)
        val temporary = File(filesDir, "$REPORT.tmp")
        temporary.writeText(asciiJson(report.toString(2)))
        temporary.renameTo(File(filesDir, REPORT))
        show("T40 / $run / " + if (report.has("error")) "stopped at $stage" else "complete")
    }

    private fun show(text: String) = runOnUiThread { status.text = text }

    private fun connect(): MoonpoolHostEngine {
        val result = CompletableFuture<MoonpoolHostEngine.Connection>()
        MoonpoolHostEngine.connect(this) { result.complete(it) }
        val connection = result.get(WAIT_SECONDS, TimeUnit.SECONDS)
        check(connection is MoonpoolHostEngine.Connection.Connected) { "no host engine" }
        return connection.engine
    }

    private fun device() = JSONObject()
        .put("release", Build.VERSION.RELEASE)
        .put("sdk", Build.VERSION.SDK_INT)
        .put("model", Build.MODEL)
        .put("webView", WebViewCompat.getCurrentWebViewPackage(this)?.versionName ?: JSONObject.NULL)

    private fun features() = JSONObject().apply {
        for (feature in listOf(
            WebViewFeature.WEB_MESSAGE_LISTENER, WebViewFeature.DOCUMENT_START_SCRIPT, WebViewFeature.MULTI_PROFILE,
            WebViewFeature.CREATE_WEB_MESSAGE_CHANNEL, WebViewFeature.WEB_MESSAGE_ARRAY_BUFFER,
        )) {
            put(feature, harness.onUi { WebViewFeature.isFeatureSupported(feature) })
        }
    }

    private companion object {
        const val REPORT = "t40-report.json"
        const val WAIT_SECONDS = 30L
        const val EVALUATE_SECONDS = 5L
    }
}

/** Escapes every non-ASCII code unit, so nothing on the way can replace one. */
internal fun asciiJson(json: String) = buildString(json.length) {
    for (unit in json) {
        if (unit.code < 0x7f) append(unit) else append(String.format(Locale.ROOT, "\\u%04x", unit.code))
    }
}
