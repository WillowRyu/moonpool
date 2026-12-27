package org.moonpool.android.bridge

import android.annotation.SuppressLint
import android.net.Uri
import android.os.Looper
import android.os.SystemClock
import android.view.InputDevice
import android.view.MotionEvent
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import androidx.webkit.WebSettingsCompat
import androidx.webkit.WebViewFeature
import java.io.IOException
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.BridgedPortal
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.guest.CloseRequestHandler
import org.moonpool.android.host.HostProviders
import org.moonpool.android.host.LifecycleState
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.PortalHostListener
import org.moonpool.android.portal.ExternalLinks
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.Portal
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.PortalWebViewClient
import org.moonpool.android.portal.Refusal

/** The library's client, watched: what the WebView asked for, and which answer it got. */
private class WatchedClient(loader: PackageLoader) : PortalWebViewClient(loader) {
    private val requests = ArrayList<JSONObject>()

    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
        val answer = super.shouldInterceptRequest(view, request)
        synchronized(requests) {
            requests += JSONObject().put("url", "${request.url}").put("method", request.method)
                .put("main", request.isForMainFrame).put("status", answer?.statusCode ?: JSONObject.NULL)
        }
        // Nothing may reach the network, not even what the library leaves to it.
        return answer ?: WebResourceResponse("text/html", "utf-8", "<!doctype html><title>Elsewhere</title>".byteInputStream())
    }

    /** What was asked for at other origins than the app's. */
    fun elsewhere() = JSONArray(all().filterNot { it.getString("url").startsWith(loader.identity.origin + "/") })

    fun all() = synchronized(requests) { requests.toList() }
}

