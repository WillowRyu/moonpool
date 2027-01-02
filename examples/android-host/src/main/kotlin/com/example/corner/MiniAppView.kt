package com.example.corner

import android.annotation.SuppressLint
import android.annotation.TargetApi
import android.app.Activity
import android.app.AlertDialog
import android.content.ContextWrapper
import android.content.res.Configuration
import android.graphics.Rect
import android.util.Log
import android.view.MotionEvent
import android.view.ViewConfiguration
import android.view.autofill.AutofillManager
import android.webkit.WebView
import android.webkit.WebViewRenderProcess
import android.webkit.WebViewRenderProcessClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.TextView
import kotlin.math.abs
import org.moonpool.android.guest.BridgedPortal
import org.moonpool.android.guest.CloseRequestHandler
import org.moonpool.android.guest.Preparation
import org.moonpool.android.host.LifecycleState
import org.moonpool.android.portal.Portal
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.Refusal

/**
 * A place on a screen for the shopping list. It opens the mini app once somebody sees it. While there is no mini app to
 * see, it says so in the app's own words.
 *
 * @param onDone what happens if the mini app asks to be closed. Without it the mini app cannot ask.
 */
@SuppressLint("ViewConstructor") // No layout file names it, because a screen keeps its place when it draws itself again.
class MiniAppView(private val screen: Activity, private val onDone: (() -> Unit)? = null) : FrameLayout(screen) {
    private val miniApps = screen.corner.miniApps
    private var account: Account? = null
    private var portal: BridgedPortal? = null

    /** Only the last attempt to open counts. The answer to an earlier one may be for somebody who has signed out. */
    private var attempt: Any? = null

    /** Why there is no mini app here. Null while it is there, or on its way. */
    private var missing: Refusal? = null

    private val slop = ViewConfiguration.get(screen).scaledTouchSlop
    private var touched = 0f

    /** Whether the user can see this place. The screen says so when it starts and when it stops. */
    var seen = false
        set(value) {
            field = value
            when {
                portal != null -> tellWhetherSeen()
                // It opens when somebody sees it.
                !value -> attempt = null
                missing == null || missing in TAKEN_AWAY -> open()
            }
        }

    /** Shows the list of [next]. What is open for somebody else ends first. With null nothing is left. */
    fun show(next: Account?) {
        if (next === account) return
        account = next
        attempt = null
        missing = null
        if (next == null) miniApps.places -= this else miniApps.places += this
        portal?.close()
        if (portal != null) {
            portal = null
            // This one may have stored something after another place has read the list. The page reads it at each return.
            miniApps.places.filter { it.seen }.forEach { it.tellWhetherSeen() }
        }
        if (seen && next != null) open() else drawNotice()
    }

    /** Everything that was stored has been deleted. So whatever has kept the list from opening can work now. */
    fun startAnew() {
        if (missing == null) return
        missing = null
        if (seen) open() else drawNotice()
    }

    fun shows(other: Portal) = portal?.portal === other

    /** The Portal has ended, and nobody here has closed it. */
    fun ended(refusal: Refusal) {
        portal = null
        failed(refusal)
    }

    /** The screen has another size, language, color or size of letters. The page stays what it is, and hears of it. */
    fun follow(configuration: Configuration) {
        val open = portal ?: return drawNotice()
        open.notifyEnvironment(configuration.language, configuration.colors)
        open.portal?.webView?.look(configuration)
    }

    private fun tellWhetherSeen() {
        portal?.notifyLifecycle(if (seen) LifecycleState.RESUMED else LifecycleState.PAUSED)
    }

    private fun open() {
        val account = account ?: return
        val attempt = Any().also { attempt = it }
        missing = null
        drawNotice()
        val closes = onDone?.let { done -> CloseRequestHandler { asking, _ -> if (asking === portal) done() } }
        miniApps.prepare(account, resources.configuration, closes, wanted = { attempt === this.attempt }) { preparation ->
            if (attempt !== this.attempt) {
                (preparation as? Preparation.Ready)?.portal?.close()
                return@prepare
            }
            this.attempt = null
            when (preparation) {
                is Preparation.Ready -> load(preparation.portal)
                is Preparation.Refused -> failed(preparation.refusal)
            }
        }
    }

    private fun load(prepared: BridgedPortal) {
        val page = Page(screen)
        when (val opening = prepared.open(page)) {
            is PortalOpening.Opened -> {
                portal = prepared
                page.webViewRenderProcessClient = HangingPages
                removeAllViews()
                addView(page)
                // The device may have changed since the preparation began.
                follow(resources.configuration)
            }
            is PortalOpening.Refused -> {
                // It may belong to the store of the mini app already, so nobody else can use it.
                page.destroy()
                failed(opening.refusal)
            }
        }
    }

