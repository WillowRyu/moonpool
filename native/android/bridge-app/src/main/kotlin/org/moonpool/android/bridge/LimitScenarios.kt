package org.moonpool.android.bridge

import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.guest.GuestChannel
import org.moonpool.android.host.MoonpoolHostEngine

/**
 * P13: what a mini app can leave with its host (SPEC §4.8.1). Its page goes around the client, which would refuse most
 * of this before it is sent.
 */
internal class LimitScenarios(harness: Harness, engine: MoonpoolHostEngine, hook: String) :
    PortalScenarios(harness, engine, hook) {

    /** Waits until the host has looked at [count] texts of the page. */
    private fun Opened.awaitDelivered(count: Int) = poll("$count texts") {
        harness.onUi { true.takeIf { bridged.observations().channel[GuestChannel.Outcome.DELIVERED] == count } }
    }

    /** Texts of exactly the longest length and objects with the most members, and a little more of each. */
    fun lengths(): JSONObject {
        val host = WatchedHost()
        val around = """{"jsonrpc":"2.0","id":15,"result":{"value":""},"documentGeneration":"1"}""".length
        host.memory[APP, "longest"] = "\"${"x".repeat(LONGEST - around)}\""
        host.memory[APP, "longer"] = "\"${"x".repeat(LONGEST - around + 1)}\""
        val portal = connected(APP, GRANTED, host.providers)
        portal.page.run(
            """
            $CLIENT
            await client.initialize();
            $RAW
            post(11, 'portal.ping', undefined, $LONGEST);
            post(12, 'portal.ping', undefined, $LONGEST + 1);
            const members = (count) => Object.fromEntries(Array.from({ length: count }, (_, index) => ['m' + index, index]));
            post(13, 'storage.set', { key: 'members', value: members(4096) });
            post(14, 'storage.set', { key: 'members', value: members(4097) });
            post(15, 'storage.get', { key: 'longest' });
            post(16, 'storage.get', { key: 'longer' });
            __t40.raw.postMessage('x'.repeat($LONGEST + 1));
            // The kernel answers the first of these itself, and that must not count for the one behind it.
            post(17, 'storage.get', { key: 'k'.repeat(524_288) });
            post(18, 'storage.get', { key: 'next' });
            """,
        )
        portal.page.received(8)
        settle()
        val answers = portal.page.read(
            """Object.fromEntries(__t40.log.slice(2).map((text) => {
              const { id, result, error } = JSON.parse(text);
              return [id, { length: text.length, ...(text.length < 1000 ? { result, error } : {}) }];
            }))""",
        )
        val heard = JSONArray(host.calls.map { JSONArray(it.take(3)) })
        return JSONObject().put("answers", answers).put("heard", heard).put("observed", portal.observe()).also { portal.close() }
    }

    /** 1,200 short calls. Those that wait end with their document, and the six that run go on and keep their places. */
    fun calls(): JSONObject {
        val host = WatchedHost().apply { holding = true }
        val portal = connected(APP, GRANTED, host.providers)
        val post = "$RAW const ask = (first, last) => { for (let n = first; n <= last; n += 1) post(100 + n, 'storage.get', { key: String(n) }); };"
        portal.page.run("$CLIENT await client.initialize(); $post ask(1, 6)")
        host.awaitCalls(6)
        portal.page.run("$post ask(7, 1200)")
        portal.awaitDelivered(1 + 1200)
        settle()
        val full = portal.observe()
        portal.page.leave("location.reload()")
        val name = portal.page.start("$CLIENT await client.initialize(); return attempt('storage.get', { key: 'next' })")
        portal.page.received(2)
        settle()
        val waits = JSONObject().put("outcome", portal.page.outcome(name) ?: "pending").put("heard", host.calls.size)
        host.release()
        val next = poll("the answer") { portal.page.outcome(name) }
        settle()
        return portal.report(host).put("full", full).put("waits", waits).put("next", next)
    }

    /** The same by length: one of the longest calls takes all the places, and what waits behind it has exactly the most units. */
    fun units(): JSONObject {
        val host = WatchedHost().apply { holding = true }
        val portal = connected(APP, GRANTED, host.providers)
        val post = "$RAW const ask = (n, length) => post(100 + n, 'storage.get', { key: String(n) }, length);"
        portal.page.run("$CLIENT await client.initialize(); $post ask(1, $LONGEST)")
        host.awaitCalls(1)
        portal.page.run("$post ask(2, $LONGEST); ask(3, $LONGEST); ask(4, ${9_437_184 - 2 * LONGEST}); ask(5, 0)")
        portal.awaitDelivered(1 + 5)
        settle()
        val full = portal.observe()
        val running = host.calls.size
        host.release()
        portal.page.received(2 + 4)
        settle()
        return portal.report(host).put("full", full).put("running", running)
    }

    /**
     * `http.request` has six places of its own, and the app six requests. The service takes each connection and then
     * keeps silent, so a request ends when this closes its connection.
     */
    fun requests(): JSONObject = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1")).use { service ->
        val connections = CopyOnWriteArrayList<Socket>()
        thread { runCatching { while (true) connections += service.accept() } }
        val origin = "https://127.0.0.1:${service.localPort}"
        val app = registration(APP, services = listOf(origin))
        val host = WatchedHost()
        fun opened() = open(ready(app, GRANTED, host.providers)).also { it.page.awaitDocument() }
        val request = "attempt('http.request', { url: '$origin/' })"
        val ten = "$CLIENT await client.initialize(); return Promise.all(Array.from({ length: 10 }, () => $request))"

        val one = opened()
        val two = opened()
        val first = one.page.start(ten)
        poll("six connections") { connections.size.takeIf { it == 6 } }
        val second = two.page.start(ten)
        settle()
        val counts = JSONObject().put("running", connections.size)
        val report = JSONObject().put("meanwhile", one.page.run("$CLIENT return attempt('storage.get', { key: 'k' })"))
        // Those that run may be what ends the session at the service, so they go on. Nobody gets their place before their end.
        report.put("reset", one.page.run("$CLIENT return attempt('http.resetSession')"))
            .put("one", poll("the answers") { one.page.outcome(first) }).put("two", poll("the answers") { two.page.outcome(second) })
        val next = one.page.start("$CLIENT return $request")
        settle()
        counts.put("after the reset", connections.size)
        connections.forEach(Socket::close)
        poll("the next request") { connections.size.takeIf { it == 7 } }
        connections.last().close()
        report.put("next", poll("the end of the next request") { one.page.outcome(next) })
        settle()
        counts.put("in all", connections.size)
        report.put("connections", counts).put("observed", JSONArray(listOf(one, two).map { it.observe() }))
        one.close()
        two.close()
        report
    }

    private companion object {
        const val APP = "com.example.limits"
        const val LONGEST = 4_194_304
        val GRANTED = granting(listOf("storage", "http"))

        /** Page code: a request of at least [length] units, past the client. White space around a text belongs to it. */
        const val RAW = "const post = (id, method, params, length = 0) => __t40.raw.postMessage(" +
            "JSON.stringify({ jsonrpc: '2.0', id, method, params, documentGeneration: '1' }).padEnd(length));"
    }
}
