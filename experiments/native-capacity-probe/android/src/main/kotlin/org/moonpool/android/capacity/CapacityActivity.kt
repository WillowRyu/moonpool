package org.moonpool.android.capacity

import android.app.Activity
import android.content.ComponentCallbacks2
import android.content.res.Configuration
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.ViewGroup
import android.webkit.WebView
import android.widget.LinearLayout
import java.net.Socket
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import org.moonpool.android.guest.BridgedPortal
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.guest.ColorScheme
import org.moonpool.android.guest.HostConfiguration
import org.moonpool.android.guest.Preparation
import org.moonpool.android.host.LifecycleState
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.PortalHostListener
import org.moonpool.android.host.PortalHostRuntime
import org.moonpool.android.host.StoragePartition
import org.moonpool.android.host.StorageProvider
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.SharedPreferencesRegistrationStore

/** Keeps nothing. Answers `plain:<n>` and `control:<n>` with a text whose value has n units, and never answers `never`. */
private class Storage : StorageProvider {
    val waiting = AtomicInteger()
    private val held = mutableListOf<Pair<CompletableFuture<Unit>, String>>()

    override fun get(partition: StoragePartition, key: String): CompletionStage<String?> {
        val (kind, length) = key.split(":").takeIf { it.size == 2 } ?: return CompletableFuture.completedFuture(null)
        return CompletableFuture.supplyAsync { "\"" + (if (kind == "plain") "a" else "\\u0001").repeat(length.toInt()) + "\"" }
    }

    override fun set(partition: StoragePartition, key: String, value: String): CompletionStage<*> {
        if (key != "never") return CompletableFuture.completedFuture(Unit)
        // The value stays with whoever has not finished with it.
        return CompletableFuture<Unit>().also {
            synchronized(held) { held += it to value }
            waiting.incrementAndGet()
        }
    }

    /** Gives up what has waited. What stays in memory then is the library's. */
    fun forget() = synchronized(held) { held.clear() }

    override fun delete(partition: StoragePartition, key: String): CompletionStage<*> = CompletableFuture.completedFuture(Unit)
    override fun eraseApp(miniAppId: String): CompletionStage<*> = CompletableFuture.completedFuture(Unit)
    override fun eraseAccount(account: String): CompletionStage<*> = CompletableFuture.completedFuture(Unit)
}

private class Guest(val bridged: BridgedPortal, val webView: WebView)

