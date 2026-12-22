package org.moonpool.android.loader

import android.annotation.SuppressLint
import android.content.Context
import android.webkit.CookieManager
import android.webkit.ServiceWorkerClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.CookieManagerCompat
import androidx.webkit.ProfileStore
import androidx.webkit.WebViewCompat
import java.io.ByteArrayInputStream
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.Portal
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.SharedPreferencesRegistrationStore
import org.moonpool.android.portal.WebViewProfiles

/** What the scenarios need from the activity: its context, UI thread, layout and page reads. */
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

/**
 * T38 part 2 (L12–L18, and L25 with the HTTPS fixture): the store gate in real WebViews. Every guest admission
 * goes through `PortalWeb`. The scenario itself reaches the apps' Profiles
 * directly, outside the library, only to stand in for a breach: a native
 * cookie write, a policy change, or a store seeded before the gate existed.
 */
// The device section requires MULTI_PROFILE, and PortalWeb refuses without it. The
// host-side views run only fixed test pages.
@SuppressLint("RequiresFeature", "SetJavaScriptEnabled")
internal class AdmissionScenarios(private val harness: Harness, private val fixture: FixtureOrigins) {
    private val context = harness.context
    private val store = SharedPreferencesRegistrationStore(context)
    private val registry = PortalRegistry(store)

    /** Labels of every Portal admitted in these scenarios, across sessions. UI thread. */
    private val labels = HashMap<Portal, String>()

    // Read before any admission: what this new process finds of the last one's deny.
    // The legacy store runs next: Android WebView writes a new service worker's
    // state to disk lazily, and the collector stops the app soon after the report.
    fun execute(): JSONObject = JSONObject()
        .put("restart", restart())
        .put("legacy", legacy())
        .put("shared", shared())
        .put("policy", policy())
        .put(
            "present",
            JSONObject()
                .put("httponly", present("httponly", origin("httponly"), "t38-hidden=1; Secure; HttpOnly; Max-Age=86400"))
                .put("foreign", present("foreign", FOREIGN_URL, "t38-foreign=1; Secure; Max-Age=86400")),
        )
        .put("partitioned", partitioned())
        .put("simulated", simulated())
        .put("locality", locality())
        .put("bindings", JSONObject().apply { for (app in APPS) put(app, binding(app)) })

    /**
     * One PortalWeb with recorded cookie calls and retirement callbacks. With
     * [failingListener] its listener throws after recording, which must not
     * stop the cleanup of the next Portal.
     */
    private inner class Session(private val failingListener: Boolean = false) {
        val retirements = JSONArray()
        var mode = RecordingCookies.Mode.REAL
        var cookies: RecordingCookies? = null

        val web = PortalWeb(
            registry,
            { real -> RecordingCookies(real, mode).also { cookies = it } },
        ) { portal, refusal ->
            // Called after every retiring handle is inactive and before this one's cleanup.
            val sameStore = labels.filterKeys { it.identity.id == portal.identity.id }
            retirements.put(
                JSONObject()
                    .put("portal", labels[portal])
                    .put("refusal", refusal.name)
                    .put("active", JSONObject().apply { sameStore.forEach { (p, label) -> put(label, p.isActive) } })
                    .put("attached", JSONObject().apply { sameStore.forEach { (p, label) -> put(label, p.webView.parent != null) } })
                    .put(
                        "destroyed",
                        JSONObject().apply { sameStore.forEach { (p, label) -> put(label, (p.webView as TrackedWebView).destroyed) } },
                    ),
            )
            if (failingListener) throw IllegalStateException("listener failure after recording")
        }

        fun open(label: String, app: String, mode: RecordingCookies.Mode = RecordingCookies.Mode.REAL): Attempt =
            harness.onUi {
                this.mode = mode
                cookies = null
                val webView = TrackedWebView(context)
                val sink = SinkClient()
                webView.webViewClient = sink
                harness.attach(webView)
                var recorder: RecordingClient? = null
                val opening = web.open(webView, MiniAppRegistration(id(app), root(app))) { loader ->
                    RecordingClient(loader).also { recorder = it }
                }
                if (opening is PortalOpening.Opened) labels[opening.portal] = label
                Attempt(label, webView, opening, cookies, recorder, sink)
            }

        /** Describes an attempt: its page if admitted, or proof that nothing loaded if refused. */
        fun record(attempt: Attempt): JSONObject {
            val entry = JSONObject()
                .put("outcome", attempt.outcome)
                .put("events", attempt.cookies?.events ?: JSONArray())
            val portal = attempt.portal
            if (portal != null) {
                entry.put("page", harness.awaitPage(attempt.webView))
                attempt.recorder?.let { client ->
                    synchronized(client.requests) { entry.put("requests", JSONArray(client.requests.toString())) }
                }
            } else {
                Thread.sleep(REFUSED_WAIT_MS)
                harness.onUi {
                    entry.put("url", attempt.webView.url ?: JSONObject.NULL)
                    synchronized(attempt.sink.requests) { entry.put("requests", JSONArray(attempt.sink.requests.toString())) }
                    (attempt.webView.parent as? android.view.ViewGroup)?.removeView(attempt.webView)
                    attempt.webView.destroy()
                }
            }
            return entry
        }
    }

