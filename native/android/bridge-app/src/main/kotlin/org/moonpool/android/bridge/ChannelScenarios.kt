package org.moonpool.android.bridge

import android.annotation.SuppressLint
import android.net.Uri
import android.webkit.WebView
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.GuestChannel
import org.moonpool.android.portal.Inspection
import org.moonpool.android.portal.Portal
import org.moonpool.android.portal.PortalBridge
import org.moonpool.android.portal.PortalOpening
import org.moonpool.android.portal.PortalRegistry
import org.moonpool.android.portal.PortalWeb
import org.moonpool.android.portal.SharedPreferencesRegistrationStore

/**
 * The channel with a [RecordingHost] behind it, in real Portals and WebViews.
 * Only here can a scenario repeat a real message with one detail changed, or
 * decide when host text exists.
 */
@SuppressLint("RequiresFeature") // The report's feature section requires all of them.
internal class ChannelScenarios(private val harness: Harness, private val startScript: String, private val hook: String) {
    private val context = harness.context
    private val endings = JSONArray()
    private val portals = LinkedHashMap<String, Recorded>()

    private val web = PortalWeb(
        PortalRegistry(SharedPreferencesRegistrationStore(context)),
        listener = { portal, refusal ->
            endings.put(JSONObject().put("told", label(portal)).put("refusal", refusal.name).put("portals", states()))
        },
    )

    /**
     * One Portal with a real channel and a recording host. [wrap] may stand
     * around the channel. Only a [relayed] one can repeat a message with one
     * detail changed; WebView calls every other channel directly, under the
     * library's own origin rule.
     */
    inner class Recorded(app: String, relayed: Boolean = false, wrap: (PortalBridge) -> PortalBridge = { it }) {
        val host = RecordingHost()
        val channel = GuestChannel(host, startScript)
        val relay = Relay(channel)
        val webView = harness.onUi { TrackedWebView(context) }
        private val inspected = harness.onUi { web.inspect(context, registration(app)) as Inspection.Accepted }
            .also { harness.prepareStore(web, it.app) }
        val opening: PortalOpening = harness.onUi {
            harness.attach(webView)
            web.open(webView, inspected.app, wrap(if (relayed) relay else channel)) { loader ->
                WebViewCompat.addDocumentStartJavaScript(webView, hook, setOf(loader.identity.origin))
                LocalClient(loader)
            }
        }
        val portal: Portal get() = (opening as PortalOpening.Opened).portal
        val page = Page(harness, webView)

        /** UI thread: hands the channel one message; returns what it was counted as and what the host saw. */
        fun offer(message: Received): JSONObject {
            val before = channel.counts()
            val texts = host.texts.size
            val calls = host.calls.size
            channel.onPostMessage(message.view, message.message, message.origin, message.mainFrame, message.reply)
            val counted = channel.counts().filter { (outcome, count) -> count != (before[outcome] ?: 0) }.keys
            return JSONObject()
                .put("counted", JSONArray(counted.map { it.name }))
                .put("texts", host.texts.size - texts)
                .put("calls", JSONArray(host.calls.drop(calls)))
        }

        fun counts() = JSONObject(harness.onUi { channel.counts().mapKeys { it.key.name } })

        fun calls() = JSONArray(harness.onUi { host.calls.toList() })

        fun close() = harness.onUi { portal.close() }
    }

    private fun label(portal: Portal) = portals.entries.firstOrNull { (_, recorded) -> recorded.portal === portal }?.key ?: "?"

    private fun states() = JSONObject().apply {
        for ((name, recorded) in portals) {
            put(
                name,
                JSONObject().put("active", recorded.portal.isActive).put("attached", recorded.webView.parent != null)
                    .put("destroyed", recorded.webView.destroyed),
            )
        }
    }

