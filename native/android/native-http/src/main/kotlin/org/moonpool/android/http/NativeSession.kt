package org.moonpool.android.http

import android.content.Context
import java.io.IOException
import java.io.UncheckedIOException
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit
import org.json.JSONObject

/**
 * The native sessions of the mini apps in this process (SPEC §8.7).
 *
 * @param clock the time in epoch seconds
 * @param clear empties a jar; a test may let it fail
 */
class NativeSessions(
    private val publicSuffixes: Lazy<PublicSuffixList>,
    private val clock: () -> Long = { System.currentTimeMillis() / 1000 },
    private val clear: (CookieJar) -> Unit = CookieJar::clear,
) {
    private val sessions = HashMap<String, NativeSession>()

    /** The one session of [appId], whichever Portal asks. */
    fun of(appId: String): NativeSession =
        synchronized(sessions) { sessions.getOrPut(appId) { NativeSession(publicSuffixes, clock, clear) } }

    companion object {
        private var shared: NativeSessions? = null

        /** Those that every Portal of the process uses. */
        fun shared(context: Context): NativeSessions = synchronized(this) {
            val assets = context.applicationContext.assets
            shared ?: NativeSessions(lazy { PublicSuffixList.of(assets.open(PublicSuffixList.ASSET).use { it.readBytes() }) })
                .also { shared = it }
        }
    }
}

/**
 * One mini app's cookies and its requests in progress. All its Portals share them. A Portal that closes leaves
 * them as they are (SPEC §6.5), and they last as long as the process.
 */
class NativeSession internal constructor(
    private val publicSuffixes: Lazy<PublicSuffixList>,
    private val clock: () -> Long,
    private val clear: (CookieJar) -> Unit,
) {
    /** What belongs to the time between two resets. */
    private class Generation {
        /** Some servers authenticate a connection and not each request, so no other session may use it. */
        val client by lazy { ServiceExchange.CLIENT.newBuilder().connectionPool(newConnectionPool()).build() }
        val unanswered = HashSet<CompletableFuture<String>>()
    }

    /** Guards the jar and the generation. Calls are answered under it, so that their order is that of the resets. */
    private val lock = Any()
    private val jar = CookieJar(publicSuffixes)

    /** Null once a clear has failed: nothing may use what is left of the old session. */
    private var generation: Generation? = Generation()

    /** At most so many requests of the app at a time, a provisional number like those of [ServiceExchange]. */
    private val workers = ThreadPoolExecutor(6, 6, 5, TimeUnit.SECONDS, LinkedBlockingQueue()) { Thread(it, "MoonpoolHttp") }
        .apply { allowCoreThreadTimeOut(true) }

    /** Runs [step] on the cookies at the present time, or answers that there is no session. */
    internal fun onCookies(step: (CookieJar, Long) -> String): String =
        synchronized(lock) { if (generation == null) Outcome.SESSION_RESET else step(jar, clock()) }

    /**
     * Ends the session and starts an empty one. Requests that wait are not sent any more. Those under way go on,
     * as they may be what ends the session at the service, but they change no cookie. All of them are answered here.
     */
    internal fun reset(): String = synchronized(lock) {
        val ended = generation ?: return Outcome.SESSION_RESET
        // The fence comes first, so a clear that fails leaves no session at all instead of the old one.
        generation = null
        ended.unanswered.forEach { it.complete(Outcome.SESSION_RESET) }
        try {
            clear(jar)
        } catch (_: Exception) {
            return Outcome.SESSION_RESET
        }
        generation = Generation()
        Outcome.DONE
    }

    /** Sends [exchange] when its turn comes, unless its document has ended by then ([isCurrent]). */
    internal fun start(exchange: ServiceExchange, isCurrent: () -> Boolean): CompletionStage<String> {
        val answer = CompletableFuture<String>()
        val begun = synchronized(lock) { generation?.also { it.unanswered += answer } }
            ?: return CompletableFuture.completedFuture(Outcome.SESSION_RESET)
        workers.execute {
            val outcome = runCatching { run(exchange, begun, isCurrent) }
            synchronized(lock) {
                begun.unanswered -= answer
                // Does nothing if a reset has answered already.
                outcome.fold(answer::complete, answer::completeExceptionally)
            }
        }
        return answer
    }

    private fun run(exchange: ServiceExchange, begun: Generation, isCurrent: () -> Boolean): String {
        // The jar needs the list, and nobody should wait for the file at the lock. The client reads the trusted
        // certificates. Both can take a while the first time, so the document is asked for only afterwards.
        publicSuffixes.value
        val client = begun.client
        val cookies = synchronized(lock) {
            if (generation !== begun) return Outcome.SESSION_RESET
            // SPEC §5.2: nobody hears this answer. From here on the request is under way.
            if (!isCurrent()) return Outcome.NETWORK
            if (exchange.credentials) jar.header(exchange.target, clock()) else ""
        }
        return try {
            exchange.send(client, cookies).use { response ->
                // SPEC §6.5: the header brings the cookies, also if the body fails afterwards.
                synchronized(lock) {
                    if (generation !== begun) return Outcome.SESSION_RESET
                    if (exchange.credentials) jar.receive(exchange.receivedCookies, exchange.target, clock())
                }
                Outcome.result(exchange.read(response))
            }
        } catch (_: IOException) {
            Outcome.NETWORK
        } catch (_: UncheckedIOException) {
            Outcome.NETWORK
        }
    }
}

/** How a call ends, in the words of `createNativeProviders` in the shared bundle. The kernel makes the reply of it. */
internal object Outcome {
    const val INVALID_PARAMS = """{"kind":"invalidParams"}"""
    const val DENIED = """{"kind":"denied"}"""
    const val NETWORK = """{"kind":"network"}"""
    const val SESSION_RESET = """{"kind":"sessionReset"}"""
    val DONE = result(JSONObject())

    fun result(result: JSONObject) = JSONObject().put("kind", "result").put("result", result).toString()
}
