package org.moonpool.android.loader

import android.annotation.SuppressLint
import android.os.Bundle
import android.webkit.WebResourceResponse
import android.webkit.WebView
import androidx.webkit.ProfileStore
import java.io.File
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.ProfileDirectory
import org.moonpool.android.portal.Refusal
import org.moonpool.android.portal.SharedPreferencesRegistrationStore
import org.moonpool.android.portal.WebViewProfiles

/**
 * L27: first registrations over four real processes of the host app (SPEC §8.2).
 * The collector starts one process for each step and kills it afterwards: the
 * first one before WebView has written down its Profiles, the others after.
 *
 * Step 1 leaves something of every kind in the store of the app "first", and in a
 * Profile of the host. WebView forgets both, but gives their directories to the
 * Profiles that step 2 makes, in the same order. The library makes the first of
 * them for the app "second" and has to empty it. The host makes the other one and
 * does not, which shows what would be there.
 */
@SuppressLint("RequiresFeature") // PortalWeb refuses without the features before any Profile call.
internal class StoreActivity : ScenarioActivity() {
    private val store by lazy { SharedPreferencesRegistrationStore(this) }
    private val web by lazy { PortalWeb(registry(store)) }
    private val views = HostViews(this)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val step = intent.getIntExtra("step", 0)
        val name = "t38-stores-$step.json"
        File(filesDir, name).delete()
        show("T38 / stores / step $step")
        val steps = listOf(::leave, ::inherit, ::confirm, ::lose)
        Thread({
            val report = JSONObject().put("step", step).put("found", onUi { profiles() }).put("before", records())
            try {
                steps[step - 1](report)
            } catch (failure: Throwable) {
                report.put("error", failure.stackTraceToString())
            }
            write(name, report.put("profiles", onUi { profiles() }).put("after", records()))
            show("T38 / stores / step $step / " + if (report.has("error")) "stopped" else "complete")
        }, "MoonpoolT38Stores").start()
    }

    /**
     * WebView writes down a new Profile after ten seconds, or once none of its
     * views is shown any more. So all of this takes less, and one view stays.
     */
    private fun leave(report: JSONObject) {
        onUi { attach(WebView(this)) }
        val first = identity("first")
        report.put("first", start("first"))
        report.put("firstWorker", views.seed(first.profileName, first.origin))
        report.put("firstCookie", cookie(first.profileName, first.origin))
        onUi { ProfileStore.getInstance().getOrCreateProfile(HOST) }
        report.put("host", views.leave(HOST, first.origin, "left-by-the-host"))
        report.put("hostWorker", views.seed(HOST, first.origin))
        report.put("hostCookie", cookie(HOST, first.origin))
    }

    private fun inherit(report: JSONObject) {
        val first = identity("first")
        val second = identity("second")
        report.put("unprepared", open("first"))
        report.put("second", start("second"))
        report.put("inSecond", look(second.profileName, first.origin, views::networkPage))
        onUi { ProfileStore.getInstance().getOrCreateProfile(HOST) }
        report.put("inHost", look(HOST, first.origin, ::sinkResponse))
        report.put("first", start("first"))
        report.put("halted", halt("halted"))
    }

    private fun confirm(report: JSONObject) {
        // Verifying the store needs no preparation.
        report.put("first", open("first"))
        report.put("second", start("second"))
        val halted = identity("halted")
        report.put("unprepared", open("halted"))
        report.put("halted", start("halted"))
        report.put("inHalted", look(halted.profileName, halted.origin))
    }

    private fun lose(report: JSONObject) {
        // The host deletes the Profile, which stands for any loss of a store that was there.
        report.put("deleted", onUi { ProfileStore.getInstance().deleteProfile(identity("first").profileName) })
        report.put("first", start("first"))
        report.put("second", start("second"))
    }

    private fun identity(app: String) = MiniAppIdentity.of("com.example.store.$app")

    private fun registration(app: String) = identity(app).id.let { MiniAppRegistration(it, "moonpool-apps/$it") }

    /** Starts the app as a host does: its store first, then a Portal. The gate checks it again either way. */
    private fun start(app: String): JSONObject {
        val prepared = prepare(web, registration(app))
        return open(app).put("prepared", prepared?.name ?: JSONObject.NULL)
    }

    /** Opens the app without preparing its store. Its page says what it found and leaves a mark of its own. */
    private fun open(app: String): JSONObject {
        val (webView, opening) = onUi {
            val webView = WebView(this)
            attach(webView)
            webView to web.open(webView, registration(app))
        }
        val result = when (opening) {
            is PortalOpening.Refused -> JSONObject().put("outcome", opening.refusal.name)
                .put("url", onUi { webView.url } ?: JSONObject.NULL)
            is PortalOpening.Opened -> JSONObject().put("outcome", if (opening.portal.created) "CREATED" else "VERIFIED")
                .put("page", awaitPage(webView))
        }
        onUi { (opening as? PortalOpening.Opened)?.portal?.close() ?: views.dispose(webView) }
        return result
    }

    /**
     * What the host finds in the Profile at [origin], without the policy and the loader of the library.
     * With [network], also who answers there: a service worker, or that in place of a server.
     */
    private fun look(profileName: String, origin: String, network: (() -> WebResourceResponse)? = null) = JSONObject()
        .put("marks", views.marks(profileName, origin))
        .put("cookie", onUi { cookies(profileName).getCookie(origin) ?: JSONObject.NULL })
        .apply { if (network != null) put("worker", views.workerControl(profileName, origin, network)) }

    private fun cookies(profileName: String) = ProfileStore.getInstance().getOrCreateProfile(profileName).cookieManager

    private fun cookie(profileName: String, origin: String): Any {
        val stored = CompletableFuture<Boolean>()
        onUi { cookies(profileName).setCookie(origin, "t38-left=1; Secure; HttpOnly; Max-Age=86400") { stored.complete(it) } }
        val answer = stored.get(WAIT_SECONDS, TimeUnit.SECONDS)
        onUi { cookies(profileName).flush() }
        return answer
    }

    /**
     * Makes the store of [app] with a WebView that never says that the store is
     * empty, as if the process ended before. What the host puts into the Profile
     * then stands for what an earlier Profile left there.
     */
    private fun halt(app: String): JSONObject {
        val silent = object : ProfileDirectory() {
            override fun supported() = WebViewProfiles.supported()

            override fun exists(name: String) = WebViewProfiles.exists(name)

            override fun create(name: String) = WebViewProfiles.create(name)

            override fun retire(name: String, refusal: Refusal) = WebViewProfiles.retire(name, refusal)

            override fun retireAccount(key: String, refusal: Refusal) = WebViewProfiles.retireAccount(key, refusal)

            override fun whenPagesAreGone(name: String, then: () -> Unit) = WebViewProfiles.whenPagesAreGone(name, then)

            override fun empty(name: String, done: () -> Unit) = Unit
        }
        val refusal: Refusal? = prepare(PortalWeb(registry(store, silent, limitMs = 200)), registration(app))
        val identity = identity(app)
        return open(app).put("prepared", refusal?.name ?: JSONObject.NULL)
            .put("left", views.leave(identity.profileName, identity.origin, "left-in-the-halted-store"))
    }

    private fun profiles() = JSONArray(ProfileStore.getInstance().allProfileNames.sorted())

    private fun records() = JSONObject().apply {
        for (app in listOf("first", "second", "halted")) put(app, store.bindingFor(identity(app).id)?.stage?.name ?: JSONObject.NULL)
    }

    private companion object {
        const val HOST = "t38-host-profile"
    }
}