    /** G03: documents that are not the app's own package have neither the channel nor the API. */
    fun strangers(): JSONObject {
        val result = JSONObject()
        val look = "({ url: location.href, origin: self.origin, channel: typeof window.${Relay.CHANNEL}, " +
            "api: typeof window.moonpool, hook: typeof window.__t40 })"
        val portal = Recorded("com.example.bridge.a") { channel ->
            object : PortalBridge by channel {
                override fun install(portal: Portal) {
                    channel.install(portal)
                    // The channel is installed; nothing has been loaded yet.
                    portal.webView.evaluateJavascript(look) { result.put("initial", JSONObject(it)) }
                }
            }
        }
        portal.page.awaitDocument().log(1)
        harness.evaluate(portal.webView, "setTimeout(() => { location.href = 'https://other.example/' })")
        result.put("foreign", poll("foreign document") {
            (harness.evaluate(portal.webView, "JSON.stringify($look)") as? JSONObject)?.takeIf { it.getString("url").contains("other.example") }
        })
        // T44 will retire the Portal here. Until then the document's generation stays, without a document.
        harness.onUi { portal.channel.send("1", "to nobody") }
        harness.evaluate(portal.webView, "setTimeout(() => { history.back() })")
        result.put("back", portal.page.awaitDocument().log(1)).put("calls", portal.calls()).put("counts", portal.counts())
        portal.close()
        return result
    }

    /** G05: exact text and order in both directions. */
    fun exact(): JSONObject {
        val units = List(0x10000) { it.toChar() }
        val samples = listOf(units.joinToString(""), units.joinToString("x"), "0123456789abcdef".repeat(1 shl 18)) +
            List(1000) { "message $it" }
        val portal = Recorded("com.example.bridge.a")
        portal.page.awaitDocument().log(1)
        portal.page.run("for (const text of __t40.samples()) __t40.raw.postMessage(text)")
        val fromPage = poll("the page's texts") { harness.onUi { portal.host.texts.toList() }.takeIf { it.size >= samples.size } }
        samples.forEach { portal.channel.send("1", it) }
        portal.page.received(1 + samples.size)
        val fromHost = portal.page.run(
            "const texts = __t40.log.slice(1); const [a, b, c, ...rest] = texts;" +
                "return { count: texts.length, digests: await Promise.all([a, b, c, rest.join('\\n')].map(__t40.digest)) }",
        )
        portal.close()
        val digests = fromPage.take(3) + fromPage.drop(3).joinToString("\n")
        return JSONObject()
            .put("fromPage", JSONObject().put("count", fromPage.size).put("digests", JSONArray(digests.map(::digest))))
            .put("fromHost", fromHost.get("value"))
    }

    /** G06: a real message with one detail changed, as ordinary text and as the start of a document. */
    fun sender(): JSONObject {
        val result = JSONObject()
        val portal = Recorded("com.example.bridge.a", relayed = true)
        val other = Recorded("com.example.bridge.b", relayed = true)
        portal.page.awaitDocument().log(1)
        other.page.awaitDocument().log(1)
        // Two messages of the page itself that are not one plain text.
        val before = harness.onUi { portal.host.texts.size }
        portal.page.run("__t40.raw.postMessage(new ArrayBuffer(8)); __t40.raw.postMessage('port', [new MessageChannel().port1])")
        portal.page.run("__t40Other.postMessage('hello'); __t40.raw.postMessage('probe')")
        poll("the probe") { harness.onUi { portal.host.texts.size.takeIf { it > before && portal.relay.other != null } } }
        result.put("fromPage", JSONObject().put("texts", JSONArray(harness.onUi { portal.host.texts.toList() })).put("counts", portal.counts()))
        harness.onUi {
            val identity = portal.portal.identity
            val probe = portal.relay.received.last()
            val start = probe.copy(message = WebMessageCompat(Relay.STARTED), reply = portal.relay.other!!)
            val port = WebViewCompat.createWebMessageChannel(portal.webView)[0]
            val changes = linkedMapOf<String, (Received) -> Received>()
            changes["webView"] = { it.copy(view = other.webView) }
            for (origin in listOf(
                other.portal.identity.origin, "http://${identity.host}", "${identity.origin}:8443", "${identity.origin}.",
                "${identity.origin}/", "https://sub.${identity.host}", "null", "",
            )) {
                changes["origin $origin"] = { it.copy(origin = Uri.parse(origin)) }
            }
            changes["frame"] = { it.copy(mainFrame = false) }
            changes["type"] = { it.copy(message = WebMessageCompat(ByteArray(8))) }
            changes["port"] = { it.copy(message = WebMessageCompat(it.message.data, arrayOf(port))) }
            for ((kind, message) in listOf("text" to probe, "start" to start)) {
                val cases = JSONObject()
                for ((name, change) in changes) cases.put(name, portal.offer(change(message)))
                result.put(kind, cases.put("unchanged", portal.offer(message)))
            }
            result.put("strangersText", portal.offer(probe.copy(reply = other.relay.received.last().reply)))
            // The second reply object now stands for a new document, so the first one's has been replaced.
            result.put("replaced", JSONObject()
                .put("text", portal.offer(probe))
                .put("start", portal.offer(probe.copy(message = start.message))))
            portal.portal.close()
            result.put("ended", JSONObject()
                .put("text", portal.offer(probe.copy(reply = start.reply)))
                .put("start", portal.offer(start)))
        }
        other.close()
        return result
    }

