package org.moonpool.android.loader

import android.annotation.SuppressLint
import android.net.Uri
import android.webkit.CookieManager
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import androidx.webkit.ProfileStore
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.Authenticator
import java.net.CookieHandler
import java.net.HttpURLConnection
import java.net.InetSocketAddress
import java.net.PasswordAuthentication
import java.net.Proxy
import java.net.ProxySelector
import java.net.Socket
import java.net.SocketAddress
import java.net.URI
import java.net.URL
import java.security.KeyFactory
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateFactory
import java.security.spec.PKCS8EncodedKeySpec
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.portal.LoaderResponse
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.Portal
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.PortalWebViewClient
import org.moonpool.android.portal.RemoteImage
import org.moonpool.android.portal.RemoteImageException
import org.moonpool.android.portal.RemoteImageRegistration
import org.moonpool.android.portal.SharedPreferencesRegistrationStore
import org.moonpool.android.portal.WebViewProfiles

/** The fixture's origins, from the ports run_t38.py passes. */
internal class FixtureOrigins(main: Int, port: Int, private val plainPort: Int, private val socksPort: Int) {
    private val origins = mapOf(
        "{main}" to "https://localhost:$main",
        "{alias}" to "https://127.0.0.1:$main",
        "{port}" to "https://localhost:$port",
        "{plain}" to "http://localhost:$plainPort",
    )

    val main: String get() = origins.getValue("{main}")
    val port: String get() = origins.getValue("{port}")

    /** A SOCKS proxy that asks for a password. */
    val socks: Proxy get() = Proxy(Proxy.Type.SOCKS, InetSocketAddress("127.0.0.1", socksPort))

    fun fill(template: String) = origins.entries.fold(template) { text, (name, origin) -> text.replace(name, origin) }

    /** One plain HTTP request over a raw socket, which the app's cleartext ban does not cover. */
    fun requestPlain(path: String): String = Socket("localhost", plainPort).use { socket ->
        socket.getOutputStream().write("GET $path HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".toByteArray())
        socket.getInputStream().bufferedReader().readLine().orEmpty()
    }

    fun json(): JSONObject = JSONObject(origins.mapKeys { it.key.trim('{', '}') })
}

/**
 * T38 part 3 (L19–L24): registered remote images against the HTTPS fixture.
 * Each target carries its stage and case in the query, so the fixture's
 * receipts name the request they came from.
 */
