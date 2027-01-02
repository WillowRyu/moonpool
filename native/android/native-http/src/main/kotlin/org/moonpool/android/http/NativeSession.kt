package org.moonpool.android.http

import android.content.Context
import java.io.File
import java.io.IOException
import java.io.UncheckedIOException
import java.nio.CharBuffer
import java.security.MessageDigest
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock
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

        /** Whoever ends a document also ends its calls. That must not wait for the [lock], so this set needs none. */
        val unanswered: MutableSet<CompletableFuture<List<CharSequence>>> = ConcurrentHashMap.newKeySet()
    }

    /**
     * Guards everything here but the file. Calls are answered under it, so that their order is that of the resets.
     * The end of a Portal waits for a call that just begins, so nobody waits for the device with this lock.
     */
    private val lock = Any()
    private val jar = CookieJar(publicSuffixes)

    /**
     * For the worker that reads the cookies of a response. It takes [TURN] inside of it and the [lock] inside of that, and nobody the
     * other way round.
     */
    private val reading = Any()

    /** For the worker whose request has very long cookies, until it is over. It takes the others inside of it. */
    private val sending = Any()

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

    /** At most so many requests of the app at a time, whichever of its Portals asks. */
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

    /**
     * Runs [step] on the cookies and what [read] makes, both at the time of its turn, or answers that there is no session.
     * The [outcome] of what the step returns can take a while, so it is made by another thread without the [lock].
     */
    internal fun <T, R> onCookies(read: () -> T, step: (T, CookieJar, Long) -> R, outcome: (R) -> List<CharSequence>) =
        call(read) { asked, answer ->
            val current = generation
            if (current == null) {
                answer.complete(Outcome.SESSION_RESET)
                return@call ServiceCall.NOTHING_LEFT
            }
            val found = step(asked, jar, clock())
            current.expects(answer)
            keep().whenCompleteAsync({ _, _ -> answer.completeWith { outcome(found) } }, keeper)
        }

    /** [begin] has the [lock]. What [read] makes can take a while, so it comes before that. */
    private fun <T> call(read: () -> T, begin: (T, CompletableFuture<List<CharSequence>>) -> CompletionStage<*>): ServiceCall {
        val answer = CompletableFuture<List<CharSequence>>()
        return ServiceCall(answer) {
            val asked = read()
            synchronized(lock) { begin(asked, answer) }
        }
    }

    /** With the [lock]: if this generation ends first, [answer] is that. */
    private fun Generation.expects(answer: CompletableFuture<List<CharSequence>>) {
        unanswered += answer
        answer.whenComplete { _, _ -> unanswered -= answer }
    }

    /** What [outcome] makes without the [lock], or its failure, if no reset was first. */
    private fun CompletableFuture<List<CharSequence>>.completeWith(outcome: () -> List<CharSequence>) {
        val made = runCatching(outcome)
        synchronized(lock) { made.fold(::complete, ::completeExceptionally) }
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
        ended?.unanswered?.forEach { it.complete(Outcome.SESSION_RESET) }
    }

    /**
     * Ends the session and starts an empty one. Requests that wait are not sent any more. Those under way go on,
     * as they may be what ends the session at the service, but they change no cookie. All of them are answered here.
     * The answer comes once the old cookies are gone from the device too.
     */
    internal fun reset() = call({ }) { _, answer ->
        if (lost) {
            answer.complete(Outcome.SESSION_RESET)
            return@call ServiceCall.NOTHING_LEFT
        }
        startAnew().thenAccept { deleted -> answer.complete(if (deleted) Outcome.DONE else Outcome.SESSION_RESET) }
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

    /**
     * Makes and sends [exchange] when its turn comes, unless its document has ended by then ([isCurrent]). It belongs to
     * the session of this moment. So a reset answers it also while it waits, and it has ended when its work has.
     */
    internal fun request(exchange: () -> ServiceExchange, isCurrent: () -> Boolean): ServiceCall = synchronized(lock) {
        val begun = generation ?: return ServiceCall.answered(Outcome.SESSION_RESET)
        val answer = CompletableFuture<List<CharSequence>>()
        begun.expects(answer)
        ServiceCall(answer) {
            CompletableFuture.runAsync({ answer.completeWith { run(exchange(), begun, isCurrent) } }, workers)
        }
    }

    private fun run(exchange: ServiceExchange, begun: Generation, isCurrent: () -> Boolean): List<CharSequence> {
        // The client has the cookies of a request twice while it sends them, and that can be 8 MB. So requests with more
        // than any usual service takes go one after another.
        val isLong = exchange.credentials && synchronized(lock) { jar.headerLength(exchange.target) } > USUAL_COOKIES
        return if (isLong) synchronized(sending) { send(exchange, begun, isCurrent) } else send(exchange, begun, isCurrent)
    }

    private fun send(exchange: ServiceExchange, begun: Generation, isCurrent: () -> Boolean): List<CharSequence> {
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
                if (exchange.credentials) kept = receive(exchange, begun)
                // After a reset nobody needs the body.
                if (synchronized(lock) { generation !== begun }) return Outcome.SESSION_RESET
                exchange.read(response)
            }
        } catch (_: IOException) {
            Outcome.NETWORK
        } catch (_: UncheckedIOException) {
            Outcome.NETWORK
        } finally {
            exchange.forget()
            kept?.join()
        }
    }

    /**
     * SPEC §6.5: the header of a response brings its cookies, also if the body fails afterwards. Returns the end of the
     * change of the file.
     */
    private fun receive(exchange: ServiceExchange, begun: Generation): CompletableFuture<Void> {
        val now = clock()
        // A header can have tens of thousands of them, and what is made of those on the way is many times as long. Several
        // workers can make that faster than it is collected, and fill the heap. So they take turns, those of all mini
        // apps together, and each time for some of the cookies only. Each app has one response among them, so those of one
        // hardly hold up another.
        synchronized(reading) {
            val rest = jar.read(exchange.receivedCookies, exchange.target, now).iterator()

            // Returns false if that was all, or if nobody needs the rest after a reset.
            fun takeSome(): Boolean {
                if (!rest.hasNext()) return false
                val cookies = rest.next()
                return synchronized(lock) { (generation === begun).also { if (it) jar.receive(cookies, now) } }
            }
            while (TURN.withLock(::takeSome)) Unit
        }
        return synchronized(lock) { if (generation === begun) keep() else ServiceCall.NOTHING_LEFT }
    }

    private companion object {
        /** In octets. Most services refuse a header that is longer than 8 or 16 KiB. */
        const val USUAL_COOKIES = 65_536

        /** For some of the cookies of a response. Whoever has waited longest is the next. */
        val TURN = ReentrantLock(true)

        /** Up to [count] threads, which end when there is nothing to do. */
        fun threads(count: Int, name: String) =
            ThreadPoolExecutor(count, count, 5, TimeUnit.SECONDS, LinkedBlockingQueue()) { Thread(it, name) }
                .apply { allowCoreThreadTimeOut(true) }
    }
}