    /** G07: subframes. The page posts through every channel object it can reach in one. */
    fun frames(): JSONObject {
        val portal = Recorded("com.example.bridge.a")
        portal.page.awaitDocument().log(1)
        val frames = portal.page.run(
            """
            const told = new Promise((resolve) => addEventListener('message', ({ data }) => resolve(data), { once: true }));
            const kinds = {
              initial: {}, child: { src: 'child.html' }, srcdoc: { srcdoc: '<p>srcdoc</p>' },
              blank: { src: 'child.html' }, sandboxed: { src: 'child.html', sandbox: 'allow-scripts' },
            };
            window.frameLogs = {};
            const result = {};
            for (const [kind, attributes] of Object.entries(kinds)) {
              const frame = Object.assign(document.createElement('iframe'), attributes);
              const load = () => new Promise((resolve) => { frame.onload = resolve; });
              const loaded = load();
              document.body.append(frame);
              if (kind === 'sandboxed') { result[kind] = await told; continue; }
              // The initial empty document is used at once.
              if (kind !== 'initial') await loaded;
              if (kind === 'blank') { frame.src = 'about:blank'; await load(); }
              const inner = frame.contentWindow;
              const channel = inner.__t40?.raw ?? inner.${Relay.CHANNEL};
              const log = frameLogs[kind] = [];
              channel?.addEventListener('message', ({ data }) => log.push(data));
              channel?.postMessage('from ' + kind);
              channel?.postMessage('${Relay.STARTED}');
              result[kind] = { url: inner.location.href, channel: typeof channel, onWindow: typeof inner.${Relay.CHANNEL},
                api: typeof inner.moonpool };
            }
            __t40.raw.postMessage('from the main frame');
            return result;
            """,
        ).get("value")
        poll("the main frame's text") { harness.onUi { portal.host.texts.size.takeIf { it > 0 } } }
        settle()
        val result = JSONObject().put("frames", frames)
            .put("texts", JSONArray(harness.onUi { portal.host.texts.toList() }))
            .put("logs", portal.page.read("frameLogs"))
            .put("counts", portal.counts()).put("calls", portal.calls())
        portal.close()
        return result
    }

