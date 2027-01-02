package org.moonpool.android.http

import java.io.File
import java.io.IOException
import java.io.OutputStream
import java.io.PrintStream
import java.lang.management.ManagementFactory
import java.lang.ref.WeakReference
import java.net.ServerSocket
import java.nio.CharBuffer
import java.nio.file.Files
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage
import java.util.concurrent.CountDownLatch
import java.util.concurrent.CyclicBarrier
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import kotlin.system.measureNanoTime
import okhttp3.ConnectionSpec
import okhttp3.HttpUrl.Companion.toHttpUrl
import okio.Buffer
import okio.Source
import okio.buffer
import org.json.JSONObject

/**
 * For check_sessions.py: the native session of one app on the real files of this computer, over several processes.
 * Every case has a directory of its own, and a new [Host] stands for a new process. It also writes the results of
 * requests, for check_responses.mjs.
 */
private const val APP = "com.example.app"
private val SITE = CookieTarget("shop.example", "/a/b")
private val SERVICE = "https://shop.example/a/b".toHttpUrl()
private const val DAY = 86_400L
private lateinit var publicSuffixes: Lazy<PublicSuffixList>
private val failures = ArrayList<String>()
private var checks = 0

private fun expect(expected: Any?, actual: Any?, what: String) {
    checks += 1
    // Some of them are very long.
    if (expected != actual) failures += "$what: expected ${"$expected".take(500)}, got ${"$actual".take(500)}"
}

private fun <T> CompletionStage<T>.result(): T = toCompletableFuture().get(20, TimeUnit.SECONDS)

private fun CompletionStage<*>.fails() = runCatching { result() }.isFailure

private fun NativeSession.onCookies(step: (CookieJar, Long) -> List<CharSequence>) = onCookies({ }, { _, jar, now -> step(jar, now) }) { it }

/** As a response from [target] brings them. */
private fun CookieJar.receive(fields: List<String>, target: CookieTarget, now: Long) =
    read(fields, target, now).forEach { receive(it, now) }

/** Lets the call begin at once, as if it were the only one. */
private fun ServiceCall.result(): List<CharSequence> {
    begin()
    return outcome.result()
}

/** What a step answers that is no outcome of the library. */
private val OK = listOf("ok")

private fun Any.field(name: String) = javaClass.getDeclaredField(name).apply { isAccessible = true }

/** Tells how much all threads have made. */
private val MEMORY = ManagementFactory.getThreadMXBean() as com.sun.management.ThreadMXBean

private val NativeSession.generation get() = field("generation").get(this)!!

/** Calls that nobody has an answer for. A reset goes through them. */
private fun NativeSession.unanswered() = generation.run { field("unanswered").get(this) as Collection<*> }.size

private class Host(
    val directory: File,
    private val now: Long = 1_000_000,
    load: Boolean = true,
    list: Lazy<PublicSuffixList> = publicSuffixes,
) {
    val session = NativeSessions(list, directory) { now }.of(APP)

    init {
        if (load) session.load().result()
    }

    fun receive(vararg fields: String, from: CookieTarget = SITE) =
        session.onCookies { jar, now -> OK.also { jar.receive(fields.asList(), from, now) } }.result()

    /** As the kernel passes it on for a mini app. */
    fun set(name: String, value: String = "1", path: String = "/", maxAge: Long? = null) = services().take(
        "cookies.set",
        JSONObject().put("url", "$SERVICE").put("name", name).put("path", path).put("value", value).put("maxAge", maxAge).toString(),
        null,
    ) { true }.result()

    /** What the mini app has of this session. */
    fun services(origin: String = "https://shop.example", room: (Int) -> CharBuffer = CharBuffer::allocate) =
        NativeServices(session, ServiceOrigins.of(listOf(origin))!!, room)

    /** What a request would carry, or the outcome without a session. */
    fun header() = session.onCookies { jar, now -> listOf("[${jar.header(SITE, now)}]") }.result().single()

    /** The outcome that [header] is without a session. */
    val lost = Outcome.SESSION_RESET.single()

    fun entries(): List<Cookie> = ArrayList<Cookie>().also { all ->
        session.onCookies { jar, _ -> OK.also { all += jar.entries() } }.result()
    }

    /** A request that is never sent: when its turn comes its document has ended. [asked] hears of that moment. */
    fun request(asked: () -> Unit = {}) = session.request({ ServiceExchange(SERVICE, "GET", emptyMap(), null, credentials = true) }) {
        asked()
        false
    }
}

/** Sends a request with [body] to a port where nobody listens. Returns its exchange, and the body if somebody still has it. */
private fun Host.sendsInVain(body: String): Pair<ServiceExchange, WeakReference<String>> {
    val port = ServerSocket(0).use { it.localPort }
    val exchange = ServiceExchange("http://127.0.0.1:$port/".toHttpUrl(), "POST", emptyMap(), body, credentials = true)
    expect(Outcome.NETWORK, session.request({ exchange }) { true }.result(), "the outcome")
    return exchange to WeakReference(body)
}