@SuppressLint("RequiresFeature") // PortalWeb refuses without MULTI_PROFILE before any Profile call.
internal class ImageScenarios(
    private val harness: Harness,
    private val fixture: FixtureOrigins,
    private val vectors: JSONObject,
    private val own: JSONObject,
) {
    private val context = harness.context
    private val store = SharedPreferencesRegistrationStore(context)
    private val web = PortalWeb(PortalRegistry(store))
    private val cases = objects(vectors.getJSONArray("cases"))

    fun execute(): JSONObject {
        val result = JSONObject().put("registrations", registrations())
        val globals = HostGlobals(harness, fixture)
        globals.install()
        try {
            result.put("control", globals.control())
            val limits = startLimits()
            result.put("direct", direct())
            result.put("idle", idle())
            result.put("pageA", pageA())
            result.put("pageB", pageB())
            result.put("race", race("race", ::PortalWebViewClient))
            result.put("deferredRace", race("race-deferred", ::DeferredImages))
            result.put("raceAcross", raceAcross())
            result.put("closing", closing())
            result.put("limits", JSONObject(limits.mapValues { it.value.get(WAIT_SECONDS, TimeUnit.SECONDS) }))
            result.put("calls", globals.calls())
            result.put("proxied", globals.proxied())
            result.put("stores", stores())
        } finally {
            globals.remove()
        }
        return result
    }

    /** L19: refused registrations bind nothing and load nothing. */
    private fun registrations(): JSONObject = harness.onUi {
        JSONObject().apply {
            for (case in listOf(vectors, own).flatMap { objects(it.getJSONArray("registrations")) }) {
                val images = objects(case.getJSONArray("images"))
                    .map { RemoteImage(it.getString("path"), it.getString("target"), it.getString("type")) }
                val targets = strings(case.getJSONArray("redirectTargets"))
                val app = case.optString("app", "a")
                val identity = MiniAppIdentity.of("com.example.images.$app")
                val before = state(identity)
                val webView = WebView(context)
                val opening = web.open(
                    webView,
                    MiniAppRegistration(identity.id, root(app), RemoteImageRegistration(images, targets)),
                )
                put(
                    case.getString("name"),
                    JSONObject().put("outcome", if (opening is PortalOpening.Refused) opening.refusal.name else "OPENED")
                        .put("url", webView.url ?: JSONObject.NULL)
                        .put("bound", before.first() != null)
                        .put("unchanged", state(identity) == before),
                )
                webView.destroy()
            }
        }
    }

    private fun state(identity: MiniAppIdentity) =
        listOf(store.bindingFor(identity.id), store.ownerOf(identity.profileName), WebViewProfiles.exists(identity.profileName))

    /** L20: every case read straight from the loader. */
    private fun direct(): JSONArray {
        val loader = loaderA(registrationA("direct"))
        return JSONArray().apply {
            for (case in cases) put(describe(get(loader, case.getString("path"))).put("name", case.getString("name")))
        }
    }

    /** L20: an image after the server has closed the connection the previous one left open. */
    private fun idle(): JSONArray {
        val loader = loaderA(registrationA("idle"))
        val before = describe(get(loader, "images/direct"))
        Thread.sleep(SERVER_IDLE_MS)
        return JSONArray().put(before).put(describe(get(loader, "images/direct")))
    }

    /** L20: the time limits. Each case lasts as long as its limit, so they run beside the other stages. */
    private fun startLimits(): Map<String, CompletableFuture<JSONObject>> {
        val loader = loaderA(timed("limits"))
        return listOf("held", "drip", "crawl").associateWith { name ->
            val read = {
                val start = System.nanoTime()
                describe(get(loader, "images/$name")).put("ms", TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start))
            }
            CompletableFuture.supplyAsync(read) { Thread(it, "MoonpoolT38 $name").start() }
        }
    }

    private fun loaderA(images: RemoteImageRegistration) =
        PackageLoader(context.assets, MiniAppIdentity.of("com.example.images.a"), root("a"), images)

    private fun get(loader: PackageLoader, path: String) =
        loader.respond("GET", Uri.parse("${loader.identity.origin}/$path?guest=secret"))!!

    private fun describe(response: LoaderResponse): JSONObject {
        val entry = JSONObject().put("status", response.status).put("mime", response.mimeType)
            .put("headers", JSONObject(response.headers))
            .put("failure", response.imageFailure?.name ?: JSONObject.NULL)
        response.body.use { body ->
            try {
                val bytes = body.readBytes()
                entry.put("length", bytes.size).put("sha256", sha256(bytes))
            } catch (broken: IOException) {
                entry.put("broken", (broken as? RemoteImageException)?.reason?.name ?: broken.javaClass.name)
                // A broken body stays broken.
                entry.put("breaksAgain", runCatching { body.read() }.isFailure)
            }
        }
        return entry
    }

    /** L22, L23: the same cases as images in A's page, then fetches and attempts to run an image. */
    private fun pageA(): JSONObject {
        val portal = open("a", registrationA("page"))
        val paths = JSONArray(cases.map { it.getString("path") })
        val result = JSONObject().put("images", ask(portal, "window.__images($paths)"))
        result.put("reads", ask(portal, "window.__reads(${readsA()})"))
        result.put("execute", ask(portal, "window.__execute('images/disguised')"))
        harness.onUi { portal.close() }
        return result
    }

    private fun readsA() = JSONArray()
        // Guest headers and a guest credential on an image route.
        .put(request("images/direct", JSONObject().put("headers", JSONObject().put("Authorization", "guest").put("X-Guest", "1"))))
        .put(request("images/direct", JSONObject().put("method", "HEAD")))
        .put(request("images/direct", JSONObject().put("method", "POST").put("body", "guest")))
        .put(request("images/refused-path", JSONObject()))
        .put(request("images/cut", JSONObject()))
        .put(request("images/unregistered", JSONObject()))
        .put(request("images/%64irect", JSONObject()))
        .put(request("images/direct/", JSONObject()))
        .put(request("Images/direct", JSONObject()))

    /** L22: B's identical path has B's target, and A's other paths mean nothing in B. */
    private fun pageB(): JSONObject {
        val portal = open("b", registration(objects(vectors.getJSONArray("b")), emptyList(), "page-b"))
        val result = JSONObject()
            .put("images", ask(portal, "window.__images(${JSONArray(listOf("images/direct", "images/typed"))})"))
            .put("reads", ask(portal, "window.__reads(${JSONArray().put(request("images/typed", JSONObject()))})"))
        harness.onUi { portal.close() }
        return result
    }

    /**
     * L24: a package file read while the server holds one image, then several.
     * WebView loads both on the same few threads. [DeferredImages] is the
     * design ADR 0039 rejected, measured for comparison.
     */
    private fun race(stage: String, client: (PackageLoader) -> PortalWebViewClient): JSONObject {
        val portal = open("a", timed(stage), client)
        val result = JSONObject()
        for (count in listOf(1, MANY)) result.put("$count", ask(portal, "window.__race('images/slow', $count, 'data.json')"))
        harness.onUi { portal.close() }
        return result
    }

    /** L24: a second app's Portal reads its own file while the first app's images are held. */
    private fun raceAcross(): JSONObject {
        val a = open("a", timed("race-across"))
        val b = open("b", RemoteImageRegistration())
        harness.evaluate(a.webView, "window.__race('images/slow', $MANY, 'data.json'), null")
        val result = JSONObject().put("b", ask(b, "window.__race('', 0, 'images.js')"))
        result.put("a", harness.awaitPage(a.webView))
        harness.onUi {
            a.close()
            b.close()
        }
        return result
    }

    /** L24: ending a Portal by [Portal.close] and by a store refusal while the server holds two of its images. */
    private fun closing(): JSONObject {
        val result = JSONObject()
        for (how in listOf("closed", "retired")) {
            val images = timed(how)
            val portal = open("a", images)
            harness.evaluate(portal.webView, "window.__start(['images/held', 'images/held-body']), null")
            Thread.sleep(HOLD_MS)
            harness.onUi {
                if (how == "closed") {
                    portal.close()
                } else {
                    // A policy change under the live Portal makes the next admission retire it.
                    guest("a").setAcceptCookie(true)
                    val webView = WebView(context)
                    val opening = web.open(webView, MiniAppRegistration(portal.identity.id, root("a"), images))
                    result.put("refusal", (opening as? PortalOpening.Refused)?.refusal?.name ?: JSONObject.NULL)
                    webView.destroy()
                }
            }
            val after = get(portal.loader, "images/slow")
            result.put(
                how,
                JSONObject().put("active", portal.isActive).put("retiredBy", portal.retiredBy?.name ?: JSONObject.NULL)
                    .put("after", describe(after)),
            )
        }
        return result
    }

    /** L21: what the default store and both guest stores hold after every image response. */
    private fun stores(): JSONObject = harness.onUi {
        JSONObject()
            .put("default", CookieManager.getInstance().getCookie(fixture.main + "/") ?: JSONObject.NULL)
            .put("a", guest("a").hasCookies())
            .put("b", guest("b").hasCookies())
    }

    private fun guest(app: String) =
        ProfileStore.getInstance().getProfile(MiniAppIdentity.of("com.example.images.$app").profileName)!!.cookieManager

    private fun open(
        app: String,
        images: RemoteImageRegistration,
        client: (PackageLoader) -> PortalWebViewClient = ::PortalWebViewClient,
    ): Portal {
        val registration = MiniAppRegistration("com.example.images.$app", root(app), images)
        harness.prepare(web, registration)
        val opening = harness.onUi {
            val webView = WebView(context)
            harness.attach(webView)
            web.open(webView, registration, client)
        }
        val portal = (opening as? PortalOpening.Opened)?.portal
            ?: throw IllegalStateException("images $app refused: ${(opening as PortalOpening.Refused).refusal}")
        harness.awaitPage(portal.webView)
        return portal
    }

    /** Starts one of the page's `__t38` tasks and waits for its result. */
    private fun ask(portal: Portal, script: String): Any {
        harness.evaluate(portal.webView, "$script, null")
        return harness.awaitPage(portal.webView)
    }

    private fun timed(stage: String) = registration(objects(vectors.getJSONArray("timed")), emptyList(), stage)

    private fun registrationA(stage: String) = registration(cases, strings(vectors.getJSONArray("redirectTargets")), stage)

    private fun registration(images: List<JSONObject>, redirectTargets: List<String>, stage: String) = RemoteImageRegistration(
        images.map {
            val path = it.getString("path")
            val tag = "?stage=$stage&case=${path.substringAfterLast('/')}"
            RemoteImage(path, fixture.fill(it.getString("target")) + tag, it.getString("type"))
        },
        redirectTargets.map(fixture::fill),
    )

    private fun request(path: String, options: JSONObject) = JSONObject().put("path", path).put("options", options)

    private companion object {
        const val HOLD_MS = 2_000L
        const val MANY = 12
        const val WAIT_SECONDS = 60L

        /** Longer than the fixture keeps an idle connection open. */
        const val SERVER_IDLE_MS = 4_000L

        fun root(app: String) = "moonpool-apps/com.example.images.$app"

        fun objects(array: JSONArray) = List(array.length()) { array.getJSONObject(it) }

        fun strings(array: JSONArray) = List(array.length()) { array.getString(it) }

        fun sha256(bytes: ByteArray) =
            MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
    }
}