    /** G09: main documents with the app's origin that the loader did not serve. All of them inherit its policy. */
    fun unpackaged(): JSONObject {
        val result = JSONObject()
        val portal = Recorded("com.example.bridge.a")
        portal.page.awaitDocument().log(1)
        val documents = mapOf(
            "blob:" to TO_BLOB,
            "about:blank" to "location.href = 'about:blank'",
        )
        for ((url, code) in documents) {
            portal.page.leave(code)
            // Whatever this document says reaches nobody without a generation.
            portal.page.run("__t40.raw.postMessage('from $url'); window.connecting = 'pending'; " +
                "window.moonpool.connect().then(() => { window.connecting = 'connected' })")
            settle()
            val entry = portal.page.describe()
                .put("connecting", portal.page.read("window.connecting"))
                .put("log", portal.page.log(0))
                .put("webViewUrl", harness.onUi { portal.webView.url } ?: JSONObject.NULL)
                .put("calls", portal.calls())
                .put("policy", portal.page.run(FORBIDDEN))
            portal.page.leave("location.href = '${portal.portal.entryUrl}'")
            result.put(url, entry.put("next", portal.page.log(1)))
        }
        // This one keeps the package's URL, so nothing tells it from a document of the package.
        portal.page.leave("location.href = \"javascript:'<!doctype html><title>Made by script</title>'\"")
        result.put("javascript:", portal.page.describe().put("title", portal.page.read("document.title"))
            .put("log", portal.page.log(1)).put("calls", portal.calls()).put("policy", portal.page.run(FORBIDDEN)))
        result.put("texts", JSONArray(harness.onUi { portal.host.texts.toList() })).put("counts", portal.counts())
        portal.close()
        return result
    }

    /** G09: a document starts outside the package while a load that the host asked for is still on its way. */
    fun pending(): JSONObject {
        val portal = Recorded("com.example.bridge.a", relayed = true)
        portal.page.awaitDocument().received(1)
        portal.page.leave(TO_BLOB).run("__t40Other.postMessage('hello')")
        poll("the other reply object") { harness.onUi { portal.relay.other } }
        val result = harness.onUi {
            portal.webView.loadUrl(portal.portal.entryUrl)
            val start = portal.relay.received.first { it.message.data == Relay.STARTED }
            portal.offer(start.copy(reply = portal.relay.other!!)).put("webViewUrl", portal.webView.url)
        }
        portal.close()
        return result
    }

    /** G10: host text is on its way to the UI thread when its document is replaced there. */
    fun late(): JSONObject {
        val portal = Recorded("com.example.bridge.a", relayed = true)
        portal.page.awaitDocument().log(1)
        portal.page.run("__t40Other.postMessage('hello')")
        poll("the other reply object") { harness.onUi { portal.relay.other } }
        harness.onUi { portal.channel.send("1", "in time") }
        harness.onUi {
            // `send` hands over to the UI thread, which is busy with this block until the replacement is done.
            portal.channel.send("1", "late")
            val start = portal.relay.received.first { it.message.data == Relay.STARTED }
            portal.offer(start.copy(reply = portal.relay.other!!))
        }
        harness.onUi { portal.channel.send("1", "later") }
        settle()
        val result = JSONObject().put("log", portal.page.log(1)).put("counts", portal.counts()).put("calls", portal.calls())
        portal.close()
        return result
    }

    /** G14: a document that starts after the host side has ended, before the Portal ends with it. */
    fun hostEnded(): JSONObject {
        val portal = Recorded("com.example.bridge.a")
        portal.page.awaitDocument().received(1)
        harness.onUi { portal.host.ended = true }
        portal.page.leave("location.reload()").run("__t40.raw.postMessage('to nobody')")
        settle()
        val result = JSONObject().put("log", portal.page.log(0)).put("counts", portal.counts())
            .put("texts", harness.onUi { portal.host.texts.size })
        portal.close()
        return result
    }

    /** G12: a bridge that ends while its document lives on. Its host never answers. */
    fun closed(): JSONObject {
        val portal = Recorded("com.example.bridge.a")
        portal.page.awaitDocument().log(1)
        val pending = portal.page.start("return (await window.moonpool.connect()).call('portal.ping')")
        poll("the pending call") { harness.onUi { portal.host.texts.size.takeIf { it > 0 } } }
        settle()
        val result = JSONObject().put("before", portal.page.outcome(pending) ?: "pending")
        harness.onUi { portal.channel.send("1", "in time") }
        harness.onUi { portal.channel.retire() }
        result.put("pending", poll("the end of the pending call") { portal.page.outcome(pending) })
            .put("later", portal.page.run("return (await window.moonpool.connect()).call('portal.ping')"))
        portal.page.run("__t40.raw.postMessage('after the end')")
        harness.onUi { portal.channel.send("1", "after the end") }
        settle()
        result.put("log", portal.page.log(1)).put("texts", harness.onUi { portal.host.texts.size })
            .put("calls", portal.calls()).put("counts", portal.counts())
        fun reloaded() = portal.page.leave("location.reload()").describe().put("log", portal.page.log(0))
        result.put("next", reloaded())
        // With a channel in the page again, a start script that was left behind would show its API.
        // Adding one throws unless the library's own has been removed.
        harness.onUi {
            WebViewCompat.addWebMessageListener(
                portal.webView, Relay.CHANNEL, setOf(portal.portal.identity.origin),
            ) { _, _, _, _, _ -> }
        }
        result.put("withChannel", reloaded())
        portal.close()
        return result
    }