/** T44: mini apps that try to leave, links that the host opens elsewhere, and mini apps that ask to be closed. */
internal class NavigationScenarios(harness: Harness, engine: MoonpoolHostEngine, hook: String) :
    PortalScenarios(harness, engine, hook) {

    private val ways = asset("t44-ways.json")

    /** One bridged Portal with everything that its host can see of it. */
    private inner class Watched(
        app: String = A,
        links: ExternalLinks? = null,
        providers: HostProviders = HostProviders(),
        onClose: CloseRequestHandler? = null,
        private val whenTold: () -> Any = { JSONObject.NULL },
    ) {
        private val told = JSONArray()
        private val library = BridgedPortals(
            context, engine,
            PortalWeb(registry(), links = links) { portal, refusal ->
                told.put(state().put("refusal", refusal.name).put("same", portal === bridged.portal).put("seen", whenTold()))
            },
            providers.storage,
        )
        val bridged: BridgedPortal = ready(registration(app), HOST, providers, library, onClose = onClose)
        lateinit var client: WatchedClient
            private set
        val opened = open(bridged) { loader -> WatchedClient(loader).also { client = it } }
        val page = opened.page.awaitDocument().apply { log(1) }

        /** UI thread. */
        private fun state() = JSONObject().put("active", bridged.portal!!.isActive)
            .put("attached", opened.webView.parent != null).put("destroyed", opened.webView.destroyed)
            .put("runtime", bridged.observations().phase.name)

        val isActive: Boolean get() = harness.onUi { bridged.portal!!.isActive }

        /**
         * Runs [code] as its own task, or as the page's reaction to a tap of the user. A document that
         * stays knows how it went (`taken`).
         */
        fun take(code: String, tap: Boolean = false) {
            val action = "$HELPERS try { ${filled(code)}; window.taken = 'done' } catch (error) { window.taken = `${'$'}{error}` }"
            if (!tap) {
                page.read("(setTimeout(async () => { $action }), null)")
                return
            }
            page.read("(document.documentElement.addEventListener('click', async () => { fetch('child.js?tapped'); $action }, { once: true }), null)")
            // The end of the Portal can come before the request that tells of the tap.
            poll("a tap that the page has heard") {
                harness.onUi { if (bridged.portal!!.isActive) opened.webView.tap() }
                Thread.sleep(100)
                true.takeIf { !isActive || client.all().any { it.getString("url").endsWith("?tapped") } }
            }
        }

        fun awaitEnd(what: String) = poll("end of the Portal: $what") { true.takeIf { !isActive } }

        /** How the Portal is, what its host was told, and what the WebView asked for elsewhere. */
        fun report(): JSONObject = harness.onUi { state().put("told", told) }
            .put("retiredBy", harness.onUi { bridged.portal!!.retiredBy?.name } ?: JSONObject.NULL)
            .put("elsewhere", client.elsewhere())

        /** Whether the document that is shown can still use its host, and how many there have been. */
        fun alive(): JSONObject = report().put("page", page.describe()).put("session", initialize())
            .put("ping", page.run("return (await window.moonpool.connect()).call('portal.ping')"))
            .put("channel", counts())

        /** The ticket of a page that was served and never shown. Not on the UI thread, like WebView. */
        fun ticket(): String = client.shouldInterceptRequest(opened.webView, MainRequest(bridged.portal!!.entryUrl))
            .responseHeaders.getValue("Server-Timing").substringAfter('"').substringBefore('"')

        fun counts() = JSONObject(harness.onUi { bridged.observations().channel.mapKeys { it.key.name } })

        fun initialize() = page.run("return (await window.moonpool.connect()).initialize()")

        fun close() = opened.close()
    }

    private fun filled(code: String) = code.replace("{away}", AWAY).replace("{host}", MiniAppIdentity.of(A).host)
        .replace("{other}", MiniAppIdentity.of(B).host)

    private fun WebView.tap() {
        val now = SystemClock.uptimeMillis()
        for ((at, action) in listOf(now to MotionEvent.ACTION_DOWN, now + 60 to MotionEvent.ACTION_UP)) {
            val event = MotionEvent.obtain(now, at, action, width / 2f, height / 2f, 0)
            event.source = InputDevice.SOURCE_TOUCHSCREEN
            dispatchTouchEvent(event)
            event.recycle()
        }
    }

    /** Takes every way of [group] in a Portal of its own, next to another Portal of the same app and one of another. */
    private fun each(group: String, outcome: (Watched, JSONObject) -> JSONObject): JSONObject {
        val bystanders = mapOf("sameApp" to Watched(), "otherApp" to Watched(B))
        bystanders.values.forEach { it.initialize() }
        val listed = ways.getJSONArray(group)
        val results = JSONObject()
        for (index in 0 until listed.length()) {
            val way = listed.getJSONObject(index)
            val portal = Watched()
            val result = outcome(portal, way)
            // The answer to a request that was on its way when the page had its last word.
            result.put("elsewhere", portal.client.elsewhere())
            results.put(way.getString("name"), result.put("bystanders", bystanders.values.all { it.isActive }))
            portal.close()
        }
        return JSONObject().put("ways", results)
            .put("bystanders", JSONObject(bystanders.mapValues { (_, portal) -> portal.alive().also { portal.close() } }))
    }

    private fun Watched.take(way: JSONObject) = take(way.getString("code"), way.optBoolean("tap"))

    /** N01: pages of the package replace each other. */
    fun moves() = each("moves") { portal, way ->
        portal.initialize()
        portal.take(way)
        portal.page.awaitDocument()
        val log = portal.page.log(1)
        val early = portal.page.run("return (await window.moonpool.connect()).call('profile.get')")
        portal.alive().put("log", log).put("early", early)
    }

    /** N02: the main document tries to go elsewhere. */
    fun leaves() = each("leaves", ::ended)

    /** N03: a frame, an embedded page or a form tries it. */
    fun embeds() = each("embeds", ::ended)

    private fun ended(portal: Watched, way: JSONObject): JSONObject {
        portal.take(way)
        portal.awaitEnd(way.getString("name"))
        settle()
        return portal.report()
    }

    /** N04: ways that stay in the document, or that WebView itself refuses. */
    fun stays() = each("stays") { portal, way ->
        val document = portal.page.describe()
        portal.take(way)
        settle()
        settle()
        // The code ran to its end, and its frames asked for these pages of the package.
        val pages = portal.client.all().filterNot { it.getBoolean("main") }.map { "${Uri.parse(it.getString("url")).path}" }
        portal.alive().put("same", portal.page.read("__t40.id") == portal.page.id).put("before", document)
            .put("taken", portal.page.read("window.taken") ?: JSONObject.NULL)
            .put("pages", JSONArray(pages.filter { it.endsWith(".html") }))
    }

    /** N05: links that lead out of the app, with every kind of host policy. */
    fun links(): JSONObject {
        val result = JSONObject()
        class Policy(private val answer: () -> Boolean) : ExternalLinks {
            val calls = JSONArray()
            var watched: Watched? = null

            override fun open(portal: Portal, url: Uri): Boolean {
                val same = portal === watched?.bridged?.portal
                calls.put(JSONObject().put("url", "$url").put("same", same).put("active", portal.isActive)
                    .put("uiThread", Looper.myLooper() == Looper.getMainLooper())
                    // The library calls from a task of its own, not out of the WebView's question.
                    .put("asked", Throwable().stackTrace.any { it.methodName == "shouldOverrideUrlLoading" }))
                return answer()
            }
        }
        fun attempt(name: String, code: String, tap: Boolean = true, policy: Policy = Policy { true }, stays: Boolean = true) {
            val portal = Watched(links = policy).also { policy.watched = it }
            portal.initialize()
            // A call that the document has made just before must still be answered.
            portal.take("window.pinged = window.moonpool.connect().then((client) => client.call('portal.ping')); $code", tap)
            if (stays) {
                poll("the link") { harness.onUi { policy.calls.length() }.takeIf { it > 0 } }
                settle()
                val pinged = portal.page.run("return window.pinged")
                result.put(name, portal.alive().put("pinged", pinged).put("same", portal.page.read("__t40.id") == portal.page.id))
            } else {
                portal.awaitEnd(name)
                settle()
                result.put(name, portal.report())
            }
            result.getJSONObject(name).put("calls", policy.calls)
            portal.close()
        }
        attempt("link", "link({ href: '{away}' })")
        attempt("blank link", "link({ href: '{away}', target: '_blank' })")
        attempt("window.open", "window.open('http://other.example/plain?a=1#b')")
        attempt("from a frame", "(await frame({ src: 'child.html' })).contentWindow.eval(\"top.location = '{away}'\")")
        // WebView describes a form that only changes the address like a link.
        attempt("form", "form({ action: '{away}' })")
        attempt("refused", "link({ href: '{away}' })", policy = Policy { false }, stays = false)
        attempt("failed", "link({ href: '{away}' })", policy = Policy { throw IOException("no browser") }, stays = false)
        // One tap is good for one address.
        attempt("twice", "location.href = '{away}'; setTimeout(() => { location.href = '{away}?again' }, 100)", stays = false)
        attempt("without a tap", "location.href = '{away}'", tap = false, stays = false)
        for ((name, url) in listOf(
            "other app" to "https://{other}/index.html", "own host with http" to "http://{host}/index.html",
            "trailing dot" to "https://{other}./index.html", "user info" to "https://bank.example@other.example/away", "custom scheme" to "moonpool://com.example.bridge.b/",
            "intent" to "intent://other.example/#Intent;scheme=https;end", "mailto" to "mailto:someone@other.example",
            "blob" to "' + page('x') + '",
        )) {
            attempt(name, "location.href = '$url'", stays = false)
        }
        attempt("frame", "frame({ src: '{away}' })", stays = false)
        attempt("form with POST", "form({ action: '{away}', method: 'post' })", stays = false)

        // The Portal ends between the cancelled navigation and the hand-over.
        val late = Policy { true }
        val portal = Watched(links = late).also { late.watched = it }
        val cancelled = harness.onUi {
            val asked = portal.client.shouldOverrideUrlLoading(portal.opened.webView, MainRequest(AWAY, tapped = true))
            portal.bridged.close()
            asked
        }
        settle()
        return result.put("closed meanwhile", portal.report().put("cancelled", cancelled).put("calls", late.calls))
    }

    /** N06: what an ended Portal still has under way comes to nothing, and only a new Portal shows the app again. */
    fun afterwards(): JSONObject {
        val host = WatchedHost()
        val portal = Watched(PROVIDER, providers = host.providers, whenTold = { host.calls.size })
        val keep = "const client = await window.moonpool.connect(); await client.initialize(); await client.call('storage.set', { key: 'kept', value: 1 })"
        portal.page.run(keep)
        val tickets = listOf(portal.ticket(), portal.ticket())
        val live = harness.onUi { List(2) { portal.bridged.portal!!.redeem(tickets[0]) } }
        host.holding = true
        portal.page.start("return (await window.moonpool.connect()).call('storage.get', { key: 'held' })")
        host.awaitCalls(2)
        // The host may start some of these before the page is stopped, and none after its end.
        portal.take(
            "const client = await window.moonpool.connect();" +
                "for (let n = 0; n < 200; n += 1) client.call('storage.set', { key: 'k' + n, value: n }).catch(() => {});" +
                "location.href = '{away}'",
        )
        portal.awaitEnd("with calls")
        settle()
        val calls = host.calls.size
        val before = portal.counts()
        host.release()
        settle()
        check(runtimeOf(portal.bridged).awaitTermination(30, TimeUnit.SECONDS)) { "the runtime has not stopped" }
        val again = harness.onUi {
            val webView = TrackedWebView(context)
            val bridged = portal.bridged
            bridged.notifyLifecycle(LifecycleState.PAUSED)
            bridged.portal!!.fail(Refusal.HOST_RUNTIME_FAILED)
            bridged.portal!!.close()
            bridged.close()
            runCatching { bridged.open(webView) }.exceptionOrNull()?.javaClass?.simpleName.also { webView.destroy() }
        }
        val result = JSONObject().put("ended", portal.report()).put("calls", JSONArray(listOf(calls, host.calls.size)))
            .put("counts", JSONArray(listOf(before, portal.counts()))).put("again", again ?: JSONObject.NULL)
            .put("tickets", JSONArray(live + harness.onUi { portal.bridged.portal!!.redeem(tickets[1]) }))
        val next = Watched(PROVIDER, providers = host.providers)
        result.put("next", JSONObject().put("log", next.page.log(1)).put("session", next.initialize())
            .put("kept", next.page.run("return (await window.moonpool.connect()).call('storage.get', { key: 'kept' })"))
            .put("newRuntime", runtimeOf(next.bridged) !== runtimeOf(portal.bridged)).put("state", next.report()))
        next.close()

        // Two Portals cannot share a client, because it answers for one of them.
        val first = Watched()
        val second = ready(A)
        val webView = harness.onUi { TrackedWebView(context) }
        val shared = harness.onUi { runCatching { second.open(webView) { first.client } }.exceptionOrNull()?.javaClass?.simpleName }
        result.put("sharedClient", JSONObject().put("failure", shared ?: JSONObject.NULL)
            .put("url", harness.onUi { webView.url } ?: JSONObject.NULL)
            .put("second", harness.onUi { second.observations().phase.name }).put("first", first.alive()))
        harness.onUi { webView.destroy() }
        first.close()
        return result
    }

    /** N07, N08, N10: documents that the loader did not serve, and pages that the host itself loads. */
    @SuppressLint("RequiresFeature", "UnsafeOptInUsageError") // Each getter runs only with its feature.
    fun unserved(): JSONObject {
        val result = JSONObject()
        fun Watched.back(load: () -> Unit): JSONObject {
            load()
            val log = page.awaitDocument().log(1)
            return alive().put("log", log)
        }

        val scripted = Watched()
        result.put("settings", harness.onUi {
            val settings = scripted.opened.webView.settings
            fun read(feature: String, get: () -> Boolean) = if (WebViewFeature.isFeatureSupported(feature)) get() else JSONObject.NULL
            JSONObject()
                .put("appLinks", read(WebViewFeature.ENTERPRISE_AUTHENTICATION_APP_LINK_POLICY) {
                    WebSettingsCompat.getEnterpriseAuthenticationAppLinkPolicyEnabled(settings)
                })
                .put("backForwardCache", read(WebViewFeature.BACK_FORWARD_CACHE) { WebSettingsCompat.getBackForwardCacheEnabled(settings) })
                .put("windows", settings.supportMultipleWindows())
        })
        scripted.initialize()
        scripted.page.leave(TO_SCRIPTED)
        settle()
        result.put("scripted", scripted.report().put("page", scripted.page.describe()).put("log", scripted.page.log(0))
            .put("channel", scripted.counts()))
        result.put("afterScripted", scripted.back { scripted.take("location.href = 'second.html'") })
        scripted.close()

        for ((name, code) in mapOf("missing" to "location.href = 'missing.html'", "posted" to "form({ action: 'second.html', method: 'post' })")) {
            val portal = Watched()
            portal.initialize()
            portal.take(code)
            poll("the error page") { harness.onUi { portal.opened.webView.url?.takeIf { !it.endsWith("index.html") } } }
            settle()
            result.put(name, portal.report().put("asked", JSONArray(portal.client.all().filter { it.getBoolean("main") }))
                .put("channel", portal.counts())
                .put("after", portal.back { harness.onUi { portal.opened.webView.loadUrl(portal.bridged.portal!!.entryUrl) } }))
            portal.close()
        }
        val foreign = Watched()
        harness.onUi { foreign.opened.webView.loadUrl(AWAY) }
        foreign.awaitEnd("loaded by the host")
        settle()
        result.put("loadedByHost", foreign.report())
        return result
    }

    /** N09: mini apps ask to be closed. */
    fun closing(): JSONObject {
        val result = JSONObject()
        val call = "const attempt = async (params) => { const client = await window.moonpool.connect();" +
            "return client.call('portal.close', params).then((value) => ({ value }), ({ code }) => ({ code })) };"

        /** A host that writes down each request, what the guest had been sent by then, and does [then]. */
        class Asked(val then: (BridgedPortal) -> Unit = {}) : CloseRequestHandler {
            val requests = JSONArray()

            override fun requested(portal: BridgedPortal, reason: String?) {
                requests.put(JSONObject().put("reason", reason ?: JSONObject.NULL)
                    .put("sent", portal.observations().channel.entries.firstOrNull { it.key.name == "SENT" }?.value ?: 0)
                    .put("uiThread", Looper.myLooper() == Looper.getMainLooper()))
                then(portal)
            }
        }
        fun Watched.requests(asked: Asked) = JSONObject().put("requests", asked.requests).put("state", report())
            .put("closing", harness.onUi { bridged.observations() }.let {
                JSONObject().put("asked", it.runtime.closeRequests).put("stale", it.runtime.staleCloseRequests)
                    .put("late", it.lateCloseRequests).put("failed", it.failedCloseRequests)
            })

        // Requests that are refused, and then every kind of reason.
        val kept = Asked()
        val patient = Watched(onClose = kept)
        val early = patient.page.run("$call return attempt()")
        val session = patient.initialize()
        val answers = patient.page.run(
            """
            $call
            const answers = [];
            for (const params of [{ reason: 1 }, { reason: null }, { other: 'x' }, { reason: 'x', other: 'x' },
              undefined, {}, { reason: '' }, { reason: ' done ' }, { reason: '\ud800"\u2028한\u0000' }, { reason: 'x'.repeat(100000) }]) {
              answers.push(await attempt(params));
            }
            return answers;
            """,
        )
        settle()
        result.put("kept", patient.requests(kept).put("early", early).put("session", session).put("answers", answers)
            .put("alive", patient.alive()))
        patient.close()

        val without = Watched()
        without.initialize()
        result.put("without", without.page.run("$call return [await attempt({ reason: 1 }), await attempt()]")
            .put("alive", without.alive()))
        without.close()

        // The host closes at once, although the page asks three times.
        val others = mapOf("sameApp" to Watched(), "otherApp" to Watched(B))
        val prompt = Asked { it.close() }
        val closed = Watched(onClose = prompt)
        closed.initialize()
        closed.page.start("$call return Promise.all([attempt({ reason: 'first' }), attempt({ reason: 'second' }), attempt()])")
        closed.awaitEnd("closed by its host")
        settle()
        result.put("closed", closed.requests(prompt).put("counts", closed.counts())
            .put("others", JSONObject(others.mapValues { (_, portal) -> portal.alive().also { portal.close() } })))

        // The host's handler fails.
        val failing = Asked { throw IOException("private detail") }
        val unlucky = Watched(onClose = failing)
        unlucky.initialize()
        val told = unlucky.page.run("$call return [await attempt({ reason: 'x' }), await attempt()]")
        settle()
        result.put("failed", unlucky.requests(failing).put("answers", told).put("log", unlucky.page.log(4)).put("alive", unlucky.alive()))
        unlucky.close()

        // The host takes its time, and by then another Portal shows the app.
        var dismiss: (() -> Unit)? = null
        val slow = Asked { dismiss = it::close }
        val first = Watched(onClose = slow)
        first.initialize()
        first.page.run("$call return attempt({ reason: 'later' })")
        poll("the request") { harness.onUi { dismiss } }
        val replacement = Watched(onClose = slow)
        replacement.initialize()
        harness.onUi { dismiss!!() }
        settle()
        result.put("replaced", first.requests(slow).put("replacement", replacement.alive()))

        // A request that reaches the UI thread when its document, or then its Portal, has ended.
        replacement.page.leave("location.reload()").log(1)
        val events = BridgedPortal::class.java.getDeclaredField("events").apply { isAccessible = true }
            .get(replacement.bridged) as PortalHostListener
        val runtime = runtimeOf(replacement.bridged)
        val before = slow.requests.length()
        harness.onUi { events.onCloseRequested(runtime, "1", "of the first document") }
        settle()
        val alive = replacement.alive()
        harness.onUi {
            events.onCloseRequested(runtime, "2", "just before the end")
            replacement.bridged.close()
        }
        settle()
        return result.put("late", replacement.requests(slow).put("before", before).put("alive", alive))
    }

    private companion object {
        const val A = "com.example.bridge.a"
        const val B = "com.example.bridge.b"
        const val PROVIDER = "com.example.provider.a"
        const val AWAY = "https://other.example/away"

        /** Page code: the elements that `t44-ways.json` uses. */
        const val HELPERS = """
            const make = (tag, attributes) => {
              const element = document.createElement(tag);
              for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
              return element;
            };
            const embed = (tag, attributes) => { document.body.append(make(tag, attributes)) };
            const loaded = (element) => new Promise((resolve) => { element.addEventListener('load', resolve, { once: true }) });
            const frame = async (attributes) => {
              const element = make('iframe', attributes);
              const done = loaded(element);
              document.body.append(element);
              await done;
              return element;
            };
            const link = (attributes) => { const a = make('a', attributes); document.body.append(a); a.click() };
            const form = (attributes) => { const f = make('form', attributes); document.body.append(f); f.submit() };
            const ahead = (url) => {
              const rules = make('script', { type: 'speculationrules' });
              rules.textContent = JSON.stringify({ prefetch: [{ urls: [url], eagerness: 'immediate' }] });
              document.head.append(rules);
            };
            const page = (text) => URL.createObjectURL(new Blob([text], { type: 'text/html' }));
        """
    }
}
