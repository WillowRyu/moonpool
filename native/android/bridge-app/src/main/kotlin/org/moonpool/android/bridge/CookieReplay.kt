package org.moonpool.android.bridge

import java.net.URI
import java.time.Instant
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.http.CookieChange
import org.moonpool.android.http.CookieIdentity
import org.moonpool.android.http.CookieJar
import org.moonpool.android.http.CookieTarget
import org.moonpool.android.http.PublicSuffixList
import org.moonpool.android.http.SameSite

/**
 * C04: replays cases of the cookie profile on the library's jar with their own clock. The app runs it on
 * Android, and check_cookies.py on the development machine. Neither knows the expected results.
 */
internal object CookieReplay {
    fun run(publicSuffixes: Lazy<PublicSuffixList>, cases: JSONArray): JSONArray {
        val results = List(cases.length()) { index ->
            val case = cases.getJSONObject(index)
            // Only generated cases have limits of their own, which are small, so that they reach them often.
            val limits = case.optJSONArray("limits")
            val jar = if (limits == null) CookieJar(publicSuffixes) else CookieJar(publicSuffixes, limits.getInt(0), limits.getInt(1))
            val steps = case.getJSONArray("steps")
            val observations = List(steps.length()) { observe(jar, steps.getJSONObject(it)) }
            JSONObject().put("id", case.getString("id")).put("observations", JSONArray(observations))
        }
        return JSONArray(results)
    }

    private fun observe(jar: CookieJar, step: JSONObject): Any {
        val url = URI(step.getString("url"))
        val target = CookieTarget(url.host.removeSurrounding("[", "]"), url.rawPath.ifEmpty { "/" })
        val now = Instant.parse(step.getString("now")).epochSecond
        return when (val op = step.getString("op")) {
            "receive" -> {
                val fields = step.getJSONArray("fields")
                for (cookies in jar.read(List(fields.length(), fields::getString), target, now)) jar.receive(cookies, now)
                JSONObject.NULL
            }
            "header" -> jar.header(target, now)
            "read" -> JSONArray(jar.readable(target, now).map {
                JSONObject().put("name", it.identity.name).put("value", it.value).put("path", it.identity.path)
            })
            "set" -> step.getJSONObject("fields").run {
                val maxAge = if (has("maxAge")) getLong("maxAge") else null
                jar.set(target, getString("name"), getString("value"), optString("path", "/"), maxAge, now) == CookieChange.DONE
            }
            "delete" -> step.getJSONObject("fields").run {
                val identity = CookieIdentity(
                    getString("name"), getString("domain"), getString("path"), getBoolean("hostOnly"),
                )
                jar.delete(identity, now)
            }
            "jar" -> JSONArray(jar.entries().map {
                JSONObject()
                    .put("name", it.identity.name).put("value", it.value)
                    .put("domain", it.identity.domain).put("path", it.identity.path)
                    .put("hostOnly", it.identity.hostOnly).put("httpOnly", it.httpOnly).put("secure", it.secure)
                    .put("expiresAt", it.expiresAt?.let { at -> Instant.ofEpochSecond(at).toString() } ?: JSONObject.NULL)
                    .put("sameSite", when (it.sameSite) {
                        SameSite.DEFAULT -> "default"
                        SameSite.STRICT -> "Strict"
                        SameSite.LAX -> "Lax"
                        SameSite.NONE -> "None"
                    })
            })
            "count" -> jar.entries().size
            else -> error("unknown step $op")
        }
    }
}