/** How a call ends, in the words of `createNativeProviders` in the shared bundle. The kernel makes the reply of it. */
internal object Outcome {
    val INVALID_PARAMS = kind("invalidParams")
    val DENIED = kind("denied")
    val NETWORK = kind("network")
    val SESSION_RESET = kind("sessionReset")
    val STORAGE_FULL = kind("storageFull")
    val DONE = result(JSONObject())

    private fun kind(name: String) = listOf<CharSequence>("""{"kind":"$name"}""")

    private fun result(result: JSONObject) = listOf<CharSequence>("""{"kind":"result","result":$result}""")

    /** The result of `http.request`, with the [body] beside the JSON text. */
    fun response(status: Int, headers: JSONObject, body: CharSequence) =
        result(JSONObject().put("status", status).put("headers", headers)) + body

    /** The result of `cookies.get`. It can be long, so it is written where it stays, in a [room] for so many units. */
    fun cookies(cookies: List<Cookie>, room: (units: Int) -> CharBuffer): List<CharSequence> {
        // Each of them is written twice, and always here. Texts of their own would need several times as much memory as all of it.
        val json = StringBuilder()
        fun each(use: () -> Unit) = cookies.forEachIndexed { index, (identity, value) ->
            json.setLength(0)
            json.append(if (index == 0) "{" else ",{")
            json.append("\"name\":").appendQuoted(identity.name).append(",\"value\":").appendQuoted(value)
            json.append(",\"domain\":").appendQuoted(identity.domain).append(",\"path\":").appendQuoted(identity.path)
            json.append(",\"hostOnly\":").append(identity.hostOnly).append('}')
            use()
        }
        val before = """{"kind":"result","result":{"cookies":["""
        val after = "]}}"
        var units = (before.length + after.length).toLong()
        var longest = 0
        each {
            units += json.length
            longest = maxOf(longest, json.length)
        }
        if (units > LONGEST_TEXT) throw IOException("the cookies are too long for one text")
        val text = room(units.toInt()).put(before)
        // Many units at once. One by one they would take several times as long.
        val piece = CharArray(longest)
        each {
            json.toCharArray(piece, 0, 0, json.length)
            text.put(piece, 0, json.length)
        }
        text.put(after).flip()
        return listOf(text)
    }

    /** Adds [text] as JSON. What a cookie has is ASCII, and its only control character is the tab (C04 rule D1). */
    private fun StringBuilder.appendQuoted(text: String): StringBuilder {
        append('"')
        for (letter in text) when (letter) {
            '"', '\\' -> append('\\').append(letter)
            '\t' -> append("\\t")
            else -> append(letter)
        }
        return append('"')
    }
}
