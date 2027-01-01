package org.moonpool.android.guest

import android.annotation.SuppressLint
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.webkit.WebView
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.ScriptHandler
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import java.util.Collections
import java.util.EnumMap
import java.util.WeakHashMap
import org.json.JSONObject
import org.moonpool.android.host.PortalHostRuntime
import org.moonpool.android.portal.Portal
import org.moonpool.android.portal.PortalBridge

/**
 * The host side of one Portal as its [GuestChannel] uses it. Called on the UI
 * thread, so no call may block.
 */
interface GuestHost {
    /**
     * Ends the current document and admits the next one. Returns its generation,
     * or null if this host side has ended.
     */
    fun admitDocument(): String?

    /** Ends the current document without a successor. */
    fun endDocument()

    /**
     * Takes one text that the document admitted as [documentGeneration] sent. Returns false if it has no room for the text
     * (SPEC §4.8.1). Otherwise [taken] runs on any thread once the kernel has read it, unless the document ends first.
     */
    fun deliver(documentGeneration: String, text: String, taken: () -> Unit): Boolean

    /**
     * SPEC §4.9: tells the document that it is hidden, if it has initialized and does not know. [told] runs on any thread,
     * after the [GuestChannel.send] for that.
     */
    fun tellHidden(documentGeneration: String, told: () -> Unit)

    /** Ends this host side for good. */
    fun retire()
}

/**
 * One Portal's authenticated channel to its guest documents (SPEC §3.1, §5.2
 * and §9.1). [BridgedPortals] creates it; a test may give it its own [GuestHost].
 *
 * WebView gives each document its own reply object, so the reply object of a
 * message names the document that sent it. One document at a time is admitted:
 * the last one that said it had started. Only its texts reach the host, and
 * host text leaves only through its reply object.
 *
 * Everything runs on the UI thread. Only [send] may be called from any thread.
 */
