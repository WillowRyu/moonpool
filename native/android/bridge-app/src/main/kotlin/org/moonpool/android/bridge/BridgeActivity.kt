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
 * Reference scenarios of T40, T42, T44, T46, T49, T51 and T54. A driver thread opens bridged Portals in
 * real WebViews and writes `files/<task>-report.json`; `verify_<task>.py` checks
 * the criteria. Only the services of T42 and T49 reach the network, and of that only the
 * fixture's loopback ports, given as intent extras. The page of T51 reaches ports of this device.
 */
class BridgeActivity : Activity() {
    private lateinit var status: TextView
    private lateinit var portals: LinearLayout
    private val main = Handler(Looper.getMainLooper())

    @Volatile
    private var isShown = false

    override fun onStart() {
        super.onStart()
        isShown = true
    }

    override fun onStop() {
        super.onStop()
        isShown = false
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val task = intent.getStringExtra("task")
        val run = intent.getStringExtra("run")
        require(task != null && task in listOf("t40", "t42", "t42-services", "t44", "t46", "t51", "t54", "t54-load") + STARTS + DURABILITY) { "unknown task" }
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
        Thread({ execute(task, run) }, "MoonpoolDriver").start()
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

        override fun leave() {
            onUi { check(moveTaskToBack(true)) { "the app stays" } }
            poll("the background") { true.takeIf { !isShown } }
        }

        override fun comeBack() {
            // An app in the background may not start its own activity.
            ask("show")
            poll("the foreground") { true.takeIf { isShown } }
        }

        override fun ask(what: String) {
            val asked = File(filesDir, "asked")
            // The script must not find half of the line.
            check(File(filesDir, "asking").apply { writeText(what) }.renameTo(asked)) { "cannot ask" }
            poll("answer to $what") { true.takeIf { !asked.exists() } }
        }
    }

    private fun execute(task: String, run: String) {
        val output = File(filesDir, "$task-report.json").apply { delete() }
        val report = JSONObject().put("run", run)
        var stage = "device"
        try {
            val section = { name: String, scenario: () -> Any ->
                stage = name
                show("$task / $run / $name")
                report.put(name, scenario())
                Unit
            }
            // First, because the next sections need WebView already.
            if (task in STARTS) section("start") { StartScenario(harness, ::connect).start(warm = task == "t54-warm") }
            section("device") { device() }
            section("features") { features() }
            stage = "engine"
            val hook = assets.open("t40-hook.js").use { it.readBytes() }.decodeToString()
            when (task) {
                "t40" -> bridge(section, hook)
                "t42" -> providers(section, hook)
                "t44" -> navigation(section, hook)
                "t46" -> processes(section, hook)
                "t42-services" -> services(section, hook)
                "t51" -> security(section, hook)
                "t54" -> pool(section, hook)
                "t54-load" -> load(section, hook)
                in DURABILITY -> durability(section, hook, task)
            }
        } catch (failure: Throwable) {
            report.put(
                "error",
                JSONObject().put("stage", stage).put("type", failure.javaClass.name)
                    .put("message", failure.message ?: JSONObject.NULL),
            )
        }
        report.put("complete", true)
        val temporary = File(filesDir, "${output.name}.tmp")
        temporary.writeText(asciiJson(report.toString(2)))
        temporary.renameTo(output)
        show("$task / $run / " + if (report.has("error")) "stopped at $stage" else "complete")
    }

    private fun bridge(section: (String, () -> Any) -> Unit, hook: String) {
        val script = checkNotNull(GuestScripts.load(this)) { "the packaged guest scripts are not the build's" }
        val channel = ChannelScenarios(harness, script, hook)
        val kernel = KernelScenarios(harness, connect(), hook)
        section("refusals") { kernel.refusals() }
        section("page") { kernel.page() }
        section("strangers") { channel.strangers() }
        section("callStack") { kernel.callStack() }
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
    }

    private fun providers(section: (String, () -> Any) -> Unit, hook: String) {
        val engine = connect()
        val providers = ProviderScenarios(harness, engine, hook)
        val limits = LimitScenarios(harness, engine, hook)
        section("unanswered") { providers.beginTimeout() }
        section("manifests") { providers.manifests() }
        section("page") { providers.page() }
        section("vectors") { providers.vectors() }
        section("failures") { providers.failures() }
        section("documents") { providers.documents() }
        section("replaced") { providers.replaced() }
        section("underWay") { providers.underWay() }
        section("busy") { providers.busy() }
        section("values") { providers.values() }
        section("longest") { providers.longest() }
        section("partitions") { providers.partitions() }
        section("order") { providers.order() }
        section("firstRequest") { providers.firstRequest() }
        section("lengths") { limits.lengths() }
        section("calls") { limits.calls() }
        section("units") { limits.units() }
        section("requests") { limits.requests() }
        section("longAnswers") { providers.longAnswers() }
        section("timeout") { providers.timeout() }
        section("engineClosed") { providers.engineClosed() }
    }

    private fun navigation(section: (String, () -> Any) -> Unit, hook: String) {
        val navigation = NavigationScenarios(harness, connect(), hook)
        section("moves") { navigation.moves() }
        section("leaves") { navigation.leaves() }
        section("embeds") { navigation.embeds() }
        section("stays") { navigation.stays() }
        section("links") { navigation.links() }
        section("afterwards") { navigation.afterwards() }
        section("unserved") { navigation.unserved() }
        section("closing") { navigation.closing() }
    }