/** Comparison for L24: answers an image at once and requests it when WebView reads the body. */
private class DeferredImages(loader: PackageLoader) : PortalWebViewClient(loader) {
    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
        if (request.url.path?.startsWith("/images/") != true) return super.shouldInterceptRequest(view, request)
        val body = object : InputStream() {
            private val image by lazy { loader.respond(request.method, request.url)!!.body }

            override fun read() = image.read()

            override fun read(buffer: ByteArray, offset: Int, length: Int) = image.read(buffer, offset, length)

            override fun close() = image.close()
        }
        return WebResourceResponse("image/gif", null, body)
    }
}

/**
 * L21: credentials the host app holds for the fixture, in every process-wide
 * place Android networking reads them. [control] shows that they are live.
 */
private class HostGlobals(private val harness: Harness, private val fixture: FixtureOrigins) {
    private val cookieCalls = AtomicInteger()
    private val authenticatorCalls = AtomicInteger()
    private val systemProxies = ProxySelector.getDefault()
    private val proxiedHosts = ConcurrentHashMap.newKeySet<String>()

    fun install() {
        ProxySelector.setDefault(
            object : ProxySelector() {
                override fun select(uri: URI): List<Proxy> {
                    val offered = when (uri.host) {
                        "socks.invalid" -> listOf(fixture.socks)
                        "127.0.0.1" -> listOf(fixture.socks, Proxy.NO_PROXY)
                        else -> return systemProxies.select(uri)
                    }
                    proxiedHosts.add(uri.host)
                    return offered
                }

                override fun connectFailed(uri: URI, address: SocketAddress, failure: IOException) = Unit
            },
        )
        CookieHandler.setDefault(
            object : CookieHandler() {
                override fun get(uri: URI, headers: Map<String, List<String>>): Map<String, List<String>> {
                    cookieCalls.incrementAndGet()
                    return mapOf("Cookie" to listOf("t38-host-session=handler"))
                }

                override fun put(uri: URI, headers: Map<String, List<String>>) {
                    cookieCalls.incrementAndGet()
                }
            },
        )
        Authenticator.setDefault(
            object : Authenticator() {
                override fun getPasswordAuthentication(): PasswordAuthentication {
                    authenticatorCalls.incrementAndGet()
                    return PasswordAuthentication("host", "secret".toCharArray())
                }
            },
        )
        installClientCertificate()
        check(setHostCookie("t38-host-session=webview; Secure")) { "host cookie not stored" }
    }