    private class Attempt(
        val label: String,
        val webView: WebView,
        val opening: PortalOpening,
        val cookies: RecordingCookies?,
        val recorder: RecordingClient?,
        val sink: SinkClient,
    ) {
        val portal: Portal? get() = (opening as? PortalOpening.Opened)?.portal
        val outcome: String
            get() = when (opening) {
                is PortalOpening.Opened -> if (opening.portal.created) "CREATED" else "VERIFIED"
                is PortalOpening.Refused -> opening.refusal.name
            }
    }

    /**
     * L16, L18: a cookie in A's store retires A1 and A2 and leaves B1 running.
     * A1 and A2 come from different PortalWeb instances, and A1's listener
     * throws; A3 is refused through a third.
     */
    private fun shared(): JSONObject {
        val session = Session(failingListener = true)
        val other = Session()
        val result = JSONObject()
        val a1 = session.open("A1", "a")
        val a2 = other.open("A2", "a")
        val b1 = session.open("B1", "b")
        result.put("A1", session.record(a1)).put("A2", other.record(a2)).put("B1", session.record(b1))
        val before = pageState(b1)
        result.put("breach", writeCookie("a", origin("a"), "t38-breach=1; Secure; HttpOnly; Max-Age=600"))
        val third = Session()
        val a3 = third.open("A3", "a")
        result.put("A3", third.record(a3))
        result.put("afterA3", harness.onUi { JSONObject().put("A1", state(a1)).put("A2", state(a2)).put("B1", state(b1)) })
        val a4 = session.open("A4", "a")
        result.put("A4", session.record(a4))
        Thread.sleep(CONTINUITY_MS)
        result.put("continuity", JSONObject().put("before", before).put("after", pageState(b1)))
        result.put("retirements", session.retirements)
        result.put("otherRetirements", other.retirements)
        result.put("thirdRetirements", third.retirements)
        result.put("read", hostRead("a"))
        result.put("cookie", readCookie("a", origin("a")))
        // Fixture cleanup, not the gate: the repeat run starts A from an empty store again.
        result.put("cleanup", expireCookie("a", origin("a"), "t38-breach"))
        harness.onUi { b1.portal?.close() }
        result.put("B1closed", harness.onUi { state(b1) })
        val b2 = session.open("B2", "b")
        result.put("B2", session.record(b2))
        harness.onUi { b2.portal?.close() }
        return result
    }

    /** L17: a policy change under a live Portal retires it; the next admission starts over. */
    private fun policy(): JSONObject {
        val session = Session()
        val result = JSONObject()
        val p1 = session.open("P1", "p")
        result.put("P1", session.record(p1))
        result.put("flip", harness.onUi { manager("p").setAcceptCookie(true); manager("p").acceptCookie() })
        val p2 = session.open("P2", "p")
        result.put("P2", session.record(p2))
        result.put("afterP2", harness.onUi { state(p1) })
        val p3 = session.open("P3", "p")
        result.put("P3", session.record(p3))
        harness.onUi { p3.portal?.close() }
        result.put("P3closed", harness.onUi { state(p3) })
        result.put("retirements", session.retirements)
        return result
    }

