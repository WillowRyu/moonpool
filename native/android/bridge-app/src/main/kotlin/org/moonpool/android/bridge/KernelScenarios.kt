package org.moonpool.android.bridge

import android.annotation.SuppressLint
import android.os.Looper
import android.webkit.WebView
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.BridgedPortal
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.guest.ColorScheme
import org.moonpool.android.guest.HostConfiguration
import org.moonpool.android.guest.Preparation
import org.moonpool.android.host.LifecycleState
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.PortalHostRuntime
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.SharedPreferencesRegistrationStore
import org.moonpool.android.portal.WebViewProfiles

/** Whole bridged Portals: the shared client in a real page, the channel, and a real private host runtime each. */
@SuppressLint("RequiresFeature") // The report's feature section requires all of them.
internal class KernelScenarios(
    private val harness: Harness,
    private val engine: MoonpoolHostEngine,
    private val hook: String,
) {
    private val context = harness.context
    private val store = SharedPreferencesRegistrationStore(context)
    private val endings = JSONArray()

    private val web = PortalWeb(
        PortalRegistry(store),
        listener = { portal, refusal -> endings.put(JSONObject().put("app", portal.identity.id).put("refusal", refusal.name)) },
    )
    private val portals = BridgedPortals(context, engine, web)

    /** How `prepare` answered, one entry per answer: the outcome, and where and when it came. */
    private class Answers {
        val outcomes = ArrayList<Preparation>()
        val asPromised = ArrayList<Boolean>()
    }

    private fun prepare(app: String, host: HostConfiguration = HOST, portals: BridgedPortals = this.portals): Answers {
        val answers = Answers()
        harness.onUi {
            var returned = false
            portals.prepare(registration(app), host) {
                answers.outcomes += it
                answers.asPromised += returned && Looper.myLooper() == Looper.getMainLooper()
            }
            returned = true
        }
        poll("the preparation of $app") { harness.onUi { answers.outcomes.firstOrNull() } }
        return answers
    }

    private fun ready(app: String, host: HostConfiguration = HOST) =
        (prepare(app, host).outcomes.first() as Preparation.Ready).portal

    private inner class Opened(val bridged: BridgedPortal, val webView: TrackedWebView) {
        val page = Page(harness, webView)

        fun observe() = observe(bridged)

        fun close() = harness.onUi { bridged.close() }
    }

    /** The library keeps the runtime to itself. Only a test has to look at it or end it. */
    private fun runtimeOf(bridged: BridgedPortal) =
        BridgedPortal::class.java.getDeclaredField("runtime").apply { isAccessible = true }.get(bridged) as PortalHostRuntime

    /** What the library counted, and what the isolate itself says of its document: null once it has ended. */
    private fun observe(bridged: BridgedPortal): JSONObject {
        val isolate = CompletableFuture<String?>()
        runtimeOf(bridged).readState { isolate.complete(it) }
        val state = isolate.get(30, TimeUnit.SECONDS)
        // The isolate's answers take another way than its state, so the last of them may still be coming.
        settle()
        val seen = harness.onUi { bridged.observations() }
        return JSONObject().put("runtimeId", seen.runtimeId).put("phase", seen.phase.name)
            .put("isolate", state?.let(::JSONObject) ?: JSONObject.NULL)
            .put("runtime", JSONObject()
                .put("staleGuestTexts", seen.runtime.staleGuestTexts)
                .put("staleHostTexts", seen.runtime.staleHostTexts)
                .put("receiveEvaluations", seen.runtime.receiveEvaluations)
                .put("hostTexts", seen.runtime.hostTexts))
            .put("channel", JSONObject(seen.channel.mapKeys { it.key.name }))
    }

    /** Opens a prepared Portal; [hooked] adds the test script before the bridge's own. */
    private fun open(bridged: BridgedPortal, hooked: Boolean = true): Opened = harness.onUi {
        val webView = TrackedWebView(context)
        harness.attach(webView)
        val opening = bridged.open(webView) { loader ->
            if (hooked) WebViewCompat.addDocumentStartJavaScript(webView, hook, setOf(loader.identity.origin))
            LocalClient(loader)
        }
        check(opening is PortalOpening.Opened) { "refused: ${(opening as PortalOpening.Refused).refusal}" }
        Opened(bridged, webView)
    }

    /** Opens [app] and waits for its first document's generation. */
    private fun connected(app: String, host: HostConfiguration = HOST) =
        open(ready(app, host)).also { it.page.awaitDocument().log(1) }

    private fun state(app: String) = MiniAppIdentity.of(app).let { identity ->
        JSONObject().put("record", store.bindingFor(app) != null).put("owner", store.ownerOf(identity.profileName) != null)
            .put("profile", harness.onUi { WebViewProfiles.exists(identity.profileName) })
    }

    private fun refusal(app: String, portals: BridgedPortals = this.portals): JSONObject {
        val before = state(app)
        val answers = prepare(app, portals = portals)
        settle()
        val outcomes = answers.outcomes.map {
            when (it) {
                is Preparation.Refused -> it.refusal.name
                is Preparation.Ready -> "READY".also { _ -> harness.onUi { it.portal.close() } }
            }
        }
        return JSONObject().put("outcomes", JSONArray(outcomes)).put("asPromised", JSONArray(answers.asPromised))
            .put("before", before).put("after", state(app))
    }

    /** G02: nothing is bound for an app the bridge cannot serve. */
    fun refusals() = JSONObject().apply {
        for (feature in listOf(WebViewFeature.WEB_MESSAGE_LISTENER, WebViewFeature.DOCUMENT_START_SCRIPT)) {
            val without = BridgedPortals(context, engine, web) { it != feature && WebViewFeature.isFeatureSupported(it) }
            put("no $feature", refusal(REFUSED, without))
        }
        for (app in listOf("legacy", "unversioned", "unusable")) put(app, refusal("com.example.bridge.$app"))
    }

    /** G03, G04: a mini app's own script uses the bridge. The same package without a bridge is the control. */
    fun page(): JSONObject {
        val app = "com.example.bridge.page"
        fun result(webView: WebView) = poll("the page's result") {
            harness.evaluate(webView, "JSON.stringify(window.t40page ?? null)") as? JSONObject
        }
        val prepared = ready(app)
        // No WebView exists yet, so no guest has asked for anything.
        val phase = harness.onUi { prepared.observations().phase.name }
        val bridged = open(prepared, hooked = false)
        val page = result(bridged.webView)
        val observed = bridged.observe()
        bridged.close()
        val control = harness.onUi {
            val webView = TrackedWebView(context)
            harness.attach(webView)
            (web.open(webView, registration(app), ::LocalClient) as PortalOpening.Opened).portal
        }
        val plain = result(control.webView)
        harness.onUi { control.close() }

        fun names(from: JSONObject) = (from.remove("globals") as JSONArray).let { all -> List(all.length()) { all.getString(it) } }
        val globals = names(page)
        val plainGlobals = names(plain)
        return JSONObject().put("phaseBefore", phase).put("page", page).put("control", plain).put("observed", observed)
            .put("globals", globals.size).put("added", JSONArray(globals - plainGlobals.toSet()))
            .put("missing", JSONArray(plainGlobals - globals.toSet()))
    }

    /** G05: the shared vectors through the real kernel. */
    fun vectors(): JSONObject {
        val shared = asset("t36-vectors.json")
        val config = shared.getJSONObject("configs").getJSONObject("a")
        val hostInfo = config.getJSONObject("hostInfo")
        val environment = config.getJSONObject("environment")
        val scopes = config.getJSONArray("grantedScopes")
        val portal = connected("com.example.a", HostConfiguration(
            hostInfo.getString("name"), hostInfo.getString("version"), List(scopes.length()) { scopes.getString(it) },
            environment.getString("locale"), ColorScheme.valueOf(environment.getString("colorScheme").uppercase()),
        ))
        fun inputs(list: JSONArray) = List(list.length()) { list.getJSONObject(it).getString("input") }
        fun ping(id: String) = "{\"jsonrpc\":\"2.0\",$id,\"method\":\"portal.ping\",\"documentGeneration\":\"1\"}"
        // Silence would not tell a text that was dropped for its duplicate member from one
        // that never arrived. So the first ping has two ids and the last answer is the second's.
        val texts = inputs(shared.getJSONArray("a")) + inputs(asset("native-text-vectors.json").getJSONArray("text")) +
            ping("\"id\":91,\"\\u0069d\":92") + ping("\"id\":93")
        portal.page.run(
            "for (const text of ${asciiJson(JSONArray(texts).toString())}) __t40.raw.postMessage(text);" +
                "while (!__t40.log.at(-1).includes('\"id\":93')) await new Promise((resolve) => setTimeout(resolve, 20))",
        )
        return JSONObject().put("log", portal.page.log(1)).put("observed", portal.observe()).also { portal.close() }
    }

    /** G05: many calls at once are answered in the order they were made, and then one request of 4 MiB. */
    fun order(): JSONObject {
        val portal = connected("com.example.bridge.a")
        val result = portal.page.run(
            """
            const client = await window.moonpool.connect();
            await client.initialize();
            const settled = [];
            await Promise.all(Array.from({ length: 500 }, (_, index) =>
              client.call('portal.ping').then(() => settled.push(index))));
            // JSON allows any number of spaces before the last brace.
            const last = JSON.stringify({ jsonrpc: '2.0', id: 502, method: 'portal.ping', documentGeneration: '1' });
            __t40.raw.postMessage(last.slice(0, -1) + ' '.repeat(1 << 22) + '}');
            while (__t40.log.length < 503) await new Promise((resolve) => setTimeout(resolve, 20));
            return { settled, answered: __t40.log.slice(2).map((text) => JSON.parse(text).id) };
            """,
        )
        portal.close()
        return result
    }

    /** G08: every way a document of the package can replace another, and three that keep it. */
    fun documents(): JSONObject {
        val portal = connected("com.example.bridge.a")
        val documents = JSONArray()

        /** What a new document finds: it is uninitialized, id 1 is free, and then it has the Portal's own session. */
        fun visit(how: String) {
            val opening = portal.page.run(
                """
                const client = await window.moonpool.connect();
                __t40.raw.postMessage('{bad');
                const first = await client.call('portal.ping').then(() => null, (error) => error.code);
                return { first, session: await client.initialize() };
                """,
            )
            documents.put(portal.page.describe().put("how", how).put("opening", opening).put("log", portal.page.log(4)))
        }
        visit("entry")
        for ((how, leave) in listOf(
            "reload" to "location.reload()",
            "link" to "document.getElementById('link').click()",
            "replace" to "location.replace('index.html?replaced')",
            "form" to "document.getElementById('form').submit()",
            "back" to "history.back()",
        )) {
            portal.page.leave(leaveBusy(leave))
            visit(how)
        }
        val before = portal.observe()
        val kept = portal.page.run(
            """
            const client = await window.moonpool.connect();
            const moved = client.call('portal.ping');
            history.pushState({}, '', 'pushed.html');
            location.hash = 'part';
            await moved;
            // WebView runs the start scripts again in the window that `open` keeps.
            const rewritten = client.call('portal.ping');
            document.open();
            document.write('<!doctype html><title>Rewritten</title>');
            document.close();
            return { moved: await moved, rewritten: await rewritten, title: document.title, url: location.href,
              same: client === await window.moonpool.connect() };
            """,
        )
        return JSONObject().put("documents", documents).put("before", before).put("kept", kept)
            .put("generations", portal.page.read("__t40.log.map((text) => JSON.parse(text).documentGeneration)"))
            .put("after", portal.observe()).also { portal.close() }
    }

    /** The document leaves calls behind that the host has not answered yet: they are made in microtasks of its last task. */
    private fun leaveBusy(leave: String) =
        "window.moonpool.connect().then((client) => { for (let n = 0; n < 50; n += 1) client.call('portal.ping').catch(() => {}) });" +
            "Promise.resolve().then(() => {}).then(() => { $leave })"

    /** G09: the kernel has no document while the WebView shows one that the loader did not serve. */
    fun outside(): JSONObject {
        val portal = connected("com.example.bridge.a")
        val entry = harness.onUi { portal.bridged.portal!!.entryUrl }
        val initialize = "return (await window.moonpool.connect()).initialize()"
        val result = JSONObject().put("before", portal.page.run(initialize))
        portal.page.leave(leaveBusy(TO_BLOB))
        settle()
        result.put("outside", portal.observe())
        portal.page.leave("location.href = '$entry'")
        return result.put("after", portal.page.run(initialize)).put("back", portal.observe()).also { portal.close() }
    }

    /** G13: prepared Portals that never open, for three reasons, and one that its store retires. */
    fun leftovers(): JSONObject {
        val unopened = ready(STORE)
        harness.onUi { unopened.close() }
        // The screen may be gone by the time the Portal is ready.
        val failed = ready(STORE)
        val failure = harness.onUi {
            val webView = TrackedWebView(context).apply { destroy() }
            runCatching { failed.open(webView) }.exceptionOrNull()?.javaClass?.simpleName
        }
        val live = connected(STORE)
        val refused = ready(STORE)
        val refusal = harness.onUi {
            breakPolicy(STORE)
            val webView = TrackedWebView(context)
            (refused.open(webView) as PortalOpening.Refused).refusal.name.also { webView.destroy() }
        }
        return JSONObject().put("failure", failure).put("refusal", refusal).put("unopened", observe(unopened))
            .put("failed", observe(failed)).put("refused", observe(refused)).put("retired", live.observe())
    }

    /** G11, G12: three live Portals, two of the same app. */
    fun several(): JSONObject {
        val open = linkedMapOf(
            "A1" to connected("com.example.bridge.a"),
            "A2" to connected("com.example.bridge.a"),
            "B1" to connected("com.example.bridge.b"),
        )
        val start = "const client = await window.moonpool.connect(); const session = await client.initialize();" +
            "await client.call('portal.ping'); return session"
        val ping = "return (await window.moonpool.connect()).call('portal.ping')"
        val result = JSONObject()
        for ((name, portal) in open) result.put(name, JSONObject().put("session", portal.page.run(start)))
        open.getValue("A1").close()
        for (name in listOf("A2", "B1")) result.getJSONObject(name).put("afterA1", open.getValue(name).page.run(ping))
        settle()
        for ((name, portal) in open) {
            result.getJSONObject(name).put("observed", portal.observe()).put("destroyed", portal.webView.destroyed)
            if (name != "A1") result.getJSONObject(name).put("log", portal.page.log(4))
        }
        open.getValue("A2").close()
        open.getValue("B1").close()
        return result
    }

    /** G15: changes before there is a document, before one initializes and after; the third document starts without news. */
    fun notifications(): JSONObject {
        val bridged = ready("com.example.bridge.b")
        harness.onUi { bridged.notifyEnvironment(locale = "en-US") }
        val portal = open(bridged)
        val result = JSONObject()
        val initialize = "window.notes = []; const client = await window.moonpool.connect();" +
            "client.onNotification(({ method, params }) => { window.notes.push([method, params]) });" +
            "return client.initialize()"
        fun tell(state: LifecycleState, scheme: ColorScheme) {
            bridged.notifyLifecycle(state)
            bridged.notifyEnvironment(colorScheme = scheme)
        }
        for (name in listOf("first", "second", "third")) {
            if (name == "first") portal.page.awaitDocument() else portal.page.leave("location.reload()")
            portal.page.received(1)
            if (name != "third") harness.onUi { tell(LifecycleState.PAUSED, ColorScheme.DARK) }
            settle()
            val early = portal.page.log(1)
            val session = portal.page.run(initialize)
            harness.onUi {
                tell(LifecycleState.RESUMED, ColorScheme.LIGHT)
                bridged.notifyEnvironment(locale = "en-GB", colorScheme = ColorScheme.LIGHT)
            }
            val log = portal.page.log(5)
            result.put(name, JSONObject().put("early", early).put("session", session)
                .put("notes", portal.page.read("window.notes")).put("log", log))
        }
        portal.close()
        return result
    }

    /** G02, G14: one runtime ends on its own. Then the engine closes under another Portal and a prepared one. */
    fun runtimeLoss(): JSONObject {
        val open = mapOf("a" to connected("com.example.bridge.a"), "b" to connected("com.example.bridge.b"))
        val prepared = ready(REFUSED)
        val before = state(REFUSED)
        val earlier = harness.onUi { endings.length() }
        fun awaitEndings(count: Int) = poll("$count endings") { harness.onUi { (endings.length() - earlier).takeIf { it == count } } }
        runtimeOf(open.getValue("a").bridged).retire()
        awaitEndings(1)
        val result = JSONObject()
            .put("survivor", open.getValue("b").page.run("return (await window.moonpool.connect()).initialize()"))
        engine.close()
        awaitEndings(2)
        result.put("endings", endings)
        for ((name, portal) in open) {
            result.put(name, harness.onUi {
                JSONObject().put("retiredBy", portal.bridged.portal?.retiredBy?.name ?: JSONObject.NULL)
                    .put("attached", portal.webView.parent != null).put("destroyed", portal.webView.destroyed)
            })
        }
        val late = harness.onUi {
            val webView = TrackedWebView(context)
            val opening = prepared.open(webView)
            JSONObject().put("outcome", (opening as? PortalOpening.Refused)?.refusal?.name ?: "OPENED")
                .put("url", webView.url ?: JSONObject.NULL).also { webView.destroy() }
        }
        return result.put("preparedBefore", late.put("before", before).put("after", state(REFUSED)))
            .put("closedEngine", refusal(REFUSED))
    }

    private fun asset(name: String) = JSONObject(context.assets.open(name).use { it.readBytes() }.decodeToString())

    private companion object {
        const val REFUSED = "com.example.bridge.refused"
        const val STORE = "com.example.bridge.p"
        val HOST = HostConfiguration("Moonpool bridge", "0.4.0", listOf("profile", "storage"), "ko-KR", ColorScheme.LIGHT)
    }
}