    /** A certificate the host app uses with its own servers, set for the whole process. */
    private fun installClientCertificate() {
        val resources = harness.context.resources
        val certificate = resources.openRawResource(R.raw.t38_client)
            .use { CertificateFactory.getInstance("X.509").generateCertificate(it) }
        val key = resources.openRawResource(R.raw.t38_client_key)
            .use { KeyFactory.getInstance("RSA").generatePrivate(PKCS8EncodedKeySpec(it.readBytes())) }
        val file = File(harness.context.filesDir, "t38-client.keystore")
        KeyStore.getInstance(KeyStore.getDefaultType()).run {
            load(null, null)
            setKeyEntry("client", key, KEYSTORE_PASSWORD.toCharArray(), arrayOf(certificate))
            file.outputStream().use { store(it, KEYSTORE_PASSWORD.toCharArray()) }
        }
        System.setProperty("javax.net.ssl.keyStore", file.path)
        System.setProperty("javax.net.ssl.keyStorePassword", KEYSTORE_PASSWORD)
    }

    /** The host's own requests: its credentials reach both HTTPS listeners and the proxy, and the plain one answers. */
    fun control(): JSONObject {
        val result = JSONObject().put("main", status(fixture.main + "/control?stage=control&case=main"))
            .put("port", status(fixture.port + "/control?stage=control&case=port"))
            .put("plain", fixture.requestPlain("/static/direct?stage=control&case=plain"))
            .put("socks", throughProxy())
        return result.put("calls", calls())
    }

