package org.moonpool.android.http

import java.io.IOException
import java.nio.CharBuffer
import java.util.concurrent.TimeUnit
import okhttp3.Headers
import okhttp3.HttpUrl
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okio.Buffer
import okio.ForwardingSource
import okio.GzipSource
import okio.Source
import okio.buffer
import org.json.JSONObject

/**
 * One HTTP request of a mini app and its response (SPEC §6.5). The shared kernel has checked the parameters, so
 * only what the service sends is checked here.
 *
 * @param headers of the mini app, with lowercase names
 * @param credentials whether the session's cookies are sent and the response's are kept
 * @param room where the text of the response lies, for at most so many units
 */
internal class ServiceExchange(
    private val url: HttpUrl,
    private val method: String,
    private val headers: Map<String, String>,
    private var body: CharSequence?,
    val credentials: Boolean,
    private val room: (units: Int) -> CharBuffer = CharBuffer::allocate,
) {
    val target = CookieTarget(url.host, url.encodedPath)
    private var cookies = ""
    private var status = 0
    private var received = Headers.headersOf()
    private var content: TextBody? = null

    val receivedCookies get() = received.values("Set-Cookie")

    /** Sends the request with a `Cookie` field of [cookies] and returns once the response's header is there. */
    fun send(client: OkHttpClient, cookies: String): Response {
        this.cookies = cookies
        content = TextBody(body ?: "").takeIf { body != null || method in setOf("POST", "PUT", "PATCH") }
        val request = Request.Builder().url(url).method(method, content).tag(ServiceExchange::class.java, this).build()
        return client.newCall(request).execute()
    }

    /** The result for the mini app. Reads the body, and fails with an IOException if the response breaks a rule. */
    fun read(response: Response): List<CharSequence> {
        if (status !in 200..599) throw IOException("the status is out of range")
        val headers = projectedHeaders()
        val codings = codings()
        // There can be thousands of fields, and the body can take its time.
        received = Headers.headersOf()
        return Outcome.response(status, headers, text(response, codings))
    }

    /**
     * Once the exchange has ended. OkHttp's timer holds on to a request, and so to all of this, until the time is over
     * that it might have taken. The body and the cookies can be long.
     */
    fun forget() {
        body = null
        content?.forget()
        cookies = ""
        received = Headers.headersOf()
    }

    private fun projectedHeaders(): JSONObject {
        val projected = JSONObject()
        for (name in PROJECTED) {
            val values = received.values(name)
            if (name == "location" && values.size > 1) throw IOException("the location is ambiguous")
            if (values.isEmpty() || values.size > 1 && name !in LISTS) continue
            val value = values.joinToString(", ")
            if (value.any { it in "\r\n\u0000" }) throw IOException("a header is malformed")
            projected.put(name, value)
        }
        return projected
    }

    /** How the body is coded. Only one coding can be undone, so nobody needs more than two of all that a service names. */
    private fun codings() = received.values("Content-Encoding").asSequence().flatMap { it.splitToSequence(',') }
        .map { it.trim().lowercase() }.filter { it.isNotEmpty() && it != "identity" }.take(2).toList()

    private fun text(response: Response, codings: List<String>): CharSequence {
        // OkHttp would wait for the body that a wrong header promises. It knows better only after a HEAD.
        if (status == 204 || status == 304) return ""
        // The limit holds before the decoding too: the header of a gzip body could go on for ever.
        val source = Limited(response.body.source()).buffer()
        if (source.exhausted()) return ""
        val content = when (codings) {
            emptyList<String>() -> source
            listOf("gzip") -> Limited(GzipSource(source)).buffer()
            else -> throw IOException("the content coding is unknown")
        }
        // A wrong byte fails, and a byte order mark stays.
        return readText(content, MAX_BODY_BYTES, room)
    }

    /** Fails as soon as there is more than a body may have. */
    private class Limited(source: Source) : ForwardingSource(source) {
        private var left = MAX_BODY_BYTES.toLong()

        override fun read(sink: Buffer, byteCount: Long): Long {
            val count = super.read(sink, byteCount)
            if (count > 0) left -= count
            if (left < 0) throw IOException("the body is too long")
            return count
        }
    }

    /**
     * Keeps the exchange from OkHttp, which would act on some of it: a request with `only-if-cached` is not sent, and
     * the answer to some responses is another request or an exception. So OkHttp sees none of the mini app's headers,
     * and of every response a `200` without headers.
     */
    private object Unseen : Interceptor {
        override fun intercept(chain: Interceptor.Chain): Response {
            val exchange = checkNotNull(chain.request().tag(ServiceExchange::class.java))
            val response = chain.proceed(exchange.complete(chain.request()))
            exchange.status = response.code
            exchange.received = response.headers
            return response.newBuilder().code(200).headers(Headers.headersOf()).build()
        }
    }

    private fun complete(request: Request): Request {
        val complete = request.newBuilder()
        // OkHttp has asked for gzip, which `text` undoes. A part of a coded body could not be decoded.
        if ("range" in headers) complete.removeHeader("Accept-Encoding")
        headers.forEach { (name, value) -> complete.header(name, value) }
        if (cookies.isNotEmpty()) complete.header("Cookie", cookies)
        return complete.build()
    }

    companion object {
        /** Most of what the body of a response may have. Letters that JSON writes with more units can make it less. */
        private const val MAX_BODY_BYTES = 2 * 1024 * 1024

        /** Without progress, and for the whole exchange. */
        private const val STALL_SECONDS = 40L
        private const val TOTAL_SECONDS = 120L

        /** SPEC §6.5: the fields a mini app gets to see, and those of them that may be repeated. */
        private val PROJECTED =
            listOf("cache-control", "content-type", "date", "location", "retry-after", "server", "www-authenticate")
        private val LISTS = setOf("cache-control", "www-authenticate")

        /** The client for exchanges. Each session has its own connections. */
        val CLIENT: OkHttpClient by lazy {
            credentialFreeClient()
                .addNetworkInterceptor(Unseen)
                .connectTimeout(STALL_SECONDS, TimeUnit.SECONDS)
                .readTimeout(STALL_SECONDS, TimeUnit.SECONDS)
                .writeTimeout(STALL_SECONDS, TimeUnit.SECONDS)
                .callTimeout(TOTAL_SECONDS, TimeUnit.SECONDS)
                .build()
        }
    }
}
