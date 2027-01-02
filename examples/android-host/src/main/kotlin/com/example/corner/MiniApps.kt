package com.example.corner

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.net.Uri
import android.util.Log
import java.util.concurrent.CompletableFuture
import kotlin.math.roundToInt
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.guest.CloseRequestHandler
import org.moonpool.android.guest.ColorScheme
import org.moonpool.android.guest.HostConfiguration
import org.moonpool.android.guest.Preparation
import org.moonpool.android.host.DeviceStorage
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.MoonpoolHostEngine.Connection
import org.moonpool.android.host.MoonpoolHostEngine.RefusalReason
import org.moonpool.android.host.Profile
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.portal.Erasing
import org.moonpool.android.portal.HostAccount
import org.moonpool.android.portal.MiniAppRegistration
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.Refusal
import org.moonpool.android.portal.RemoteImage
import org.moonpool.android.portal.RemoteImageRegistration
import org.moonpool.android.portal.SharedPreferencesRegistrationStore

/**
 * What the Moonpool libraries need once for each process, and what this app gives to its mini app. UI thread only.
 */
class MiniApps(private val app: Context) {
    /** Every place that shows a mini app, or is about to. */
    val places = LinkedHashSet<MiniAppView>()

    private val registry = PortalRegistry(SharedPreferencesRegistrationStore(app), NativeSessions.shared(app))
    private val web = PortalWeb(registry, links = { _, url -> openInBrowser(url) }) { portal, refusal ->
        places.find { it.shows(portal) }?.ended(refusal)
    }
    private val storage = DeviceStorage(app) { partition, failure ->
        Log.w(TAG, "${partition.miniAppId} could not store something: ${failure.javaClass.simpleName}")
    }

    private var engine: MoonpoolHostEngine? = null
    private var portals: BridgedPortals? = null
    private val waiting = ArrayList<(BridgedPortals?, Refusal) -> Unit>()
    private val preparations = ArrayDeque<() -> Unit>()

    /**
     * Gets a Portal of the shopping list ready for [account]. Without [onDone] the mini app cannot ask to be closed.
     *
     * One after the other. A preparation cannot be called off, and as long as one for the last user is under way, Moonpool
     * refuses the next user. So each has to wait for the one before, and begins only if it is still [wanted] then.
     */
    fun prepare(
        account: Account, screen: Configuration, onDone: CloseRequestHandler?, wanted: () -> Boolean,
        result: (Preparation) -> Unit,
    ) {
        preparations += {
            if (wanted()) {
                begin(account, screen, onDone) { preparation ->
                    result(preparation)
                    next()
                }
            } else {
                next()
            }
        }
        if (preparations.size == 1) preparations.first()()
    }

    private fun next() {
        preparations.removeFirst()
        preparations.firstOrNull()?.invoke()
    }

    private fun begin(
        account: Account, screen: Configuration, onDone: CloseRequestHandler?, again: Boolean = true,
        result: (Preparation) -> Unit,
    ): Unit = withPortals { portals, refusal ->
        if (portals == null) return@withPortals result(Preparation.Refused(refusal))
        val host = HostConfiguration(
            "Corner", BuildConfig.VERSION_NAME, listOf("profile", "storage", "http"), screen.language, screen.colors,
        )
        // The name and nothing else. What a mini app knows, it can send to anybody.
        val profile = Profile(account.name)
        portals.prepare(
            SHOPPING_LIST, account.key, host, { CompletableFuture.completedFuture(profile) }, onDone,
        ) { preparation ->
            // Nobody hears that an engine without a Portal has gone. The next preparation finds out, and needs a new one.
            if (again && preparation is Preparation.Refused && engine?.isClosed == true) {
                begin(account, screen, onDone, again = false, result)
            } else {
                result(preparation)
            }
        }
    }

    /** Deletes what the mini app has stored for [account]. [done] says whether everything is gone. */
    fun erase(account: Account, done: (Boolean) -> Unit) = erase(Erasing.Account(account.key), done)

    /**
     * The same for everybody who uses this device, and then every place tries again. It is the way out if the store of the
     * mini app is refused. To delete what one account has does not always help: the library may not know whose the store is.
     */
    fun startAnew() = erase(Erasing.App(SHOPPING_LIST.id)) { places.toList().forEach { it.startAnew() } }

    private fun erase(what: Erasing, done: (Boolean) -> Unit) = withPortals { portals, _ ->
        if (portals == null) done(false) else portals.erase(what) { refusal -> done(refusal == null) }
    }

    /**
     * Android can end the process of the engine at any time, for example when memory is short, and every Portal ends with
     * it. So nobody keeps the Portals, and the first who finds none that work connects a new engine for all.
     */
    private fun withPortals(use: (BridgedPortals?, Refusal) -> Unit) {
        if (engine?.isClosed == false) return use(portals, Refusal.HOST_RUNTIME_FAILED)
        waiting += use
        if (waiting.size > 1) return
        MoonpoolHostEngine.connect(app) { connection ->
            engine = (connection as? Connection.Connected)?.engine
            portals = engine?.let { BridgedPortals(app, it, web, storage) }
            val reason = (connection as? Connection.Refused)?.reason
            val old = reason == RefusalReason.UNSUPPORTED || reason == RefusalReason.MISSING_FEATURE
            val all = waiting.toList()
            waiting.clear()
            all.forEach { it(portals, if (old) Refusal.UNSUPPORTED else Refusal.HOST_RUNTIME_FAILED) }
        }
    }

    /**
     * The mini app has chosen the address. With a selector Android looks for an app that opens any web page, so no other
     * app gets it, also not one that has claimed this very address. Returns whether a browser has it. Without one Moonpool
     * ends the Portal, because a page may only stay if its link has gone somewhere else (SPEC §9.2).
     */
    private fun openInBrowser(url: Uri): Boolean {
        val browser = Intent(Intent.ACTION_VIEW, Uri.fromParts("http", "", null)).addCategory(Intent.CATEGORY_BROWSABLE)
        val intent = Intent(Intent.ACTION_VIEW, url).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        intent.selector = browser
        return try {
            app.startActivity(intent)
            true
        } catch (none: ActivityNotFoundException) {
            false
        }
    }

    companion object {
        const val TAG = "Corner"

        /**
         * What the shop tells everybody. A registered origin is open to the page with every path, so it is another one than
         * that of [Shop], where this app signs in.
         */
        private const val SERVICE = "https://localhost:47444"

        /** The library stores a digest of it only. */
        private val Account.key get() = HostAccount.named(id)

        private val SHOPPING_LIST = MiniAppRegistration(
            id = "com.example.shopping",
            packageRoot = "com.example.shopping",
            images = RemoteImageRegistration(
                listOf(RemoteImage("today.png", "$SERVICE/images/today.png", "image/png")),
            ),
            services = listOf(SERVICE),
        )
    }
}

val Configuration.language: String get() = locales[0].toLanguageTag()
val Configuration.colors get() = if (isNightModeActive) ColorScheme.DARK else ColorScheme.LIGHT

/** In percent, as WebView has it. */
val Configuration.textZoom get() = (100 * fontScale).roundToInt()
