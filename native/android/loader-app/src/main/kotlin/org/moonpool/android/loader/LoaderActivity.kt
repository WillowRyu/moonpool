package org.moonpool.android.loader

import android.annotation.SuppressLint
import android.app.Activity
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.content.Context
import android.webkit.CookieManager
import android.webkit.WebView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.webkit.ProfileStore
import androidx.webkit.WebViewCompat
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
import org.moonpool.android.portal.ProfileDirectory
import org.moonpool.android.portal.RegistrationStore
import org.moonpool.android.portal.SharedPreferencesRegistrationStore
import org.moonpool.android.portal.StoredBinding
import org.moonpool.android.portal.WebViewProfiles

/**
 * T38 reference scenarios. A driver thread runs the shared vectors against the
 * portal-web library, opens Portals A and B in real WebViews (part 1), runs the
 * store gate (part 2) and remote image (part 3) scenarios and writes
 * `files/t38-report.json`; `verify_t38.py` checks the criteria. In parts 1 and
 * 2 a local sink answers the requests the loader leaves to the network. Part 3
 * reaches only the fixture's loopback ports, given as intent extras.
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
        val ports = listOf("main", "port", "plain", "socks").map { intent.getIntExtra("${it}Port", 0) }
        require(ports.all { it > 0 }) { "missing fixture port" }
        val fixture = FixtureOrigins(ports[0], ports[1], ports[2], ports[3])
        Thread({ Scenario(run, fixture).execute() }, "MoonpoolT38Driver").start()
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

    /** The activity side of the part 2 scenarios. */
    private val harness = object : Harness {
        override val context: Context get() = this@LoaderActivity

        override fun <T> onUi(block: () -> T): T = this@LoaderActivity.onUi(block)

        override fun attach(webView: WebView) {
            portals.addView(webView, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f))
        }

        override fun awaitPage(webView: WebView): Any = this@LoaderActivity.awaitPage(webView)

        override fun evaluate(webView: WebView, script: String): Any? = this@LoaderActivity.evaluate(webView, script)
    }

    /** The JSON value of [script], which must return a JSON string, or null. */
    private fun evaluate(webView: WebView, script: String): Any? {
        val value = CompletableFuture<String>()
        main.post { webView.evaluateJavascript(script) { value.complete(it) } }
        // The callback receives the JSON form of the returned string.
        val text = JSONTokener(value.get(WAIT_SECONDS, TimeUnit.SECONDS)).nextValue()
        return if (text is String) JSONTokener(text).nextValue() else null
    }

    /** Polls the page's `window.__t38` until the page reports a result. */
    private fun awaitPage(webView: WebView): Any {
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(PAGE_SECONDS)
        while (System.nanoTime() < deadline) {
            val state = evaluate(webView, "JSON.stringify(window.__t38 || null)")
            if (state is JSONObject && state.optBoolean("done")) return state.get("result")
            Thread.sleep(POLL_MS)
        }
        return "timeout"
    }

    private inner class Scenario(private val run: String, private val fixture: FixtureOrigins) {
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
                stage = "admission"
                report.put("admission", AdmissionScenarios(harness, fixture).execute())
                stage = "images"
                val (images, own) = listOf("t38-images.json", "t38-android-images.json").map { name ->
                    JSONObject(assets.open(name).use { it.readBytes() }.decodeToString())
                }
                report.put("images", ImageScenarios(harness, fixture, images, own).execute().put("origins", fixture.json()))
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
         * L04, L12: refusals of unverifiable store states. Each case first plants
         * its state the same way in both runs, then checks that binding refuses
         * and leaves the record and Profile as they were.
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
                store.record(StoredBinding(it.id, it.origin, it.profileName, RULE))
            }
            // The app's binding names another origin and Profile.
            case("conflictingBinding", "com.example.loader.conflict") {
                store.record(StoredBinding(it.id, "https://mp-wrong.invalid", "moonpool-v1-wrong", RULE))
            }
            // The app's record is correct and its Profile exists, but another id owns the Profile.
            case("foreignOwner", "com.example.loader.owned") {
                WebViewProfiles.create(it.profileName)
                store.record(StoredBinding(it.id, it.origin, it.profileName, RULE))
                store.record(StoredBinding("com.example.loader.usurper", "https://mp-usurper.invalid", it.profileName, RULE))
            }
            // Another id already owns this app's Profile name.
            case("ownedProfile", "com.example.loader.claimed") {
                store.record(StoredBinding("com.example.loader.squatter", "https://mp-squatter.invalid", it.profileName, RULE))
            }
            // L12: a correct record in part 1's format, without the store rule, and its Profile.
            case("ineligibleRecord", "com.example.loader.ruleless") {
                WebViewProfiles.create(it.profileName)
                AdmissionScenarios.writeRecordWithoutRule(this@LoaderActivity, it)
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
            fun case(name: String, supported: Boolean, writes: Boolean, binds: Int, rule: String? = null) {
                val store = Memory(writes)
                val directory = Directory(supported, store)
                if (rule != null) {
                    // An existing binding and Profile recorded under [rule].
                    store.bindings[identity.id] = StoredBinding(identity.id, identity.origin, identity.profileName, rule)
                    store.owners[identity.profileName] = identity.id
                    directory.created.add(identity.profileName)
                }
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
            case("otherRule", supported = true, writes = true, binds = 1, rule = "worker-src-none/0")
            case("currentRule", supported = true, writes = true, binds = 1, rule = RULE)
            return result
        }

        private fun state(store: SharedPreferencesRegistrationStore, identity: MiniAppIdentity) = JSONObject()
            .put(
                "binding",
                store.bindingFor(identity.id)?.let { "${it.origin}|${it.profileName}|${it.eligibility}" } ?: JSONObject.NULL,
            )
            .put("owner", store.ownerOf(identity.profileName) ?: JSONObject.NULL)
            .put("profile", WebViewProfiles.exists(identity.profileName))

        private fun describe(outcome: PortalRegistry.Outcome) = when (outcome) {
            is PortalRegistry.Outcome.Bound -> if (outcome.created) "CREATED" else "VERIFIED"
            is PortalRegistry.Outcome.Refused -> outcome.refusal.name
        }

        /** L03/L04: refusals through the full open sequence leave the WebView unused. */
        private fun refusals(): JSONObject {
            val store = SharedPreferencesRegistrationStore(this@LoaderActivity)
            val web = PortalWeb(PortalRegistry(store))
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
                val opening = web.open(webView, registration)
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

        /** L06–L11, L13: Portals A and B in real WebViews bound to their own Profiles. */
        @SuppressLint("RequiresFeature") // Read only after PortalWeb.open has bound a Profile.
        private fun portals(): JSONObject {
            val result = JSONObject()
            val opened = onUi {
                var cookies: RecordingCookies? = null
                val web = PortalWeb(PortalRegistry(SharedPreferencesRegistrationStore(this@LoaderActivity)), { real ->
                    RecordingCookies(real, RecordingCookies.Mode.REAL).also { cookies = it }
                })
                listOf("a" to ROOT_A, "b" to ROOT_B).associate { (name, root) ->
                    val webView = WebView(this@LoaderActivity)
                    portals.addView(webView, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f))
                    var recorder: RecordingClient? = null
                    cookies = null
                    val opening = web.open(webView, MiniAppRegistration("com.example.loader.$name", root)) { loader ->
                        RecordingClient(loader).also { recorder = it }
                    }
                    name to Opened(webView, opening, recorder, cookies)
                }
            }
            for ((name, portal) in opened) {
                val entry = JSONObject().put("events", portal.cookies?.events ?: JSONArray())
                when (val opening = portal.opening) {
                    is PortalOpening.Opened -> entry.put("outcome", if (opening.portal.created) "CREATED" else "VERIFIED")
                        .put("entryUrl", opening.portal.entryUrl)
                        .put("page", awaitPage(portal.webView))
                    is PortalOpening.Refused -> entry.put("outcome", opening.refusal.name)
                }
                onUi {
                    entry.put("profile", WebViewCompat.getProfile(portal.webView).name)
                        .put("url", portal.webView.url ?: JSONObject.NULL)
                }
                portal.recorder?.let { client ->
                    synchronized(client.requests) { entry.put("requests", JSONArray(client.requests.toString())) }
                    synchronized(client.errors) { entry.put("errors", JSONArray(client.errors.toString())) }
                }
                result.put(name, entry)
            }
            result.put("cookies", cookies())
            onUi {
                for ((_, portal) in opened) {
                    when (val opening = portal.opening) {
                        is PortalOpening.Opened -> opening.portal.close()
                        is PortalOpening.Refused -> {
                            portals.removeView(portal.webView)
                            portal.webView.destroy()
                        }
                    }
                }
            }
            return result
        }

        private inner class Opened(
            val webView: WebView,
            val opening: PortalOpening,
            val recorder: RecordingClient?,
            val cookies: RecordingCookies?,
        )

        /**
         * L11, L13: each page tried to write a cookie for its own origin under the
         * gate's deny. Reading both origins through each Profile's cookie manager
         * and the default one shows whether any store holds one.
         */
        @SuppressLint("RequiresFeature") // Both Profiles exist once the Portals opened.
        private fun cookies(): JSONObject {
            val apps = vectors.getJSONObject("apps")
            val origins = listOf("a", "b").map { apps.getJSONObject(it).getString("origin") }
            return onUi {
                val store = ProfileStore.getInstance()
                val managers = listOf("a", "b").associate { name ->
                    name to store.getProfile(MiniAppIdentity.of(apps.getJSONObject(name).getString("id")).profileName)!!
                        .cookieManager
                } + ("default" to CookieManager.getInstance())
                val stored = JSONObject()
                val present = JSONObject()
                for ((name, manager) in managers) {
                    stored.put(name, JSONArray(origins.map { manager.getCookie(it) ?: JSONObject.NULL }))
                    present.put(name, manager.hasCookies())
                }
                JSONObject().put("origins", JSONArray(origins)).put("stored", stored).put("present", present)
            }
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
        const val RULE = PackageLoader.STORE_RULE
    }
}
