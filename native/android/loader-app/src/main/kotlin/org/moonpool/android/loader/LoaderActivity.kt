package org.moonpool.android.loader

import android.annotation.SuppressLint
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.WebView
import androidx.webkit.ProfileStore
import androidx.webkit.WebViewCompat
import java.io.File
import java.security.MessageDigest
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.portal.Erasing
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.PackageManifest
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.SharedPreferencesRegistrationStore
import org.moonpool.android.portal.StoreStage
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
internal class LoaderActivity : ScenarioActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val run = intent.getStringExtra("run")
        require(run == "first" || run == "repeat") { "unknown run" }
        File(filesDir, REPORT).delete()
        show("T38 / $run / starting")
        val ports = listOf("main", "port", "plain", "socks").map { intent.getIntExtra("${it}Port", 0) }
        require(ports.all { it > 0 }) { "missing fixture port" }
        val fixture = FixtureOrigins(ports[0], ports[1], ports[2], ports[3])
        Thread({ Scenario(run, fixture).execute() }, "MoonpoolT38Driver").start()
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
                report.put("registryModel", RegistryModel(this@LoaderActivity).execute())
                stage = "accountModel"
                report.put("accountModel", AccountModel(this@LoaderActivity).execute())
                stage = "registry"
                report.put("registry", onUi { registry() })
                stage = "records"
                report.put("records", onUi { records() })
                stage = "refusals"
                report.put("refusals", onUi { refusals() })
                stage = "portals"
                report.put("portals", portals())
                stage = "admission"
                report.put("admission", AdmissionScenarios(this@LoaderActivity, fixture).execute())
                stage = "images"
                val (images, own) = listOf("t38-images.json", "t38-android-images.json").map { name ->
                    JSONObject(assets.open(name).use { it.readBytes() }.decodeToString())
                }
                report.put("images", ImageScenarios(this@LoaderActivity, fixture, images, own).execute().put("origins", fixture.json()))
            } catch (failure: Throwable) {
                report.put(
                    "error",
                    JSONObject().put("stage", stage).put("type", failure.javaClass.name)
                        .put("message", failure.message ?: JSONObject.NULL),
                )
            }
            write(REPORT, report)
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
            val registry = registry(store)
            val result = JSONObject()

            fun case(name: String, id: String, plant: (MiniAppIdentity) -> Unit) {
                val identity = MiniAppIdentity.of(id)
                plant(identity)
                val before = state(store, identity)
                val outcome = registry.bind(identity, HostAccount.NONE)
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
                store.record(StoredBinding(it.id, it.origin, it.profileName, RULE, StoreStage.CONFIRMED, HostAccount.NONE.key))
            }
            // The app's binding names another origin and Profile.
            case("conflictingBinding", "com.example.loader.conflict") {
                store.record(StoredBinding(it.id, "https://mp-wrong.invalid", "moonpool-v1-wrong", RULE, StoreStage.CONFIRMED, HostAccount.NONE.key))
            }
            // The app's record is correct and its Profile exists, but another id owns the Profile.
            case("foreignOwner", "com.example.loader.owned") {
                WebViewProfiles.create(it.profileName)
                store.record(StoredBinding(it.id, it.origin, it.profileName, RULE, StoreStage.CONFIRMED, HostAccount.NONE.key))
                store.record(StoredBinding("com.example.loader.usurper", "https://mp-usurper.invalid", it.profileName, RULE, StoreStage.CONFIRMED, HostAccount.NONE.key))
            }
            // Another id already owns this app's Profile name.
            case("ownedProfile", "com.example.loader.claimed") {
                store.record(StoredBinding("com.example.loader.squatter", "https://mp-squatter.invalid", it.profileName, RULE, StoreStage.CONFIRMED, HostAccount.NONE.key))
            }
            // L12: a correct record in part 1's format, without the store rule, and its Profile.
            case("ineligibleRecord", "com.example.loader.ruleless") {
                WebViewProfiles.create(it.profileName)
                AdmissionScenarios.writeRecordWithoutRule(this@LoaderActivity, it)
            }
            return result
        }

        /**
         * L26, L28: the records of the device. A write fails here because its directory
         * takes no new file; then the earlier record stands, also on the disk once
         * another app's record has been written.
         */
        private fun records(): JSONObject {
            val name = "t38-records"
            deleteSharedPreferences(name)
            val store = SharedPreferencesRegistrationStore(this@LoaderActivity, name)
            val (first, second, third) = listOf("first", "second", "third").map { MiniAppIdentity.of("com.example.records.$it") }
            fun binding(of: MiniAppIdentity, stage: StoreStage) = StoredBinding(of.id, of.origin, of.profileName, RULE, stage, HostAccount.NONE.key)
            val directory = File(dataDir, "shared_prefs")
            fun failing(write: () -> Boolean): Boolean {
                check(directory.setWritable(false))
                try {
                    return write()
                } finally {
                    check(directory.setWritable(true))
                }
            }
            fun stages() = JSONArray(listOf(first, second, third).map { store.bindingFor(it.id)?.stage?.name ?: JSONObject.NULL })
            fun owned() = JSONArray(listOf(first, second, third).map { store.ownerOf(it.profileName) == it.id })

            val result = JSONObject()
            result.put("written", JSONArray(StoreStage.entries.map { store.record(binding(first, it)) && store.bindingFor(first.id) == binding(first, it) }))
            store.record(binding(first, StoreStage.NEW))
            result.put("failed", JSONArray(listOf(binding(first, StoreStage.UNCONFIRMED), binding(second, StoreStage.NEW)).map { failing { store.record(it) } }))
            result.put("stages", stages()).put("owned", owned())
            store.record(binding(third, StoreStage.UNCONFIRMED))
            val file = File(directory, "$name.xml").readText()
            result.put("onDisk", JSONObject().apply {
                for (stage in StoreStage.entries) put(stage.name, "\"${stage.name}\"".replace("\"", "&quot;") in file)
                put("second", second.id in file)
            })
            // Two erasings: their marks, and the one write that ends the first and leaves its app without a store.
            val erasings = listOf(Erasing.App(first.id), Erasing.Account(HostAccount.named("anna")))
            val ended = listOf(binding(first, StoreStage.NEW).copy(account = StoredBinding.NOBODY))
            fun open() = JSONObject().put("erasings", JSONArray(erasings.map { it in store.erasings() })).put("all", store.erasings().size)
                .put("ended", store.bindingFor(first.id) == ended.single())
            result.put("erasings", JSONArray().put(open())
                .put(failing { store.begin(erasings[0]) }).put(open())
                .put(erasings.all(store::begin)).put(open())
                .put(failing { store.end(erasings[0], ended) }).put(open())
                .put(store.end(erasings[0], ended)).put(open()))
            result.put("bindings", JSONArray(store.bindings().map { it.id }.sorted()))
            // What an earlier version of the library, or a damaged file, has.
            val texts = getSharedPreferences(name, MODE_PRIVATE)
            fun read(text: String): String {
                texts.edit().putString("app/${second.id}", text).commit()
                return store.bindingFor(second.id).toString()
            }
            result.put("noStage", read("{\"origin\":\"o\",\"profile\":\"p\",\"eligibility\":\"e\"}"))
            result.put("strangeStage", read("{\"origin\":\"o\",\"profile\":\"p\",\"eligibility\":\"e\",\"stage\":\"later\"}"))
            result.put("unreadable", read("{"))
            return result
        }

        private fun state(store: SharedPreferencesRegistrationStore, identity: MiniAppIdentity) = JSONObject()
            .put(
                "binding",
                store.bindingFor(identity.id)?.let { "${it.origin}|${it.profileName}|${it.eligibility}|${it.stage}" } ?: JSONObject.NULL,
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
            val web = PortalWeb(registry(store))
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

        /** L06–L11, L13: A and B in real WebViews bound to their own Profiles, under the loader's policy alone. */
        @SuppressLint("RequiresFeature") // Read only after PortalWeb.open has bound a Profile.
        private fun portals(): JSONObject {
            val result = JSONObject()
            var cookies: RecordingCookies? = null
            val web = PortalWeb(registry(SharedPreferencesRegistrationStore(this@LoaderActivity)), { real ->
                RecordingCookies(real, RecordingCookies.Mode.REAL).also { cookies = it }
            })
            val apps = mapOf("a" to ROOT_A, "b" to ROOT_B)
            for ((name, root) in apps) prepare(web, MiniAppRegistration("com.example.loader.$name", root))
            val opened = onUi {
                apps.entries.associate { (name, root) ->
                    val webView = UnguardedWebView(this@LoaderActivity)
                    attach(webView)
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
                            (portal.webView.parent as? ViewGroup)?.removeView(portal.webView)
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

    private companion object {
        const val REPORT = "t38-report.json"
        const val ROOT_A = "moonpool-apps/com.example.loader.a"
        const val ROOT_B = "moonpool-apps/com.example.loader.b"
        const val RULE = PackageLoader.STORE_RULE
    }
}
