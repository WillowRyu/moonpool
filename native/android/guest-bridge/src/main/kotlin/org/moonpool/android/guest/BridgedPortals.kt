package org.moonpool.android.guest

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.webkit.WebView
import androidx.webkit.WebViewFeature
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.host.HostCall
import org.moonpool.android.host.HostProviders
import org.moonpool.android.host.HostService
import org.moonpool.android.host.LifecycleState
import org.moonpool.android.host.LongTexts
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.PortalHostListener
import org.moonpool.android.host.PortalHostRuntime
import org.moonpool.android.host.ProfileProvider
import org.moonpool.android.host.StoragePartition
import org.moonpool.android.host.StorageProvider
import org.moonpool.android.http.NativeServices
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.http.ServiceOrigins
import org.moonpool.android.portal.Erasing
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.InspectedPackage
import org.moonpool.android.portal.Inspection
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.Portal
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.PortalWebViewClient
import org.moonpool.android.portal.Refusal

enum class ColorScheme(internal val value: String) { LIGHT("light"), DARK("dark") }

/**
 * What the trusted host grants a mini app and tells it about itself (SPEC §5).
 * The mini app can read all of it, so it never holds a credential.
 */
class HostConfiguration(
    val hostName: String,
    val hostVersion: String,
    val grantedScopes: List<String>,
    val locale: String,
    val colorScheme: ColorScheme,
)

/**
 * SPEC §6.2: a mini app asks for the Portal that shows it to be dismissed.
 */
fun interface CloseRequestHandler {
    /**
     * Takes the mini app off the screen, now or after an animation, and calls [BridgedPortal.close] on
     * [portal], which ends that Portal and no other however late it comes. The mini app has its
     * answer already, so an exception changes nothing for it and is only logged. [reason] is the mini
     * app's own text, exactly as it gave it, or null: it can be very long and say anything, so
     * shorten it before it is shown or passed on. Runs on the UI thread, once for each
     * request, and a page can ask again until its Portal ends.
     */
    fun requested(portal: BridgedPortal, reason: String?)
}

/** The result of [BridgedPortals.prepare]. */
sealed interface Preparation {
    /** Open it or close it: until then it holds a host runtime. */
    class Ready(val portal: BridgedPortal) : Preparation

    class Refused(val refusal: Refusal) : Preparation
}

/**
 * Makes Portals whose guests can reach the host: each has its own private host
 * runtime and authenticated guest channel. An app that is granted `http` or
 * `cookies` has one native session with its registered services, whichever
 * Portal asks, until the app resets it (SPEC §6.5) or opens for another account.
 *
 * What an earlier process should have erased and has not is erased from here on.
 *
 * @param storage keeps what mini apps store with `storage.*`, such as [org.moonpool.android.host.DeviceStorage]. Null
 *   if this host app does not have the capability in any of its Portals.
 * @param service what answers an app's `http.*` and `cookies.*`; a test may give another.
 * @param features whether WebView supports a feature; a test may deny one.
 */
