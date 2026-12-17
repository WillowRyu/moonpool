package org.moonpool.android.loader

import android.annotation.SuppressLint
import android.app.Activity
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.webkit.CookieManager
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.webkit.ProfileStore
import androidx.webkit.WebViewCompat
import java.io.ByteArrayInputStream
import java.io.File
import java.security.MessageDigest
import java.util.Locale
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.PackageManifest
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.PortalWebViewClient
import org.moonpool.android.portal.ProfileDirectory
import org.moonpool.android.portal.RegistrationStore
import org.moonpool.android.portal.SharedPreferencesRegistrationStore
import org.moonpool.android.portal.StoredBinding
import org.moonpool.android.portal.WebViewProfiles

/**
 * T38 part 1 reference scenarios. A driver thread runs the shared vectors
 * against the portal-web library, opens Portals A and B in real WebViews and
 * writes `files/t38-report.json`; `verify_t38.py` checks the criteria.
 * The app has no INTERNET permission, and requests the loader leaves to the
 * network are answered by a local sink, so nothing leaves the device.
 */
class LoaderActivity : Activity() {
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
        show("T38 / $run / starting")
        Thread({ Scenario(run).execute() }, "MoonpoolT38Driver").start()
    }

    private fun show(text: String) = runOnUiThread { status.text = text }

    private fun <T> onUi(block: () -> T): T {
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

    /** Records every request a Portal's WebView makes and how it was answered. */
    private class RecordingClient(loader: PackageLoader) : PortalWebViewClient(loader) {
        val requests = JSONArray()
        val errors = JSONArray()

        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
            val answer = super.shouldInterceptRequest(view, request)
            synchronized(requests) {
                requests.put(
                    JSONObject()
                        .put("url", request.url.toString())
                        .put("method", request.method)
                        .put("mainFrame", request.isForMainFrame)
                        .put("handled", answer != null)
                        .put("status", answer?.statusCode ?: JSONObject.NULL),
                )
            }
            // Test-only sink: a request the loader leaves to the network stops here.
            return answer ?: WebResourceResponse(
                "text/plain", "utf-8", 404, "Not Found", emptyMap(), ByteArrayInputStream(ByteArray(0)),
            )
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            synchronized(errors) {
                errors.put(
                    JSONObject()
                        .put("url", request.url.toString())
                        .put("code", error.errorCode)
                        .put("description", error.description.toString())
                        .put("mainFrame", request.isForMainFrame),
                )
            }
        }
    }

    private inner class Scenario(private val run: String) {
        private var stage = "start"
        private val vectors by lazy { JSONObject(assets.open("t38-vectors.json").use { it.readBytes() }.decodeToString()) }

        fun execute() {
            val report = JSONObject().put("run", run)
            try {
                stage = "device"
                report.put("device", device())
                stage = "identities"
                report.put("identities", identities())
                stage = "manifests"
                report.put("manifests", manifests())
                stage = "loader"
                report.put("loader", loaderVectors())
                stage = "registryModel"
                report.put("registryModel", registryModel())
                stage = "registry"
                report.put("registry", onUi { registry() })
                stage = "refusals"
                report.put("refusals", onUi { refusals() })
                stage = "portals"
                report.put("portals", portals())
            } catch (failure: Throwable) {
                report.put(
                    "error",
                    JSONObject().put("stage", stage).put("type", failure.javaClass.name)
                        .put("message", failure.message ?: JSONObject.NULL),
                )
            }
            report.put("complete", true)
            val file = File(filesDir, REPORT)
            val temporary = File(filesDir, "$REPORT.tmp")
            temporary.writeText(asciiJson(report.toString(2)))
            temporary.renameTo(file)
            show("T38 / $run / " + if (report.has("error")) "stopped at $stage" else "complete")
        }

        private fun device() = JSONObject()
            .put("release", Build.VERSION.RELEASE)
            .put("sdk", Build.VERSION.SDK_INT)
            .put("model", Build.MODEL)
            .put("webView", WebViewCompat.getCurrentWebViewPackage(this@LoaderActivity)?.versionName ?: JSONObject.NULL)
            .put("multiProfile", onUi { WebViewProfiles.supported() })

        /** L02: the mapping and its round trip through the platform URL parser. */
        private fun identities() = JSONArray().apply {
            val cases = vectors.getJSONArray("identities")
            for (index in 0 until cases.length()) {
                val id = cases.getJSONObject(index).getString("id")
                val entry = JSONObject().put("id", id)
                try {
                    val identity = MiniAppIdentity.of(id)
                    val parsed = Uri.parse(identity.origin + "/")
                    entry.put("valid", true).put("key", identity.key).put("origin", identity.origin)
                        .put("profile", identity.profileName)
                        .put("roundTrip", "${parsed.scheme}|${parsed.host}|${parsed.port}|${parsed.encodedPath}")
                } catch (invalid: IllegalArgumentException) {
                    entry.put("valid", false)
                }
                put(entry)
            }
        }

        /** L03: the native reading of each shared manifest vector. */
        private fun manifests() = JSONArray().apply {
            val cases = vectors.getJSONArray("manifests")
            for (index in 0 until cases.length()) {
                val case = cases.getJSONObject(index)
                val entry = JSONObject().put("name", case.getString("name"))
                try {
                    val manifest = PackageManifest.parse(case.getString("text"))
                    entry.put("valid", true).put("id", manifest.id).put("entry", manifest.entry)
                } catch (invalid: PackageManifest.InvalidManifestException) {
                    entry.put("valid", false).put("field", invalid.field)
                }
                put(entry)
            }
        }

        /** L05: direct requests to each app's loader. */
        private fun loaderVectors() = JSONArray().apply {
            val apps = vectors.getJSONObject("apps")
            val loaders = listOf("a", "b").associateWith {
                val app = apps.getJSONObject(it)
                PackageLoader(assets, MiniAppIdentity.of(app.getString("id")), app.getString("root"))
            }
            val cases = vectors.getJSONArray("loader")
            for (index in 0 until cases.length()) {
                val case = cases.getJSONObject(index)
                val response = loaders.getValue(case.getString("loader"))
                    .respond(case.getString("method"), Uri.parse(case.getString("url")))
                val entry = JSONObject().put("name", case.getString("name")).put("handled", response != null)
                if (response != null) {
                    entry.put("status", response.status).put("mime", response.mimeType)
                        .put("policy", response.headers["Content-Security-Policy"] ?: JSONObject.NULL)
                        .put("nosniff", response.headers["X-Content-Type-Options"] == "nosniff")
                        .put("bodySha256", sha256(response.body.use { it.readBytes() }))
                }
                put(entry)
            }
        }

        /**
         * L04: refusals of unverifiable store states. Each case first plants its
         * state the same way in both runs, then checks that binding refuses and
         * leaves the record and Profile as they were.
         */
        private fun registry(): JSONObject {
            val store = SharedPreferencesRegistrationStore(this@LoaderActivity)
            val registry = PortalRegistry(store)
            val result = JSONObject()

            fun case(name: String, id: String, plant: (MiniAppIdentity) -> Unit) {
                val identity = MiniAppIdentity.of(id)
                plant(identity)
                val before = state(store, identity)
                val outcome = registry.bind(identity)
                result.put(
                    name,
                    JSONObject()
                        .put("outcome", describe(outcome))
                        .put("before", before)
                        .put("after", state(store, identity)),
                )
            }

            // A Profile exists that no binding accounts for.
            case("orphanProfile", "com.example.loader.orphan") { WebViewProfiles.create(it.profileName) }
            // A binding exists whose Profile is gone (never created here).
            case("missingProfile", "com.example.loader.lost") {
                store.record(StoredBinding(it.id, it.origin, it.profileName))
            }
            // The app's binding names another origin and Profile.
            case("conflictingBinding", "com.example.loader.conflict") {
                store.record(StoredBinding(it.id, "https://mp-wrong.invalid", "moonpool-v1-wrong"))
            }
            // The app's record is correct and its Profile exists, but another id owns the Profile.
            case("foreignOwner", "com.example.loader.owned") {
                WebViewProfiles.create(it.profileName)
                store.record(StoredBinding(it.id, it.origin, it.profileName))
                store.record(StoredBinding("com.example.loader.usurper", "https://mp-usurper.invalid", it.profileName))
            }
            // Another id already owns this app's Profile name.
            case("ownedProfile", "com.example.loader.claimed") {
                store.record(StoredBinding("com.example.loader.squatter", "https://mp-squatter.invalid", it.profileName))
            }
            return result
        }

        /**
         * L04: the binding order against in-memory stores, including states the
         * device cannot produce: no MULTI_PROFILE and a failed durable write.
         */
        private fun registryModel(): JSONObject {
            class Memory(val writes: Boolean) : RegistrationStore {
                val bindings = HashMap<String, StoredBinding>()
                val owners = HashMap<String, String>()

                override fun bindingFor(id: String) = bindings[id]

                override fun ownerOf(profileName: String) = owners[profileName]

                override fun record(binding: StoredBinding): Boolean {
                    if (!writes) return false
                    bindings[binding.id] = binding
                    owners[binding.profileName] = binding.id
                    return true
                }
            }

            class Directory(val supported: Boolean, val store: Memory) : ProfileDirectory {
                val created = ArrayList<String>()
                var recordedBeforeCreate = true

                override fun supported() = supported

                override fun exists(name: String) = name in created

                override fun create(name: String) {
                    // The binding must be durable before its store exists.
                    if (store.owners[name] == null) recordedBeforeCreate = false
                    created.add(name)
                }
            }

            val identity = MiniAppIdentity.of("com.example.loader.model")
            val result = JSONObject()
            fun case(name: String, supported: Boolean, writes: Boolean, binds: Int) {
                val store = Memory(writes)
                val directory = Directory(supported, store)
                val registry = PortalRegistry(store, directory)
                val outcomes = JSONArray()
                repeat(binds) { outcomes.put(describe(registry.bind(identity))) }
                result.put(
                    name,
                    JSONObject()
                        .put("outcomes", outcomes)
                        .put("bindings", store.bindings.size)
                        .put("created", JSONArray(directory.created))
                        .put("recordedBeforeCreate", directory.recordedBeforeCreate),
                )
            }
            case("unsupported", supported = false, writes = true, binds = 1)
            case("unrecorded", supported = true, writes = false, binds = 1)
            case("createThenVerify", supported = true, writes = true, binds = 2)
            return result
        }

        private fun state(store: SharedPreferencesRegistrationStore, identity: MiniAppIdentity) = JSONObject()
            .put("binding", store.bindingFor(identity.id)?.let { "${it.origin}|${it.profileName}" } ?: JSONObject.NULL)
            .put("owner", store.ownerOf(identity.profileName) ?: JSONObject.NULL)
            .put("profile", WebViewProfiles.exists(identity.profileName))

        private fun describe(outcome: PortalRegistry.Outcome) = when (outcome) {
            is PortalRegistry.Outcome.Bound -> if (outcome.created) "CREATED" else "VERIFIED"
            is PortalRegistry.Outcome.Refused -> outcome.refusal.name
        }

        /** L03/L04: refusals through the full open sequence leave the WebView unused. */
        private fun refusals(): JSONObject {
            val store = SharedPreferencesRegistrationStore(this@LoaderActivity)
            val registry = PortalRegistry(store)
            val result = JSONObject()
            val cases = mapOf(
                "invalidId" to MiniAppRegistration("Com.Example.Loader", ROOT_A),
                "invalidRoot" to MiniAppRegistration("com.example.loader.root", "moonpool-apps/../moonpool-apps/com.example.loader.a"),
                "missingManifest" to MiniAppRegistration("com.example.loader.none", "moonpool-apps/com.example.loader.none"),
                "manifestMismatch" to MiniAppRegistration("com.example.loader.mismatch", ROOT_A),
                "invalidManifest" to MiniAppRegistration("com.example.loader.broken", "moonpool-apps/com.example.loader.broken"),
            )
            for ((name, registration) in cases) {
                val webView = WebView(this@LoaderActivity)
                val opening = PortalWeb.open(webView, registration, registry)
                val identity = runCatching { MiniAppIdentity.of(registration.id) }.getOrNull()
                result.put(
                    name,
                    JSONObject()
                        .put("outcome", if (opening is PortalOpening.Refused) opening.refusal.name else "OPENED")
                        .put("url", webView.url ?: JSONObject.NULL)
                        .put("after", identity?.let { state(store, it) } ?: JSONObject.NULL),
                )
                webView.destroy()
            }
            return result
        }

        /** L06–L11: Portals A and B in real WebViews bound to their own Profiles. */
        @SuppressLint("RequiresFeature") // Read only after PortalWeb.open has bound a Profile.
        private fun portals(): JSONObject {
            val result = JSONObject()
            val opened = onUi {
                val registry = PortalRegistry(SharedPreferencesRegistrationStore(this@LoaderActivity))
                listOf("a" to ROOT_A, "b" to ROOT_B).associate { (name, root) ->
                    val webView = WebView(this@LoaderActivity)
                    portals.addView(webView, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f))
                    var recorder: RecordingClient? = null
                    val opening = PortalWeb.open(
                        webView,
                        MiniAppRegistration("com.example.loader.$name", root),
                        registry,
                    ) { loader -> RecordingClient(loader).also { recorder = it } }
                    name to Triple(webView, opening, recorder)
                }
            }
            for ((name, portal) in opened) {
                val (webView, opening, recorder) = portal
                val entry = JSONObject()
                if (opening is PortalOpening.Opened) {
                    entry.put("outcome", if (opening.created) "CREATED" else "VERIFIED")
                        .put("entryUrl", opening.entryUrl)
                        .put("page", awaitPage(webView))
                } else {
                    entry.put("outcome", (opening as PortalOpening.Refused).refusal.name)
                }
                onUi {
                    entry.put("profile", WebViewCompat.getProfile(webView).name).put("url", webView.url ?: JSONObject.NULL)
                }
                recorder?.let { client ->
                    synchronized(client.requests) { entry.put("requests", JSONArray(client.requests.toString())) }
                    synchronized(client.errors) { entry.put("errors", JSONArray(client.errors.toString())) }
                }
                result.put(name, entry)
            }
            result.put("cookies", cookies())
            onUi {
                for ((_, portal) in opened) {
                    portals.removeView(portal.first)
                    portal.first.destroy()
                }
            }
            return result
        }

        /**
         * L11: each page wrote a cookie for its own origin. Reading both origins
         * through each Profile's cookie manager shows which store holds them. The
         * cookies are then expired, so the stores hold no test cookie afterwards.
         */
        @SuppressLint("RequiresFeature") // Both Profiles exist once the Portals opened.
        private fun cookies(): JSONObject {
            val apps = vectors.getJSONObject("apps")
            val origins = listOf("a", "b").map { apps.getJSONObject(it).getString("origin") }
            val managers = onUi {
                val store = ProfileStore.getInstance()
                listOf("a", "b").associate { name ->
                    name to store.getProfile(MiniAppIdentity.of(apps.getJSONObject(name).getString("id")).profileName)!!
                        .cookieManager
                } + ("default" to CookieManager.getInstance())
            }
            fun read() = onUi {
                JSONObject().apply {
                    for ((name, manager) in managers) {
                        put(name, JSONArray(origins.map { manager.getCookie(it) ?: JSONObject.NULL }))
                    }
                }
            }
            val written = read()
            for (name in listOf("a", "b")) {
                for (origin in origins) {
                    val done = CompletableFuture<Boolean>()
                    main.post { managers.getValue(name).setCookie(origin, "t38-owner=; Max-Age=0; Secure") { done.complete(it) } }
                    done.get(WAIT_SECONDS, TimeUnit.SECONDS)
                }
                val flushed = CompletableFuture<Unit>()
                main.post {
                    managers.getValue(name).flush()
                    flushed.complete(Unit)
                }
                flushed.get(WAIT_SECONDS, TimeUnit.SECONDS)
            }
            return JSONObject().put("origins", JSONArray(origins)).put("written", written).put("expired", read())
        }

        /** Polls the page's `window.__t38` until the probe finishes. */
        private fun awaitPage(webView: WebView): Any {
            val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(PAGE_SECONDS)
            while (System.nanoTime() < deadline) {
                val value = CompletableFuture<String>()
                main.post { webView.evaluateJavascript("JSON.stringify(window.__t38 || null)") { value.complete(it) } }
                // The callback receives the JSON form of the returned string.
                val text = JSONTokener(value.get(WAIT_SECONDS, TimeUnit.SECONDS)).nextValue()
                val state = if (text is String) JSONTokener(text).nextValue() else null
                if (state is JSONObject && state.optBoolean("done")) return state.get("result")
                Thread.sleep(POLL_MS)
            }
            return "timeout"
        }

        private fun sha256(bytes: ByteArray) =
            MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
    }

    /** Escapes every non-ASCII code unit, so writing the report cannot replace one. */
    private fun asciiJson(json: String) = buildString(json.length) {
        for (unit in json) {
            if (unit.code < 0x7f) append(unit) else append(String.format(Locale.ROOT, "\\u%04x", unit.code))
        }
    }

    private companion object {
        const val REPORT = "t38-report.json"
        const val ROOT_A = "moonpool-apps/com.example.loader.a"
        const val ROOT_B = "moonpool-apps/com.example.loader.b"
        const val WAIT_SECONDS = 20L
        const val PAGE_SECONDS = 150L
        const val POLL_MS = 250L
    }
}
