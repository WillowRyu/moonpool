package org.moonpool.android.portal

import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import java.util.Locale
import java.util.UUID

/**
 * SPEC §9.2: the host's policy for links that lead out of a mini app. Without one, such a
 * link ends the Portal like every other way out.
 */
fun interface ExternalLinks {
    /**
     * The user tapped something in [portal] that leads to [url], an `http` or `https` address
     * that a mini app chose. WebView has already cancelled the navigation, and the Portal
     * still shows its document. Returns true once the address has been handed to the system
     * browser; false, or an exception, ends the Portal. Called on the UI thread.
     *
     * Hand it to a browser and to nothing else. An `ACTION_VIEW` intent alone can open any app that has
     * claimed the address, also the host itself, and the mini app chooses what such a link says.
     * Never load [url] in a WebView of the host, and never add anything private to it.
     */
    fun open(portal: Portal, url: Uri): Boolean
}

/**
 * SPEC §9.2: keeps one [portal]'s WebView on documents of its own package, and ends the
 * Portal when its guest tries to leave.
 *
 * WebView asks [cancels] before every `GET` navigation of the main frame that a page starts. The
 * package's policy stops frames, embedded pages and other forms that lead out of the app, and
 * reports it to [PackageLoader.violationUrl]. What is left, such as a page that the host
 * itself loads, reaches [answer].
 */
internal class NavigationGuard(private val portal: Portal, private val links: ExternalLinks?) {
    private val main = Handler(Looper.getMainLooper())
    private val loader = portal.loader

    /** The tickets of main documents that have been served and have not started yet. */
    private val tickets = LinkedHashSet<String>()

    /** UI thread. Whether WebView must drop the navigation, which has not requested anything yet. */
    fun cancels(request: WebResourceRequest): Boolean {
        val url = request.url
        if (loader.serves(url)) return false
        if (links != null && isExternalLink(request)) {
            // Handed over only when WebView has the answer, so the navigation is gone by then.
            main.post { handOver(links, url) }
        } else {
            portal.fail(Refusal.NAVIGATION_FORBIDDEN)
        }
        return true
    }

    private fun isExternalLink(request: WebResourceRequest): Boolean {
        val url = request.url
        val host = url.host?.lowercase(Locale.ROOT)
        // `https://bank.example@other.example/` would look like another address than it is.
        return request.isForMainFrame && request.hasGesture() && url.scheme in EXTERNAL_SCHEMES &&
            !host.isNullOrEmpty() && url.encodedUserInfo == null && !PackageLoader.isReserved(host)
    }

    private fun handOver(links: ExternalLinks, url: Uri) {
        if (!portal.isActive) return
        val opened = try {
            links.open(portal, url)
        } catch (failure: Exception) {
            Log.e("Moonpool", "the host could not open an external link", failure)
            false
        }
        if (!opened) portal.fail(Refusal.NAVIGATION_FORBIDDEN)
    }

    /** UI thread. The process that ran the page has ended. */
    fun rendererGone() = portal.fail(Refusal.RENDERER_GONE)

    /** Any thread but the UI thread. Null leaves the request to the network, which no document may come from. */
    fun answer(request: WebResourceRequest): WebResourceResponse? {
        val own = loader.serves(request.url)
        val leaves = request.isForMainFrame && !own
        if (leaves || request.method == "POST" && request.url.toString() == loader.violationUrl) {
            main.post { portal.fail(Refusal.NAVIGATION_FORBIDDEN) }
        }
        if (leaves) return loader.failure(403).toWebResourceResponse()
        val response = loader.respond(request.method, request.url) ?: return null
        val document = request.isForMainFrame && response.status == 200 && request.method == "GET"
        return response.toWebResourceResponse(if (document) ticket() else emptyMap())
    }

    /**
     * A header that only the document made from this response can read, before any script of
     * the page. A document that a script made has no response, and so no ticket.
     */
    private fun ticket(): Map<String, String> {
        val ticket = UUID.randomUUID().toString()
        synchronized(tickets) {
            tickets += ticket
            // Navigations that were given up leave theirs behind.
            if (tickets.size > MOST_TICKETS) tickets.remove(tickets.first())
        }
        return mapOf("Server-Timing" to "moonpool;desc=\"$ticket\"")
    }

    /** Whether a main document that this Portal's loader served has [ticket]. Each is good once. */
    fun redeem(ticket: String): Boolean = synchronized(tickets) { tickets.remove(ticket) }

    private companion object {
        val EXTERNAL_SCHEMES = setOf("http", "https")
        const val MOST_TICKETS = 32
    }
}
