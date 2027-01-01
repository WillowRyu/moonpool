package org.moonpool.android.bridge

import android.annotation.SuppressLint
import android.os.Looper
import androidx.webkit.WebViewCompat
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.BridgedPortal
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.guest.CloseRequestHandler
import org.moonpool.android.guest.ColorScheme
import org.moonpool.android.guest.HostConfiguration
import org.moonpool.android.guest.Preparation
import org.moonpool.android.host.HostProviders
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.PortalHostRuntime
import org.moonpool.android.host.StorageProvider
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.PortalWebViewClient
import org.moonpool.android.portal.SharedPreferencesRegistrationStore
import org.moonpool.android.portal.WebViewProfiles

/** What the scenarios with whole bridged Portals share: they open them and look into them. */
@SuppressLint("RequiresFeature") // The report's feature section requires all of them.
internal abstract class PortalScenarios(
    protected val harness: Harness,
    protected val engine: MoonpoolHostEngine,
    private val hook: String,
) {
    protected val context = harness.context
    protected val store = SharedPreferencesRegistrationStore(context)
    protected val endings = JSONArray()

    protected val web = web(NativeSessions.shared(context))

    /** One library for each storage. */
    private val libraries = HashMap<StorageProvider?, BridgedPortals>()

    protected fun web(sessions: NativeSessions) = PortalWeb(
        PortalRegistry(store, sessions),
        listener = { portal, refusal -> endings.put(JSONObject().put("app", portal.identity.id).put("refusal", refusal.name)) },
    )

    protected fun registry() = PortalRegistry(store, web.sessions)

    protected fun portals(storage: StorageProvider?) = libraries.getOrPut(storage) { BridgedPortals(context, engine, web, storage) }

    /** How `prepare` answered, one entry per answer: the outcome, and where and when it came. */
    protected class Answers {
        val outcomes = ArrayList<Preparation>()
        val asPromised = ArrayList<Boolean>()
    }

    protected fun begin(
        app: MiniAppRegistration,
        host: HostConfiguration = HOST,
        providers: HostProviders = HostProviders(),
        portals: BridgedPortals = portals(providers.storage),
        account: HostAccount = HostAccount.NONE,
        onClose: CloseRequestHandler? = null,
    ): Answers {
        val answers = Answers()
        harness.onUi {
            var returned = false
            portals.prepare(app, account, host, providers.profile, onClose) {
                answers.outcomes += it
                answers.asPromised += returned && Looper.myLooper() == Looper.getMainLooper()
            }
            returned = true
        }
        return answers
    }

    private fun prepare(
        app: MiniAppRegistration,
        host: HostConfiguration,
        providers: HostProviders,
        portals: BridgedPortals,
        account: HostAccount,
        onClose: CloseRequestHandler? = null,
    ) = begin(app, host, providers, portals, account, onClose).also { awaitAnswer(app.id, it) }

    protected fun awaitAnswer(app: String, answers: Answers) =
        poll("the preparation of $app") { harness.onUi { answers.outcomes.firstOrNull() } }

    protected fun ready(
        app: MiniAppRegistration,
        host: HostConfiguration = HOST,
        providers: HostProviders = HostProviders(),
        portals: BridgedPortals = portals(providers.storage),
        account: HostAccount = HostAccount.NONE,
        onClose: CloseRequestHandler? = null,
    ) = (prepare(app, host, providers, portals, account, onClose).outcomes.first() as Preparation.Ready).portal

    protected fun ready(app: String, host: HostConfiguration = HOST, providers: HostProviders = HostProviders()) =
        ready(registration(app), host, providers)

    protected inner class Opened(val bridged: BridgedPortal, val webView: TrackedWebView) {
        val page = Page(harness, webView)

        fun observe() = observe(bridged)

        fun close() = harness.onUi { bridged.close() }
    }

    /** What the host saw of [this] Portal's calls, and what the library counted. Closes the Portal. */
    protected fun Opened.report(host: WatchedHost): JSONObject {
        val worker = runtimeOf(bridged).workerThreadName
        return JSONObject().put("calls", JSONArray(host.calls.map(::JSONArray)))
            .put("onRuntimeThread", host.threads.all { it == worker }).put("observed", observe()).also { close() }
    }

    /** The library keeps the runtime to itself. Only a test has to look at it or end it. */
    protected fun runtimeOf(bridged: BridgedPortal) =
        BridgedPortal::class.java.getDeclaredField("runtime").apply { isAccessible = true }.get(bridged) as PortalHostRuntime

    /** What the library counted, and what the isolate itself says of its document: null once it has ended. */
    protected fun observe(bridged: BridgedPortal): JSONObject {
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
                .put("guestTextsWithoutRoom", seen.runtime.guestTextsWithoutRoom)
                .put("staleHostTexts", seen.runtime.staleHostTexts)
                .put("receiveEvaluations", seen.runtime.receiveEvaluations)
                .put("hostTexts", seen.runtime.hostTexts)
                .put("providerCalls", seen.runtime.providerCalls)
                .put("staleProviderCalls", seen.runtime.staleProviderCalls)
                .put("failedProviderCalls", seen.runtime.failedProviderCalls)
                .put("staleProviderAnswers", seen.runtime.staleProviderAnswers))
            .put("channel", JSONObject(seen.channel.mapKeys { it.key.name }))
    }

    /** Opens a prepared Portal; [hooked] adds the test script before the bridge's own and keeps the page off the network. */
    protected fun open(
        bridged: BridgedPortal,
        hooked: Boolean = true,
        client: (PackageLoader) -> PortalWebViewClient = ::LocalClient,
    ): Opened = harness.onUi { openHere(bridged, hooked, client) }

    /** UI thread: as [open]. */
    protected fun openHere(
        bridged: BridgedPortal,
        hooked: Boolean = true,
        client: (PackageLoader) -> PortalWebViewClient = ::LocalClient,
    ): Opened {
        val webView = TrackedWebView(context)
        harness.attach(webView)
        val opening = bridged.open(webView) { loader ->
            if (hooked) {
                WebViewCompat.addDocumentStartJavaScript(webView, hook, setOf(loader.identity.origin))
                client(loader)
            } else {
                PortalWebViewClient(loader)
            }
        }
        check(opening is PortalOpening.Opened) { "refused: ${(opening as PortalOpening.Refused).refusal}" }
        return Opened(bridged, webView)
    }

    /** Opens [app] and waits for its first document's generation. */
    protected fun connected(app: String, host: HostConfiguration = HOST, providers: HostProviders = HostProviders()) =
        open(ready(app, host, providers)).also { it.page.awaitDocument().log(1) }

    /** What [app] has in the registration data and in the WebView. */
    protected fun state(app: String) = MiniAppIdentity.of(app).let { identity ->
        JSONObject().put("record", store.bindingFor(app) != null).put("owner", store.ownerOf(identity.profileName) != null)
            .put("profile", harness.onUi { WebViewProfiles.exists(identity.profileName) })
    }

    protected fun refusal(app: String, portals: BridgedPortals = portals(null)): JSONObject {
        val before = state(app)
        val answers = prepare(registration(app), HOST, HostProviders(), portals, HostAccount.NONE)
        settle()
        return described(answers).put("before", before).put("after", state(app))
    }

    /** Every answer that a preparation has given. */
    protected fun described(answers: Answers): JSONObject {
        val outcomes = answers.outcomes.map {
            when (it) {
                is Preparation.Refused -> it.refusal.name
                is Preparation.Ready -> "READY".also { _ -> harness.onUi { it.portal.close() } }
            }
        }
        return JSONObject().put("outcomes", JSONArray(outcomes)).put("asPromised", JSONArray(answers.asPromised))
    }

    /** The host of [description], as the shared vectors describe one, with [scopes] granted. */
    protected fun configuration(description: JSONObject, scopes: JSONArray): HostConfiguration {
        val hostInfo = description.getJSONObject("hostInfo")
        val environment = description.getJSONObject("environment")
        return HostConfiguration(
            hostInfo.getString("name"), hostInfo.getString("version"), scopes.strings(),
            environment.getString("locale"), ColorScheme.valueOf(environment.getString("colorScheme").uppercase()),
        )
    }

    protected fun text(name: String) = context.assets.open(name).use { it.readBytes() }.decodeToString()

    protected fun asset(name: String) = JSONObject(text(name))

    protected companion object {
        fun granting(scopes: List<String>) = HostConfiguration("Moonpool bridge", "0.4.0", scopes, "ko-KR", ColorScheme.LIGHT)

        val HOST = granting(listOf("profile", "storage"))

        /** Page code: the document's client, and a call whose error is a value too. */
        const val CLIENT = "const client = await window.moonpool.connect();" +
            "const attempt = (method, params) => client.call(method, params).then((value) => ({ value })," +
            "({ name, code, message, data }) => ({ name, code, message, data }));"
    }
}

internal fun JSONArray.strings() = List(length()) { getString(it) }
