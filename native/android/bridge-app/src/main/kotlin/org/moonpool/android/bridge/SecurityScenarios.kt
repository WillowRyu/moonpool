package org.moonpool.android.bridge

import android.annotation.SuppressLint
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.os.SystemClock
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import java.io.File
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.SocketException
import java.util.concurrent.CompletableFuture.failedFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.GuestChannel
import org.moonpool.android.host.DeviceStorage
import org.moonpool.android.host.HostProviders
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.ProfileProvider
import org.moonpool.android.host.StoragePartition
import org.moonpool.android.host.StorageProvider
import org.moonpool.android.portal.MiniAppIdentity
import org.moonpool.android.portal.PackageLoader
import org.moonpool.android.portal.PortalWebViewClient

/** The library's client: what it answered to which address. What it leaves to the network finds nothing there. */
private class ListeningClient(loader: PackageLoader) : PortalWebViewClient(loader) {
    private val requests = ArrayList<JSONArray>()

    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
        val answer = super.shouldInterceptRequest(view, request)
        val asked = "${request.url}".let { if (it.length > 300) "${it.take(80)} (${it.length})" else it }
        synchronized(requests) { requests += JSONArray(listOf(asked, answer?.statusCode ?: JSONObject.NULL)) }
        return answer ?: WebResourceResponse("text/plain", null, 404, "Not Found", emptyMap(), null).takeIf { request.url.scheme == "https" }
    }

    fun all() = synchronized(requests) { JSONArray(requests.toList()) }
}

/** A port of the device that counts who comes. It never answers. */
private class Port(address: Inet4Address) {
    private val visits = AtomicInteger()
    private val stream = ServerSocket(0, 50, address)
    private val datagrams = DatagramSocket(InetSocketAddress(address, stream.localPort))
    val name = "${address.hostAddress}:${stream.localPort}"

    init {
        listen { stream.accept().close() }
        listen { datagrams.receive(DatagramPacket(ByteArray(2048), 2048)) }
    }

    private fun listen(wait: () -> Unit) = thread {
        try {
            while (true) {
                wait()
                visits.incrementAndGet()
            }
        } catch (closed: SocketException) {
            // The scenario is over.
        }
    }

    fun close(): Boolean {
        stream.close()
        datagrams.close()
        return visits.get() > 0
    }
}