    /** G13: the order in which Portals end: by request, by a store refusal, and when the bridge cannot be installed. */
    fun ending(): JSONObject {
        val result = JSONObject()

        /** Records every Portal's state when its bridge is retired, and may fail there. */
        fun observed(name: String, fails: Boolean) = { channel: PortalBridge ->
            object : PortalBridge by channel {
                override fun retire() {
                    endings.put(JSONObject().put("bridge", name).put("portals", states()))
                    channel.retire()
                    if (fails) throw IllegalStateException("bridge failure after recording")
                }
            }
        }

        fun open(name: String, app: String, fails: Boolean = false) =
            Recorded(app, wrap = observed(name, fails)).also { portals[name] = it; it.page.awaitDocument().log(1) }

        val alone = open("alone", "com.example.bridge.a", fails = true)
        alone.close()
        result.put("alone", harness.onUi { states() })
        open("first", "com.example.bridge.p", fails = true)
        open("second", "com.example.bridge.p")
        val bystander = open("bystander", "com.example.bridge.b")
        harness.onUi { breakPolicy("com.example.bridge.p") }
        val refused = Recorded("com.example.bridge.p")
        result.put("refused", (refused.opening as PortalOpening.Refused).refusal.name)
        result.put("afterRefusal", harness.onUi { states() })
        bystander.page.run("__t40.raw.postMessage('still here')")
        result.put("bystander", poll("the bystander's text") { harness.onUi { bystander.host.texts.lastOrNull() } })
        bystander.close()

        val uninstalled = Recorded("com.example.bridge.p") { channel ->
            object : PortalBridge by channel {
                override fun install(portal: Portal) {
                    channel.install(portal)
                    throw IllegalStateException("no channel")
                }
            }
        }
        settle()
        result.put("uninstalled", JSONObject()
            .put("refusal", (uninstalled.opening as PortalOpening.Refused).refusal.name)
            .put("url", harness.onUi { uninstalled.webView.url } ?: JSONObject.NULL)
            .put("calls", uninstalled.calls()))
        for (left in listOf(refused, uninstalled)) harness.onUi { left.webView.destroy() }
        return result.put("endings", endings)
    }

    private fun digest(text: String): String {
        // The charset encoder would replace an unpaired surrogate.
        val bytes = ByteBuffer.allocate(text.length * 2).order(ByteOrder.LITTLE_ENDIAN)
        bytes.asCharBuffer().put(text)
        return MessageDigest.getInstance("SHA-256").digest(bytes.array()).joinToString("") { "%02x".format(it) }
    }

    private companion object {
        /** SPEC §8.4: tries what the package's policy forbids and returns the directives that stopped it. */
        const val FORBIDDEN = """
            const violated = [];
            document.addEventListener('securitypolicyviolation', (event) => violated.push(event.effectiveDirective));
            fetch('https://other.example/', { mode: 'no-cors' }).catch(() => {});
            new Worker(URL.createObjectURL(new Blob([''])));
            const frame = Object.assign(document.createElement('iframe'), { src: 'https://other.example/' });
            document.documentElement.append(frame);
            while (violated.length < 3) await new Promise((resolve) => setTimeout(resolve, 20));
            return violated.sort();
        """
    }
}
