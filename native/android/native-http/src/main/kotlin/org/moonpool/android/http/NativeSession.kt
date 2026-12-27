package org.moonpool.android.http

import android.content.Context
import java.io.File
import java.io.IOException
import java.io.UncheckedIOException
import java.security.MessageDigest
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit
import org.json.JSONObject

/**
 * The native sessions of the mini apps in this process (SPEC §8.7).
 *
 * @param directory where their cookies with an expiry are kept for the next process, out of backups
 * @param clock the time in epoch seconds
 */
class NativeSessions(
    private val publicSuffixes: Lazy<PublicSuffixList>,
    private val directory: File,
    private val clock: () -> Long = { System.currentTimeMillis() / 1000 },
) {
    private val sessions = HashMap<String, NativeSession>()

    /** The one session of [appId], whichever Portal asks. It answers nothing before [NativeSession.load]. */
    fun of(appId: String): NativeSession = synchronized(sessions) {
        sessions.getOrPut(appId) { NativeSession(publicSuffixes, clock, SessionFile(directory, fileName(appId))) }
    }

    companion object {
        private var shared: NativeSessions? = null

        /** Those that every Portal of the process uses. */
        fun shared(context: Context): NativeSessions = synchronized(this) {
            val app = context.applicationContext
            shared ?: NativeSessions(
                lazy { PublicSuffixList.of(app.assets.open(PublicSuffixList.ASSET).use { it.readBytes() }) },
                File(app.noBackupFilesDir, "moonpool/cookies"),
            ).also { shared = it }
        }

        /** The SHA-256 digest of the app id. */
        fun fileName(appId: String) =
            MessageDigest.getInstance("SHA-256").digest(appId.toByteArray()).joinToString("") { "%02x".format(it) }
    }
}

/**
 * One mini app's cookies and its requests in progress. All its Portals share them, and a Portal that closes leaves
 * them as they are (SPEC §6.5). Cookies with an expiry are there again in the next process (ADR 0054). A call
 * that has changed one is answered once the change is on the device.
 */
