package org.moonpool.android.bridge

import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.net.SocketTimeoutException
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletableFuture.completedFuture
import java.util.concurrent.CompletableFuture.failedFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.BridgedPortals
import org.moonpool.android.host.HostProviders
import org.moonpool.android.host.HostService
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.PortalHostListener
import org.moonpool.android.host.PortalHostRuntime
import org.moonpool.android.host.Profile
import org.moonpool.android.host.ProfileProvider
import org.moonpool.android.host.StorageProvider
import org.moonpool.android.http.NativeServices
import org.moonpool.android.http.NativeSessions
import org.moonpool.android.http.PublicSuffixList
import org.moonpool.android.http.ServiceOrigins

/**
 * The sample providers, watched: every call is written down as its provider got
 * it. While [holding], a call has reached its provider and its work waits.
 */
internal class WatchedHost(user: Profile = Profile("Mina"), val memory: MemoryStorage = MemoryStorage()) {
    val calls = CopyOnWriteArrayList<List<String>>()
    val threads: MutableSet<String> = ConcurrentHashMap.newKeySet()
    private val waiting = CopyOnWriteArrayList<() -> Unit>()

    @Volatile
    var holding = false

    /** Set by a test whose provider breaks the rules: it keeps its caller waiting until this is open. */
    @Volatile
    var gate: CountDownLatch? = null

    val profile = object : ProfileProvider {
        override fun get() = watch("profile.get") { SampleProfile(user).get() }
    }
    val storage = object : StorageProvider {
        override fun get(miniAppId: String, key: String) =
            watch("storage.get", miniAppId, key) { memory.get(miniAppId, key) }

        override fun set(miniAppId: String, key: String, value: String) =
            watch("storage.set", miniAppId, key, value) { memory.set(miniAppId, key, value).thenApply { } }

        override fun delete(miniAppId: String, key: String) =
            watch("storage.delete", miniAppId, key) { memory.delete(miniAppId, key).thenApply { } }
    }
    val providers = HostProviders(profile, storage)

    private fun <T> watch(vararg call: String, work: () -> CompletionStage<T>): CompletionStage<T> {
        threads += Thread.currentThread().name
        if (!holding) return work().also { calls += call.asList() }
        val later = CompletableFuture<T>()
        waiting += { work().thenAccept(later::complete) }
        calls += call.asList()
        gate?.await(2, TimeUnit.MINUTES)
        return later
    }

    /** The calls so far, with digests in place of keys and values, which may be very long. */
    fun digests() = JSONArray(calls.map { call -> JSONArray(call.take(2) + call.drop(2).map(::sha256)) })

    /** Driver thread: waits until [count] calls have reached their provider. */
    fun awaitCalls(count: Int) = poll("$count provider calls") { calls.size.takeIf { it == count } }

    /** Driver thread: the work that waits is done now, that of the last call first. */
    fun release() {
        holding = false
        waiting.asReversed().forEach { it() }
        waiting.clear()
    }
}