    private fun processes(section: (String, () -> Any) -> Unit, hook: String) {
        val processes = ProcessScenarios(harness, connect(), hook)
        section("renderer") { processes.renderer() }
        section("moments") { processes.moments() }
        section("failing") { processes.failing() }
        section("hidden") { processes.hidden() }
        section("background") { processes.background() }
        section("hung") { processes.hung() }
        section("isolate") { processes.isolate() }
        // Last: the engine that all others use ends here.
        section("sandbox") { processes.engine() }
    }

    private fun services(section: (String, () -> Any) -> Unit, hook: String) {
        val ports = listOf("main", "second", "wrong", "control").associateWith { intent.getIntExtra("${it}Port", 0) }
        require(ports.values.all { it > 0 }) { "missing fixture port" }
        val main = ports["main"]
        val places = ports.mapValues { "https://localhost:${it.value}" } +
            mapOf("ip" to "https://127.0.0.1:$main", "ipv6" to "https://[::1]:$main", "port" to "$main")
        val services = ServiceScenarios(harness, connect(), hook, places)
        section("hostBefore") { services.hostBefore() }
        section("registrations") { services.registrations() }
        section("cookies") { services.cookies() }
        // Not at the end: WebView writes down a new Profile after ten seconds, and the run ends with a kill.
        section("shop") { services.shop() }
        section("cases") { services.cases() }
        section("hostAfter") { services.hostAfter() }
    }

    private fun security(section: (String, () -> Any) -> Unit, hook: String) {
        val page = assets.open("t51-page.js").use { it.readBytes() }.decodeToString()
        val security = SecurityScenarios(harness, connect(), hook + page)
        section("shell") { security.shell() }
        section("settings") { security.settings() }
        section("manifest") { security.manifest() }
        section("forged") { security.forged() }
        section("names") { security.names() }
        section("files") { security.files() }
        section("keys") { security.keys() }
        section("connections") { security.connections() }
        section("deviceFeatures") { security.device() }
        section("failures") { security.failures() }
    }

    private fun pool(section: (String, () -> Any) -> Unit, hook: String) {
        val pool = PoolScenarios(harness, connect(), hook)
        section("warmUp") { pool.warmUp() }
        section("order") { pool.order() }
        section("visible") { pool.visible() }
        section("told") { pool.told() }
        section("between") { pool.between() }
        section("number") { pool.number() }
        section("warnings") { pool.warnings() }
        section("standing") { pool.standing() }
    }

    private fun load(section: (String, () -> Any) -> Unit, hook: String) {
        val page = assets.open("t54-page.js").use { it.readBytes() }.decodeToString()
        val load = LoadScenarios(harness, connect(), hook + page, "https://localhost:${intent.getIntExtra("mainPort", 0)}")
        section("longest") { load.longest() }
        section("everything") { load.everything() }
        section("flood") { load.flood() }
        section("away") { load.away() }
        section("files") { load.files() }
    }

    /** One process of T49. run_t49.py starts one after the other. */
    private fun durability(section: (String, () -> Any) -> Unit, hook: String, task: String) {
        val page = assets.open("t49-page.js").use { it.readBytes() }.decodeToString()
        val kept = DurabilityScenarios(harness, connect(), hook + page, "https://localhost:${intent.getIntExtra("mainPort", 0)}")
        when (task) {
            "t49-store" -> {
                section("values") { kept.values() }
                section("order") { kept.order() }
                section("room") { kept.room() }
                section("left") { kept.leave() }
            }
            "t49-count" -> section("counter") { kept.count() }
            "t49-accounts" -> {
                section("fullDevice") { kept.fullDevice() }
                section("counter") { kept.counter() }
                section("kept") { kept.kept() }
                section("taken") { kept.taken() }
                section("closed") { kept.closed() }
                section("pagesEnded") { kept.pagesEnded() }
                section("change") { kept.change() }
                // Last: WebView never finishes what this begins.
                section("changeHalted") { kept.changeHalted() }
            }
            "t49-erase" -> {
                section("changeResumed") { kept.changeResumed() }
                section("app") { kept.app() }
                section("account") { kept.account() }
                section("backlog") { kept.backlog() }
                section("failing") { kept.failing() }
                section("forLater") { kept.leaveForLater() }
                section("eraseHalted") { kept.eraseHalted() }
            }
            "t49-repair" -> {
                section("eraseResumed") { kept.eraseResumed() }
                section("damaged") { kept.damaged() }
                section("lost") { kept.loseStore() }
                section("repairs") { kept.repairs() }
                // Last: WebView never finishes what this begins.
                section("stuck") { kept.stuck() }
            }
        }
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
        const val WAIT_SECONDS = 30L
        const val EVALUATE_SECONDS = 5L
        val STARTS = listOf("t54-cold", "t54-warm")
        val DURABILITY = listOf("store", "count", "accounts", "erase", "repair").map { "t49-$it" }
    }
}

/** Escapes every non-ASCII code unit, so nothing on the way can replace one. */
internal fun asciiJson(json: String) = buildString(json.length) {
    for (unit in json) {
        if (unit.code < 0x7f) append(unit) else append(String.format(Locale.ROOT, "\\u%04x", unit.code))
    }
}
