package org.moonpool.android.loader

import android.annotation.SuppressLint
import android.view.ViewGroup
import android.webkit.ServiceWorkerClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.ProfileStore
import androidx.webkit.WebViewCompat
import org.json.JSONArray
import org.json.JSONObject

/**
 * WebViews of the test itself, outside the library. They run only fixed pages
 * without a policy, to leave something in a Profile or to see what is in it.
 */
@SuppressLint("RequiresFeature", "SetJavaScriptEnabled")
internal class HostViews(private val harness: Harness) {
    /** Loads [url] with [client] in the Profile, waits for its page and gives the page's result. */
    private fun page(profileName: String, url: String, client: WebViewClient, prepare: () -> Unit = {}): Any {
        val webView = harness.onUi {
            prepare()
            WebView(harness.context).also { view ->
                WebViewCompat.setProfile(view, profileName)
                view.settings.javaScriptEnabled = true
                view.settings.domStorageEnabled = true
                view.webViewClient = client
                harness.attach(view)
                view.loadUrl(url)
            }
        }
        return harness.awaitPage(webView).also { harness.onUi { dispose(webView) } }
    }

    private fun workers(profileName: String) =
        ProfileStore.getInstance().getOrCreateProfile(profileName).serviceWorkerController

    /** Leaves a service worker of [origin] in the Profile that supplies the entry, from its cache or by itself. */
    fun seed(profileName: String, origin: String): Any {
        fun answer(request: WebResourceRequest) = when (request.url.toString()) {
            origin + SEED_PATH -> AdmissionScenarios.text("text/html", SEED_PAGE)
            "$origin/sw.js" -> AdmissionScenarios.text("text/javascript", WORKER)
            else -> sinkResponse()
        }
        val client = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) = answer(request)
        }
        return page(profileName, origin + SEED_PATH, client) {
            workers(profileName).setServiceWorkerClient(
                object : ServiceWorkerClient() {
                    override fun shouldInterceptRequest(request: WebResourceRequest) = answer(request)
                },
            )
        }
    }

    /**
     * Loads the entry of [origin], which a kept service worker would supply.
     * [network] answers in place of a server. Chromium may ask it although there is a worker, whose answer
     * then replaces a 404. The worker's own requests are refused as network loads: a 404 for its script would
     * make Chromium drop the registration.
     */
    fun workerControl(profileName: String, origin: String, network: () -> WebResourceResponse = ::sinkResponse): JSONObject {
        val requests = JSONArray()
        val workerRequests = JSONArray()
        val client = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
                synchronized(requests) {
                    requests.put(JSONObject().put("url", request.url.toString()).put("mainFrame", request.isForMainFrame))
                }
                return if (request.isForMainFrame) network() else sinkResponse()
            }
        }
        val page = page(profileName, "$origin/index.html", client) {
            workers(profileName).serviceWorkerWebSettings.blockNetworkLoads = true
            workers(profileName).setServiceWorkerClient(
                object : ServiceWorkerClient() {
                    override fun shouldInterceptRequest(request: WebResourceRequest): WebResourceResponse? {
                        synchronized(workerRequests) { workerRequests.put(request.url.toString()) }
                        return null
                    }
                },
            )
        }
        return JSONObject().put("page", page)
            .put("requests", synchronized(requests) { JSONArray(requests.toString()) })
            .put("workerRequests", synchronized(workerRequests) { JSONArray(workerRequests.toString()) })
    }

    /** The answer of a server for a Profile that should have no worker, so that there is a page to wait for. */
    fun networkPage() = AdmissionScenarios.text("text/html", NETWORK_PAGE)

    /** What every kind of website storage of [origin] holds under the key of [StoreMarks]. */
    fun marks(profileName: String, origin: String): Any = marked(profileName, origin, null)

    /** Leaves [mark] in every kind of website storage of [origin]. */
    fun leave(profileName: String, origin: String, mark: String): Any = marked(profileName, origin, mark)

    private fun marked(profileName: String, origin: String, mark: String?): Any {
        val script = harness.context.assets.open(MARKS).use { it.readBytes() }.decodeToString()
        val html = "<!doctype html><meta charset=\"utf-8\"><title>T38 host marks</title><script>$script</script>" +
            "<script>window.__t38marks(${mark?.let(JSONObject::quote)});</script>"
        val client = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse =
                if (request.isForMainFrame) AdmissionScenarios.text("text/html", html) else sinkResponse()
        }
        return page(profileName, "$origin/__t38-marks", client)
    }

    fun dispose(webView: WebView) {
        (webView.parent as? ViewGroup)?.removeView(webView)
        webView.destroy()
    }

    private companion object {
        const val SEED_PATH = "/__t38-seed"
        const val MARKS = "moonpool-apps/com.example.store.first/marks.js"

        val NETWORK_PAGE = """
            <!doctype html><meta charset="utf-8"><title>T38 no worker</title>
            <script>window.__t38 = { done: true, result: { source: 'network' } };</script>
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
            // A killed process may leave the worker and lose what was in its cache.
            const page = (source) => new Response('<!doctype html><meta charset="utf-8"><script>window.__t38 = { done: true, ' +
              'result: { source: "' + source + '", origin: self.origin, controlled: navigator.serviceWorker.controller !== null } };</' +
              'script>', { headers: { 'Content-Type': 'text/html' } });
            self.addEventListener('install', (event) => {
              event.waitUntil(
                caches.open('t38')
                  .then((cache) => cache.put('/index.html', page('worker-cache')))
                  .then(() => self.skipWaiting()),
              );
            });
            self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
            self.addEventListener('fetch', (event) => {
              // The host's own pages have to load where this worker is kept.
              const path = new URL(event.request.url).pathname;
              if (path.startsWith('/__t38')) return;
              const own = () => path === '/index.html' ? page('worker') : new Response('', { status: 404 });
              event.respondWith(caches.match(event.request).then((hit) => hit || own()));
            });
        """.trimIndent()
    }
}