    /** L14, L18: a natively written cookie refuses the next admission, in this process and the next. */
    private fun present(app: String, cookieUrl: String, cookie: String): JSONObject {
        val session = Session()
        val result = JSONObject()
        val x1 = session.open("X1", app)
        result.put("X1", session.record(x1))
        if (x1.portal != null) {
            harness.onUi { x1.portal?.close() }
            result.put("X1closed", harness.onUi { state(x1) })
            result.put("write", writeCookie(app, cookieUrl, cookie))
        }
        val x2 = session.open("X2", app)
        result.put("X2", session.record(x2))
        result.put("retirements", session.retirements)
        result.put("read", hostRead(app))
        result.put("cookie", readCookie(app, cookieUrl))
        return result
    }

    /**
     * L25: an HTTPS page leaves only a partitioned cookie in the app's store,
     * while the host briefly allows cookies there. Deny is back before the next
     * admission, so only the presence check can find what happened.
     */
    private fun partitioned(): JSONObject {
        val app = "partitioned"
        val session = Session()
        val result = JSONObject()
        val x1 = session.open("X1", app)
        result.put("X1", session.record(x1))
        if (x1.portal != null) {
            harness.onUi { x1.portal?.close() }
            val webView = harness.onUi {
                manager(app).setAcceptCookie(true)
                WebView(context).also { view ->
                    WebViewCompat.setProfile(view, MiniAppIdentity.of(id(app)).profileName)
                    view.settings.javaScriptEnabled = true
                    harness.attach(view)
                    view.loadUrl(fixture.main + "/cookie/partitioned?stage=partitioned&case=write")
                }
            }
            result.put("write", harness.awaitPage(webView))
            harness.onUi {
                dispose(webView)
                manager(app).setAcceptCookie(false)
                manager(app).flush()
            }
        }
        val x2 = session.open("X2", app)
        result.put("X2", session.record(x2))
        result.put("read", hostRead(app))
        result.put("present", harness.onUi { manager(app).hasCookies() })
        result.put("info", harness.onUi { JSONArray(CookieManagerCompat.getCookieInfo(manager(app), fixture.main + "/")) })
        return result
    }

    /** L15: failures simulated in the recorded cookie wrapper. */
    private fun simulated(): JSONObject {
        val session = Session()
        val unknown = session.open("U1", "unknown", RecordingCookies.Mode.CHECK_FAILS)
        val unverified = session.open("V1", "unverified", RecordingCookies.Mode.DENY_IGNORED)
        return JSONObject().put("unknown", session.record(unknown)).put("unverified", session.record(unverified))
    }

    /**
     * L12: a store from before the rule. Seeded once, outside the library and
     * without the policy, it keeps a service worker that answers from its
     * cache. Its record has no rule, so the gate refuses it; the control shows
     * what a load would have run instead.
     */
    private fun legacy(): JSONObject {
        val app = "legacy"
        val identity = MiniAppIdentity.of(id(app))
        val result = JSONObject()
        val seeded = harness.onUi { WebViewProfiles.exists(identity.profileName) }
        result.put("seed", if (seeded) "existing" else seed(identity))
        harness.onUi {
            if (store.bindingFor(identity.id) == null) writeRecordWithoutRule(context, identity)
        }
        result.put("before", binding(app))
        val session = Session()
        val attempt = session.open("L1", app)
        result.put("L1", session.record(attempt))
        result.put("after", binding(app))
        result.put("control", workerControl(identity))
        return result
    }

