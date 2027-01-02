package org.moonpool.android.bridge

import android.os.Debug
import java.io.File
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors
import java.util.concurrent.Future
import kotlin.concurrent.thread
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.GuestChannel
import org.moonpool.android.host.HostProviders
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.StoragePartition
import org.moonpool.android.host.StorageProvider

/**
 * T54: what mini apps can take from their host app, and for how long (E10 to E14). The pages go around the client of the
 * library, which keeps to the limits of SPEC §4.8.1 by itself. No page gets around the script of the library below it.
 *
 * Sizes are in megabytes and times in milliseconds.
 */
internal class LoadScenarios(harness: Harness, engine: MoonpoolHostEngine, hook: String, private val service: String) :
    PortalScenarios(harness, engine, hook) {

    private fun opened(app: String, storage: StorageProvider = MemoryStorage(), vararg services: String) =
        open(ready(registration(app, services = services.toList()), GRANTED, HostProviders(storage = storage)))
            .apply { page.awaitDocument().run("$CLIENT await client.initialize()") }

    private fun hostile(app: String, storage: StorageProvider = MemoryStorage(), vararg services: String) =
        opened(app, storage, *services).apply { value("return __t54.takeApart(client)") }

    /** What [code] returns. An error of the page is one of the scenario too. */
    private fun Opened.value(code: String) = page.run("$CLIENT $code").also { check(!it.has("error")) { "$it" } }.opt("value")

    /** What the page's own code named [name] has returned in the end. A Portal that ends before that fails the scenario. */
    private fun Opened.end(name: String) = poll("the end") {
        harness.onUi { bridged.portal?.retiredBy }?.let { error("the Portal has ended: $it") }
        page.outcome(name)
    }.get("value")

    private fun Opened.delivered() = harness.onUi { bridged.observations().channel[GuestChannel.Outcome.DELIVERED] ?: 0 }

    private fun watched(work: () -> Any?): JSONObject {
        collect()
        val watch = Watch(harness)
        val value = try {
            work()
        } finally {
            watch.stop()
        }
        return watch.report().put("value", value)
    }

    /** What is left in the heap once nobody needs the rest. */
    private fun collect(): JSONObject {
        repeat(2) {
            Runtime.getRuntime().gc()
            Thread.sleep(100)
        }
        return JSONObject().put("heap", heap()).put("resident", resident())
    }

    /** E10: the longest texts, requests and answers, with letters that take different ways through the host. */
    fun longest(): JSONObject {
        val report = JSONObject()
        val portal = hostile(HOSTILE[0], services = arrayOf(service))
        // No client of the library would send these. The engine gets six characters for each of them.
        for ((name, letter) in listOf("controls" to "\\u0001", "halves" to "\\ud800")) {
            // The kernel says of each that it is no JSON. The ping makes sure that it has read this one.
            val text = "__t54.send(client, '$letter'.repeat(4_194_304)); await client.call('portal.ping'); " +
                "return __t40.log.filter((text) => text.includes('-32700')).length"
            report.put("text of $name", watched { portal.value(text) })
        }
        for ((name, letter, count) in listOf(
            Triple("plain", "a", 4_194_000), Triple("korean", "가", 4_194_000), Triple("pairs", "😀", 2_097_000),
            Triple("quotes", "\"", 2_097_000), Triple("controls", "\\u0001", 699_000),
        )) {
            val request = "{ url: '$service/?case=load&step=request-$name', method: 'POST', body: '$letter'.repeat($count) }"
            report.put("request of $name", watched { portal.value("return (await client.call('http.request', $request)).status") })
        }
        for (name in listOf("plain", "korean", "pairs", "quotes", "controls")) {
            val request = "{ url: '$service/?case=load&step=$name' }"
            report.put("answer of $name", watched { portal.value("return __t40.digest((await client.call('http.request', $request)).bodyText)") })
        }
        portal.close()
        return report
    }

    /**
     * E11, E14: what one, two and three hostile mini apps make the host hold, each of them all that it can. The calls that
     * wait are a few long ones, many that are just too short to be long ones, or many of which a program could make much
     * more. Others read their cookies, which are as long as they can be, and get tens of thousands of new ones with each
     * response. The last kind sends texts of which its kernel makes much more.
     */
    fun everything() = JSONObject().apply {
        fun add(kind: String, count: Int, load: String) {
            put("$kind $count", everything(count, load))
            // All kernels share a process, and the app cannot look into it.
            harness.ask("kernels $kind $count")
        }
        harness.ask("kernels before")
        for (count in 1..3) add("large", count, "everything(client, places, { first: 4_179_600, waiting: 3, units: 4_179_600 }, $SECONDS)")
        add("small", 3, "everything(client, places, { first: 4_179_600, waiting: 575, units: 15_900 }, $SECONDS)")
        add("parts", 3, "everything(client, places, { first: 4_179_600, waiting: 290, units: 5_000, parts: true }, $SECONDS)")
        add("cookies", 3, "cookies(client, places, $SECONDS)")
        for (count in 1..3) add("objects", count, "objects(client, $SECONDS)")
    }

    private fun everything(count: Int, load: String): JSONObject {
        // A service that takes connections and never says a word.
        val silent = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
        val connections = CopyOnWriteArrayList<Socket>()
        thread { runCatching { while (true) connections += silent.accept() } }
        val origin = "https://127.0.0.1:${silent.localPort}"
        // The same service for an app, but not for its cookies.
        val other = service.replace("localhost", "127.0.0.1")
        val ordinary = opened(ORDINARY)
        val portals = HOSTILE.take(count).map { hostile(it, LargeValues, origin, service, other) }
        val places = "{ silent: '$origin/', loud: '$service/?case=load&step=mixed', service: '$service', other: '$other' }"
        val report = watched {
            val running = portals.map { it.page.start("$CLIENT const places = $places; return __t54.$load") }
            val pings = ordinary.value("return __t54.ping(client, $SECONDS)")
            val seen = portals.zip(running).map { (portal, name) -> portal.end(name) }
            JSONObject().put("ordinary", pings).put("hostile", JSONArray(seen)).put("connections", connections.size)
        }
        (portals + ordinary).forEach { it.close() }
        settle()
        report.put("closed", collect())
        // In this order, because OkHttp would connect again.
        silent.close()
        connections.forEach(Socket::close)
        settle()
        return report.put("ended", collect())
    }

    /** E12: a page sends texts without pause and faster than anybody reads, beside an ordinary mini app. */
    fun flood() = JSONObject().put("tiny", flood("null", atOnce = 400, most = 50_000))
        .put("middle", flood("'가'.repeat(16_400)", atOnce = 64, most = 20_000))
        .put("large", flood("'가'.repeat(1_048_576)", atOnce = 4, most = 200))

    private fun flood(text: String, atOnce: Int, most: Int): JSONObject {
        val ordinary = opened(ORDINARY)
        val portal = hostile(HOSTILE[0])
        val before = portal.delivered()
        return watched {
            val running = portal.page.start("$CLIENT return __t54.flood(client, $text, $atOnce, $most, $SECONDS)")
            val pings = ordinary.value("return __t54.ping(client, $SECONDS)")
            val sent = portal.end(running)
            JSONObject().put("ordinary", pings).put("sent", sent).put("delivered", portal.delivered() - before)
        }.also {
            portal.close()
            ordinary.close()
        }
    }

    /** E12: a page sends 32 large texts while the UI thread has something else to do. */
    fun away(): JSONObject {
        val portal = hostile(HOSTILE[0])
        val before = portal.delivered()
        return watched {
            // The page has its text when the UI thread goes away.
            portal.page.start("$CLIENT const text = '가'.repeat(1048576); setTimeout(() => { for (let n = 0; n < 32; n += 1) __t54.send(client, text) }, 300)")
            Thread.sleep(250)
            harness.onUi { Thread.sleep(1_500) }
            poll("all texts") { true.takeIf { portal.delivered() - before >= 32 } }
            portal.delivered() - before
        }.also { portal.close() }
    }

    /** E13: a page asks 16 times for a large file of its package and does not read it. */
    fun files(): JSONObject {
        val portal = opened(HOSTILE[0])
        val report = watched {
            portal.value("window.kept = await Promise.all(Array.from({ length: 16 }, (_, n) => fetch('large.json?' + n))); return kept.filter(({ ok }) => ok).length")
                .also { Thread.sleep(1_000) }
        }
        portal.close()
        settle()
        return report.put("closed", collect())
    }

    /** Has one of the largest values, and a new text of it for every call. */
    private object LargeValues : StorageProvider by MemoryStorage() {
        private val value = ("\"" + "a".repeat(1_048_571) + "가\"").toCharArray()

        override fun get(partition: StoragePartition, key: String): CompletionStage<String?> = CompletableFuture.supplyAsync { String(value) }
    }

    private companion object {
        val HOSTILE = listOf("com.example.kept.a", "com.example.kept.b", "com.example.kept.c")
        const val ORDINARY = "com.example.limits"
        val GRANTED = granting(listOf("storage", "http", "cookies"))
        const val SECONDS = 3
    }
}