    /** How the proxy turns a plain socket away, after Java has answered its password request. */
    private fun throughProxy(): String = try {
        Socket(fixture.socks).use { it.connect(InetSocketAddress.createUnresolved("socks.invalid", 443), 10_000) }
        "connected"
    } catch (refused: IOException) {
        refused.message.orEmpty()
    }

    private fun status(url: String): Int {
        val connection = URL(url).openConnection() as HttpURLConnection
        return try {
            connection.responseCode
        } finally {
            connection.disconnect()
        }
    }

    fun calls(): JSONObject = JSONObject().put("cookies", cookieCalls.get()).put("authenticator", authenticatorCalls.get())

    /** The hosts for which someone asked for a proxy and was offered the SOCKS one. */
    fun proxied(): JSONArray = JSONArray(proxiedHosts.sorted())

    fun remove() {
        ProxySelector.setDefault(systemProxies)
        CookieHandler.setDefault(null)
        Authenticator.setDefault(null)
        System.clearProperty("javax.net.ssl.keyStore")
        System.clearProperty("javax.net.ssl.keyStorePassword")
        setHostCookie("t38-host-session=; Max-Age=0; Secure")
        harness.onUi { CookieManager.getInstance().flush() }
    }

    private fun setHostCookie(cookie: String): Boolean {
        val stored = CompletableFuture<Boolean>()
        harness.onUi { CookieManager.getInstance().setCookie(fixture.main + "/", cookie) { stored.complete(it) } }
        return stored.get(20, TimeUnit.SECONDS)
    }

    private companion object {
        /** Protects a throwaway key that t38_fixture.py generates. */
        const val KEYSTORE_PASSWORD = "t38-fixture"
    }
}