class NativeSession internal constructor(
    private val publicSuffixes: Lazy<PublicSuffixList>,
    private val clock: () -> Long,
    private val file: SessionFile,
) {
    /** What belongs to the time between two resets. */
    private class Generation {
        /**
         * Some servers authenticate a connection and not each request, so no other session may use it. Nor may one resume
         * its TLS session, by which a server can know the client again.
         */
        val client by lazy { ServiceExchange.CLIENT.newBuilder().connectionPool(newConnectionPool()).withTlsOfItsOwn().build() }
        val unanswered = HashSet<CompletableFuture<String>>()
    }

    /**
     * Guards everything here but the file. Calls are answered under it, so that their order is that of the resets.
     * The end of a Portal waits for a call that is just starting, so nobody waits for the device with this lock.
     */
    private val lock = Any()
    private val jar = CookieJar(publicSuffixes)

    /** Null if there is no session: nothing may use what is left of an old one. */
    private var generation: Generation? = null

    /** A reset has failed, so there is none until the process ends or the host app erases the data. */
    private var lost = false

    /** The end of the first [load], or of what has made it needless. Null before that. */
    private var loaded: CompletableFuture<Void>? = null

    /** The cookies that the file has once [written] is complete. */
    private var lasting = emptyList<Cookie>()
    private var written: CompletableFuture<Void> = CompletableFuture.completedFuture(null)

    /** The [lasting] that the file has. Null if that is not certain. Only the [keeper] uses it. */
    private var onDevice: List<Cookie>? = null

    /** Everything that happens to the file, in order. */
    private val keeper = threads(1, "MoonpoolCookies")

    /** At most so many requests of the app at a time, a provisional number like those of [ServiceExchange]. */
    private val workers = threads(6, "MoonpoolHttp")

    /**
     * Reads the cookies that an earlier process has left. The stage completes on another thread, and never fails: a file
     * that cannot be read is not an empty one, so it gives no session until a reset or an erasing.
     */
    fun load(): CompletionStage<*> = synchronized(lock) {
        loaded ?: CompletableFuture<Void>().also { reading ->
            loaded = reading
            keeper.execute {
                val left = runCatching(file::read).getOrNull()
                onDevice = left
                synchronized(lock) {
                    // Nobody wants them any more if the session has started anew meanwhile.
                    if (left != null && loaded === reading) {
                        jar.restore(left)
                        lasting = left
                        generation = Generation()
                    }
                }
                reading.complete(null)
            }
        }
    }

    /** Runs [step] on the cookies at the present time, or answers that there is no session. */
    internal fun onCookies(step: (CookieJar, Long) -> String): CompletionStage<String> = synchronized(lock) {
        val current = generation ?: return CompletableFuture.completedFuture(Outcome.SESSION_RESET)
        val outcome = step(jar, clock())
        val kept = keep()
        if (kept.isDone) return CompletableFuture.completedFuture(outcome)
        val answer = CompletableFuture<String>()
        current.unanswered += answer
        kept.whenComplete { _, _ -> answer(current, answer) { it.complete(outcome) } }
        answer
    }

    /** With the [lock]: the end of the last change of the file, which has all that the jar has now. */
    private fun keep(): CompletableFuture<Void> {
        val now = jar.entries().filter { it.expiresAt != null }
        if (now == lasting) return written
        lasting = now
        written = CompletableFuture.runAsync({
            // One write is enough for all the changes that have come since, so an app cannot pile them up.
            val latest = synchronized(lock) { lasting }
            if (latest === onDevice) return@runAsync
            try {
                file.write(latest)
                onDevice = latest
            } catch (_: Exception) {
                // An old file must not come back. Until a write succeeds the cookies last as long as the process.
                discard()
            }
        }, keeper)
        return written
    }

    /** On the [keeper]: deletes the file. If that fails there is no session any more. */
    private fun discard() = try {
        onDevice = null
        file.delete()
        true
    } catch (_: Exception) {
        synchronized(lock) {
            lost = true
            end()
        }
        runCatching { file.markEnded() }
        false
    }

    /** With the [lock]: nobody gets the old cookies any more, and whoever waits hears that the session has ended. */
    private fun end() {
        val ended = generation
        generation = null
        jar.clear()
        ended?.unanswered?.toList()?.forEach { it.complete(Outcome.SESSION_RESET) }
    }

    /**
     * Ends the session and starts an empty one. Requests that wait are not sent any more. Those under way go on,
     * as they may be what ends the session at the service, but they change no cookie. All of them are answered here.
     * The stage completes once the old cookies are gone from the device too.
     */
    internal fun reset(): CompletionStage<String> = synchronized(lock) {
        if (lost) return CompletableFuture.completedFuture(Outcome.SESSION_RESET)
        startAnew().thenApply { deleted -> if (deleted) Outcome.DONE else Outcome.SESSION_RESET }
    }

    /**
     * Like a reset, for the host app. It also ends what a reset cannot: a session that was lost. The stage fails
     * if the old cookies are still on the device, and there is no session then.
     */
    fun erase(): CompletionStage<*> = synchronized(lock) {
        startAnew().thenAccept { deleted ->
            if (!deleted) throw IOException("the cookies are still there")
            synchronized(lock) {
                if (lost) generation = Generation()
                lost = false
            }
        }
    }

    /** With the [lock]: the fence comes first, so if the rest fails there is no session instead of the old one. */
    private fun startAnew(): CompletableFuture<Boolean> {
        end()
        if (!lost) generation = Generation()
        lasting = emptyList()
        val deleted = CompletableFuture.supplyAsync(::discard, keeper)
        written = deleted.thenAccept { }
        loaded = written
        return deleted
    }

    /** Answers a call of [begun]. If the session has ended meanwhile, its end has answered already. */
    private fun answer(begun: Generation, answer: CompletableFuture<String>, complete: (CompletableFuture<String>) -> Unit) =
        synchronized(lock) {
            begun.unanswered -= answer
            complete(answer)
        }

    /** Sends [exchange] when its turn comes, unless its document has ended by then ([isCurrent]). */
    internal fun start(exchange: ServiceExchange, isCurrent: () -> Boolean): CompletionStage<String> {
        val answer = CompletableFuture<String>()
        val begun = synchronized(lock) { generation?.also { it.unanswered += answer } }
            ?: return CompletableFuture.completedFuture(Outcome.SESSION_RESET)
        workers.execute {
            val outcome = runCatching { run(exchange, begun, isCurrent) }
            answer(begun, answer) { outcome.fold(it::complete, it::completeExceptionally) }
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
        var kept: CompletableFuture<Void>? = null
        return try {
            exchange.send(client, cookies).use { response ->
                // SPEC §6.5: the header brings the cookies, also if the body fails afterwards.
                synchronized(lock) {
                    if (generation !== begun) return Outcome.SESSION_RESET
                    if (exchange.credentials) {
                        jar.receive(exchange.receivedCookies, exchange.target, clock())
                        kept = keep()
                    }
                }
                Outcome.result(exchange.read(response))
            }
        } catch (_: IOException) {
            Outcome.NETWORK
        } catch (_: UncheckedIOException) {
            Outcome.NETWORK
        } finally {
            kept?.join()
        }
    }

    private companion object {
        /** Up to [count] threads, which end when there is nothing to do. */
        fun threads(count: Int, name: String) =
            ThreadPoolExecutor(count, count, 5, TimeUnit.SECONDS, LinkedBlockingQueue()) { Thread(it, name) }
                .apply { allowCoreThreadTimeOut(true) }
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