private const val MIB = 1024.0 * 1024.0

private fun heap() = Runtime.getRuntime().run { totalMemory() - freeMemory() } / MIB

/** How often the heap of this process was collected so far. */
private fun collections() = Debug.getRuntimeStat("art.gc.gc-count").toLong()

/** All that was ever made in the heap of this process. */
private fun made() = Debug.getRuntimeStat("art.gc.bytes-allocated").toLong() / MIB

/** Anonymous and shared memory of this process. What belongs to files does not grow with what a page sends. */
private fun resident() = File("/proc/self/status").readLines()
    .filter { it.startsWith("RssAnon:") || it.startsWith("RssShmem:") }.sumOf { it.filter(Char::isDigit).toLong() } / 1024.0

/** Looks at the host app all the time, from threads of its own. */
private class Watch(private val harness: Harness) {
    private val start = System.nanoTime()
    private val before = JSONObject().put("heap", heap()).put("resident", resident())
    private val threads = Executors.newCachedThreadPool()
    @Volatile private var isDone = false
    private val madeBefore = made()
    @Volatile private var live = 0.0
    @Volatile private var looked = 0
    @Volatile private var highest = 0.0
    @Volatile private var resident = 0.0
    @Volatile private var delay = 0.0
    private val looks = listOf(
        // What is made while the heap is collected stays until the next time, in use or not. So only what was there before
        // counts, and only after a single collection, because another one frees some of the rest too.
        look(30) {
            val count = collections()
            val made = made()
            Runtime.getRuntime().gc()
            val madeMeanwhile = made() - made
            val left = heap() - madeMeanwhile
            if (collections() == count + 1) {
                live = maxOf(live, left)
                looked += 1
            }
        },
        look(1) { highest = maxOf(highest, heap()) },
        look(20) { resident = maxOf(resident, resident()) },
        look(1) {
            val asked = System.nanoTime()
            harness.onUi { }
            delay = maxOf(delay, (System.nanoTime() - asked) / 1e6)
        },
    )

    private fun look(pause: Long, step: () -> Unit): Future<*> = threads.submit {
        while (!isDone) {
            step()
            Thread.sleep(pause)
        }
    }

    fun stop() {
        isDone = true
        threads.shutdown()
        looks.forEach { it.get() }
    }

    /**
     * The most of the heap that was in use and how often that could be told, the most that it had with what was not
     * collected yet, all that was made in it, the most memory, and how long a task has waited for the UI thread.
     */
    fun report(): JSONObject = JSONObject().put("milliseconds", (System.nanoTime() - start) / 1e6).put("before", before)
        .put("live", live).put("looked", looked).put("highest", highest).put("made", made() - madeBefore)
        .put("resident", resident).put("delay", delay)
}
