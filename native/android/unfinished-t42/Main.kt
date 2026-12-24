package org.moonpool.android.bridge

import java.io.File
import java.net.URI
import java.security.MessageDigest
import java.util.concurrent.CompletableFuture
import javax.net.ssl.HttpsURLConnection
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.http.*

internal fun JSONArray.strings() = List(length()) { getString(it) }

internal fun <T : Any> poll(what: String, read: () -> T?): T {
    val deadline = System.nanoTime() + (System.getProperty("limit") ?: "60").toLong() * 1_000_000_000
    while (System.nanoTime() < deadline) {
        read()?.let { return it }
        Thread.sleep(2)
    }
    error("no $what")
}

private class DesktopBench(private val sessions: NativeSessions, private val failing: NativeSessions, private val places: Map<String, String>) : ServiceBench {
    private class Open(val scopes: List<String>, val services: NativeServices) { @Volatile var document = 1 }
    private val portals = HashMap<String, Open>()

    private var last = System.nanoTime(); private var steps = 0
    fun timed(what: String) { val now = System.nanoTime(); if (now - last > 300_000_000) println("${(now - last) / 1_000_000} ms before $what"); last = now }
    override fun open(name: String, described: JSONObject) {
        val origins = checkNotNull(ServiceOrigins.of(described.getJSONArray("services").strings())) { "origins of $name" }
        portals[name] = Open(described.getJSONArray("scopes").strings(), NativeServices((if (described.optString("sessions") == "clear fails") failing else sessions).of(described.getString("app")), origins))
    }
    override fun close(name: String) { portals.remove(name)!!.document = 0 }
    override fun reload(name: String) { portals.getValue(name).document += 1 }

    override fun call(name: String, method: String, params: JSONObject): () -> JSONObject? {
        timed("$name $method ${params.optString("url").substringAfter("?")}")
        val portal = portals.getValue(name)
        val prepared = JSONObject(params.toString())
        if (method == "http.request") {
            if (!prepared.has("method")) prepared.put("method", "GET")
            if (!prepared.has("credentials")) prepared.put("credentials", "include")
            prepared.optJSONObject("headers")?.let { headers ->
                val lower = JSONObject()
                headers.keys().forEach { lower.put(it.lowercase(), headers.getString(it).trim(' ', '\t')) }
                prepared.put("headers", lower)
            }
        }
        if (method == "cookies.set" && !prepared.has("path")) prepared.put("path", "/")
        val document = portal.document
        val answer = try { portal.services.start(method, prepared.toString()) { portal.document == document }.toCompletableFuture() }
            catch (failure: Exception) { failure.printStackTrace(); CompletableFuture.failedFuture<String>(failure) }
        return {
            if (!answer.isDone) null else try { shown(JSONObject(answer.get())) }
            catch (failure: Exception) { failure.printStackTrace(); JSONObject().put("kind", "failed") }
        }
    }

    private fun shown(outcome: JSONObject): JSONObject {
        val result = outcome.optJSONObject("result") ?: return outcome
        val text = result.optString("bodyText")
        if (text.length > 1000) {
            val bytes = ByteArray(2 * text.length) { (text[it / 2].code shr 8 * (it % 2)).toByte() }
            val sha = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
            result.put("bodyText", JSONObject().put("length", text.length).put("sha256", sha))
        }
        return JSONObject().put("value", result)
    }

    override fun control(path: String) {
        val connection = URI(places.getValue("control") + path).toURL().openConnection() as HttpsURLConnection
        check(connection.responseCode == 200) { "the fixture did not see $path" }
        connection.inputStream.close()
    }
}

fun main(arguments: Array<String>) {
    val input = JSONObject(File(arguments[0]).readText())
    val places = input.getJSONObject("places").let { p -> p.keys().asSequence().associateWith(p::getString) }
    val list = lazy { PublicSuffixList.of(File(arguments[1]).readBytes()) }
    val sessions = NativeSessions(list)
    val failing = NativeSessions(list, clear = failingOnce())
    val outcomes = ServiceCases(input.getJSONObject("file"), places, DesktopBench(sessions, failing, places)).run()
    File(arguments[2]).writeText(outcomes.toString())
}