/** Does what `run_android.py` asks for: one line of JSON for each command and one for each answer. */
class CapacityActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private lateinit var portals: LinearLayout
    private val storage = Storage()
    private var engine: MoonpoolHostEngine? = null
    private var library: BridgedPortals? = null
    private val guests = mutableMapOf<String, Guest>()
    private val kernels = mutableListOf<PortalHostRuntime>()
    private val configured = AtomicInteger()
    private val warnings = JSONArray()
    private var runs = 0

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        portals = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        setContentView(portals)
        application.registerComponentCallbacks(object : ComponentCallbacks2 {
            override fun onTrimMemory(level: Int) { warnings.put(level) }
            override fun onConfigurationChanged(configuration: Configuration) = Unit
            @Deprecated("The system still calls it.") override fun onLowMemory() { warnings.put("low") }
        })
        val port = intent.getIntExtra("port", 0)
        thread {
            Socket("127.0.0.1", port).use { socket ->
                val answers = socket.getOutputStream().bufferedWriter()
                for (line in socket.getInputStream().bufferedReader().lineSequence()) {
                    val answer = CompletableFuture<JSONObject>()
                    main.post {
                        try {
                            perform(JSONObject(line), answer::complete)
                        } catch (failure: Exception) {
                            answer.complete(JSONObject().put("error", failure.toString()))
                        }
                    }
                    answers.write(answer.get().toString() + "\n")
                    answers.flush()
                }
            }
        }
    }

    private fun perform(command: JSONObject, answer: (JSONObject) -> Unit) {
        val app = command.optString("app")
        when (val what = command.getString("do")) {
            "describe" -> answer(
                JSONObject().put("os", Build.VERSION.RELEASE).put("api", Build.VERSION.SDK_INT).put("model", Build.MODEL)
                    .put("webView", WebView.getCurrentWebViewPackage()?.versionName).put("mostJavaHeap", mostJavaHeap()),
            )
            "memory" -> answer(JSONObject().put("host", javaHeap()).put("native", nativeHeap()).put("warnings", warnings))
            "warm" -> {
                // Starts the processes of WebView without anything of a mini app.
                val view = WebView(this)
                view.loadDataWithBaseURL(null, "<!doctype html><title>Blank</title>", "text/html", null, null)
                until({ view.progress == 100 }) {
                    if (command.getBoolean("engine")) connected { answer(JSONObject()) } else answer(JSONObject())
                }
            }
            "open" -> open(app, answer)
            // The body of an async function, with everything of the page's `capacity` at hand.
            "run" -> {
                val watch = Watch()
                call(guests.getValue(app), command.getString("code")) { value -> answer(JSONObject().put("value", value).put("host", watch.end())) }
            }
            "waiting" -> {
                val watch = Watch()
                send(guests.getValue(app), command.getInt("count"), command.getInt("length"), 0) { answer(watch.end()) }
            }
            "hide" -> {
                val guest = guests.getValue(app)
                portals.removeView(guest.webView)
                if (command.getBoolean("told")) guest.bridged.notifyLifecycle(LifecycleState.PAUSED)
                // Lets the system end the page's process earlier than the host app while nobody sees it.
                if (command.optBoolean("waived")) guest.webView.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_BOUND, true)
                answer(JSONObject())
            }
            "close" -> {
                val guest = guests.remove(app)!!
                portals.removeView(guest.webView)
                guest.bridged.close()
                guest.webView.destroy()
                storage.forget()
                answer(JSONObject().put("released", true))
            }
            "kernels" -> startKernels(command.getInt("count"), answer)
            else -> error("unknown command $what")
        }
    }

    private fun connected(then: (MoonpoolHostEngine) -> Unit) {
        engine?.let { return then(it) }
        MoonpoolHostEngine.connect(this) { connection ->
            main.post {
                val found = (connection as MoonpoolHostEngine.Connection.Connected).engine
                engine = found
                then(found)
            }
        }
    }

    /** The times are those of the wall clock, in milliseconds since the command began. */
    private fun open(app: String, answer: (JSONObject) -> Unit) {
        val began = System.currentTimeMillis()
        val start = System.nanoTime()
        fun passed() = (System.nanoTime() - start) / 1e6
        connected { engine ->
            val seen = JSONObject().put("engine", passed())
            val registry = PortalRegistry(SharedPreferencesRegistrationStore(this), NativeSessions.shared(this))
            val library = library ?: BridgedPortals(this, engine, PortalWeb(registry), storage).also { library = it }
            val configuration = HostConfiguration("Capacity", "1.0.0", listOf("storage"), "ko-KR", ColorScheme.LIGHT)
            library.prepare(MiniAppRegistration(app, "packages/$app"), HostAccount.NONE, configuration) { preparation ->
                if (preparation !is Preparation.Ready) return@prepare answer(JSONObject().put("error", (preparation as Preparation.Refused).refusal.name))
                seen.put("prepared", passed())
                val webView = WebView(this)
                seen.put("webView", passed())
                portals.addView(webView, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
                val opening = preparation.portal.open(webView)
                if (opening !is PortalOpening.Opened) return@prepare answer(JSONObject().put("error", (opening as PortalOpening.Refused).refusal.name))
                seen.put("opened", passed())
                val guest = Guest(preparation.portal, webView)
                guests[app] = guest
                page(webView) {
                    call(guest, "return capacity.ready") { marks ->
                        marks as JSONObject
                        for (name in marks.keys()) seen.put(name, marks.getDouble(name) - began)
                        answer(seen)
                    }
                }
            }
        }
    }

    /** Waits for the page's own scripts. */
    private fun page(webView: WebView, then: () -> Unit) {
        webView.evaluateJavascript("typeof capacity") { type -> if (type == "\"object\"") then() else main.postDelayed({ page(webView, then) }, 2) }
    }

    /** WebView does not wait for a promise, so this asks again until the page has its value. */
    private fun call(guest: Guest, code: String, then: (Any) -> Unit) {
        val name = "outcome${++runs}"
        guest.webView.evaluateJavascript("(async () => { $code })().then((value) => { window.$name = JSON.stringify([value ?? null]) }, (error) => { window.$name = JSON.stringify([String(error)]) }); null") {
            fun ask() {
                guest.webView.evaluateJavascript("window.$name ?? null") { text ->
                    if (text == "null") main.postDelayed(::ask, 5) else then(JSONArray(JSONTokener(text).nextValue() as String).get(0))
                }
            }
            ask()
        }
    }

    /** Sends [count] calls that nobody answers, in groups. */
    private fun send(guest: Guest, count: Int, length: Int, sent: Int, then: () -> Unit) {
        if (sent >= count) return then()
        val group = minOf(100, count - sent)
        val goal = storage.waiting.get() + group
        call(guest, "capacity.wait($group, $length)") { until({ storage.waiting.get() == goal }) { send(guest, count, length, sent + group, then) } }
    }

    private fun startKernels(count: Int, answer: (JSONObject) -> Unit) {
        val manifest = assets.open("packages/com.example.capacity.a/moonpool.json").bufferedReader().readText()
        val config = """{"manifest":$manifest,"hostInfo":{"name":"Capacity","version":"1.0.0","platform":"android"},""" +
            """"grantedScopes":["storage"],"environment":{"locale":"ko-KR","colorScheme":"light"}}"""
        connected { engine ->
            val start = System.nanoTime()
            while (kernels.size < count) {
                kernels += engine.createPortalRuntime(object : PortalHostListener {
                    override fun onLoaded(runtime: PortalHostRuntime, loadCheck: String) =
                        runtime.configure(config, StoragePartition("com.example.capacity.a", "none"))
                    override fun onConfigured(runtime: PortalHostRuntime) { configured.incrementAndGet() }
                    override fun onHostText(runtime: PortalHostRuntime, documentGeneration: String, text: String) = Unit
                    override fun onRetired(runtime: PortalHostRuntime, cause: PortalHostRuntime.RetireCause) = Unit
                })
            }
            until({ configured.get() == count }) {
                answer(JSONObject().put("milliseconds", (System.nanoTime() - start) / 1e6).put("host", javaHeap()))
            }
        }
    }

    private fun until(isDone: () -> Boolean, then: () -> Unit) {
        if (isDone()) then() else main.postDelayed({ until(isDone, then) }, 1)
    }
}
