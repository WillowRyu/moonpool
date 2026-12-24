package org.moonpool.android.bridge

import java.io.IOException
import java.net.InetSocketAddress
import java.net.Proxy
import java.net.ProxySelector
import java.net.SocketAddress
import java.net.URI
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.http.CookieJar

/** Puts places for the names in braces, for example an origin for `main`. */
internal fun Map<String, String>.fill(text: String) =
    entries.fold(text) { filled, (name, place) -> filled.replace("{$name}", place) }

/** What empties a jar in the Portals whose clear fails. It fails only once, and that has to be enough. */
internal fun failingOnce(): (CookieJar) -> Unit {
    var failed = false
    return { jar ->
        if (!failed) {
            failed = true
            error("injected")
        }
        jar.clear()
    }
}

/** The only proxy for a request is a SOCKS one, and nobody listens there. A plain socket gets none. */
private object OnlySocks : ProxySelector() {
    private val socks = Proxy(Proxy.Type.SOCKS, InetSocketAddress("127.0.0.1", 9))

    override fun select(uri: URI) = listOf(if (uri.scheme == "https") socks else Proxy.NO_PROXY)

    override fun connectFailed(uri: URI, address: SocketAddress, failure: IOException) = Unit
}

/** Where the service cases run: in pages of this app, or on the development machine without any. */
internal interface ServiceBench {
    /** Opens a Portal as the case file describes it. */
    fun open(name: String, described: JSONObject)

    fun close(name: String)

    /** Replaces the document of a Portal. */
    fun reload(name: String)

    /** Starts a call. The result reads its outcome, which is null until the call has ended. */
    fun call(name: String, method: String, params: JSONObject): () -> JSONObject?

    /** Asks the control listener of the fixture, and returns once it has answered. */
    fun control(path: String)
}

/**
 * Does what the cases of `t42-services.json` say, step by step, and reports what came of each step. It does not
 * know what should: verify_t42_services.py compares the report, and what the service received, with the file.
 * Cases whose requests somebody else makes are left out.
 */
internal class ServiceCases(private val file: JSONObject, private val places: Map<String, String>, private val bench: ServiceBench) {
    private val device = ProxySelector.getDefault()

    fun run(): JSONObject {
        STANDING.forEach(::open)
        val outcomes = JSONObject()
        for (case in file.getJSONArray("cases").objects().filterNot { it.has("by") }) {
            // The first case sees what an earlier process has left. Every other one begins without cookies.
            if (outcomes.length() > 0) {
                for (name in listOf("A1", "B")) await(bench.call(name, "http.resetSession", JSONObject()))
            }
            outcomes.put(case.getString("id"), run(case))
        }
        STANDING.forEach(bench::close)
        return outcomes
    }

    private fun run(case: JSONObject): JSONArray {
        val later = HashMap<String, () -> JSONObject?>()
        return JSONArray(case.getJSONArray("steps").objects().map { perform(case.getString("id"), it, later) ?: JSONObject.NULL })
    }

    /** The outcome of the call that the step makes or waits for, if it does. */
    private fun perform(case: String, step: JSONObject, later: HashMap<String, () -> JSONObject?>): JSONObject? {
        when {
            step.has("open") -> open(step.getString("open"))
            step.has("close") -> bench.close(step.getString("close"))
            step.has("reload") -> bench.reload(step.getString("reload"))
            step.has("wait") -> Thread.sleep(step.getLong("wait"))
            step.has("proxies") -> ProxySelector.setDefault(if (step.getString("proxies") == "socks") OnlySocks else device)
            step.has("held") -> bench.control("/held?case=$case&step=${step.getString("held")}")
            step.has("release") -> bench.control("/release?case=$case&step=${step.getString("release")}")
            step.has("answered") -> return await(later.getValue(step.getString("answered")))
            step.has("later") -> later[step.getString("request")] = start(case, step)
            step.has("until") -> return poll("${step.getString("until")} in $case") {
                await(start(case, step)).takeIf { step.getString("until") in it.toString() }
            }
            else -> return await(start(case, step))
        }
        return null
    }

    private fun open(name: String) {
        val described = JSONObject(file.getJSONObject("portals").getJSONObject(name).toString())
        bench.open(name, described.put("services", JSONArray(described.getJSONArray("services").strings().map(places::fill))))
    }

    private fun start(case: String, step: JSONObject): () -> JSONObject? {
        val params = JSONObject(step.optJSONObject("params")?.toString() ?: "{}")
        val method = step.optString("call").ifEmpty { "http.request" }
        if (method != "http.resetSession" && !params.has("url")) {
            val url = places.fill(step.optString("url").ifEmpty { "{main}/s" })
            params.put("url", if (step.has("request")) "$url?case=$case&step=${step.getString("request")}" else url)
        }
        step.optJSONObject("size")?.let { enlarge(params, it) }
        return bench.call(step.getString("in"), method, params)
    }

    /** Gives the URL its length and the header fields their size, for the cases that try the limits. */
    private fun enlarge(params: JSONObject, size: JSONObject) {
        if (size.has("url")) params.put("url", "${params.getString("url")}&".padEnd(size.getInt("url"), 'a'))
        // One field counts 32 octets besides its text.
        if (size.has("headers")) params.put("headers", JSONObject().put("x", "a".repeat(size.getInt("headers") - 33)))
    }

    private fun await(outcome: () -> JSONObject?) = poll("the end of a call", outcome)

    private companion object {
        /** The Portals that stay open. Cases open and close the others. */
        val STANDING = listOf("A1", "A2", "B")
    }
}

private fun JSONArray.objects() = List(length()) { getJSONObject(it) }