    private fun seed(identity: MiniAppIdentity): Any {
        val webView = harness.onUi {
            ProfileStore.getInstance().getOrCreateProfile(identity.profileName)
            val client = LegacyClient(identity.origin)
            ProfileStore.getInstance().getProfile(identity.profileName)!!.serviceWorkerController
                .setServiceWorkerClient(
                    object : ServiceWorkerClient() {
                        override fun shouldInterceptRequest(request: WebResourceRequest) = client.answer(request)
                    },
                )
            WebView(context).also { view ->
                WebViewCompat.setProfile(view, identity.profileName)
                view.settings.javaScriptEnabled = true
                view.settings.domStorageEnabled = true
                view.webViewClient = client
                harness.attach(view)
                view.loadUrl(identity.origin + SEED_PATH)
            }
        }
        val page = harness.awaitPage(webView)
        harness.onUi { dispose(webView) }
        return page
    }

    /**
     * Loads the legacy entry where only the worker can supply it: the page's
     * own requests get a 404 and the worker's are refused as network loads.
     * A 404 for the worker's script would make Chromium drop the registration.
     */
    private fun workerControl(identity: MiniAppIdentity): JSONObject {
        val sink = SinkClient()
        val workerRequests = JSONArray()
        val webView = harness.onUi {
            val workers = ProfileStore.getInstance().getProfile(identity.profileName)!!.serviceWorkerController
            workers.serviceWorkerWebSettings.blockNetworkLoads = true
            workers.setServiceWorkerClient(
                object : ServiceWorkerClient() {
                    override fun shouldInterceptRequest(request: WebResourceRequest): WebResourceResponse? {
                        synchronized(workerRequests) { workerRequests.put(request.url.toString()) }
                        return null
                    }
                },
            )
            WebView(context).also { view ->
                WebViewCompat.setProfile(view, identity.profileName)
                view.settings.javaScriptEnabled = true
                view.settings.domStorageEnabled = true
                view.webViewClient = sink
                harness.attach(view)
                view.loadUrl(identity.origin + "/index.html")
            }
        }
        val page = harness.awaitPage(webView)
        return harness.onUi {
            dispose(webView)
            JSONObject().put("page", page)
                .put("requests", synchronized(sink.requests) { JSONArray(sink.requests.toString()) })
                .put("workerRequests", synchronized(workerRequests) { JSONArray(workerRequests.toString()) })
        }
    }

