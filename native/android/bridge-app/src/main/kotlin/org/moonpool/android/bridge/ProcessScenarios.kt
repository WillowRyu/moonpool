package org.moonpool.android.bridge

import android.annotation.SuppressLint
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.WebViewCompat
import java.io.IOException
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.BridgedPortal
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.guest.GuestChannel
import org.moonpool.android.guest.GuestScripts
import org.moonpool.android.guest.Preparation
import org.moonpool.android.host.LifecycleState
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.MoonpoolHostEngine.Connection
import org.moonpool.android.host.PortalHostListener
import org.moonpool.android.host.PortalHostRuntime
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.Inspection
import org.moonpool.android.portal.Portal
import org.moonpool.android.portal.PortalBridge
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.PortalWebViewClient
import org.moonpool.android.portal.Refusal

/**
 * T46: processes that end or hang under a Portal, and Portals that nobody sees.
 *
 * No process crashes here. WebView's own call ends the process of a page, as the system does when
 * it needs the memory, and the engine's own call ends its connection as the loss of its process does.
 */
@SuppressLint("RequiresFeature") // The report's feature section requires all of them.
internal class ProcessScenarios(harness: Harness, engine: MoonpoolHostEngine, hook: String) :
    PortalScenarios(harness, engine, hook) {

    /** One bridged Portal with everything that its host can see of it. */
    private inner class Living(
        app: String = A,
        private val engine: MoonpoolHostEngine = this@ProcessScenarios.engine,
        private val whenTold: () -> Unit = {},
    ) {
        private val told = JSONArray()
        val host = WatchedHost()
        val library: BridgedPortals = BridgedPortals(
            context, engine,
            PortalWeb(registry()) { portal, refusal ->
                told.put(state().put("refusal", refusal.name).put("same", portal === bridged.portal)
                    .put("engineClosed", engine.isClosed).put("calls", host.calls.size))
                whenTold()
            },
            host.storage,
        )
        val bridged: BridgedPortal = ready(registration(app), HOST, host.providers, library)
        val opened = open(bridged)
        val webView get() = opened.webView
        val page = opened.page.awaitDocument().apply { log(1) }

        /** UI thread. */
        private fun state() = JSONObject().put("active", bridged.portal!!.isActive)
            .put("attached", webView.parent != null).put("destroyed", webView.destroyed)
            .put("runtime", bridged.observations().phase.name)

        fun awaitEnd() = poll("the end of the Portal") { harness.onUi { true.takeIf { !bridged.portal!!.isActive } } }

        fun report(): JSONObject = harness.onUi {
            state().put("told", told).put("retiredBy", bridged.portal!!.retiredBy?.name ?: JSONObject.NULL)
        }

        fun initialize() = page.run("return (await window.moonpool.connect()).initialize()")

        /** Whether the page can still use its host, and how many documents there have been. */
        fun alive(): JSONObject = report().put("url", page.read("location.href")).put("session", initialize())
            .put("ping", page.run("return (await window.moonpool.connect()).call('portal.ping')"))
            .put("documents", harness.onUi { bridged.observations().channel[GuestChannel.Outcome.ADMITTED] })

        /** Starts a call whose provider answers when the test says so. */
        fun hold(): String {
            val before = host.calls.size
            host.holding = true
            return page.start("return (await window.moonpool.connect()).call('storage.get', { key: 'kept' })")
                .also { host.awaitCalls(before + 1) }
        }

        /** Whether the page answers at all. One that hangs does not. */
        fun answers() = page.read("true") == true

        fun hang() {
            page.read("(setTimeout(() => { while (true) {} }), null)")
        }

        fun close() = opened.close()
    }

    /** Ends the process that runs the page of [webView]. Returns false if it has ended already. */
    private fun endProcess(webView: WebView) =
        harness.onUi { checkNotNull(WebViewCompat.getWebViewRenderProcess(webView)).terminate() }

    /** Q02, Q03: the process of one app's pages ends under two Portals with work under way. */
    fun renderer(): JSONObject {
        val result = JSONObject()
        val shown = harness.onUi {
            WebView(context).also {
                // The host's own page. WebView would end the app if it lost its process too.
                it.settings.javaScriptEnabled = true
                it.webViewClient = WebViewClient()
                harness.attach(it)
                it.loadData("<!doctype html><title>Host</title>", "text/html", "utf-8")
            }
        }
        val prepared = ready(A)
        var atOnce: Opened? = null
        var next: Answers? = null
        lateinit var first: Living
        first = Living(whenTold = {
            // The host opens the app again before the library has finished with the lost ones: a Portal that it
            // has prepared already, and another one.
            atOnce = openHere(prepared)
            next = Answers().also { answers ->
                first.library.prepare(registration(A), HostAccount.NONE, HOST, first.host.profile) { answers.outcomes += it }
            }
        })
        val second = Living()
        val other = Living(B)
        other.initialize()
        val keep = "localStorage.setItem('kept', 'by the page'); const client = await window.moonpool.connect();" +
            "await client.initialize(); return client.call('storage.set', { key: 'kept', value: 1 })"
        result.put("kept", first.page.run(keep))
        second.initialize()
        second.hold()
        first.hold()
        // The host may start some of these before the process ends, and none after the end of the Portal.
        first.page.start("const client = await window.moonpool.connect();" +
            "for (let n = 0; n < 200; n += 1) client.call('storage.set', { key: 'k' + n, value: n }).catch(() => {})")
        endProcess(first.webView)
        first.awaitEnd()
        second.awaitEnd()
        settle()
        val calls = first.host.calls.size
        for (lost in listOf(first, second)) {
            lost.host.release()
            check(runtimeOf(lost.bridged).awaitTermination(30, TimeUnit.SECONDS)) { "the runtime has not stopped" }
            harness.onUi {
                lost.bridged.notifyLifecycle(LifecycleState.PAUSED)
                lost.bridged.portal!!.fail(Refusal.HOST_RUNTIME_FAILED)
                lost.bridged.close()
            }
        }
        settle()
        result.put("first", first.report()).put("second", second.report())
            .put("calls", JSONArray(listOf(calls, first.host.calls.size))).put("other", other.alive())
            .put("host", harness.evaluate(shown, "JSON.stringify(document.title)") ?: JSONObject.NULL)

        val again = open((awaitAnswer(A, next!!) as Preparation.Ready).portal)
        val page = again.page.awaitDocument()
        result.put("next", JSONObject().put("log", page.log(1))
            .put("early", page.run("return (await window.moonpool.connect()).call('profile.get')"))
            .put("session", page.run("return (await window.moonpool.connect()).initialize()"))
            .put("kept", page.run("return (await window.moonpool.connect()).call('storage.get', { key: 'kept' })"))
            .put("keptByPage", page.read("localStorage.getItem('kept')"))
            .put("newRuntime", runtimeOf(again.bridged) !== runtimeOf(first.bridged)))
            .put("atOnce", atOnce!!.page.awaitDocument().run("return (await window.moonpool.connect()).initialize()"))
        again.close()
        atOnce.close()
        other.close()
        harness.onUi { shown.destroy() }
        return result
    }

    /** Q04: a process that ends under a WebView whose Portal is just starting, and under one that got no Portal. */
    fun moments(): JSONObject {
        val result = JSONObject()
        val told = JSONArray()
        val library = BridgedPortals(context, engine, PortalWeb(registry()) { _, refusal -> told.put(refusal.name) }, storage = null)

        // Before the first document: its answer waits until the process has ended.
        val starting = ready(registration(A), portals = library)
        val webView = harness.onUi { TrackedWebView(context) }
        val asked = CountDownLatch(1)
        val gate = CountDownLatch(1)
        harness.onUi {
            harness.attach(webView)
            val opening = starting.open(webView) { loader ->
                object : PortalWebViewClient(loader) {
                    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                        asked.countDown()
                        gate.await(30, TimeUnit.SECONDS)
                        return super.shouldInterceptRequest(view, request)
                    }
                }
            }
            check(opening is PortalOpening.Opened) { "not opened" }
        }
        check(asked.await(30, TimeUnit.SECONDS)) { "the page was not asked for" }
        poll("a process to end") { true.takeIf { endProcess(webView) } }
        poll("the end of the Portal") { harness.onUi { true.takeIf { !starting.portal!!.isActive } } }
        gate.countDown()
        settle()
        result.put("starting", JSONObject().put("told", JSONArray("$told")).put("destroyed", webView.destroyed)
            .put("phase", harness.onUi { starting.observations().phase.name })
            .put("documents", harness.onUi { starting.observations().channel[GuestChannel.Outcome.ADMITTED] ?: 0 }))

        // Two views that are bound to the store and got no Portal: one because its bridge failed, one because
        // the store was refused. The host still has both when the process ends that runs the app's pages.
        val app = harness.onUi { (web.inspect(context, registration(A)) as Inspection.Accepted).app }
        for (name in listOf("bridge", "store")) {
            val live = Living()
            val kept = harness.onUi { TrackedWebView(context).also(harness::attach) }
            val refusal = harness.onUi {
                if (name == "store") breakPolicy(A)
                (web.open(kept, app, FailingBridge) as? PortalOpening.Refused)?.refusal?.name
            }
            val active = harness.onUi { live.bridged.portal!!.isActive }
            val ended = endProcess(if (active) live.webView else kept)
            settle()
            result.put(name, JSONObject().put("refusal", refusal ?: JSONObject.NULL).put("live", active).put("ended", ended)
                .put("endedAgain", endProcess(kept)).put("destroyed", kept.destroyed).put("portal", live.report()))
            harness.onUi { kept.destroy() }
        }
        val next = Living()
        result.put("next", next.alive())
        next.close()
        return result
    }

    /** Q05: every step of the end that runs code of others throws, also with a checked exception. */
    fun failing(): JSONObject {
        val told = JSONArray()
        val web = PortalWeb(registry()) { _, refusal ->
            told.put(refusal.name)
            throw IOException("a listener of the host")
        }
        val app = harness.onUi { (web.inspect(context, registration(A)) as Inspection.Accepted).app }
        harness.prepareStore(web, app)
        val script = checkNotNull(GuestScripts.load(context))
        val views = List(2) { harness.onUi { TrackedWebView(context) } }
        val hosts = List(2) { RecordingHost() }
        val opened = harness.onUi {
            views.zip(hosts) { view, host ->
                harness.attach(view)
                val channel = GuestChannel(host, script)
                val bridge = object : PortalBridge by channel {
                    override fun retire() {
                        channel.retire()
                        throw IOException("a bridge of the host")
                    }
                }
                (web.open(view, app, bridge, ::LocalClient) as PortalOpening.Opened).portal
            }
        }
        poll("both documents") { harness.onUi { true.takeIf { hosts.all { it.calls.isNotEmpty() } } } }
        val ended = CompletableFuture<String>()
        engine.createPortalRuntime(object : PortalHostListener {
            override fun onLoaded(runtime: PortalHostRuntime, loadCheck: String) = throw IOException("a listener of the runtime")

            override fun onConfigured(runtime: PortalHostRuntime) = Unit

            override fun onHostText(runtime: PortalHostRuntime, documentGeneration: String, text: String, gone: () -> Unit) = Unit

            override fun onRetired(runtime: PortalHostRuntime, cause: PortalHostRuntime.RetireCause) {
                ended.complete(cause.name)
                throw IOException("a listener of the runtime")
            }
        })
        endProcess(views[0])
        poll("both ends") { harness.onUi { true.takeIf { told.length() == 2 } } }
        settle()
        return harness.onUi {
            JSONObject().put("told", told).put("runtime", ended.get(30, TimeUnit.SECONDS)).put("portals", JSONArray(opened.indices.map {
                JSONObject().put("active", opened[it].isActive).put("retiredBy", opened[it].retiredBy?.name ?: JSONObject.NULL)
                    .put("attached", views[it].parent != null).put("destroyed", views[it].destroyed)
                    .put("calls", JSONArray(hosts[it].calls))
            }))
        }
    }

    /** Q06: a page that never comes back. Its Portal closes, and the app opens again. */
    fun hung(): JSONObject {
        val result = JSONObject()
        val other = Living(B)
        other.initialize()
        for (name in listOf("alone", "with another")) {
            val stuck = Living()
            val sibling = if (name == "alone") null else Living()
            stuck.initialize()
            stuck.hang()
            val seen = JSONObject().put("answers", stuck.answers())
            stuck.close()
            // Pages of one app share a process, so this one hangs as well until its Portal has ended too.
            if (sibling != null) seen.put("sibling", sibling.answers()).also { sibling.close() }
            val next = Living()
            result.put(name, seen.put("closed", stuck.report()).put("next", next.alive()))
            next.close()
        }
        result.put("other", other.alive())
        other.close()
        return result
    }

    /** Q07: the host hides one Portal and shows it again. */
    fun hidden(): JSONObject {
        val portal = Living()
        val neighbour = Living()
        portal.page.run(LISTEN)
        neighbour.page.run(LISTEN)
        val held = portal.hold()
        harness.onUi { portal.bridged.notifyLifecycle(LifecycleState.PAUSED) }
        settle()
        val result = JSONObject().put("pending", portal.page.outcome(held) ?: JSONObject.NULL)
        val before = portal.page.read("window.beats") as Int
        Thread.sleep(HIDDEN_MILLISECONDS)
        result.put("beats", portal.page.read("window.beats") as Int - before)
        portal.host.release()
        result.put("answer", poll("the held answer") { portal.page.outcome(held) }).put("hidden", portal.alive())
        result.put("told", portal.page.read("window.seen"))
        // A document that starts while its Portal is hidden is hidden too.
        portal.page.leave("location.reload()").log(1)
        portal.page.run(LISTEN)
        result.put("reloaded", portal.page.read("document.visibilityState"))
        harness.onUi { portal.bridged.notifyLifecycle(LifecycleState.RESUMED) }
        settle()
        result.put("seen", portal.page.read("window.seen")).put("shown", portal.alive())
            .put("neighbour", neighbour.alive().put("seen", neighbour.page.read("window.seen")))
        portal.close()
        neighbour.close()
        return result
    }

    /** Q08: the user leaves the host app and comes back. Meanwhile the process of one app ends. */
    fun background(): JSONObject {
        val portal = Living()
        val lost = Living(B)
        portal.page.run(LISTEN)
        lost.initialize()
        val held = portal.hold()
        harness.leave()
        settle()
        val result = JSONObject().put("away", portal.page.read("document.visibilityState"))
        portal.host.release()
        result.put("answer", poll("the held answer") { portal.page.outcome(held) })
        endProcess(lost.webView)
        lost.awaitEnd()
        settle()
        result.put("lost", lost.report())
        val next = Living(B)
        result.put("nextAway", next.alive())
        harness.comeBack()
        settle()
        result.put("seen", portal.page.read("window.seen")).put("back", portal.alive()).put("next", next.alive())
            .put("nextShown", next.page.read("document.visibilityState"))
        portal.close()
        next.close()
        return result
    }

    /** Tells the runtime of [portal] that its isolate has ended, as the engine does, with one of the engine's reasons. */
    private fun endIsolate(portal: Living, reason: String) {
        val isolate = PortalHostRuntime::class.java.getDeclaredField("isolate").apply { isAccessible = true }
            .get(runtimeOf(portal.bridged))!!
        val information = Class.forName("androidx.javascriptengine.TerminationInfo")
        val info = information.getDeclaredConstructor(Int::class.java, String::class.java).apply { isAccessible = true }
            .newInstance(information.getField(reason).getInt(null), "a test")
        isolate.javaClass.getDeclaredMethod("maybeSetIsolateDead", information).apply { isAccessible = true }.invoke(isolate, info)
    }

    /** Q09: the engine ends one isolate and no other. */
    fun isolate(): JSONObject {
        val lost = Living()
        val other = Living(B)
        endIsolate(lost, "STATUS_UNKNOWN_ERROR")
        lost.awaitEnd()
        settle()
        val next = Living()
        return JSONObject().put("lost", lost.report()).put("other", other.alive()).put("next", next.alive())
            .put("engineClosed", engine.isClosed).also { listOf(other, next).forEach { it.close() } }
    }

    /** What the engine's library does when the system tells it that the process is gone. */
    private fun endEngine(engine: MoonpoolHostEngine) {
        val sandbox = MoonpoolHostEngine::class.java.getDeclaredField("sandbox").apply { isAccessible = true }.get(engine)!!
        sandbox.javaClass.getMethod("killImmediatelyOnThread").invoke(sandbox)
    }

    /**
     * Q10: the engine's process ends, and each time the host connects a new engine: under a Portal with a
     * call under way and a prepared one, while the provider of an older Portal keeps its runtime waiting;
     * because one runtime used too much memory, which it can learn from the engine or first from a failed
     * evaluation; while the last Portal is closing; and while nobody uses the engine.
     */
    fun engine(): JSONObject {
        val result = JSONObject()
        val last = listOf("process", "memory", "evaluation", "closing", "unused").fold(engine) { current, name ->
            val connected = CompletableFuture<Connection>()
            var asked = false
            val connect = {
                if (!asked) MoonpoolHostEngine.connect(context) { connected.complete(it) }
                asked = true
            }
            val seen = JSONObject()
            val library = BridgedPortals(context, current, PortalWeb(registry()), storage = null)
            fun lost(end: (Living) -> Unit) {
                val busy = Living(A, current, connect)
                busy.page.run("localStorage.setItem('kept', '$name'); return (await window.moonpool.connect()).initialize()")
                busy.hold()
                end(busy)
                busy.awaitEnd()
                busy.host.release()
                settle()
                seen.put("busy", busy.report())
            }
            when (name) {
                "process" -> {
                    val stuck = Living(B, current, connect)
                    val gate = CountDownLatch(1)
                    stuck.initialize()
                    stuck.host.gate = gate
                    stuck.hold()
                    val prepared = ready(registration(A), portals = library)
                    lost { endEngine(current) }
                    connected.get(30, TimeUnit.SECONDS)
                    gate.countDown()
                    stuck.awaitEnd()
                    settle()
                    val late = harness.onUi { TrackedWebView(context) }
                    seen.put("other", stuck.report()).put("prepared", harness.onUi {
                        (prepared.open(late) as? PortalOpening.Refused)?.refusal?.name.also { late.destroy() }
                    } ?: JSONObject.NULL)
                }
                "memory" -> lost { endIsolate(it, "STATUS_MEMORY_LIMIT_EXCEEDED") }
                "evaluation" -> {
                    val other = Living(B, current, connect)
                    lost { portal ->
                        val failure = Class.forName("androidx.javascriptengine.MemoryLimitExceededException")
                            .getConstructor(String::class.java).newInstance("a test")
                        PortalHostRuntime::class.java.declaredMethods.single {
                            it.parameterTypes.toList() == listOf(PortalHostRuntime.RetireCause::class.java, Throwable::class.java)
                        }.invoke(runtimeOf(portal.bridged), PortalHostRuntime.RetireCause.INBOUND_FAILED, failure)
                    }
                    other.awaitEnd()
                    settle()
                    seen.put("other", other.report())
                }
                "closing" -> {
                    // The runtime closes first, and hears only then that its isolate has ended.
                    val closing = Living(A, current, connect)
                    val held = CountDownLatch(1)
                    val gate = CountDownLatch(1)
                    closing.page.run("localStorage.setItem('kept', '$name')")
                    runtimeOf(closing.bridged).readState {
                        held.countDown()
                        gate.await(30, TimeUnit.SECONDS)
                    }
                    check(held.await(30, TimeUnit.SECONDS)) { "the runtime is not held" }
                    closing.close()
                    endEngine(current)
                    gate.countDown()
                    check(runtimeOf(closing.bridged).awaitTermination(30, TimeUnit.SECONDS)) { "the runtime has not stopped" }
                    seen.put("closing", closing.report())
                }
                else -> {
                    endEngine(current)
                    settle()
                    seen.put("noticed", current.isClosed)
                }
            }
            seen.put("oldEngine", refusal(A, library)).put("engineClosed", current.isClosed)
            harness.onUi(connect)
            val closed = CompletableFuture<Boolean>()
            current.close { closed.complete(true) }
            seen.put("closed", runCatching { closed.get(5, TimeUnit.SECONDS) }.getOrDefault(false))

            val connection = connected.get(30, TimeUnit.SECONDS)
            val next = checkNotNull(connection as? Connection.Connected) { "$name: $connection" }.engine
            val portals = listOf(Living(A, next), Living(B, next))
            seen.put("next", JSONArray(portals.map { it.alive() }))
                .put("keptByPage", portals[0].page.read("localStorage.getItem('kept')")).put("nextClosed", next.isClosed)
            portals.forEach {
                it.close()
                // The next round must not find a runtime that has not closed yet.
                check(runtimeOf(it.bridged).awaitTermination(30, TimeUnit.SECONDS)) { "a runtime has not stopped" }
            }
            result.put(name, seen)
            next
        }
        last.close()
        return result
    }

    private object FailingBridge : PortalBridge {
        override fun install(portal: Portal) = throw IllegalStateException("no bridge")

        override fun tellHidden(told: () -> Unit) = told()

        override fun retire() = Unit
    }

    private companion object {
        const val A = "com.example.provider.a"
        const val B = "com.example.bridge.b"
        const val HIDDEN_MILLISECONDS = 3000L

        /** Page code: writes down what the page hears of being hidden and shown, and counts a fast timer. */
        const val LISTEN = """
            window.seen = [document.visibilityState];
            window.beats = 0;
            setInterval(() => { window.beats += 1 }, 50);
            document.addEventListener('visibilitychange', () => { window.seen.push(document.visibilityState) });
            const client = await window.moonpool.connect();
            client.onNotification(({ method, params }) => { window.seen.push(`${'$'}{method} ${'$'}{params.state}`) });
            return client.initialize();
        """
    }
}