class BridgedPortals(
    context: Context,
    private val engine: MoonpoolHostEngine,
    private val web: PortalWeb,
    private val storage: StorageProvider?,
    private val service: (InspectedPackage) -> HostService? = { nativeService(web.sessions, it) },
    private val features: (String) -> Boolean = WebViewFeature::isFeatureSupported,
) {
    private val context = context.applicationContext
    private val main = Handler(Looper.getMainLooper())

    init {
        main.post { web.resumeErasings(::eraseValues) }
    }

    /**
     * Checks everything that needs no store, starts the Portal's host runtime,
     * so that a guest loads only once its host is ready, and prepares the app's
     * store. The shared kernel checks the whole manifest before that (SPEC §7),
     * so an app that it refuses gets no store.
     *
     * [account] is the one that is signed in to the host app, or [HostAccount.NONE] if the host app has no accounts. If
     * another one has used the mini app before, everything that its pages and its native session have stored is
     * deleted first. While the app is open for that one, it is refused as [Refusal.OTHER_ACCOUNT_OPEN].
     *
     * The scopes of [configuration] say what the mini app may use of the host's capabilities. Without a [profile]
     * `profile.get` is unavailable. [onCloseRequested] dismisses the Portal when
     * the mini app asks, and without it `portal.close` is unavailable. Call on the UI
     * thread. [result] runs there exactly once, after this call has returned.
     */
    fun prepare(
        registration: MiniAppRegistration,
        account: HostAccount,
        configuration: HostConfiguration,
        profile: ProfileProvider? = null,
        onCloseRequested: CloseRequestHandler? = null,
        result: (Preparation) -> Unit,
    ) {
        check(Looper.myLooper() == Looper.getMainLooper()) { "BridgedPortals.prepare runs on the UI thread" }
        fun refuse(refusal: Refusal) {
            main.post { result(Preparation.Refused(refusal)) }
        }
        if (!GuestChannel.REQUIRED_FEATURES.all(features)) return refuse(Refusal.BRIDGE_UNSUPPORTED)
        val script = GuestScripts.load(context) ?: return refuse(Refusal.BRIDGE_UNSUPPORTED)
        val app = when (val inspection = web.inspect(context, registration)) {
            is Inspection.Refused -> return refuse(inspection.refusal)
            is Inspection.Accepted -> inspection.app
        }
        web.resumeErasings(::eraseValues)
        val portal = BridgedPortal(
            web, app, account, script, kernelConfig(app, configuration), HostProviders(profile, storage), service(app),
            onCloseRequested, main, result,
        )
        portal.reservation.refusal?.let { return refuse(it) }
        try {
            engine.createPortalRuntime(portal.events)
        } catch (failure: RuntimeException) {
            // The engine is closed, or its sandbox cannot start another isolate.
            portal.reservation.close()
            refuse(Refusal.HOST_RUNTIME_FAILED)
        }
    }

    /**
     * Erases everything that one mini app has stored, or everything that all of them have stored for one account. Every
     * Portal concerned ends at once as [Refusal.DATA_ERASED], also those that are being prepared. An app that is refused
     * because its store is missing, unsuitable or holds cookies can be used again after that.
     *
     * Call on the UI thread. [result] runs there exactly once, after this call has returned. Null means that
     * everything is gone. After [Refusal.ERASING_UNFINISHED] nothing that is concerned opens before the erasing has
     * succeeded, and it is tried again with every [prepare] and in the next process. After any other refusal
     * nothing has begun: no Portal has ended, and nothing is tried again.
     */
    fun erase(erasing: Erasing, result: (Refusal?) -> Unit) = web.erase(erasing, { eraseValues(erasing) }, result)

    private fun eraseValues(erasing: Erasing): CompletionStage<*> = when (erasing) {
        is Erasing.App -> storage?.eraseApp(erasing.id)
        is Erasing.Account -> storage?.eraseAccount(erasing.key)
    } ?: CompletableFuture.completedFuture(null)

    /** The manifest has been parsed as one JSON value, so its text goes in unchanged. */
    private fun kernelConfig(app: InspectedPackage, host: HostConfiguration): String {
        val hostInfo = JSONObject().put("name", host.hostName).put("version", host.hostVersion).put("platform", "android")
        val environment = JSONObject().put("locale", host.locale).put("colorScheme", host.colorScheme.value)
        return "{\"hostInfo\":$hostInfo,\"manifest\":${app.manifest}," +
            "\"grantedScopes\":${JSONArray(host.grantedScopes)},\"environment\":$environment}"
    }
}

/** The one session that the app has, with the services that its registration approves. */
private fun nativeService(sessions: NativeSessions, app: InspectedPackage): HostService {
    val services = NativeServices(sessions.of(app.identity.id), checkNotNull(ServiceOrigins.of(app.services)), LongTexts::room)
    return HostService { method, params, body, isCurrent ->
        val call = services.take(method, params, body, isCurrent)
        HostCall(call.outcome, call.begin)
    }
}

/**
 * One Portal with its private host runtime and its guest channel (ADR 0025).
 * It is one Portal from [open] to its end; showing the app again takes a new
 * one. UI thread only.
 */