/** T42: mini apps in real pages use the providers of their host, each through the kernel in its own private runtime. */
internal class ProviderScenarios(harness: Harness, engine: MoonpoolHostEngine, hook: String) :
    PortalScenarios(harness, engine, hook) {

    /** What the host saw of [app]'s calls, and what the library counted. Closes the Portal. */
    private fun Opened.report(host: WatchedHost): JSONObject {
        val worker = runtimeOf(bridged).workerThreadName
        return JSONObject().put("calls", JSONArray(host.calls.map(::JSONArray)))
            .put("onRuntimeThread", host.threads.all { it == worker }).put("observed", observe()).also { close() }
    }

    /** Until its executor has stopped, an ended runtime counts what still reaches it in one of two ways. */
    private fun Opened.awaitEnd() =
        check(runtimeOf(bridged).awaitTermination(30, TimeUnit.SECONDS)) { "the runtime has not stopped" }

    /** P02: each of these manifests breaks one rule that only the shared kernel checks. */
    fun manifests() = JSONObject().apply {
        for (field in listOf("name", "version", "scope")) put(field, refusal("com.example.refused.$field"))
    }

    /** P03: the script of an ordinary mini app. This user has no picture. */
    fun page(): JSONObject {
        val host = WatchedHost(Profile("Mina 🌙 민아"))
        val portal = open(ready("com.example.provider.notes", providers = host.providers), hooked = false)
        val page = poll("the page's result") {
            harness.evaluate(portal.webView, "JSON.stringify(window.t42page ?? null)") as? JSONObject
        }
        return portal.report(host).put("page", page)
    }

    /** P04, P05: the shared vectors, one request after the other. */
    fun vectors(): JSONArray {
        val shared = asset("t42-vectors.json")
        val user = shared.getJSONObject("profile").let { Profile(it.getString("displayName"), it.getString("avatarUrl")) }
        val portals = shared.getJSONArray("portals")
        val reports = List(portals.length()) { index ->
            val described = portals.getJSONObject(index)
            val present = described.getJSONArray("providers").strings()
            val host = WatchedHost(user)
            val portal = connected(
                described.getString("app"),
                configuration(shared.getJSONObject("host"), described.getJSONArray("grantedScopes")),
                HostProviders(host.profile.takeIf { "profile" in present }, host.storage.takeIf { "storage" in present }),
            )
            val exchanges = described.getJSONArray("exchanges")
            val requests = JSONArray(List(exchanges.length()) { number ->
                exchanges.getJSONObject(number).let { JSONArray().put(it.getString("input")).put(it.has("output")) }
            })
            portal.page.run(
                """
                let texts = __t40.log.length;
                for (const [input, answered] of ${asciiJson(requests.toString())}) {
                  __t40.raw.postMessage(input);
                  texts += answered ? 1 : 0;
                  while (__t40.log.length < texts) await new Promise((resolve) => setTimeout(resolve, 5));
                }
                """,
            )
            settle()
            val log = portal.page.log(1)
            portal.report(host).put("log", log)
        }
        return JSONArray(reports)
    }

    /** P06: providers that fail at once or later, and answers that no mini app can have stored. */
    fun failures(): JSONObject {
        val storage = object : StorageProvider {
            override fun get(miniAppId: String, key: String): CompletionStage<String?> = when (key) {
                "throws" -> throw IllegalStateException(PRIVATE)
                "fails" -> failedFuture(IOException(PRIVATE))
                "is cancelled" -> CompletableFuture<String?>().apply { cancel(true) }
                "is not JSON" -> completedFuture("{$PRIVATE")
                "names a member twice" -> completedFuture("{\"$PRIVATE\":1,\"$PRIVATE\":2}")
                "is not finite" -> completedFuture("1e400")
                else -> completedFuture("\"$key\"")
            }

            override fun set(miniAppId: String, key: String, value: String) = failedFuture<Unit>(IOException(PRIVATE))

            override fun delete(miniAppId: String, key: String) = throw IllegalStateException(PRIVATE)
        }
        val profile = ProfileProvider { throw IllegalStateException(PRIVATE) }
        val portal = connected(A, providers = HostProviders(profile, storage))
        val outcomes = portal.page.run(
            """
            $CLIENT
            await client.initialize();
            const outcomes = {};
            for (const key of ['throws', 'fails', 'is cancelled', 'is not JSON', 'names a member twice', 'is not finite']) {
              outcomes[key] = await attempt('storage.get', { key });
            }
            outcomes.set = await attempt('storage.set', { key: 'k', value: 1 });
            outcomes.delete = await attempt('storage.delete', { key: 'k' });
            outcomes.profile = await attempt('profile.get');
            outcomes.works = await attempt('storage.get', { key: 'works' });
            return outcomes;
            """,
        )
        return JSONObject().put("outcomes", outcomes).put("log", portal.page.log(1)).put("observed", portal.observe())
            .also { portal.close() }
    }

    /** P07: the document that asked is gone when its provider does the work. */
    fun documents(): JSONObject {
        val host = WatchedHost()
        val portal = connected(A, providers = host.providers)
        host.holding = true
        portal.page.run(
            """
            $CLIENT
            await client.initialize();
            attempt('storage.get', { key: 'left' });
            attempt('storage.set', { key: 'left', value: 'by the first document' });
            """,
        )
        host.awaitCalls(2)
        portal.page.leave("location.reload()").log(1)
        host.release()
        settle()
        val early = portal.page.log(1)
        val session = portal.page.run("$CLIENT await client.initialize(); return attempt('storage.get', { key: 'left' })")
        val log = portal.page.log(3)
        return portal.report(host).put("early", early).put("session", session).put("log", log)
    }

    /**
     * P07: the isolate has asked for both keys before Kotlin hears of the first.
     * While that provider starts, the document is replaced. A replacement on another
     * thread has to wait until the provider has returned. Only here a provider waits:
     * it gives the second call and that thread the time to get through.
     */
    fun replaced(): JSONObject {
        val shared = asset("t42-vectors.json").getJSONObject("host")
        val config = shared.put("manifest", asset("moonpool-apps/$A/moonpool.json")).put("grantedScopes", JSONArray(listOf("storage")))
        val asked = CopyOnWriteArrayList<String>()
        val texts = CopyOnWriteArrayList<String>()
        val ready = CompletableFuture<PortalHostRuntime>()
        val other = CompletableFuture<String?>()
        val otherWaited = CompletableFuture<Boolean>()
        val storage = object : StorageProvider {
            override fun get(miniAppId: String, key: String): CompletionStage<String?> {
                asked += key
                thread { other.complete(ready.get().admitDocument()) }
                settle()
                otherWaited.complete(!other.isDone)
                ready.get().admitDocument()
                return completedFuture("\"$key\"")
            }

            override fun set(miniAppId: String, key: String, value: String) = throw UnsupportedOperationException()

            override fun delete(miniAppId: String, key: String) = throw UnsupportedOperationException()
        }
        val runtime = engine.createPortalRuntime(object : PortalHostListener {
            override fun onLoaded(runtime: PortalHostRuntime, loadCheck: String) =
                runtime.configure(config.toString(), A, HostProviders(storage = storage))

            override fun onConfigured(runtime: PortalHostRuntime) {
                ready.complete(runtime)
            }

            override fun onHostText(runtime: PortalHostRuntime, documentGeneration: String, text: String) {
                texts += text
            }

            override fun onRetired(runtime: PortalHostRuntime, cause: PortalHostRuntime.RetireCause) = Unit
        })
        fun send(generation: String, id: Int, method: String, params: JSONObject) = runtime.deliverVerifiedGuestText(
            generation,
            JSONObject().put("jsonrpc", "2.0").put("id", id).put("method", method).put("params", params)
                .put("documentGeneration", generation).toString(),
        )
        val handshake = JSONObject().put("protocolVersion", "0.2")
        poll("the configured runtime") { ready.getNow(null) }.admitDocument()
        send("1", 1, "portal.initialize", handshake)
        send("1", 2, "storage.get", JSONObject().put("key", "first"))
        send("1", 3, "storage.get", JSONObject().put("key", "second"))
        poll("the stale call") { runtime.counters().staleProviderCalls.takeIf { it > 0 } }
        val next = poll("the other replacement") { other.getNow(null) }
        send(next, 1, "portal.initialize", handshake)
        poll("the next session") { texts.size.takeIf { it == 2 } }
        val counters = runtime.counters()
        runtime.retire()
        return JSONObject().put("asked", JSONArray(asked)).put("texts", JSONArray(texts))
            .put("otherWaited", otherWaited.get())
            .put("receiveEvaluations", counters.receiveEvaluations).put("providerCalls", counters.providerCalls)
            .put("staleProviderCalls", counters.staleProviderCalls).put("staleProviderAnswers", counters.staleProviderAnswers)
    }

    /** P07: five documents that leave while the host still has calls of theirs. */
    fun busy(): JSONObject {
        val host = WatchedHost()
        val portal = connected(A, providers = host.providers)
        val keys = List(VISITS) { visit -> List(CALLS) { "$visit/$it" } }
        for (visit in keys) {
            portal.page.run("await (await window.moonpool.connect()).initialize()")
            // The calls are made in microtasks of the document's last task.
            portal.page.leave(
                "window.moonpool.connect().then((client) => { for (const key of ${JSONArray(visit)}) " +
                    "client.call('storage.set', { key, value: key }).catch(() => {}) });" +
                    "Promise.resolve().then(() => {}).then(() => { location.reload() })",
            )
        }
        settle()
        val stored = keys.flatten().filter { host.memory.get(A, it).toCompletableFuture().get() != null }
        return portal.report(host).put("stored", JSONArray(stored))
    }

    /** P08: what a page stores comes back unchanged, and the host keeps exactly its JSON text. */
    fun values(): JSONObject {
        val host = WatchedHost()
        val portal = connected(A, providers = host.providers)
        val result = portal.page.run(
            """
            $CLIENT
            await client.initialize();
            const [everyUnit, apart, large] = __t40.samples();
            const digests = {};
            for (const [key, value] of Object.entries({ everyUnit, apart, large, wide: '\uac00'.repeat(1 << 20) })) {
              await client.call('storage.set', { key, value });
              digests[key] = await __t40.digest((await client.call('storage.get', { key })).value);
            }
            await client.call('storage.set', { key: apart, value: 'under every unit' });
            const underEveryUnit = (await client.call('storage.get', { key: apart })).value;
            return { digests, underEveryUnit };
            """,
        )
        val heard = host.digests()
        host.calls.clear()
        val texts = portal.page.read("__t40.log.length") as Int
        val small = portal.page.run(
            """
            $CLIENT
            for (const text of ${asset("t42-vectors.json").getJSONArray("values")}) {
              await client.call('storage.set', { key: 'small', value: JSON.parse(text) });
              await client.call('storage.get', { key: 'small' });
            }
            """,
        )
        val log = portal.page.read("__t40.log.slice($texts)")
        return portal.report(host).put("result", result).put("heard", heard).put("small", small).put("log", log)
    }

    /**
     * P08: the longest text that the engine takes out of a runtime has 20 MiB. The page knows how the adapter
     * writes a call and an answer, so it can store values that give a text of this length, and of one more.
     */
    fun longest(): JSONObject {
        val host = WatchedHost()
        val portal = connected(A, providers = host.providers)
        val other = connected(B, providers = host.providers)
        val outcomes = portal.page.run(
            """
            $CLIENT
            await client.initialize();
            const longest = 20 * 1024 * 1024;
            const documentGeneration = '1';
            const call = (value) =>
              ({ documentGeneration, call: '1', method: 'storage.set', arguments: ['k', JSON.stringify(value)] });
            const answer = (value) =>
              ({ documentGeneration, text: JSON.stringify({ jsonrpc: '2.0', id: 5, result: { value }, documentGeneration }) });
            const set = (length, write) => {
              const free = length - JSON.stringify(write('')).length;
              const value = '\uac00'.repeat(Math.floor(free / 6)) + 'x'.repeat(free % 6);
              return attempt('storage.set', { key: 'k', value });
            };
            const outcomes = [];
            outcomes.push(await set(longest, call));
            outcomes.push(await set(longest + 1, call));
            outcomes.push(await set(longest, answer));
            outcomes.push(await __t40.digest((await client.call('storage.get', { key: 'k' })).value));
            outcomes.push(await set(longest + 1, answer));
            outcomes.push(await attempt('storage.get', { key: 'k' }));
            outcomes.push(await attempt('storage.delete', { key: 'k' }));
            return outcomes;
            """,
        )
        val report = JSONObject().put("outcomes", outcomes).put("heard", host.digests()).put("observed", portal.observe())
        // The kernel's error for an unknown method repeats its name. The one for this name is too long.
        portal.page.read(
            """(__t40.raw.postMessage(JSON.stringify({ jsonrpc: '2.0', id: 9, documentGeneration: '1',
              method: 'storage.' + 'm'.repeat(20 * 1024 * 1024) })), null)""",
        )
        poll("the end of the Portal") { harness.onUi { endings.length().takeIf { it > 0 } } }
        report.put("ended", portal.observe())
            .put("other", other.page.run("$CLIENT await client.initialize(); return attempt('storage.get', { key: 'k' })"))
        other.close()
        return report
    }

    /** P09: two Portals of one app and one of another. */
    fun partitions(): JSONObject {
        val host = WatchedHost()
        fun Opened.run(method: String, value: String? = null): Any? = page.run(
            "$CLIENT return attempt('$method', { key: 'theme'${value?.let { ", value: '$it'" } ?: ""} })",
        ).getJSONObject("value")
        fun opened(app: String) = connected(app, providers = host.providers).also { it.page.run("$CLIENT await client.initialize()") }

        val a1 = opened(A)
        val a2 = opened(A)
        val b = opened(B)
        val steps = JSONObject().put("empty", a1.run("storage.get"))
        a1.run("storage.set", "dark")
        steps.put("B before", b.run("storage.get"))
        b.run("storage.set", "light")
        steps.put("A1", a1.run("storage.get")).put("A2", a2.run("storage.get")).put("B", b.run("storage.get"))
        b.run("storage.delete")
        steps.put("A2 after B deleted", a2.run("storage.get")).put("B after B deleted", b.run("storage.get"))

        // A1 is closed while its last write is still under way.
        host.holding = true
        val before = host.calls.size
        a1.page.start("$CLIENT return attempt('storage.set', { key: 'theme', value: 'blue' })")
        host.awaitCalls(before + 1)
        a1.close()
        a1.awaitEnd()
        host.release()
        settle()
        steps.put("A2 after A1 closed", a2.run("storage.get"))
        val closed = a1.observe()
        a2.close()
        b.close()
        val again = opened(A)
        steps.put("A reopened", again.run("storage.get"))
        again.close()
        val writes = host.calls.filter { it.first() == "storage.set" }
        return JSONObject().put("steps", steps).put("closed", closed).put("writes", JSONArray(writes.map(::JSONArray)))
    }

    /** P10: 500 calls at once. They are answered from the last to the first, and meanwhile others are answered too. */
    fun order(): JSONObject {
        val host = WatchedHost()
        repeat(MANY) { host.memory.set(A, "$it", "$it") }
        val slow = connected(A, providers = host.providers)
        val other = connected(B, providers = WatchedHost().providers)
        host.holding = true
        val name = slow.page.start(
            """
            $CLIENT
            await client.initialize();
            const settled = [];
            await Promise.all(Array.from({ length: $MANY }, async (_, index) => {
              const { value } = await client.call('storage.get', { key: String(index) });
              settled.push([index, value]);
            }));
            return settled;
            """,
        )
        host.awaitCalls(MANY)
        val meanwhile = JSONObject()
            .put("same Portal", slow.page.run("$CLIENT return attempt('portal.ping')"))
            .put("other Portal", other.page.run("$CLIENT await client.initialize(); return attempt('storage.get', { key: '0' })"))
        host.release()
        val settled = poll("the answers") { slow.page.outcome(name) }
        other.close()
        val heard = JSONArray(host.calls.map { it.last() })
        return JSONObject().put("heard", heard).put("meanwhile", meanwhile).put("settled", settled)
            .put("observed", slow.observe()).also { slow.close() }
    }

    /** The provider of this Portal's one call keeps silent while the other scenarios run. */
    private val silent = WatchedHost()
    private lateinit var waiting: Opened

    /**
     * P12: the first request in a process waits until the list of public suffixes has been read. Here that takes
     * until the Portal has closed. The service is a socket of this app that only counts who connects.
     */
    fun firstRequest(): JSONObject {
        val reading = CountDownLatch(1)
        val closed = CountDownLatch(1)
        // One request at a time asks, from the one thread that sends it.
        val ready = JSONArray()
        val sessions = NativeSessions(lazy {
            reading.countDown()
            check(closed.await(30, TimeUnit.SECONDS)) { "the Portal has not closed" }
            PublicSuffixList.of(context.assets.open(PublicSuffixList.ASSET).use { it.readBytes() })
        })
        val serving = BridgedPortals(context, engine, web, service = { _, app ->
            val services = NativeServices(sessions.of(app.identity.id), ServiceOrigins.of(app.services)!!)
            HostService { method, params, isCurrent ->
                services.start(method, params) { isCurrent().also { ready.put(clientIsReady()) } }
            }
        })
        return ServerSocket(0, 50, InetAddress.getByName("127.0.0.1")).use { service ->
            service.soTimeout = 1000
            val origin = "https://127.0.0.1:${service.localPort}"
            val app = registration("com.example.service.a", services = listOf(origin))
            val request = "$CLIENT await client.initialize(); return attempt('http.request', { url: '$origin/' })"
            val first = open(ready(app, granting(listOf("http")), portals = serving))
            first.page.awaitDocument().start(request)
            check(reading.await(30, TimeUnit.SECONDS)) { "nobody has read the list" }
            first.close()
            closed.countDown()
            val unasked = connections(service)
            val second = open(ready(app, granting(listOf("http")), portals = serving))
            val answer = second.page.awaitDocument().start(request)
            val asked = connections(service)
            val outcome = poll("the end of the request") { second.page.outcome(answer) }
            second.close()
            JSONObject().put("closed", unasked).put("open", JSONObject().put("connections", asked).put("outcome", outcome))
                .put("clientReady", ready)
        }
    }

    /** Whether the client that all sessions share has been made. It reads the trusted certificates, which takes a while. */
    private fun clientIsReady() = Class.forName("org.moonpool.android.http.ServiceExchange")
        .getDeclaredField("CLIENT\$delegate").apply { isAccessible = true }.let { (it.get(null) as Lazy<*>).isInitialized() }

    /** How many connections come until there is none for a second. Each of them is closed at once. */
    private fun connections(service: ServerSocket): Int {
        var count = 0
        while (true) {
            try {
                service.accept().close()
            } catch (_: SocketTimeoutException) {
                return count
            }
            count += 1
        }
    }

    private lateinit var unanswered: String

    fun beginTimeout(): JSONObject {
        waiting = connected(A, providers = silent.providers)
        silent.holding = true
        unanswered = waiting.page.start("$CLIENT await client.initialize(); return attempt('storage.get', { key: 'late' })")
        silent.awaitCalls(1)
        return JSONObject().put("outcome", waiting.page.outcome(unanswered) ?: "pending")
    }

    /** P11: the client has given up. What the provider answers afterwards changes nothing. */
    fun timeout(): JSONObject {
        val outcome = poll("the timeout") { waiting.page.outcome(unanswered) }
        silent.release()
        val log = waiting.page.log(3)
        val after = waiting.page.run("$CLIENT return attempt('storage.get', { key: 'late' })")
        return waiting.report(silent).put("outcome", outcome).put("log", log).put("after", after)
    }

    /** P07: the whole engine closes while a provider works. */
    fun engineClosed(): JSONObject {
        val host = WatchedHost()
        val portal = connected(A, providers = host.providers)
        host.holding = true
        portal.page.start("$CLIENT await client.initialize(); return attempt('storage.set', { key: 'k', value: 1 })")
        host.awaitCalls(1)
        val ended = harness.onUi { endings.length() }
        engine.close()
        poll("the end of the Portal") { harness.onUi { endings.length().takeIf { it > ended } } }
        portal.awaitEnd()
        host.release()
        settle()
        return portal.report(host).put("endings", endings)
            .put("stored", host.memory.get(A, "k").toCompletableFuture().get())
    }

    private companion object {
        const val A = "com.example.provider.a"
        const val B = "com.example.provider.b"
        const val PRIVATE = "private"
        const val VISITS = 5
        const val CALLS = 50
        const val MANY = 500
    }
}
