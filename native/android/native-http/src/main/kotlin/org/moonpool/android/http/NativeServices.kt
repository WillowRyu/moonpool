package org.moonpool.android.http

import java.nio.CharBuffer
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
 * One call of a mini app. Whoever takes it decides when its work begins, because only a few run at a time (SPEC §4.8.1).
 *
 * @param outcome how it ends, for the kernel: JSON text, and behind it the body of a response. That can be known before
 *   the work begins: a call is refused, or a reset ends a request that waits. Cancel it if the document ends before the
 *   call has begun.
 * @param begin starts the work, once at most. The stage completes when nothing of it goes on any more, which can be
 *   later than the [outcome].
 */
class ServiceCall internal constructor(val outcome: CompletableFuture<List<CharSequence>>, val begin: () -> CompletionStage<*>) {
    internal companion object {
        val NOTHING_LEFT: CompletableFuture<Void> = CompletableFuture.completedFuture(null)

        fun answered(outcome: List<CharSequence>) = ServiceCall(CompletableFuture.completedFuture(outcome)) { NOTHING_LEFT }
    }
}

/**
 * The methods `http.*` and `cookies.*` of one Portal (SPEC §6.5). The shared kernel has checked the grant and the
 * parameters before a call gets here, and it checks each outcome on the way back.
 *
 * @param room where the text of a response lies until the kernel gets it. It is asked for at most so many units, and the
 *   text can have fewer.
 */
class NativeServices(
    private val session: NativeSession,
    private val origins: ServiceOrigins,
    private val room: (units: Int) -> CharBuffer = CharBuffer::allocate,
) {
    /**
     * Checks one call. Neither this nor the beginning of its work waits, except for the short work of another call on
     * the same cookies. The [body] of a request is not in [params], which are JSON text. [isCurrent] says on any thread
     * whether the document that made the call is still there.
     */
    fun take(method: String, params: String, body: CharSequence?, isCurrent: () -> Boolean): ServiceCall {
        val call = JSONObject(params)
        if (method == "http.resetSession") return session.reset()
        // One parser reads the URL for the approval, the request and the cookies.
        val url = call.getString("url").toHttpUrlOrNull() ?: return ServiceCall.answered(Outcome.INVALID_PARAMS)
        if (url !in origins) return ServiceCall.answered(Outcome.DENIED)
        val target = CookieTarget(url.host, url.encodedPath)
        return when (method) {
            "http.request" -> session.request(exchange(url, call, body), isCurrent)
            "cookies.get" -> session.onCookies { jar, now -> readable(jar, target, now) }
            "cookies.set" -> session.onCookies { jar, now -> set(jar, target, call, now) }
            "cookies.delete" -> session.onCookies { jar, now -> delete(jar, target, call, now) }
            else -> throw IllegalArgumentException("unknown service method")
        }
    }

    private fun exchange(url: HttpUrl, call: JSONObject, body: CharSequence?) = ServiceExchange(
        url,
        call.getString("method"),
        call.optJSONObject("headers")?.let { headers -> headers.keys().asSequence().associateWith(headers::getString) }.orEmpty(),
        body,
        credentials = call.getString("credentials") == "include",
        room,
    )

    private fun readable(jar: CookieJar, target: CookieTarget, now: Long): List<CharSequence> {
        val cookies = jar.readable(target, now).map { (identity, value) ->
            JSONObject().put("name", identity.name).put("value", value)
                .put("domain", identity.domain).put("path", identity.path).put("hostOnly", identity.hostOnly)
        }
        return Outcome.result(JSONObject().put("cookies", JSONArray(cookies)))
    }

    private fun set(jar: CookieJar, target: CookieTarget, call: JSONObject, now: Long): List<CharSequence> {
        val maxAge = if (call.has("maxAge")) call.getLong("maxAge") else null
        return when (jar.set(target, call.getString("name"), call.getString("value"), call.getString("path"), maxAge, now)) {
            CookieChange.DONE -> Outcome.DONE
            CookieChange.PROTECTED -> Outcome.DENIED
            CookieChange.FULL -> Outcome.STORAGE_FULL
        }
    }

    private fun delete(jar: CookieJar, target: CookieTarget, call: JSONObject, now: Long): List<CharSequence> {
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
}