    /** What WebView does not take over by itself. Its color is seen until the page has drawn something. */
    private fun WebView.look(configuration: Configuration) {
        setBackgroundColor(context.getColor(R.color.card))
        settings.textZoom = configuration.textZoom
    }

    /** Nothing opens again while the user looks at it: a mini app that fails can fail each time. */
    private fun failed(refusal: Refusal) {
        Log.i(MiniApps.TAG, "the shopping list is not there: $refusal")
        missing = refusal
        drawNotice()
    }

    private fun drawNotice() {
        removeAllViews()
        if (account == null) return
        screen.layoutInflater.inflate(R.layout.notice, this)
        findViewById<TextView>(R.id.notice).setText(
            when (missing) {
                null -> R.string.list_opens
                in TOO_OLD -> R.string.webview_too_old
                in REFUSED_FOR_GOOD -> R.string.list_refused
                else -> R.string.list_gone
            },
        )
        val forGood = missing in REFUSED_FOR_GOOD
        findViewById<Button>(R.id.again).apply {
            visibility = if (missing == null) GONE else VISIBLE
            setText(if (forGood) R.string.start_anew else R.string.open_again)
            setOnClickListener { if (forGood) askToStartAnew() else open() }
        }
    }

    private fun askToStartAnew() {
        AlertDialog.Builder(screen)
            .setMessage(R.string.start_anew_question)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(R.string.delete) { _, _ -> miniApps.startAnew() }
            .show()
    }

    /** A page that is longer than its place scrolls itself. Once it is at its end, the screen around it goes on. */
    override fun onInterceptTouchEvent(event: MotionEvent): Boolean {
        val page = portal?.portal?.webView ?: return false
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                touched = event.y
                parent.requestDisallowInterceptTouchEvent(page.canScrollVertically(1) || page.canScrollVertically(-1))
            }
            MotionEvent.ACTION_MOVE -> {
                val way = touched - event.y
                if (abs(way) > slop && !page.canScrollVertically(if (way > 0) 1 else -1)) {
                    parent.requestDisallowInterceptTouchEvent(false)
                }
            }
        }
        return false
    }

    private companion object {
        /** What Android takes away when it needs the memory. The list comes back with the user, once for each return. */
        val TAKEN_AWAY = setOf(Refusal.EVICTED, Refusal.RENDERER_GONE, Refusal.HOST_RUNTIME_FAILED)
        val TOO_OLD = setOf(Refusal.UNSUPPORTED, Refusal.BRIDGE_UNSUPPORTED)

        /**
         * The library cannot tell who has written into the store of the mini app, or has lost it. Opening it again never
         * helps. Deleting everything does, and only the user can say that it may go.
         */
        val REFUSED_FOR_GOOD = setOf(
            Refusal.UNVERIFIED_STORE, Refusal.STORE_MISSING, Refusal.STORE_INELIGIBLE, Refusal.BINDING_CONFLICT,
            Refusal.COOKIES_PRESENT,
        )
    }
}

/**
 * While the user types, WebView asks the views around it to show the place of the text. It names that place as it is seen,
 * and they expect it in the whole page. So as soon as the page has scrolled, a screen that scrolls too would show another
 * part of it, and the keyboard could hide what is typed.
 */
@SuppressLint("ViewConstructor") // No layout file names it.
private class Page(screen: Activity) : WebView(WithoutAutofill(screen)) {
    private var corrected = false

    override fun requestRectangleOnScreen(place: Rect, immediate: Boolean) =
        correct(place) { super.requestRectangleOnScreen(place, immediate) }

    @TargetApi(37)
    override fun requestRectangleOnScreen(place: Rect, immediate: Boolean, source: Int) =
        correct(place) { super.requestRectangleOnScreen(place, immediate, source) }

    /** In a newer Android one of the two calls the other, and the place may be corrected only once. */
    private inline fun correct(place: Rect, ask: () -> Boolean): Boolean {
        if (corrected) return ask()
        corrected = true
        place.offset(scrollX, scrollY)
        return ask().also { corrected = false }
    }
}

/**
 * For a password manager the page is a part of this app, and it may offer the login of this app for a form in it. So the page
 * finds nobody who fills in forms. To call the view not important for that is not enough, because WebView asks by itself.
 */
private class WithoutAutofill(screen: Activity) : ContextWrapper(screen) {
    override fun getSystemService(name: String): Any? =
        if (name == getSystemServiceName(AutofillManager::class.java)) null else super.getSystemService(name)
}

/**
 * Ends a page that has not answered a touch for some seconds. WebView notices that, and Moonpool does not. All pages of a
 * mini app share one process, so each place that shows it hears of [Refusal.RENDERER_GONE].
 */
private object HangingPages : WebViewRenderProcessClient() {
    override fun onRenderProcessUnresponsive(view: WebView, process: WebViewRenderProcess?) {
        process?.terminate()
    }

    override fun onRenderProcessResponsive(view: WebView, process: WebViewRenderProcess?) = Unit
}
