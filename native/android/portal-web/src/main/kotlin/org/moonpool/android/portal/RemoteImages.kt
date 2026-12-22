package org.moonpool.android.portal

import java.io.IOException
import java.io.InputStream
import java.net.Proxy
import java.net.ProxySelector
import java.net.SocketAddress
import java.net.URI
import java.security.KeyStore
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager
import okhttp3.Authenticator
import okhttp3.Call
import okhttp3.ConnectionPool
import okhttp3.ConnectionSpec
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response

/**
 * One remote image a mini app may load (SPEC §8.5).
 *
 * @param path the fixed path on the app's origin, without a leading slash. Only
 *   unreserved ASCII characters, so it has exactly one spelling.
 * @param target the canonical `https` URL the host fetches, with no user info
 *   or fragment. The mini app never learns it.
 * @param type the media type the image is delivered as, one of
 *   [RemoteImageRegistration.TYPES]. The upstream response must have it too.
 */
class RemoteImage(val path: String, val target: String, val type: String)

/**
 * Trusted registration of one app's remote images. The mini app can read the
 * bytes, so register only images it may see.
 *
 * @param redirectTargets further `https` URLs an image request may be
 *   redirected to. They have no query, because a redirect's query is not checked.
 */
class RemoteImageRegistration(
    val images: List<RemoteImage> = emptyList(),
    val redirectTargets: List<String> = emptyList(),
) {
    companion object {
        /** Raster types only: an SVG document at the app's origin could run script. */
        val TYPES: Set<String> = setOf("image/png", "image/jpeg", "image/gif", "image/webp", "image/avif")
    }
}

/** Why a remote image failed. The mini app sees only a 502 or a body that breaks off. */
class RemoteImageException internal constructor(val reason: Reason, cause: Throwable? = null) :
    IOException("remote image failed: $reason", cause) {
    enum class Reason {
        /** A redirect without a usable target, or to one this app has not registered. */
        TARGET_REFUSED,
        TOO_MANY_REDIRECTS,

        /** Neither 200 nor a redirect that is followed. */
        STATUS,
        MEDIA_TYPE,
        TOO_LARGE,

        /** No complete response: proxy, connection, TLS, a time limit, or a body cut short. */
        NETWORK,

        /** The Portal ended. */
        ENDED,
    }
}

/**
 * SPEC §8.5: the image routes of one Portal's loader. Every request, first or
 * redirected, is sent by [open], which checks its URL first.
 */
