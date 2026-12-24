package org.moonpool.android.http

import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import org.json.JSONArray
import org.json.JSONObject

/** The HTTPS origins that the trusted registration approves for one mini app (SPEC §8.6 and §8.7). */
class ServiceOrigins private constructor(private val approved: Set<HttpUrl>) {
    /** Compares scheme, host and port. */
    internal operator fun contains(url: HttpUrl) = url.resolve("/") in approved

    companion object {
        /**
         * Takes origins such as `https://api.example.com`, and only in their canonical spelling, so that what is
         * registered is what is compared. Null if one of them is anything else.
         */
        fun of(registered: List<String>): ServiceOrigins? {
            val approved = registered.map { text ->
                text.takeIf(ORIGIN::matches)?.toHttpUrlOrNull()?.takeIf { it.toString() == "$text/" } ?: return null
            }
            return ServiceOrigins(approved.toSet())
        }

        /** The kernel lets no other characters through, for example no `*`. */
        private val ORIGIN = Regex("https://[a-z0-9.:\\[\\]-]+")
    }
}

/**
 * The methods `http.*` and `cookies.*` of one Portal (SPEC §6.5). The shared kernel has checked the grant and the
 * parameters before a call gets here, and it checks each outcome on the way back.
 */
class NativeServices(private val session: NativeSession, private val origins: ServiceOrigins) {
    /**
     * Starts one call and never waits, except for the short work of another call on the same cookies.
     * [isCurrent] says on any thread whether the document that made the call is still there.
     */
    fun start(method: String, params: String, isCurrent: () -> Boolean): CompletionStage<String> {
        val call = JSONObject(params)
        if (method == "http.resetSession") return answered(session.reset())
        // One parser reads the URL for the approval, the request and the cookies.
        val url = call.getString("url").takeIf(::hasShortAuthority)?.toHttpUrlOrNull()
            ?: return answered(Outcome.INVALID_PARAMS)
        if (url !in origins) return answered(Outcome.DENIED)
        val target = CookieTarget(url.host, url.encodedPath)
        return when (method) {
            "http.request" -> session.start(exchange(url, call), isCurrent)
            "cookies.get" -> answered(session.onCookies { jar, now -> readable(jar, target, now) })
            "cookies.set" -> answered(session.onCookies { jar, now -> set(jar, target, call, now) })
            "cookies.delete" -> answered(session.onCookies { jar, now -> delete(jar, target, call, now) })
            else -> throw IllegalArgumentException("unknown service method")
        }
    }

    private fun answered(outcome: String) = CompletableFuture.completedFuture(outcome)

    /** OkHttp reads an international name of a million characters for many seconds, only to refuse it. */
    private fun hasShortAuthority(url: String) =
        url.drop("https://".length).substringBefore('/').substringBefore('?').length <= MAX_AUTHORITY

    private fun exchange(url: HttpUrl, call: JSONObject) = ServiceExchange(
        url,
        call.getString("method"),
        call.optJSONObject("headers")?.let { headers -> headers.keys().asSequence().associateWith(headers::getString) }.orEmpty(),
        if (call.has("body")) call.getString("body") else null,
        credentials = call.getString("credentials") == "include",
    )

    private fun readable(jar: CookieJar, target: CookieTarget, now: Long): String {
        val cookies = jar.readable(target, now).map { (identity, value) ->
            JSONObject().put("name", identity.name).put("value", value)
                .put("domain", identity.domain).put("path", identity.path).put("hostOnly", identity.hostOnly)
        }
        return Outcome.result(JSONObject().put("cookies", JSONArray(cookies)))
    }

    private fun set(jar: CookieJar, target: CookieTarget, call: JSONObject, now: Long): String {
        val maxAge = if (call.has("maxAge")) call.getLong("maxAge") else null
        val stored = jar.set(target, call.getString("name"), call.getString("value"), call.getString("path"), maxAge, now)
        return if (stored) Outcome.DONE else Outcome.DENIED
    }

    private fun delete(jar: CookieJar, target: CookieTarget, call: JSONObject, now: Long): String {
        val identity = CookieIdentity(
            call.getString("name"), call.getString("domain"), call.getString("path"), call.getBoolean("hostOnly"),
        )
        return when {
            // SPEC §6.5: the URL's scope bounds what may be named.
            !target.matches(identity) -> Outcome.INVALID_PARAMS
            jar.delete(identity, now) -> Outcome.DONE
            else -> Outcome.DENIED
        }
    }

    private companion object {
        /** A name of 253 characters and a port. */
        const val MAX_AUTHORITY = 259
    }
}