/** Answers one request with these [fields], all of one [name], once [asked] has returned. Returns its call, which has not begun. */
private fun Host.asks(
    fields: List<String>, name: String = "Set-Cookie", path: String = "/a/b", status: Int = 200, made: (ServiceExchange) -> Unit = {},
    asked: () -> Unit = {},
): ServiceCall {
    val server = ServerSocket(0)
    // A request that is never sent leaves it waiting.
    thread(isDaemon = true) {
        server.use { it.accept() }.use { connection ->
            val request = connection.getInputStream().bufferedReader()
            while (request.readLine().isNotEmpty()) Unit
            asked()
            val lines = listOf("HTTP/1.1 $status", "Content-Length: 0") + fields.map { "$name: $it" }
            connection.getOutputStream().write((lines.joinToString("\r\n") + "\r\n\r\n").toByteArray())
        }
    }
    // The library speaks to nobody without TLS.
    val client = ServiceExchange.CLIENT.newBuilder().connectionSpecs(listOf(ConnectionSpec.CLEARTEXT)).build()
    session.generation.run { field("client\$delegate").set(this, lazyOf(client)) }
    val url = "http://localhost:${server.localPort}$path".toHttpUrl()
    return session.request({ ServiceExchange(url, "GET", emptyMap(), null, credentials = true).also(made) }) { true }
}

/** Calls [asked] with the number of the time whenever a session needs the list: before it sends a request, and for a cookie with a domain. */
private class Watched(private val asked: (Int) -> Unit) : Lazy<PublicSuffixList> by publicSuffixes {
    private val times = AtomicInteger()
    override val value get() = publicSuffixes.value.also { asked(times.incrementAndGet()) }
}

/** Returns once [count] workers of all sessions wait, but neither for a service nor for their next request. Gives up after five seconds. */
private fun untilWaiting(count: Int) {
    val end = System.nanoTime() + 5_000_000_000
    val waits = setOf(Thread.State.WAITING, Thread.State.BLOCKED)
    while (Thread.getAllStackTraces().keys.count { it.name == "MoonpoolHttp" && it.state in waits } < count && System.nanoTime() < end) Thread.sleep(1)
}

/** Whether [action] comes to its end soon, although something else does not. */
private fun endsSoon(action: () -> Unit) = CompletableFuture.runAsync(action).runCatching { get(2, TimeUnit.SECONDS) }.isSuccess

/** The octets in use when nobody needs the others any more. */
private fun live(): Long {
    repeat(3) { System.gc() }
    return Runtime.getRuntime().run { totalMemory() - freeMemory() }
}

/** The names of the cookies, without those that [other] has too. */
private fun Host.names(other: Host? = null) =
    entries().map { it.identity.name }.toSet() - other?.entries().orEmpty().map { it.identity.name }.toSet()

private val Host.file get() = File(directory, NativeSessions.fileName(APP))
private fun Host.files() = directory.list().orEmpty().sorted()
private fun Host.text() = file.readText()

/** Nothing can take the place of this one or delete it. */
private fun Host.block() {
    Files.deleteIfExists(file.toPath())
    check(File(file, "something").mkdirs())
}

private fun Host.unblock() = check(file.deleteRecursively())

