package org.moonpool.android.http

import java.io.IOException
import java.io.UncheckedIOException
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
import okhttp3.ConnectionPool
import okhttp3.ConnectionSpec
import okhttp3.OkHttpClient
import okhttp3.Protocol

/**
 * What the clients for mini apps have in common (SPEC §8.5 and §8.7). A client takes no credentials from the host
 * process: no cookies, no client certificate and no password for a proxy. It follows no redirect and has no cache.
 *
 * It also sends each request once, if a network interceptor hides from OkHttp the `Retry-After: 0` of a 503.
 * The caller adds that and the time limits, and handles an [UncheckedIOException] like an [IOException].
 */
fun credentialFreeClient(): OkHttpClient.Builder =
    OkHttpClient.Builder()
        .followRedirects(false)
        .followSslRedirects(false)
        .retryOnConnectionFailure(false)
        // Over HTTP/2 OkHttp repeats a request after a 421.
        .protocols(listOf(Protocol.HTTP_1_1))
        .cookieJar(okhttp3.CookieJar.NO_COOKIES)
        .authenticator(Authenticator.NONE)
        .proxyAuthenticator(Authenticator.NONE)
        .proxySelector(WithoutSocks)
        .cache(null)
        .withTlsOfItsOwn()
        .connectionSpecs(listOf(ConnectionSpec.MODERN_TLS))
        .connectionPool(newConnectionPool())

/** A context keeps the TLS sessions that a server lets its clients resume. */
internal fun OkHttpClient.Builder.withTlsOfItsOwn(): OkHttpClient.Builder {
    // Without an explicit key manager list, the platform would answer a
    // server's certificate request from the process-wide key store.
    val tls = SSLContext.getInstance("TLS").apply { init(emptyArray(), arrayOf(platformTrust), null) }
    return sslSocketFactory(tls.socketFactory, platformTrust)
}

/** A connection the server has closed fails its next request, so idle ones go before servers usually close them. */
internal fun newConnectionPool() = ConnectionPool(5, 2, TimeUnit.SECONDS)

private val platformTrust: X509TrustManager by lazy {
    TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).run {
        init(null as KeyStore?)
        trustManagers.single() as X509TrustManager
    }
}

/**
 * The device's proxies except SOCKS ones. Java answers a SOCKS proxy's password
 * request from the process-wide `Authenticator`, and a socket cannot opt out.
 * With only SOCKS proxies the request fails, because an empty list would tell
 * OkHttp to go around them. After an IOException OkHttp would ask again, without end.
 */
private object WithoutSocks : ProxySelector() {
    override fun select(uri: URI): List<Proxy> {
        val offered = getDefault()?.select(uri).orEmpty()
        val usable = offered.filter { it.type() != Proxy.Type.SOCKS }
        if (usable.isEmpty() && offered.isNotEmpty()) throw UncheckedIOException(IOException("only SOCKS proxies"))
        return usable
    }

    override fun connectFailed(uri: URI, address: SocketAddress, failure: IOException) {
        getDefault()?.connectFailed(uri, address, failure)
    }
}