@SuppressLint("RequiresFeature") // Without the features [install] throws, and nothing else has an effect.
class GuestChannel(private val host: GuestHost, private val startScript: String) :
    PortalBridge, WebViewCompat.WebMessageListener {

    /** What became of each message. Counted for verification, without its text. */
    enum class Outcome {
        /** A document's start text gave it a generation. */
        ADMITTED,
        DELIVERED,

        // SPEC §9.1, in the order they are checked.
        PORTAL_ENDED,
        OTHER_WEB_VIEW,
        OTHER_ORIGIN,
        SUBFRAME,
        NOT_PLAIN_TEXT,

        /** SPEC §4.8.1: longer than any text may be. */
        TOO_LONG,

        /** Not from the admitted document, and not the start of a new one. */
        UNKNOWN_SENDER,

        /** A new main document that the package loader did not serve: it has no ticket. */
        UNPACKAGED_DOCUMENT,
        HOST_ENDED,

        /** Host text for the admitted document, and host text whose document had ended. */
        SENT,
        STALE,
    }

    private inner class Document(val generation: String, val reply: JavaScriptReplyProxy) {
        /** The page sends no further batch before it hears that one has been taken. */
        val batches = TextBatches { main.post { if (document === this) reply.postMessage(TAKEN) } }
    }

    /** Host text on its way to the UI thread. [gone] hears that it has left. */
    private class Outgoing(val generation: String, val text: String, val gone: () -> Unit)

    private val main = Handler(Looper.getMainLooper())
    private val counts = EnumMap<Outcome, Int>(Outcome::class.java)

    /** Guards itself. Tasks of the UI thread could not be taken back when their document ends. */
    private val outgoing = ArrayDeque<Outgoing>()

    /** Every reply object that started a document. Each may do so once. */
    private val started = Collections.newSetFromMap(WeakHashMap<JavaScriptReplyProxy, Boolean>())
    private var portal: Portal? = null
    private var installed: ScriptHandler? = null
    private var document: Document? = null

    /** The admitted document's generation, or null. */
    val generation: String? get() = document?.generation

    fun counts(): Map<Outcome, Int> = EnumMap(counts)

    /** Both calls throw if WebView lacks the feature, which refuses the Portal. */
    override fun install(portal: Portal) {
        check(this.portal == null) { "a channel serves one Portal" }
        this.portal = portal
        val origin = setOf(portal.identity.origin)
        WebViewCompat.addWebMessageListener(portal.webView, CHANNEL, origin, this)
        installed = WebViewCompat.addDocumentStartJavaScript(portal.webView, startScript, origin)
    }

    /** SPEC §9.1: every check uses what WebView reports, before the text is looked at. */
    override fun onPostMessage(
        view: WebView,
        message: WebMessageCompat,
        sourceOrigin: Uri,
        isMainFrame: Boolean,
        replyProxy: JavaScriptReplyProxy,
    ) {
        val portal = portal
        count(
            when {
                portal == null || !portal.isActive -> Outcome.PORTAL_ENDED
                view !== portal.webView -> Outcome.OTHER_WEB_VIEW
                sourceOrigin.toString() != portal.identity.origin -> Outcome.OTHER_ORIGIN
                !isMainFrame -> Outcome.SUBFRAME
                message.type != WebMessageCompat.TYPE_STRING || !message.ports.isNullOrEmpty() -> Outcome.NOT_PLAIN_TEXT
                message.data.orEmpty().length > PortalHostRuntime.LONGEST_GUEST_TEXT -> Outcome.TOO_LONG
                else -> route(portal, message.data.orEmpty(), replyProxy)
            },
        )
    }

    private fun route(portal: Portal, text: String, sender: JavaScriptReplyProxy): Outcome {
        document?.let {
            if (it.reply === sender) {
                val taken = it.batches.add(text.length)
                // Nobody can read a text that was dropped, and dropping is quick. Without a pause the page could go on for ever.
                if (!host.deliver(it.generation, text, taken)) main.postDelayed(taken, DROPPED_MS)
                return Outcome.DELIVERED
            }
        }
        if (!text.startsWith(STARTED) || !started.add(sender)) return Outcome.UNKNOWN_SENDER
        return admit(portal, text.removePrefix(STARTED), sender)
    }

    /**
     * SPEC §5.2: whatever the new document is, the previous one has been replaced and ends first.
     * SPEC §9.2: only one that the loader served gets a bridge. A document that a script made,
     * with `javascript:` for example, has the app's origin too and can even have its URL.
     */
    private fun admit(portal: Portal, ticket: String, sender: JavaScriptReplyProxy): Outcome {
        document = null
        val packaged = portal.redeem(ticket)
        val generation = if (packaged) host.admitDocument() else null.also { host.endDocument() }
        dropOutgoing()
        if (generation == null) return if (packaged) Outcome.HOST_ENDED else Outcome.UNPACKAGED_DOCUMENT
        document = Document(generation, sender)
        sender.postMessage(JSONObject().put("documentGeneration", generation).toString())
        return Outcome.ADMITTED
    }

    /**
     * Sends host text to the document admitted as [documentGeneration], unless
     * it has ended by the time the UI thread gets to it. [gone] runs there once
     * WebView has the text. Any thread.
     */
    fun send(documentGeneration: String, text: String, gone: () -> Unit = {}) {
        synchronized(outgoing) { outgoing += Outgoing(documentGeneration, text, gone) }
        main.post(::sendNext)
    }

    private fun sendNext() {
        val next = synchronized(outgoing) { outgoing.removeFirstOrNull() } ?: return
        val current = document
        if (current?.generation == next.generation) {
            current.reply.postMessage(next.text)
            count(Outcome.SENT)
            next.gone()
        } else {
            count(Outcome.STALE)
        }
    }

    /** SPEC §4.8.1: what was for the document that the host side has just ended. Nothing else has come since then. */
    private fun dropOutgoing() {
        val dropped = synchronized(outgoing) { outgoing.size.also { outgoing.clear() } }
        repeat(dropped) { count(Outcome.STALE) }
    }

    override fun tellHidden(told: () -> Unit) {
        // The document gets its text in an earlier task of the UI thread.
        generation?.let { host.tellHidden(it) { main.post(told) } } ?: told()
    }

    /** Attempts every step even if an earlier one fails. */
    override fun retire() {
        val ending = document
        document = null
        attempt { host.retire() }
        dropOutgoing()
        // SPEC §4.9: a local control for the document that was live, and for no other.
        attempt { ending?.reply?.postMessage(CLOSED) }
        attempt { installed?.remove() }
        attempt { portal?.let { WebViewCompat.removeWebMessageListener(it.webView, CHANNEL) } }
    }

    private fun count(outcome: Outcome) {
        counts[outcome] = (counts[outcome] ?: 0) + 1
    }

    private inline fun attempt(step: () -> Unit) {
        try {
            step()
        } catch (ignored: Exception) {
            // The channel has already ended; the remaining steps still run.
        }
    }

    companion object {
        val REQUIRED_FEATURES = listOf(WebViewFeature.WEB_MESSAGE_LISTENER, WebViewFeature.DOCUMENT_START_SCRIPT)

        // Agreed with guest-adapter.js.
        private const val CHANNEL = "__moonpoolAndroidGuest"
        private const val STARTED = "moonpool:document-started:"
        private const val CLOSED = "moonpool:portal-closed"
        private const val TAKEN = "moonpool:texts-taken"

        /** After that time a text for which there was no room counts as taken. */
        private const val DROPPED_MS = 1_000L
    }
}