internal class RemoteImages private constructor(
    private val routes: Map<String, Route>,
    private val targets: Set<Target>,
) {
    class Route(val type: String, val target: HttpUrl)

    /** What SPEC §8.5 compares on each hop; the scheme is always `https`. */
    private data class Target(val host: String, val port: Int, val encodedPath: String)

    private val calls = HashSet<Call>()
    private var ended = false

    val paths: Set<String> get() = routes.keys

    /** The route whose registered path is exactly [encodedPath], or null. */
    fun route(encodedPath: String?): Route? = encodedPath?.let { if (it.startsWith("/")) routes[it.substring(1)] else null }

    /**
     * Follows registered redirects to the image, checks its response and returns
     * its unread body. Blocks until the response headers arrive. Both this and
     * the body fail only with [RemoteImageException].
     */
    fun open(route: Route): InputStream {
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(TOTAL_SECONDS)
        var url = route.target
        repeat(MAX_REQUESTS) {
            if (!approved(url)) throw RemoteImageException(RemoteImageException.Reason.TARGET_REFUSED)
            val call = begin(url, route.type, deadline)
            val response = guarded(call) { call.execute() }
            if (response.code !in REDIRECTS) {
                return guarded(call, response) {
                    checkImage(response, route.type)
                    Body(call, response)
                }
            }
            url = guarded(call, response) { redirectTarget(url, response) }
            response.close()
            finish(call)
        }
        throw RemoteImageException(RemoteImageException.Reason.TOO_MANY_REDIRECTS)
    }

    /** Cancels every request and refuses new ones, for good. Safe on any thread. */
    fun end() {
        val cancelled = synchronized(calls) {
            ended = true
            calls.toList()
        }
        cancelled.forEach { it.cancel() }
    }

    private fun approved(url: HttpUrl) = isPlainHttps(url) && target(url) in targets

    /** The length limit comes first, because resolving a very long international host name takes seconds. */
    private fun redirectTarget(url: HttpUrl, response: Response): HttpUrl =
        response.header("Location")?.takeIf { it.length <= MAX_LOCATION }?.let(url::resolve)
            ?: throw RemoteImageException(RemoteImageException.Reason.TARGET_REFUSED)

    /** One call sends exactly one request. [deadline] covers the image, its redirects included. */
    private fun begin(url: HttpUrl, type: String, deadline: Long): Call {
        val request = Request.Builder().url(url).header("Accept", type).header("Accept-Encoding", "identity").build()
        val call = CLIENT.newCall(request)
        call.timeout().deadlineNanoTime(deadline)
        synchronized(calls) {
            if (ended) throw RemoteImageException(RemoteImageException.Reason.ENDED)
            calls.add(call)
        }
        return call
    }

    private fun finish(call: Call) {
        synchronized(calls) { calls.remove(call) }
    }

    private fun checkImage(response: Response, type: String) {
        if (response.code != 200) throw RemoteImageException(RemoteImageException.Reason.STATUS)
        val received = response.body.contentType()?.let { "${it.type}/${it.subtype}" }
        if (received != type) throw RemoteImageException(RemoteImageException.Reason.MEDIA_TYPE)
        if (response.body.contentLength() > MAX_BYTES) throw RemoteImageException(RemoteImageException.Reason.TOO_LARGE)
    }

    /**
     * Runs one step of [call] and ends the call if it fails. A RuntimeException
     * counts as a failure too, for example a SecurityException without the
     * INTERNET permission, because WebView handles only an IOException.
     */
    private inline fun <T> guarded(call: Call, response: Response? = null, step: () -> T): T = try {
        step()
    } catch (failure: IOException) {
        throw abandon(call, response, failure)
    } catch (failure: RuntimeException) {
        throw abandon(call, response, failure)
    }

    private fun abandon(call: Call, response: Response?, cause: Exception): RemoteImageException {
        discard(call, response)
        if (synchronized(calls) { ended }) return RemoteImageException(RemoteImageException.Reason.ENDED, cause)
        return cause as? RemoteImageException ?: RemoteImageException(RemoteImageException.Reason.NETWORK, cause)
    }

    /** Cancels first, so that closing does not wait for the rest of a body. */
    private fun discard(call: Call, response: Response?) {
        call.cancel()
        response?.close()
        finish(call)
    }

    /** An image body that fails past [MAX_BYTES] and on any incomplete response. */
    private inner class Body(private val call: Call, private val response: Response) : InputStream() {
        private val source = response.body.byteStream()
        private var received = 0L

        override fun read(): Int {
            val one = ByteArray(1)
            return if (read(one, 0, 1) == -1) -1 else one[0].toInt() and 0xff
        }

        override fun read(buffer: ByteArray, offset: Int, length: Int): Int = guarded(call, response) {
            val count = source.read(buffer, offset, length)
            if (count == -1) finish(call) else received += count
            if (received > MAX_BYTES) throw RemoteImageException(RemoteImageException.Reason.TOO_LARGE)
            count
        }

        override fun close() = discard(call, response)
    }

    companion object {
        const val MAX_REQUESTS = 5
        const val MAX_BYTES = 10L * 1024 * 1024
        private const val MAX_LOCATION = 8 * 1024

        /** Without progress, and for the whole image. */
        private const val STALL_SECONDS = 10L
        private const val TOTAL_SECONDS = 30L

        private val REDIRECTS = setOf(301, 302, 303, 307, 308)
        private val SEGMENT = Regex("[A-Za-z0-9._~-]+")

        /**
         * SPEC §8.5: the dedicated image client. It takes no credentials from
         * the host process and sends nothing that [open] did not check: no
         * redirect, retry or cookie of its own.
         */
        private val CLIENT: OkHttpClient by lazy {
            val trust = platformTrust()
            // Without an explicit key manager list, the platform would answer a
            // server's certificate request from the process-wide key store.
            val tls = SSLContext.getInstance("TLS").apply { init(emptyArray(), arrayOf(trust), null) }
            OkHttpClient.Builder()
                .followRedirects(false)
                .followSslRedirects(false)
                .retryOnConnectionFailure(false)
                // OkHttp repeats a 503 that carries `Retry-After: 0`.
                .addNetworkInterceptor { it.proceed(it.request()).newBuilder().removeHeader("Retry-After").build() }
                // Over HTTP/2 it also repeats a 421.
                .protocols(listOf(Protocol.HTTP_1_1))
                .cookieJar(CookieJar.NO_COOKIES)
                .authenticator(Authenticator.NONE)
                .proxyAuthenticator(Authenticator.NONE)
                .proxySelector(WithoutSocks)
                .cache(null)
                .sslSocketFactory(tls.socketFactory, trust)
                .connectionSpecs(listOf(ConnectionSpec.MODERN_TLS))
                // A connection the server has closed fails its next request, so
                // drop idle ones before servers usually do.
                .connectionPool(ConnectionPool(5, 2, TimeUnit.SECONDS))
                .connectTimeout(STALL_SECONDS, TimeUnit.SECONDS)
                .readTimeout(STALL_SECONDS, TimeUnit.SECONDS)
                .writeTimeout(STALL_SECONDS, TimeUnit.SECONDS)
                .build()
        }

        private fun platformTrust(): X509TrustManager =
            TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).run {
                init(null as KeyStore?)
                trustManagers.single() as X509TrustManager
            }

        /**
         * The device's proxies except SOCKS ones. Java answers a SOCKS proxy's
         * password request from the process-wide `Authenticator`, and a socket
         * cannot opt out. With only SOCKS proxies the image fails, because an
         * empty list would tell OkHttp to go around them.
         */
        private object WithoutSocks : ProxySelector() {
            override fun select(uri: URI): List<Proxy> {
                val offered = getDefault()?.select(uri).orEmpty()
                val usable = offered.filter { it.type() != Proxy.Type.SOCKS }
                check(usable.isNotEmpty() || offered.isEmpty()) { "only SOCKS proxies" }
                return usable
            }

            override fun connectFailed(uri: URI, address: SocketAddress, failure: IOException) {
                getDefault()?.connectFailed(uri, address, failure)
            }
        }

        /** The routes of [registration], or null if any entry is malformed or repeats a path. */
        fun of(registration: RemoteImageRegistration): RemoteImages? {
            val routes = LinkedHashMap<String, Route>()
            for (image in registration.images) {
                val target = registeredTarget(image.target)
                if (target == null || !isValidPath(image.path) || image.type !in RemoteImageRegistration.TYPES) return null
                if (routes.put(image.path, Route(image.type, target)) != null) return null
            }
            val redirects = registration.redirectTargets.map { text ->
                registeredTarget(text)?.takeIf { it.encodedQuery == null } ?: return null
            }
            return RemoteImages(routes, (routes.values.map { it.target } + redirects).map(::target).toSet())
        }

        private fun isValidPath(path: String) =
            path.split('/').all { SEGMENT.matches(it) && it != "." && it != ".." }

        /** Accepts only the canonical spelling, so what is registered is what is compared and sent. */
        private fun registeredTarget(text: String): HttpUrl? =
            text.toHttpUrlOrNull()?.takeIf { it.toString() == text && isPlainHttps(it) && it.encodedFragment == null }

        private fun isPlainHttps(url: HttpUrl) =
            url.isHttps && url.encodedUsername.isEmpty() && url.encodedPassword.isEmpty()

        private fun target(url: HttpUrl) = Target(url.host, url.port, url.encodedPath)
    }
}