    /** Serves the legacy seed page and its worker, with no policy header. */
    private class LegacyClient(private val origin: String) : WebViewClient() {
        fun answer(request: WebResourceRequest): WebResourceResponse {
            val url = request.url.toString()
            return when (url) {
                origin + SEED_PATH -> text("text/html", SEED_PAGE)
                "$origin/sw.js" -> text("text/javascript", WORKER)
                else -> sinkResponse()
            }
        }

        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) = answer(request)
    }

    /**
     * L13: what a new process finds of the previous one's deny, before this
     * process admits anything. In the first run the Profiles do not exist yet.
     */
    private fun restart(): JSONObject = harness.onUi {
        JSONObject().apply {
            for (app in listOf("a", "p")) {
                val profile = ProfileStore.getInstance().getProfile(MiniAppIdentity.of(id(app)).profileName)
                put(app, profile?.cookieManager?.acceptCookie() ?: JSONObject.NULL)
            }
        }
    }

    /**
     * L13: the gate's deny is local to the guest Profiles. After every
     * admission, the default Profile still accepts cookies, and a host page in
     * it stores and reads one. Setting the default policy leaves the guests
     * refusing. The host cookie is expired afterwards.
     */
    private fun locality(): JSONObject {
        val result = JSONObject()
        result.put("defaultAccepts", harness.onUi { CookieManager.getInstance().acceptCookie() })
        val webView = harness.onUi {
            WebView(context).also { view ->
                view.settings.javaScriptEnabled = true
                view.webViewClient = object : WebViewClient() {
                    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse =
                        if (request.url.toString() == HOST_URL) text("text/html", DEFAULT_PAGE) else sinkResponse()
                }
                harness.attach(view)
                view.loadUrl(HOST_URL)
            }
        }
        result.put("hostPage", harness.awaitPage(webView))
        harness.onUi { dispose(webView) }
        result.put(
            "hostStore",
            harness.onUi {
                CookieManager.getInstance().flush()
                CookieManager.getInstance().getCookie(HOST_URL) ?: JSONObject.NULL
            },
        )
        result.put(
            "guestsAfterDefaultAccept",
            harness.onUi {
                CookieManager.getInstance().setAcceptCookie(true)
                JSONObject().apply { for (app in listOf("a", "b", "p")) put(app, manager(app).acceptCookie()) }
            },
        )
        val done = CompletableFuture<Boolean>()
        harness.onUi { CookieManager.getInstance().setCookie(HOST_URL, "t38-host=; Max-Age=0; Secure") { done.complete(it) } }
        done.get(WAIT_SECONDS, TimeUnit.SECONDS)
        result.put(
            "hostCleanup",
            harness.onUi {
                CookieManager.getInstance().flush()
                CookieManager.getInstance().hasCookies()
            },
        )
        return result
    }

    /** Host-supplied HTML at the app's origin that reads the stored marker; no guest code. */
    private fun hostRead(app: String): Any {
        val identity = MiniAppIdentity.of(id(app))
        val webView = harness.onUi {
            WebView(context).also { view ->
                WebViewCompat.setProfile(view, identity.profileName)
                view.settings.javaScriptEnabled = true
                view.settings.domStorageEnabled = true
                view.webViewClient = object : WebViewClient() {
                    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse =
                        if (request.url.toString() == identity.origin + HOST_PATH) {
                            text("text/html", HOST_PAGE, mapOf("Content-Security-Policy" to "worker-src 'none'"))
                        } else {
                            sinkResponse()
                        }
                }
                harness.attach(view)
                view.loadUrl(identity.origin + HOST_PATH)
            }
        }
        val page = harness.awaitPage(webView)
        harness.onUi { dispose(webView) }
        return page
    }

    private fun state(attempt: Attempt): JSONObject {
        val portal = attempt.portal ?: return JSONObject().put("portal", false)
        return JSONObject()
            .put("active", portal.isActive)
            .put("retiredBy", portal.retiredBy?.name ?: JSONObject.NULL)
            .put("attached", portal.webView.parent != null)
            .put("destroyed", (portal.webView as TrackedWebView).destroyed)
    }

    private fun pageState(attempt: Attempt): Any? =
        harness.evaluate(attempt.webView, "JSON.stringify(window.__t38state ? window.__t38state() : null)")

    private fun manager(app: String): CookieManager =
        ProfileStore.getInstance().getProfile(MiniAppIdentity.of(id(app)).profileName)!!.cookieManager

    /** A native write into the app's store, outside the library: the stand-in for a breach. */
    private fun writeCookie(app: String, url: String, cookie: String): JSONObject {
        val stored = CompletableFuture<Boolean>()
        harness.onUi { manager(app).setCookie(url, cookie) { stored.complete(it) } }
        val callback = stored.get(WAIT_SECONDS, TimeUnit.SECONDS)
        return harness.onUi {
            manager(app).flush()
            JSONObject().put("stored", callback).put("present", manager(app).hasCookies())
                .put("readback", manager(app).getCookie(url) ?: JSONObject.NULL)
        }
    }

    private fun expireCookie(app: String, url: String, name: String): JSONObject {
        val done = CompletableFuture<Boolean>()
        harness.onUi { manager(app).setCookie(url, "$name=; Max-Age=0; Secure; HttpOnly") { done.complete(it) } }
        val callback = done.get(WAIT_SECONDS, TimeUnit.SECONDS)
        return harness.onUi {
            manager(app).flush()
            JSONObject().put("stored", callback).put("present", manager(app).hasCookies())
        }
    }

    private fun readCookie(app: String, url: String): Any = harness.onUi { manager(app).getCookie(url) ?: JSONObject.NULL }

    private fun binding(app: String): JSONObject = harness.onUi {
        val identity = MiniAppIdentity.of(id(app))
        JSONObject()
            .put(
                "binding",
                store.bindingFor(identity.id)?.let { "${it.origin}|${it.profileName}|${it.eligibility}" } ?: JSONObject.NULL,
            )
            .put("owner", store.ownerOf(identity.profileName) ?: JSONObject.NULL)
            .put("profile", WebViewProfiles.exists(identity.profileName))
    }

    private fun dispose(webView: WebView) {
        (webView.parent as? android.view.ViewGroup)?.removeView(webView)
        webView.destroy()
    }

    companion object {
        val APPS = listOf("a", "b", "p", "httponly", "foreign", "partitioned", "unknown", "unverified", "legacy")
        const val FOREIGN_URL = "https://unrelated.example/"
        const val SEED_PATH = "/__t38-seed"
        const val HOST_PATH = "/__t38-host"
        const val HOST_URL = "https://host.t38.example/"
        const val REFUSED_WAIT_MS = 1_500L
        const val CONTINUITY_MS = 1_000L
        const val WAIT_SECONDS = 20L

        fun id(app: String) = "com.example.admission.$app"

        fun root(app: String) = "moonpool-apps/${id(app)}"

        fun origin(app: String) = MiniAppIdentity.of(id(app)).origin

        /**
         * A record in part 1's format: origin and Profile, no store rule. Written
         * directly, as a host that bound the store before the rule would have.
         */
        fun writeRecordWithoutRule(context: Context, identity: MiniAppIdentity) {
            val record = JSONObject().put("origin", identity.origin).put("profile", identity.profileName)
            check(
                context.getSharedPreferences("moonpool-portal-registrations", Context.MODE_PRIVATE).edit()
                    .putString("app/${identity.id}", record.toString())
                    .putString("profile/${identity.profileName}", identity.id)
                    .commit(),
            ) { "record not written" }
        }

        fun text(type: String, body: String, headers: Map<String, String> = emptyMap()) =
            WebResourceResponse(type, "utf-8", 200, "OK", headers, ByteArrayInputStream(body.toByteArray()))

        val HOST_PAGE = """
            <!doctype html><meta charset="utf-8"><title>T38 host read</title>
            <script>window.__t38 = { done: true, result: { marker: localStorage.getItem('t38-marker'), cookie: document.cookie } };</script>
        """.trimIndent()

        val DEFAULT_PAGE = """
            <!doctype html><meta charset="utf-8"><title>T38 host page</title>
            <script>
            document.cookie = 't38-host=1; Secure; SameSite=Strict; Max-Age=600';
            window.__t38 = { done: true, result: { cookie: document.cookie } };
            </script>
        """.trimIndent()

        val SEED_PAGE = """
            <!doctype html><meta charset="utf-8"><title>T38 legacy seed</title>
            <script>
            (async () => {
              const result = {};
              try {
                const registration = await navigator.serviceWorker.register('/sw.js', { scope: '/' });
                await navigator.serviceWorker.ready;
                const cache = await caches.open('t38');
                for (let i = 0; i < 100 && !(await cache.match('/index.html')); i += 1) {
                  await new Promise((resolve) => setTimeout(resolve, 100));
                }
                result.active = registration.active !== null;
                result.cached = (await cache.match('/index.html')) !== undefined;
              } catch (error) {
                result.error = String(error);
              }
              window.__t38 = { done: true, result };
            })();
            </script>
        """.trimIndent()

        val WORKER = """
            const page = '<!doctype html><meta charset="utf-8"><script>window.__t38 = { done: true, result: ' +
              '{ source: "worker-cache", origin: self.origin, controlled: navigator.serviceWorker.controller !== null } };</' + 'script>';
            self.addEventListener('install', (event) => {
              event.waitUntil(
                caches.open('t38')
                  .then((cache) => cache.put('/index.html', new Response(page, { headers: { 'Content-Type': 'text/html' } })))
                  .then(() => self.skipWaiting()),
              );
            });
            self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
            self.addEventListener('fetch', (event) => {
              event.respondWith(caches.match(event.request).then((hit) => hit || new Response('', { status: 404 })));
            });
        """.trimIndent()
    }
}