class BridgedPortal internal constructor(
    private val web: PortalWeb,
    private val app: InspectedPackage,
    private val account: HostAccount,
    script: String,
    private val config: String,
    private val providers: HostProviders,
    private val service: HostService?,
    private val onCloseRequested: CloseRequestHandler?,
    private val main: Handler,
    private val result: (Preparation) -> Unit,
) {
    /** For verification: the runtime and what became of each message. Counts, never text. */
    class Observations(
        val runtimeId: Int,
        val phase: PortalHostRuntime.Phase,
        val runtime: PortalHostRuntime.Counters,
        val channel: Map<GuestChannel.Outcome, Int>,
        /** Requests to close whose document had ended before the UI thread got to them, and those whose handler threw. */
        val lateCloseRequests: Int,
        val failedCloseRequests: Int,
    )

    private lateinit var runtime: PortalHostRuntime

    /** If the app's data is erased before [open], the runtime is not needed any more. Before there is one, [events] ends it. */
    internal val reservation = web.reserve(app, account) { if (answered) runtime.retire() }
    private var answered = false
    private var opened = false
    private var lateCloseRequests = 0
    private var failedCloseRequests = 0

    /** The Portal that [open] admitted. */
    var portal: Portal? = null
        private set

    private val channel = GuestChannel(
        object : GuestHost {
            override fun admitDocument() = runtime.admitDocument()

            override fun endDocument() = runtime.endDocument()

            override fun deliver(documentGeneration: String, text: String, taken: () -> Unit) =
                runtime.deliverVerifiedGuestText(documentGeneration, text, taken) == PortalHostRuntime.Delivery.QUEUED

            override fun tellHidden(documentGeneration: String, told: () -> Unit) = runtime.tellHidden(documentGeneration, told)

            override fun retire() = runtime.retire()
        },
        script,
    )

    /** Runs on the runtime's executor, so everything here is handed over and nothing waits. */
    internal val events = object : PortalHostListener {
        override fun onLoaded(runtime: PortalHostRuntime, loadCheck: String) =
            runtime.configure(
                config, StoragePartition(app.identity.id, account.key), providers, service, dismisses = onCloseRequested != null,
            )

        override fun onConfigured(runtime: PortalHostRuntime) {
            main.post {
                this@BridgedPortal.runtime = runtime
                web.prepareStore(reservation) { refusal ->
                    // Otherwise the runtime ended meanwhile, and the host has been told.
                    if (!answered) {
                        answered = true
                        if (refusal != null) runtime.retire()
                        result(refusal?.let(Preparation::Refused) ?: Preparation.Ready(this@BridgedPortal))
                    }
                }
            }
        }

        override fun onHostText(runtime: PortalHostRuntime, documentGeneration: String, text: String, gone: () -> Unit) =
            channel.send(documentGeneration, text, gone)

        /** The answer is on its way to the UI thread already, so it goes to the guest first. */
        override fun onCloseRequested(runtime: PortalHostRuntime, documentGeneration: String, reason: String?, taken: () -> Unit) {
            main.post {
                closeRequested(documentGeneration, reason)
                taken()
            }
        }

        override fun onRetired(runtime: PortalHostRuntime, cause: PortalHostRuntime.RetireCause) {
            main.post {
                val refusal = when (cause) {
                    PortalHostRuntime.RetireCause.MANIFEST_INVALID -> Refusal.MANIFEST_INVALID
                    PortalHostRuntime.RetireCause.MEMORY_EXCEEDED -> Refusal.HOST_MEMORY_EXCEEDED
                    else -> Refusal.HOST_RUNTIME_FAILED
                }
                reservation.close()
                if (answered) {
                    // Nothing happens if the Portal ended first and retired its runtime.
                    portal?.fail(refusal)
                } else {
                    answered = true
                    result(Preparation.Refused(refusal))
                }
            }
        }
    }

    /**
     * Opens the mini app in [webView], as [PortalWeb.open] does, with its bridge.
     * Allowed once. A refusal also ends the host runtime, and so does an
     * exception, for example because [webView] has been destroyed meanwhile.
     */
    fun open(
        webView: WebView,
        client: (PackageLoader) -> PortalWebViewClient = ::PortalWebViewClient,
    ): PortalOpening {
        check(!opened) { "a prepared Portal opens once" }
        opened = true
        reservation.refusal?.let { return PortalOpening.Refused(it) }
        if (runtime.phase == PortalHostRuntime.Phase.RETIRED) {
            reservation.close()
            return PortalOpening.Refused(Refusal.HOST_RUNTIME_FAILED)
        }
        try {
            return web.open(webView, reservation, channel, client).also { portal = (it as? PortalOpening.Opened)?.portal }
        } finally {
            if (portal == null) runtime.retire()
        }
    }

    /** SPEC §5.2: a document that has ended starts nothing. Its Portal, or the next document, goes on. */
    private fun closeRequested(documentGeneration: String, reason: String?) {
        if (channel.generation != documentGeneration) {
            lateCloseRequests += 1
            return
        }
        try {
            onCloseRequested?.requested(this, reason)
        } catch (failure: Exception) {
            // SPEC §6.2: reported on the host only.
            Log.e("Moonpool", "the host's close handler failed", failure)
            failedCloseRequests += 1
        }
    }

    /**
     * SPEC §6.4: the Portal is shown or hidden. Tells the current document, if it has initialized,
     * and WebView, which then does less for a hidden page ([Portal.setShown]). The document and its calls go on.
     */
    fun notifyLifecycle(state: LifecycleState) {
        channel.generation?.let { runtime.notifyLifecycle(it, state) }
        portal?.setShown(state == LifecycleState.RESUMED)
    }

    /**
     * SPEC §6.4: what changed since [BridgedPortals.prepare] was told. The current
     * document hears of it if it has initialized, and every later one starts with it.
     */
    fun notifyEnvironment(locale: String? = null, colorScheme: ColorScheme? = null) {
        // `put` leaves out a member whose value is null.
        val changes = JSONObject().put("locale", locale).put("colorScheme", colorScheme?.value)
        runtime.notifyEnvironment(changes.toString())
    }

    fun observations() = Observations(
        runtime.runtimeId, runtime.phase, runtime.counters(), channel.counts(), lateCloseRequests, failedCloseRequests,
    )

    /** Ends the Portal, or gives up a prepared one that was never opened. */
    fun close() {
        opened = true
        reservation.close()
        portal?.close() ?: runtime.retire()
    }
}