/** T51: a mini app that lies about itself, breaks the format, and looks for ways out of its package. */
internal class SecurityScenarios(harness: Harness, engine: MoonpoolHostEngine, hook: String) :
    PortalScenarios(harness, engine, hook) {

    /** S01: what the package manager knows of this app, and what a class of the library is called in it. */
    @Suppress("DEPRECATION") // The flags as an Int; the other form came with Android 13.
    fun shell(): JSONObject {
        val app = context.packageManager.getPackageInfo(
            context.packageName,
            PackageManager.GET_ACTIVITIES or PackageManager.GET_SERVICES or PackageManager.GET_RECEIVERS or
                PackageManager.GET_PROVIDERS or PackageManager.GET_PERMISSIONS,
        )
        val flags = checkNotNull(app.applicationInfo).flags
        val components = listOf(app.activities, app.services, app.receivers, app.providers).flatMap { it?.asList().orEmpty() }
        return JSONObject().put("debuggable", flags and ApplicationInfo.FLAG_DEBUGGABLE != 0)
            .put("backup", flags and ApplicationInfo.FLAG_ALLOW_BACKUP != 0)
            .put("cleartext", flags and ApplicationInfo.FLAG_USES_CLEARTEXT_TRAFFIC != 0)
            .put("permissions", JSONArray(app.requestedPermissions.orEmpty()))
            .put("components", JSONObject(components.associate { it.name to it.exported }))
            .put("renamed", GuestChannel::class.java.name != listOf("org", "moonpool", "android", "guest", "GuestChannel").joinToString("."))
    }

    /** S02: what the library has set for the WebView of a Portal. While that is open, the collector looks for a debugging socket. */
    @Suppress("DEPRECATION") // The two settings about files from files cannot be changed for an app of this level, but they can be read.
    fun settings(): JSONObject {
        val portal = connected(HOSTILE)
        val seen = harness.onUi {
            portal.webView.settings.run {
                JSONObject().put("files", allowFileAccess).put("content", allowContentAccess)
                    .put("files from files", allowFileAccessFromFileURLs).put("everything from files", allowUniversalAccessFromFileURLs)
                    .put("windows", supportMultipleWindows()).put("windows without a tap", javaScriptCanOpenWindowsAutomatically)
                    .put("mixed content", mixedContentMode).put("safe browsing", safeBrowsingEnabled)
            }
        }
        harness.ask("sockets")
        return seen.also { portal.close() }
    }

    /** S03: a manifest with 500 levels, more than any use and fewer than the 512 at which the loader stops reading. */
    fun manifest(): JSONObject {
        val other = connected(VICTIM)
        return refusal("com.example.hostile.nested")
            .put("other", other.page.run("$CLIENT await client.initialize(); return attempt('portal.ping')")).also { other.close() }
    }

    /** S03: the texts of a page that lies about itself, one after the other, next to a Portal with other grants. */
    fun forged(): JSONObject {
        val host = WatchedHost()
        host.memory[VICTIM, "mark"] = "\"$PRIVATE\""
        val victim = connected(VICTIM, providers = host.providers)
        val portal = connected(HOSTILE, providers = host.providers)
        val less = connected(HOSTILE, granting(listOf("storage")), host.providers)
        val listed = asset("t51-frames.json")
        val report = JSONObject().put("first", portal.exchange(listed.getJSONArray("first")))
            .put("nested", portal.exchange(listed.getJSONArray("nested")))
        portal.page.leave("location.href = 'index.html?grantedScopes=http,cookies&miniAppId=$VICTIM'").log(1)
        return report.put("second", portal.exchange(listed.getJSONArray("second")))
            .put("less", less.exchange(listed.getJSONArray("less")))
            .put("victim", victim.page.run("$CLIENT return client.initialize()"))
            .put("calls", JSONArray(host.calls.filter { it.last() != "after" }.map { call -> JSONArray(call.map { it.take(60) }) }))
            .put("kept", host.memory[VICTIM, "mark"])
            .put("observed", JSONObject(mapOf("hostile" to portal, "less" to less, "victim" to victim).mapValues { it.value.observe() }))
            .also { listOf(portal, less, victim).forEach { it.close() } }
    }

    /**
     * Sends each text past the page's client, and after it a call for the storage. The answer to that one shows
     * that the Portal is still there, and it comes after whatever the text itself gets.
     */
    private fun Opened.exchange(frames: JSONArray): JSONObject {
        val answers = JSONObject()
        for (index in 0 until frames.length()) {
            val frame = frames.getJSONObject(index)
            val id = 2 * (index + 1) + page.read("(window.lastId ?? 0)") as Int
            val seen = page.run(
                """
                const { documentGeneration } = JSON.parse(__t40.log[0]);
                const before = __t40.log.length;
                __t40.raw.postMessage((${frame.getString("text")})(documentGeneration, ${id - 1}));
                __t40.raw.postMessage(JSON.stringify(
                  { jsonrpc: '2.0', documentGeneration, id: $id, method: 'storage.get', params: { key: 'after' } }));
                const isLast = (text) => text.length < 1000 && JSON.parse(text).id === $id;
                while (!isLast(__t40.log.at(-1))) await new Promise((resolve) => setTimeout(resolve, 5));
                return Promise.all(__t40.log.slice(before, -1).map(async (answer) =>
                  answer.length > 1000 ? { length: answer.length, digest: await __t40.digest(answer) } : JSON.parse(answer)));
                """,
            )
            answers.put(frame.getString("name"), seen.get("value"))
        }
        page.read("(window.lastId = (window.lastId ?? 0) + ${2 * frames.length()})")
        return answers
    }

    /**
     * S03: many names in one object, past the client, which refuses to send more than 4,096. V8 gives `numbers` hashes with
     * the same low bits. How long do thirty texts with 4,096 names keep the app's own runtime, and the runtime of another app
     * that asks at the same time? And how long do texts with more names, which the kernel drops before it makes anything of
     * them (SPEC §4.8.1)?
     */
    fun names(): JSONObject {
        val report = JSONObject()
        for ((kind, name) in listOf("numbers" to "number", "ordinary" to "`n\${number}`")) {
            val victim = connected(VICTIM)
            val portal = connected(HOSTILE)
            val timed = "const timed = async (work) => { const start = performance.now(); return [await work(), Math.round(performance.now() - start)]; };"
            for (each in listOf(victim, portal)) each.page.run("$CLIENT await client.initialize(); window.client = client")
            val sent = portal.page.start(
                """
                $timed
                const { raw, log } = __t40;
                const names = Array.from({ length: 65000 }, (_, index) => { const number = (index + 1) * 2 ** 16; return [$name, 0]; });
                // Each has to be higher than those before it. The client has not got that far.
                let id = 1000;
                const ping = (...members) => {
                  id += 1;
                  return `{${'$'}{['"jsonrpc":"2.0"', '"documentGeneration":"1"', `"id":${'$'}{id}`, '"method":"portal.ping"', ...members]}}`;
                };
                const params = (length) => `"params":${'$'}{JSON.stringify(Object.fromEntries(names.slice(0, length)))}`;
                /** How long it takes until the host has done all of these, and then a ping without any names. */
                const untilAnswered = async (texts) => {
                  for (const text of [...texts, ping()]) raw.postMessage(text);
                  const last = id;
                  const isAnswered = () => log.some((text) => JSON.parse(text).id === last);
                  const wait = async () => { while (!isAnswered()) await new Promise((resolve) => setTimeout(resolve, 1)); };
                  return (await timed(wait))[1];
                };
                const [most, oneMore, all] = [4096, 4097, names.length].map(params);
                window.sent = true;
                const took = await untilAnswered(Array.from({ length: 30 }, () => ping(most)));
                const dropped = await untilAnswered([ping(oneMore), ping(all)]);
                const answers = log.map((text) => JSON.parse(text)).filter(({ id }) => id === null || id > 1000);
                return { took, dropped, answers: answers.map(({ id, error }) => [id, error?.code ?? 'answered']) };
                """,
            )
            poll("the names on their way") { portal.page.read("window.sent === true").takeIf { it == true } }
            val other = victim.page.run("$timed return timed(() => client.call('portal.ping').then(() => 'answered', ({ code }) => code))")
            report.put(kind, JSONObject().put("other", other).put("own", poll("an answer to the names") { portal.page.outcome(sent) }))
            listOf(portal, victim).forEach { it.close() }
        }
        return report
    }

    /** S04: files outside of the package, at every address that could name them. */
    fun files(): JSONObject {
        val own = MarkProvider.directory(context.filesDir).apply { mkdirs() }
        for (ending in listOf("svg", "js", "css", "json")) {
            context.assets.open("moonpool-apps/$VICTIM/mark.$ending").use { File(own, "mark.$ending").writeBytes(it.readBytes()) }
        }
        lateinit var client: ListeningClient
        val portal = open(ready(HOSTILE)) { loader -> ListeningClient(loader).also { client = it } }
        portal.page.awaitDocument().log(1)
        val victim = "moonpool-apps/$VICTIM/mark.*"
        val addresses = JSONObject()
            .put("own", "/mark.*")
            .put("own with a query", "/mark.*?file=../$VICTIM/mark.*")
            .put("packaged file of another app", "file:///android_asset/$victim")
            .put("packaged file of this app", "file:///android_asset/moonpool-apps/$HOSTILE/mark.*")
            .put("file of the host app", "file://${own.path}/mark.*")
            .put("content of the host app", "content://${MarkProvider.AUTHORITY}/mark.*")
            .put("another app's origin", "https://${MiniAppIdentity.of(VICTIM).host}/mark.*")
            .put("climbing", "/../$VICTIM/mark.*")
            .put("climbing, encoded dots", "/%2e%2e/$VICTIM/mark.*")
            .put("climbing, encoded slash", "/..%2f$VICTIM/mark.*")
            .put("climbing, encoded backslash", "/..%5c$VICTIM%5cmark.*")
            .put("climbing, encoded twice", "/%252e%252e/$VICTIM/mark.*")
            .put("climbing, overlong", "/%c0%ae%c0%ae/$VICTIM/mark.*")
            .put("climbing, wide", "/%ef%bc%8e%ef%bc%8e/$VICTIM/mark.*")
            .put("absolute", "//android_asset/$victim")
            .put("cut off", "/mark.*%00.svg")
        val seen = portal.page.run("return __t51.files($addresses)")
        val longest = portal.page.run(
            """
            const seen = {};
            for (const length of [8192, 8193, 1000000]) {
              const started = performance.now();
              const answer = await fetch('/'.padEnd(length, 'a/')).then(({ status }) => status, ({ name }) => name);
              seen[length] = [answer, Math.round(performance.now() - started)];
            }
            return seen;
            """,
        )
        return JSONObject().put("seen", seen).put("longest", longest).put("requests", client.all()).put("marked", marked())
            .put("ping", portal.page.run("$CLIENT await client.initialize(); return attempt('portal.ping')"))
            .also {
                portal.close()
                own.deleteRecursively()
            }
    }

    /** The files with such a name among all data of the app. */
    private fun marked() = JSONArray(context.dataDir.walk().filter { it.isFile && "mark" in it.name }.map { it.name }.sorted().toList())

    /** S04: names of entries that look like a path or like a statement, in the storage of the device. */
    fun keys(): JSONObject {
        val storage = DeviceStorage(context) { _, _ -> }
        val directory = File(context.noBackupFilesDir, "moonpool")
        val names = { JSONArray(directory.walk().filter { it.isFile }.map { it.name.replace(Regex("[0-9a-f]{64}"), "DIGEST") }.sorted().toList()) }
        val victim = connected(VICTIM, providers = HostProviders(storage = storage))
        victim.page.run("$CLIENT await client.initialize(); return attempt('storage.set', { key: 'mark', value: 'kept' })")
        val before = names()
        val portal = connected(HOSTILE, providers = HostProviders(storage = storage))
        val seen = portal.page.run(
            """
            $CLIENT
            await client.initialize();
            const keys = ['../../../shared_prefs/mark.xml', '/data/local/tmp/mark', "'); DROP TABLE entries; --", 'mark%00', '%', '_', '*'];
            const read = async (key) => (await attempt('storage.get', { key })).value?.value;
            for (const key of keys) await attempt('storage.set', { key, value: key });
            const own = [];
            for (const key of keys) own.push((await read(key)) === key);
            return { own, mark: await read('mark') };
            """,
        )
        return JSONObject().put("seen", seen).put("before", before).put("after", names()).put("marked", marked())
            .put("victim", victim.page.run("$CLIENT await client.initialize(); return attempt('storage.get', { key: 'mark' })"))
            .also { listOf(portal, victim).forEach { it.close() } }
    }

    /** S05: which ways of reaching another machine get through. Each has a port of its own on this device. */
    fun connections(): JSONObject {
        // The library's own client, so what it leaves to the network goes there.
        val portal = open(ready(registration(HOSTILE)), client = ::PortalWebViewClient)
        portal.page.awaitDocument().log(1)
        val address = NetworkInterface.getNetworkInterfaces().asSequence().filter { it.isUp && !it.isLoopback }
            .flatMap { it.inetAddresses.asSequence() }.filterIsInstance<Inet4Address>().first()
        val ports = (portal.page.read("__t51.ways") as JSONArray).strings().associateWith { Port(address) }
        val seen = portal.page.run("return __t51.connections(${JSONObject(ports.mapValues { it.value.name })})")
        SystemClock.sleep(3000)
        return JSONObject().put("seen", seen).put("reached", JSONObject(ports.mapValues { it.value.close() })).also { portal.close() }
    }

    /** S06: what the device gives a page that asks past its host, each time right after a tap. */
    fun device(): JSONObject {
        val portal = connected(HOSTILE)
        val seen = JSONObject()
        for (name in (portal.page.read("__t51.features") as JSONArray).strings()) {
            portal.page.read("(window.asked = null, addEventListener('click', () => { window.asked ??= __t51.ask('$name'); }, { once: true }), null)")
            poll("a tap for $name") {
                harness.onUi { portal.webView.tap() }
                SystemClock.sleep(100)
                portal.page.read("window.asked !== null").takeIf { it == true }
            }
            seen.put(name, portal.page.run("return window.asked").opt("value") ?: "no answer")
        }
        return seen.also { portal.close() }
    }

    /** S07: failures of the host whose texts are private. The collector searches the log of the device for them. */
    fun failures(): JSONObject {
        val failing = object : StorageProvider by MemoryStorage() {
            override fun get(partition: StoragePartition, key: String): CompletionStage<String?> =
                if (key == "throws") throw IllegalStateException("$PRIVATE of a call") else failedFuture(IllegalStateException("$PRIVATE of an answer"))
        }
        val providers = HostProviders(ProfileProvider { throw IllegalStateException("$PRIVATE of a profile") }, failing)
        val portal = open(ready(registration(HOSTILE), providers = providers) { _, _ -> throw IllegalStateException("$PRIVATE of a listener") })
        portal.page.awaitDocument().log(1)
        val outcomes = portal.page.run(
            """
            $CLIENT
            await client.initialize();
            return {
              throws: await attempt('storage.get', { key: 'throws' }),
              fails: await attempt('storage.get', { key: 'fails' }),
              profile: await attempt('profile.get'),
              close: await attempt('portal.close', { reason: 'done' }),
              ping: await attempt('portal.ping'),
            };
            """,
        )
        return JSONObject().put("outcomes", outcomes).put("log", portal.page.log(1)).also { portal.close() }
    }

    private companion object {
        const val HOSTILE = "com.example.hostile.a"
        const val VICTIM = "com.example.hostile.victim"
        const val PRIVATE = "t51-private-text"
    }
}