private val cases = linkedMapOf<String, (File) -> Unit>(
    "cookies with an expiry are there again, exactly" to { directory ->
        val first = Host(directory)
        first.receive(
            "sid=secret; Path=/; Secure; HttpOnly; Max-Age=600", "theme=dark; Path=/a; Max-Age=700; SameSite=Lax",
            "wide=1; Domain=shop.example; Path=/; Max-Age=800; SameSite=None; Secure", "here=1; Path=/", "s=; Max-Age=900; SameSite=Strict",
        )
        val lasting = first.entries().filter { it.expiresAt != null }
        expect(4, lasting.size, "cookies with an expiry")
        val next = Host(directory)
        expect(lasting, next.entries(), "every attribute, and the order")
        // `s` has the path of the page, /a, and came after `theme`.
        expect("[theme=dark; s=; sid=secret; wide=1]", next.header(), "the header of the next process")
        expect(listOf(next.file.name), next.files(), "files")
    },
    "an answer comes after the write" to { directory ->
        val host = Host(directory)
        for (number in 1..200) {
            host.receive("n=$number; Max-Age=600")
            expect(true, "\"value\":\"$number\"" in host.text(), "answer $number")
        }
    },
    "changes at the same time are all kept" to { directory ->
        val host = Host(directory)
        List(8) { of -> thread { for (number in 0..20) host.receive("n$of-$number=1; Max-Age=600") } }.forEach(Thread::join)
        expect(8 * 21, host.entries().size, "cookies")
        expect(host.entries(), Host(directory).entries(), "in the next process")
    },
    "changes that nobody waits for share their writes" to { directory ->
        val host = Host(directory)
        fun change(value: String) =
            host.session.onCookies { jar, now -> OK.also { jar.receive(listOf("n=$value; Max-Age=600"), SITE, now) } }.also { it.begin() }.outcome
        val alone = measureNanoTime { repeat(20) { change("a$it").result() } } / 20
        val together = measureNanoTime { List(2_000) { change("b$it") }.forEach { it.result() } }
        expect(true, together < 500 * alone, "2000 changes take less than 500 writes")
        expect(true, "\"value\":\"b1999\"" in host.text(), "the last one")
    },
    "a cookie that ends with the process ends one of the file" to { directory ->
        val host = Host(directory)
        host.receive("sid=old; Path=/; Max-Age=600", "kept=1; Path=/; Max-Age=600")
        host.receive("sid=new; Path=/")
        expect("[sid=new; kept=1]", host.header(), "this process")
        expect("[kept=1]", Host(directory).header(), "the next process")
        host.receive("kept=; Path=/; Max-Age=0")
        expect("[]", Host(directory).header(), "after the deletion of the other")
    },
    "an expiry counts from the first process on" to { directory ->
        Host(directory).receive("a=1; Max-Age=600", "b=1; Max-Age=$DAY")
        expect("[a=1; b=1]", Host(directory, 1_000_599).header(), "a second before")
        expect("[b=1]", Host(directory, 1_000_600).header(), "at the time")
        expect("[]", Host(directory, 1_000_000 + DAY).header(), "after both")
    },
    "a reset deletes the file" to { directory ->
        val host = Host(directory)
        host.receive("sid=secret; Max-Age=600")
        expect(Outcome.DONE, host.session.reset().result(), "the reset")
        expect(emptyList<String>(), host.files(), "files")
        expect("[]", host.header(), "this process")
        host.receive("sid=next; Max-Age=600")
        expect("[sid=next]", Host(directory).header(), "the next session is kept")
    },
    "nothing is answered before the file has been read" to { directory ->
        Host(directory).receive("sid=secret; Max-Age=600")
        val next = Host(directory, load = false)
        expect(next.lost, next.header(), "before")
        next.session.load().result()
        expect("[sid=secret]", next.header(), "after")
    },
    "a reset or an erasing wins over a reading that has begun" to { directory ->
        for (number in 1..100) {
            Host(directory).receive("sid=secret; Max-Age=600")
            val host = Host(directory, load = false)
            val reading = host.session.load()
            if (number % 2 == 0) expect(Outcome.DONE, host.session.reset().result(), "reset") else host.session.erase().result()
            reading.result()
            expect("[]", host.header(), "this process")
            expect("[]", Host(directory).header(), "the next process")
        }
    },
    "what a process leaves in the middle of a write is not taken" to { directory ->
        val host = Host(directory)
        host.receive("sid=whole; Max-Age=600")
        File(directory, "${host.file.name}.next").writeText(host.text().replace("whole", "half").dropLast(9))
        val next = Host(directory)
        expect("[sid=whole]", next.header(), "the old file")
        expect(listOf(next.file.name), next.files(), "files")
    },
    "a file that cannot be read gives no session" to { directory ->
        val good = Host(directory).apply { receive("sid=secret; Max-Age=600") }.text()
        val damages = mapOf(
            "empty" to "", "cut" to good.dropLast(10), "other version" to good.replace("\"version\":1", "\"version\":2"),
            "no list" to "{\"version\":1}", "strange value" to good.replace("DEFAULT", "NEVER"), "too long" to good + " ".repeat(1 shl 20),
        )
        for ((what, text) in damages) {
            expect(true, text != good, "$what differs")
            Host(directory).file.writeText(text)
            val host = Host(directory)
            expect(host.lost, host.header(), "$what: a call")
            expect(Outcome.SESSION_RESET, host.receive("a=1; Max-Age=600"), "$what: another")
            expect(text, host.text(), "$what: the file")
            if (what == "cut") host.session.erase().result() else expect(Outcome.DONE, host.session.reset().result(), "$what: a reset")
            expect("[]", host.header(), "$what: the new session")
            expect(emptyList<String>(), host.files(), "$what: files")
        }
    },
    "the cookies of an earlier process count, and go before all that were used since" to { directory ->
        val first = Host(directory)
        first.receive("used=1; Path=/a; Max-Age=600", "unused=1; Path=/x; Max-Age=600", "next=1; Path=/x; Max-Age=600")
        first.receive(*Array(177) { "n$it=1; Path=/x; Max-Age=600" })
        // The order of use is not in the file, so this changes nothing for the next process.
        expect("[used=1]", first.header(), "a request of the first process")
        val second = Host(directory)
        expect(180, second.entries().size, "cookies in the second process")
        expect("[used=1]", second.header(), "a request of the second process")
        second.receive("new=1; Path=/x; Max-Age=600")
        expect(setOf("unused"), first.names(second), "the one that goes")
        val third = Host(directory)
        expect(second.entries(), third.entries(), "cookies in the third process")
        third.receive("newer=1; Path=/x; Max-Age=600")
        expect(setOf("used"), second.names(third), "the one that goes without a request")
    },
    "a mini app hears why its cookie was not stored" to { directory ->
        val host = Host(directory)
        host.receive(*Array(180) { "n$it=1; Path=/; HttpOnly" })
        expect(Outcome.STORAGE_FULL, host.set("new"), "a new one among protected ones")
        expect(Outcome.DENIED, host.set("n7"), "one that would replace a protected one")
        expect(180, host.entries().size, "cookies")
        host.receive("n8=; Path=/; Max-Age=0")
        expect(Outcome.DONE, host.set("new"), "a new one that has a place")
        expect(Outcome.DONE, host.set("newer"), "a new one that takes the place of its own")
        expect(setOf("newer"), host.names() - Array(180) { "n$it" }.toSet(), "its cookies")
        expect(Outcome.DONE, host.session.reset().result(), "a reset")
        host.receive(*Array(179) { "m$it=1; Path=/; HttpOnly" })
        expect(Outcome.DONE, host.set("new"), "the last place after it")
        expect(180, host.entries().size, "cookies after it")
    },
    "cookies that do not fit last as long as the process" to { directory ->
        val host = Host(directory)
        host.receive("sid=old; Path=/; Max-Age=600")
        // More than a domain may have would go by themselves.
        for (number in 0 until 300) {
            host.receive("n$number=${"x".repeat(4000)}; Max-Age=600", from = CookieTarget("s${number % 2}.shop.example", "/a/b"))
        }
        expect(301, host.entries().size, "cookies in this process")
        expect(emptyList<Cookie>(), Host(directory).entries(), "the next process")
        for (number in 0 until 100) host.receive("n$number=; Max-Age=0", from = CookieTarget("s${number % 2}.shop.example", "/a/b"))
        expect(host.entries(), Host(directory).entries(), "once they fit again")
    },
    "a mini app cannot take a protected cookie off the device" to { directory ->
        val host = Host(directory)
        host.receive("sid=secret; Path=/; HttpOnly; Max-Age=600")
        // All that the jar takes, which is too long for a file.
        for (number in 1..200) {
            expect(Outcome.DONE, host.set("n$number", "x".repeat(4_000), "/" + "\"".repeat(1_000), maxAge = 600), "cookie $number")
        }
        expect(180, host.names().size, "in this process")
        expect(setOf("sid"), Host(directory).names(), "in the next one")
        host.entries().filter { !it.httpOnly }.forEach { (identity) ->
            host.session.onCookies { jar, now -> OK.also { jar.delete(identity, now) } }.result()
        }
        host.set("last", maxAge = 600)
        expect(setOf("sid", "last"), Host(directory).names(), "once they fit again")
    },
    "protected cookies that are too long for a file last as long as the process" to { directory ->
        val host = Host(directory)
        val target = CookieTarget("a.shop.example", "/" + "p".repeat(8_000) + "/")
        host.receive("sid=secret; Path=/; HttpOnly; Max-Age=600")
        host.receive(*Array(100) { "n$it=${"x".repeat(4_000)}; HttpOnly; Max-Age=600" }, from = target)
        expect(emptyList<String>(), host.files(), "files")
        expect(emptyList<Cookie>(), Host(directory).entries(), "the next process")
    },
    "without a place to write the cookies last as long as the process" to { directory ->
        check(directory.setWritable(false))
        val host = Host(File(directory, "none"))
        expect(OK, host.receive("sid=1; Max-Age=600"), "the answer")
        expect("[sid=1]", host.header(), "this process")
        check(directory.setWritable(true))
        host.receive("more=1; Max-Age=600")
        expect("[sid=1; more=1]", Host(File(directory, "none")).header(), "the next process once there is one")
    },
    "a file that cannot be replaced or deleted ends the session" to { directory ->
        val host = Host(directory)
        host.block()
        val before = host.files()
        expect(Outcome.SESSION_RESET, host.receive("a=1; Max-Age=600"), "the call that would change it")
        expect(before.single() + ".ended", (host.files() - before.toSet()).singleOrNull { it.endsWith(".ended") }, "the mark")
        expect(host.lost, host.header(), "the next call")
        host.unblock()
        expect(Outcome.SESSION_RESET, host.session.reset().result(), "a reset, although it could succeed now")
        expect(host.lost, host.header(), "and a call after it")
    },
    "a reset that cannot delete the file leaves a mark" to { directory ->
        val host = Host(directory)
        host.receive("sid=secret; Max-Age=600")
        val old = host.text()
        host.file.delete()
        host.block()
        expect(Outcome.SESSION_RESET, host.session.reset().result(), "the reset")
        expect(host.lost, host.header(), "a call")
        // The same file is back, as if only its deletion had failed.
        host.unblock()
        host.file.writeText(old)
        val next = Host(directory)
        expect("[]", next.header(), "the next process starts empty")
        expect(emptyList<String>(), next.files(), "files")
    },
    "a deletion that still fails gives no session to the next process" to { directory ->
        val host = Host(directory)
        host.block()
        host.session.reset().result()
        val next = Host(directory)
        expect(next.lost, next.header(), "the next process")
        next.unblock()
        expect(Outcome.DONE, next.session.reset().result(), "a reset there")
        expect("[]", next.header(), "and its session")
        expect(emptyList<String>(), next.files(), "files")
    },
    "a call does nothing before it begins" to { directory ->
        val host = Host(directory)
        val waiting = host.session.onCookies { jar, now -> OK.also { jar.receive(listOf("a=1; Max-Age=600"), SITE, now) } }
        val reset = host.session.reset()
        host.receive("sid=1; Max-Age=600")
        expect("[sid=1]", host.header(), "before both")
        expect(false, waiting.outcome.isDone || reset.outcome.isDone, "an answer")
        expect(OK, waiting.result(), "the change")
        expect("[a=1; sid=1]", host.entries().sortedBy { it.identity.name }.joinToString("; ", "[", "]") { "${it.identity.name}=${it.value}" }, "after it")
        expect(Outcome.DONE, reset.result(), "the reset")
        expect("[]", host.header(), "after both")
    },
    "a change has ended once it is on the device" to { directory ->
        val host = Host(directory)
        for (number in 1..50) {
            val call = host.session.onCookies { jar, now -> OK.also { jar.receive(listOf("n=$number; Max-Age=600"), SITE, now) } }
            call.begin().result()
            expect(true, call.outcome.isDone && "\"value\":\"$number\"" in host.text(), "change $number")
        }
        host.session.reset().begin().result()
        expect(emptyList<String>(), host.files(), "files after the end of a reset")
    },
    "a reset answers the requests that wait, and they are never sent" to { directory ->
        val host = Host(directory)
        var asked = 0
        val waiting = List(3) { host.request { asked += 1 } }
        expect(3, host.session.unanswered(), "requests that wait")
        expect(Outcome.DONE, host.session.reset().result(), "the reset")
        expect(List(3) { Outcome.SESSION_RESET }, waiting.map { it.outcome.getNow(null) }, "their answers")
        // Their turn can come at the same moment as the reset.
        waiting.forEach { it.begin().result() }
        expect(0, asked, "requests that were about to be sent")
        expect(Outcome.NETWORK, host.request { asked += 1 }.result(), "a request of the new session")
        expect(1, asked, "and it alone was about to be sent")
        expect(0, host.session.unanswered(), "requests left")
    },
    "a request ends with its work and not with a reset" to { directory ->
        val busy = CountDownLatch(1)
        val begun = CountDownLatch(1)
        val host = Host(directory, list = lazy { begun.countDown().also { busy.await() }.let { publicSuffixes.value } })
        val request = host.request()
        val end = request.begin().toCompletableFuture()
        begun.await()
        expect(false, request.outcome.isDone, "an answer before")
        expect(Outcome.DONE, host.session.reset().result(), "the reset")
        expect(Outcome.SESSION_RESET, request.outcome.getNow(null), "the answer")
        Thread.sleep(50)
        expect(false, end.isDone, "the end before the work is done")
        busy.countDown()
        end.result()
    },
    "nobody waits while the cookies of a response are read" to { directory ->
        val reading = CountDownLatch(1)
        val goOn = CountDownLatch(1)
        val host = Host(directory, list = Watched { if (it == 2) reading.countDown().also { goOn.await() } })
        val answered = host.asks(listOf("a=1; Domain=localhost; Max-Age=600", "b=2; Max-Age=600"))
        val end = answered.begin()
        expect(true, reading.await(20, TimeUnit.SECONDS), "a cookie is read")
        expect(true, endsSoon { host.request().outcome.cancel(false) }, "a request that comes and goes")
        expect(true, endsSoon { expect("[]", host.header(), "the cookies before") }, "another call")
        goOn.countDown()
        end.result()
        expect(setOf("a", "b"), host.names(), "the cookies after")
        expect(setOf("a", "b"), Host(directory).names(), "and in the next process")
    },
    "the cookies of one response are read after those of another, whichever mini app gets it" to { directory ->
        for ((kind, apps) in mapOf("one app" to listOf("a", "a"), "two apps" to listOf("b", "c"))) {
            val arrived = CountDownLatch(2)
            val both = CyclicBarrier(2)
            var together = false
            val list = Watched { if (arrived.count == 0L && runCatching { both.await(1, TimeUnit.SECONDS) }.isSuccess) together = true }
            val hosts = apps.distinct().associateWith { Host(File(directory, it), list = list) }
            val calls = apps.mapIndexed { number, app ->
                hosts.getValue(app).asks(listOf("n$number=1; Domain=localhost")) { arrived.countDown().also { arrived.await() } }
            }
            calls.map { it.begin() }.forEach { it.result() }
            expect(false, together, "$kind: both at the same time")
            expect(setOf("n0", "n1"), hosts.values.flatMap { it.names() }.toSet(), "$kind: the cookies")
        }
    },
    "responses with very many cookies hold up one of another mini app only for a moment" to { directory ->
        // The cookies of the second one are not stored.
        for (domain in listOf("localhost", "elsewhere")) {
            val reading = CountDownLatch(1)
            val goOn = CountDownLatch(1)
            val read = AtomicInteger()
            val long = Host(File(directory, "long $domain"), list = Watched { if (read.incrementAndGet() == 2) reading.countDown().also { goOn.await() } })
            val fields = listOf("a=;domain=$domain,".repeat(12_000))
            val first = long.asks(fields).begin()
            expect(true, reading.await(20, TimeUnit.SECONDS), "$domain: the first cookie is read")
            val second = long.asks(fields).begin()
            untilWaiting(2)
            val before = CompletableFuture<Int>()
            val other = Host(File(directory, "other $domain"), list = Watched { if (it == 2) before.complete(read.get()) })
            val end = other.asks(listOf("b=1; Domain=localhost")).begin()
            untilWaiting(3)
            goOn.countDown()
            // Twice for the requests themselves.
            expect(1_002, before.result(), "$domain: how often the long ones needed the list before")
            listOf(first, second, end).forEach { it.result() }
            expect(24_002, read.get(), "$domain: and in all")
            expect(setOf("b"), other.names(), "$domain: the cookies of the other")
        }
    },
    "a reset leaves none of the cookies that are just read" to { directory ->
        val reading = CountDownLatch(1)
        val goOn = CountDownLatch(1)
        val read = AtomicInteger()
        val host = Host(directory, list = Watched { if (read.incrementAndGet() == 2) reading.countDown().also { goOn.await() } })
        val call = host.asks(listOf("a=;domain=localhost;max-age=600,".repeat(5_000)))
        val end = call.begin()
        expect(true, reading.await(20, TimeUnit.SECONDS), "a cookie is read")
        expect(Outcome.DONE, host.session.reset().result(), "the reset")
        goOn.countDown()
        end.result()
        expect(Outcome.SESSION_RESET, call.outcome.result(), "the answer")
        expect(emptySet<String>(), host.names(), "the cookies")
        expect(emptyList<String>(), host.files(), "the files")
        expect(1_001, read.get(), "how often the list was needed, as nobody needs the rest")
    },
    "requests with very long cookies go one after another, and hold up no others" to { directory ->
        val host = Host(directory)
        // Twenty of the longest. Hardly any service would take as much.
        host.receive(*Array(20) { "n$it=${"x".repeat(4_000)}; Path=/long" }, from = CookieTarget("localhost", "/long"))
        val arrived = LinkedBlockingQueue<Int>()
        val goOn = Semaphore(0)
        val calls = List(3) { number -> host.asks(listOf("a$number=1"), path = "/long") { arrived += number; goOn.acquire() } }
        val ends = calls.map { it.begin() }
        val first = arrived.poll(20, TimeUnit.SECONDS)
        expect(2, host.asks(listOf("b=1")).result().size, "the parts of another answer meanwhile")
        expect(null, arrived.poll(300, TimeUnit.MILLISECONDS), "a second one")
        goOn.release()
        val second = arrived.poll(20, TimeUnit.SECONDS)
        expect(true, second != null && second != first, "the next once the first has its answer")
        host.session.reset().result()
        expect(Outcome.SESSION_RESET, calls[3 - first - second!!].outcome.result(), "the last after a reset")
        goOn.release(2)
        ends.forEach { it.result() }
        expect(null, arrived.poll(), "one that is sent after the reset")
    },
    "the end of a document waits for no work on the cookies" to { directory ->
        val host = Host(directory)
        val begun = CountDownLatch(1)
        val goOn = CountDownLatch(1)
        val waiting = host.request()
        val busy = thread { host.session.onCookies { _, _ -> OK.also { begun.countDown().also { goOn.await() } } }.begin() }
        expect(true, begun.await(20, TimeUnit.SECONDS), "work on the cookies")
        expect(true, endsSoon { waiting.outcome.cancel(false) }, "the end")
        goOn.countDown()
        busy.join()
        expect(0, host.session.unanswered(), "requests left")
    },
    "cookies without a path of their own share the one of their address" to { directory ->
        val host = Host(directory)
        host.receive(*Array(100) { "n$it=1" }, from = CookieTarget("shop.example", "/" + "a".repeat(8_000) + "/b"))
        val paths = host.entries().map { it.identity.path }
        expect("/" + "a".repeat(8_000), paths.first(), "the path")
        expect(1, paths.map(System::identityHashCode).distinct().size, "texts for it")
    },
    "the header of a response needs little memory on the way, whatever a service writes" to { directory ->
        // A header has room for as much. What is long is what there can be very much of.
        val room = 262_144 - 1_000
        fun often(part: String, before: String = "") = before + part.repeat((room - before.length) / part.length)
        val kinds = mapOf(
            "cookies" to listOf(often("a=,")), "fields" to List(room / 32) { "a=" }, "attributes" to listOf(often(";b", "a=")),
            "dates" to listOf(often(";expires=Wed, 09 Jun 2027 10:18:14 GMT", "a=")),
            "words in dates" to listOf(often(";expires=" + "x ".repeat(500), "a=")),
            "numbers in dates" to listOf(often(";expires=" + "1 ".repeat(500), "a=")),
            "cookies with a date" to listOf(often("a=;expires=x y z,")), "cookies with a domain" to listOf(often("a=;domain=localhost,")),
            "codings" to listOf(often(",")),
        )
        for ((kind, fields) in kinds) {
            val host = Host(File(directory, kind))
            val call = host.asks(fields, if (kind == "codings") "Content-Encoding" else "Set-Cookie")
            val before = MEMORY.totalThreadAllocatedBytes
            expect(2, call.result().size, "$kind: the parts of the answer")
            val made = (MEMORY.totalThreadAllocatedBytes - before) / 1_048_576
            expect(true, made < 45, "$kind: $made MB")
        }
    },
    "nobody waits while the cookies are written for the mini app, and they need room once" to { directory ->
        val writing = CountDownLatch(1)
        val goOn = CountDownLatch(1)
        val rooms = ArrayList<Int>()
        val host = Host(directory)
        host.receive(*Array(180) { "n$it=${"\"/".repeat(1_000)}; Path=/" })
        val services = host.services { units ->
            rooms += units
            writing.countDown().also { goOn.await() }
            CharBuffer.allocate(units)
        }
        val call = services.take("cookies.get", """{"url":"$SERVICE"}""", null) { true }
        expect(true, endsSoon { call.begin() }, "its begin")
        expect(true, writing.await(20, TimeUnit.SECONDS), "a room for the text")
        expect(true, endsSoon { host.request().outcome.cancel(false) }, "a request that comes and goes")
        goOn.countDown()
        val text = call.outcome.result().single()
        expect(true, rooms.single() - text.length in 0..1, "the room")
        val cookies = JSONObject(text.toString()).getJSONObject("result").getJSONArray("cookies")
        expect(180, cookies.length(), "cookies")
        expect("\"/".repeat(1_000), cookies.getJSONObject(179).getString("value"), "the value of the last one")
    },
    "a mini app gets its cookies, or an error if they are longer than a text may be" to { directory ->
        val host = Host(directory)
        // An address can have 8,192 letters, and its cookies have its path.
        val path = "/" + "p".repeat(8_000)
        val target = CookieTarget("a.shop.example", "$path/")
        val rooms = ArrayList<Int>()
        fun get() = host.services("https://a.shop.example") { units -> CharBuffer.allocate(units).also { rooms += units } }
            .take("cookies.get", """{"url":"https://a.shop.example$path/"}""", null) { true }.runCatching { result().single().toString() }
        expect("{\"kind\":\"result\",\"result\":{\"cookies\":[]}}", get().getOrNull(), "none")
        // All that a value can have: ASCII, and a tab between other letters.
        val letters = "1\t" + (' '..'~').filter { it !in ";," }.joinToString("")
        host.receive("a=$letters", "b=2; HttpOnly", "c=3; Domain=shop.example; Path=/", from = target)
        val expected = listOf(
            mapOf("name" to "a", "value" to letters, "domain" to "a.shop.example", "path" to path, "hostOnly" to true),
            mapOf("name" to "c", "value" to "3", "domain" to "shop.example", "path" to "/", "hostOnly" to false),
        )
        expect(expected, get().map { JSONObject(it).getJSONObject("result").getJSONArray("cookies").toList() }.getOrNull(), "two")
        rooms.clear()
        for (domain in listOf("a.shop.example", "shop.example")) {
            host.receive(*Array(180) { "n$it=${"v".repeat(4_000)}; Domain=$domain" }, from = target)
        }
        expect(true, get().exceptionOrNull()?.cause is IOException, "an error")
        expect(emptyList<Int>(), rooms, "rooms")
    },
    "nothing is left of a request whose document has ended before its turn" to { directory ->
        val host = Host(directory)
        repeat(1_000) { expect(true, host.request().outcome.cancel(false), "request $it") }
        expect(0, host.session.unanswered(), "requests left")
        val lost = host.request()
        expect(Outcome.DONE, host.session.reset().result(), "a reset")
        expect(false, lost.outcome.cancel(false), "its document ends later")
    },
    "without a session a request has its answer at once" to { directory ->
        val host = Host(directory, load = false)
        expect(Outcome.SESSION_RESET, host.request().outcome.getNow(null), "the answer")
    },
    "a response is as long as a text may be, and no longer" to { _ ->
        // Each letter with the number of units that JSON writes for it. Two more are the quotes.
        for ((letter, units) in mapOf("a" to 1, "/" to 1, "\uAC00" to 1, "\uD83D\uDE00" to 2, "\"" to 2, "\n" to 2, "\u0001" to 6)) {
            val most = (4_194_304 - 2) / units
            expect(true, letter.repeat(most) == read(letter.repeat(most)), "the longest of $units units")
            expect(units * letter.repeat(most).length / letter.length, unitsInJson(letter.repeat(most)), "its length in JSON")
            expect(true, runCatching { read(letter.repeat(most + 1)) }.exceptionOrNull() is IOException, "one more")
        }
    },
    "the text of a response gets its room before all of it is there, and no more than it can need" to { _ ->
        for ((length, room) in mapOf(0 to 0, 1 to 1, 1_000 to 1_000, AHEAD - 1 to AHEAD - 1, AHEAD to 2_000_000, 2_000_000 to 2_000_000)) {
            // Three octets for each letter.
            val rooms = ArrayList<Int>()
            val left = Buffer().writeUtf8("\uAC00".repeat(length / 3) + "x".repeat(length % 3))
            val text = readText((left as Source).buffer(), 2_000_000) { units ->
                rooms += units
                expect(true, left.size >= length - AHEAD - 8_192, "$length octets: what has come before there is a room")
                CharBuffer.allocate(units)
            }
            expect(length / 3 + length % 3, text.length, "$length octets: the length of the text")
            expect(listOf(room), rooms, "$length octets: the rooms")
        }
    },
    "a body is sent in UTF-8, whatever stands where a piece ends" to { _ ->
        for (letter in listOf("a", "\u00e9", "\uAC00", "\uD83D\uDE00")) for (before in PIECE - 3..PIECE + 3) for (count in listOf(0, 1, PIECE, 3 * PIECE)) {
            val text = "x".repeat(before) + letter.repeat(count)
            // A long one comes in a buffer, and its text does not begin at the start of the memory.
            for (body in listOf(TextBody(text), TextBody(CharBuffer.wrap("x$text").apply { position(1) }))) {
                val sent = Buffer().also(body::writeTo).readByteArray()
                expect(true, sent.contentEquals(text.toByteArray()), "$count times $letter after $before")
                expect(sent.size.toLong(), body.contentLength(), "its length")
            }
        }
    },
    "a call that waits keeps its text, and nothing that it makes of it" to { directory ->
        // An address of many parts and a list of many fields need many times as much as their text.
        val url = "https://shop.example" + "/a".repeat(4_000)
        val fields = (1..1_000).joinToString(",") { "\"h$it\":\"\"" }
        val name = "\"name\":\"n\",\"path\":\"/\""
        val services = NativeServices(Host(directory).session, ServiceOrigins.of(listOf("https://shop.example"))!!)
        for ((method, rest) in mapOf(
            "http.request" to "\"method\":\"GET\",\"headers\":{$fields},\"credentials\":\"include\"", "cookies.get" to "\"x\":1",
            "cookies.set" to "$name,\"value\":\"v\"", "cookies.delete" to "$name,\"domain\":\"shop.example\",\"hostOnly\":true",
        )) {
            // All calls have the same text here.
            val params = "{\"url\":\"$url\",$rest}"
            val before = live()
            val waiting = List(500) { services.take(method, params, null) { true } }
            val each = (live() - before) / waiting.size
            expect(true, each < 2_000, "$method: $each octets for each that waits")
            expect(0, waiting.count { it.outcome.isDone }, "$method: those that wait")
        }
    },
    "nothing keeps what was sent or received by a request that has ended" to { directory ->
        val host = Host(directory)
        host.receive("a=1", from = CookieTarget("127.0.0.1", "/"))
        // OkHttp's timer holds on to the exchange until the time is over that the request would have had.
        val (exchange, body) = host.sendsInVain("x".repeat(1_000_000))
        for (attempt in 1..50) {
            System.gc()
            if (body.get() == null) break
            Thread.sleep(20)
        }
        expect(null, body.get()?.length, "units of the body that are left")
        expect("", exchange.field("cookies").get(exchange), "the cookies that are left")
        for (status in listOf(200, 600)) {
            var answered: ServiceExchange? = null
            val outcome = host.asks(listOf("b=1"), status = status, made = { answered = it }).result()
            expect(status == 600, outcome == Outcome.NETWORK, "$status: a status that no mini app gets")
            expect(listOf<String>(), answered!!.receivedCookies, "$status: what is left of the header")
        }
    },
    "a response in wrong UTF-8 fails, wherever it is wrong" to { _ ->
        val wrong = listOf("80", "c3", "c080", "eab0", "eab041", "eda080", "f09f98", "f0808080", "f4908080", "ff", "fe", "c328")
        for (octets in wrong.map { hex -> hex.chunked(2).map { it.toInt(16).toByte() }.toByteArray() }) {
            for (before in listOf(0, 1) + (PIECE - 4..PIECE + 4)) for (after in listOf("", "a", "\uAC00".repeat(PIECE))) {
                val body = "x".repeat(before).toByteArray() + octets + after.toByteArray()
                expect(true, runCatching { read(body) }.exceptionOrNull() is IOException, "${octets.toList()} after $before")
            }
        }
        for (letter in listOf("a", "\u0000", "\u00e9", "\uFEFF", "\uFFFD", "\uAC00", "\uD83D\uDE00")) for (before in PIECE - 3..PIECE + 3) {
            val text = letter + "x".repeat(before) + letter.repeat(PIECE)
            expect(true, text == read(text), "$letter after $before")
        }
        expect("", read(""), "nothing")
    },
    "only an erasing that succeeds ends the loss of a session" to { directory ->
        val host = Host(directory)
        host.block()
        host.session.reset().result()
        expect(true, host.session.erase().fails(), "an erasing that cannot delete")
        expect(host.lost, host.header(), "a call after it")
        host.unblock()
        expect(false, host.session.erase().fails(), "one that can")
        expect("[]", host.header(), "the new session")
        host.receive("a=1; Max-Age=600")
        expect("[a=1]", Host(directory).header(), "the next process")
    },
)

/** What the library makes of a response that has these [octets] as its body. */
private fun read(octets: ByteArray) = readText(Buffer().write(octets), octets.size, CharBuffer::allocate).toString()

private fun read(text: String) = read(text.toByteArray())

/** For each body its code units, and below them its length in JSON and the text of the result beside it. */
private fun writeResponses(file: File) = file.bufferedWriter().use { lines ->
    val letters = (0..0xFFFF).map(Int::toChar).filter { !it.isSurrogate() }.map(Char::toString)
    val special = "a\"\\/\b\t\n\u000c\r\u0000\u007F\u2028\uAC00".map(Char::toString) + "\uD83D\uDE00"
    for (body in letters + special.flatMap { first -> special.map { first + it } } + "") {
        val (text, beside) = Outcome.response(200, JSONObject().put("server", "x"), body)
        expect(body, beside, "the body beside the text")
        lines.write(body.map { "%04x".format(it.code) }.joinToString("") + "\n")
        lines.write("${unitsInJson(body) + "\"\"".length} $text\n")
    }
}

/** The library says on the error output that this is no device. */
private fun startClient() {
    val errors = System.err
    System.setErr(PrintStream(OutputStream.nullOutputStream()))
    ServiceExchange.CLIENT
    System.setErr(errors)
}

fun main(args: Array<String>) {
    publicSuffixes = lazy { PublicSuffixList.of(File(args[0]).readBytes()) }
    startClient()
    writeResponses(File(args[2]))
    for ((name, case) in cases) {
        val directory = File(args[1], name.filter(Char::isLetter)).apply { check(mkdirs()) }
        val before = failures.size
        runCatching { case(directory) }.onFailure { failures += "stopped: $it" }
        println((if (failures.size == before) "ok      " else "FAILED  ") + name)
        failures.drop(before).forEach { println("          $it") }
    }
    println("${cases.size} cases, $checks checks, ${failures.size} failed")
    if (failures.isNotEmpty()) kotlin.system.exitProcess(1)
}
