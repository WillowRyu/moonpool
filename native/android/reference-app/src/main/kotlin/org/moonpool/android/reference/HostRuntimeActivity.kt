package org.moonpool.android.reference

import android.app.Activity
import android.os.Build
import android.os.Bundle
import android.os.Looper
import android.webkit.WebView
import android.widget.TextView
import java.io.File
import java.util.Locale
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject
import org.moonpool.android.host.MoonpoolHostEngine
import org.moonpool.android.host.PortalHostListener
import org.moonpool.android.host.PortalHostRuntime
import org.moonpool.android.host.StoragePartition

/**
 * T36 reference scenarios. A driver thread exercises the host-runtime library
 * and writes `files/t36-report.json`; `verify_t36.py` checks the criteria.
 * There is no guest WebView: verified guest text comes from the shared vectors.
 */
class HostRuntimeActivity : Activity() {
    private lateinit var status: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val run = intent.getStringExtra("run")
        require(run == "first" || run == "repeat") { "unknown run" }
        status = TextView(this).apply {
            textSize = 19f
            setPadding(20, 100, 20, 30)
        }
        setContentView(status)
        reportFile().delete()
        show("T36 / $run / starting")
        Thread({ Scenario(run).execute() }, "MoonpoolT36Driver").start()
    }

    private fun reportFile() = File(filesDir, REPORT)

    private fun show(text: String) = runOnUiThread { status.text = text }

    /**
     * Collects one runtime's events and where each callback ran.
     * [onFirstText] runs inside the first host-text callback (A10 and A13),
     * after the runtime's executor was held for [HOLD_MS], so everything that
     * the isolate says about the text it has read is already queued behind it.
     * A recorder that [keeps] the host texts leaves it to the scenario to say that one is [gone] (A15).
     */
    private class Recorder(
        private val keeps: Boolean = false,
        private val onFirstText: ((PortalHostRuntime) -> Unit)? = null,
    ) : PortalHostListener {
        val loaded = CompletableFuture<String>()
        val configured = CompletableFuture<Unit>()
        val retired = CompletableFuture<PortalHostRuntime.RetireCause>()
        private val lock = Object()
        private val texts = mutableListOf<String>()
        private val generations = mutableListOf<String>()
        private val kept = mutableListOf<() -> Unit>()
        private val threads = linkedSetOf<String>()
        private var mainThreadCallbacks = 0
        private var foreignThreadCallbacks = 0
        private var acted = false

        private fun observe(runtime: PortalHostRuntime) = synchronized(lock) {
            val thread = Thread.currentThread()
            threads += thread.name
            if (Looper.myLooper() == Looper.getMainLooper()) mainThreadCallbacks++
            if (thread.name != runtime.workerThreadName) foreignThreadCallbacks++
        }

        override fun onLoaded(runtime: PortalHostRuntime, loadCheck: String) {
            observe(runtime)
            loaded.complete(loadCheck)
        }

        override fun onConfigured(runtime: PortalHostRuntime) {
            observe(runtime)
            configured.complete(Unit)
        }

        override fun onHostText(runtime: PortalHostRuntime, documentGeneration: String, text: String, gone: () -> Unit) {
            observe(runtime)
            if (!keeps) gone()
            synchronized(lock) {
                texts += text
                generations += documentGeneration
                kept += gone
                lock.notifyAll()
            }
            if (onFirstText != null && !acted) {
                acted = true
                Thread.sleep(HOLD_MS)
                onFirstText.invoke(runtime)
            }
        }

        override fun onRetired(runtime: PortalHostRuntime, cause: PortalHostRuntime.RetireCause) {
            observe(runtime)
            retired.complete(cause)
            // Waits for a later phase end at once, naming the cause and failure class.
            val stopped = RetiredException("retired: ${cause.name} (${runtime.failure})")
            loaded.completeExceptionally(stopped)
            configured.completeExceptionally(stopped)
        }

        /** Waits for [count] texts, then a quiet period that would expose extras. */
        fun awaitTexts(count: Int): List<String> {
            val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(10)
            synchronized(lock) {
                while (texts.size < count) {
                    val remaining = TimeUnit.NANOSECONDS.toMillis(deadline - System.nanoTime())
                    check(remaining > 0) { "expected $count host texts, got ${texts.size}" }
                    lock.wait(remaining)
                }
            }
            Thread.sleep(QUIET_MS)
            return texts()
        }

        fun texts(): List<String> = synchronized(lock) { texts.toList() }

        fun generations(): List<String> = synchronized(lock) { generations.toList() }

        /** The host text number [index] has left the host. */
        fun gone(index: Int) = synchronized(lock) { kept[index] }()

        fun threadReport() = synchronized(lock) {
            JSONObject()
                .put("threads", JSONArray(threads.toList()))
                .put("mainThreadCallbacks", mainThreadCallbacks)
                .put("foreignThreadCallbacks", foreignThreadCallbacks)
        }
    }

    private inner class Scenario(private val run: String) {
        private val report = JSONObject()
        private val vectors = asset("t36-vectors.json")
        private val documents = asset("t36-documents.json")
        private val firstGeneration = vectors.getString("documentGeneration")
        private var stage = "start"

        fun execute() {
            try {
                describeDevice()
                stage = "connect"
                report.put("supported", MoonpoolHostEngine.isSupported())
                val engine = when (val connection = connect()) {
                    is MoonpoolHostEngine.Connection.Connected -> connection.engine
                    is MoonpoolHostEngine.Connection.Refused -> {
                        report.put("connection", refusal(connection))
                        return
                    }
                }
                report.put("connection", JSONObject().put("result", "connected"))
                report.put("features", JSONObject(engine.features))
                stage = "second connection"
                report.put("secondConnection", describe(connect()))
                stage = "runtimes A and B"
                runAandB(engine)
                stage = "unusable configuration"
                report.put("unusableConfiguration", unusableConfiguration(engine))
                stage = "unusable change"
                report.put("unusableChange", unusableChange(engine))
                stage = "replacement"
                report.put("replacement", replacement(engine))
                stage = "cycles"
                val cycles = JSONArray()
                repeat(CYCLES) { cycles.put(cycle(engine)) }
                report.put("cycles", cycles)
                stage = "retire while busy"
                report.put("retireWhileBusy", retireWhileBusy(engine))
                stage = "limits"
                report.put("limits", limits(engine))
                stage = "engine close"
                report.put("engineClose", closeEngine(engine))
            } catch (error: Exception) {
                val cause = (error as? java.util.concurrent.ExecutionException)?.cause ?: error
                report.put("error", JSONObject()
                    .put("stage", stage)
                    .put("class", cause.javaClass.simpleName)
                    .put("detail", (cause as? RetiredException)?.message))
            } finally {
                report.put("run", run).put("complete", true)
                val file = reportFile()
                val temporary = File(filesDir, "$REPORT.tmp")
                temporary.writeText(asciiJson(report.toString(2)))
                temporary.renameTo(file)
                val outcome = if (report.has("error")) "stopped at $stage" else "complete"
                show("T36 / $run / $outcome")
            }
        }

        private fun describeDevice() {
            val webView = WebView.getCurrentWebViewPackage()
            report.put("platform", "android")
                .put("os", Build.VERSION.RELEASE)
                .put("sdk", Build.VERSION.SDK_INT)
                .put("model", Build.MODEL)
                .put("abi", Build.SUPPORTED_ABIS.firstOrNull())
                .put("webView", webView?.versionName)
                .put("webViewPackage", webView?.packageName)
        }

        private fun connect(): MoonpoolHostEngine.Connection {
            val result = CompletableFuture<MoonpoolHostEngine.Connection>()
            MoonpoolHostEngine.connect(this@HostRuntimeActivity) { result.complete(it) }
            return result.get(WAIT_SECONDS, TimeUnit.SECONDS)
        }

        private fun refusal(refused: MoonpoolHostEngine.Connection.Refused) = JSONObject()
            .put("result", "refused")
            .put("reason", refused.reason.name)
            .put("detail", refused.detail)

        private fun describe(connection: MoonpoolHostEngine.Connection) = when (connection) {
            is MoonpoolHostEngine.Connection.Refused -> refusal(connection)
            is MoonpoolHostEngine.Connection.Connected -> {
                connection.engine.close()
                JSONObject().put("result", "connected")
            }
        }

        private fun config(key: String) = vectors.getJSONObject("configs").getJSONObject(key)

        /** This app has no providers (T42), so nobody hears for whom it is. */
        private fun PortalHostRuntime.configure(config: JSONObject) =
            configure(config.toString(), StoragePartition(config.getJSONObject("manifest").getString("id"), "none"))

        private fun asset(name: String) = JSONObject(assets.open(name).use { it.readBytes().toString(Charsets.UTF_8) })

        private fun cases(key: String) = vectors.optJSONArray(key) ?: documents.getJSONArray(key)

        private fun inputs(key: String): List<String> {
            val list = cases(key)
            return (0 until list.length()).map { list.getJSONObject(it).getString("input") }
        }

        private fun outputCount(key: String): Int {
            val list = cases(key)
            return (0 until list.length()).sumOf { list.getJSONObject(it).getJSONArray("outputs").length() }
        }

        private fun start(engine: MoonpoolHostEngine): Pair<PortalHostRuntime, Recorder> {
            val recorder = Recorder()
            val runtime = engine.createPortalRuntime(recorder)
            recorder.loaded.get(WAIT_SECONDS, TimeUnit.SECONDS)
            return runtime to recorder
        }

        private fun readState(runtime: PortalHostRuntime): Any {
            val result = CompletableFuture<String?>()
            runtime.readState { result.complete(it) }
            return result.get(WAIT_SECONDS, TimeUnit.SECONDS)?.let(::JSONObject) ?: JSONObject.NULL
        }

        /** Configures the runtime and admits its first document, whose generation it returns. */
        private fun configure(runtime: PortalHostRuntime, recorder: Recorder, key: String): String? {
            runtime.configure(config(key))
            recorder.configured.get(WAIT_SECONDS, TimeUnit.SECONDS)
            return runtime.admitDocument()
        }

        private fun deliver(runtime: PortalHostRuntime, key: String, generation: String = firstGeneration) =
            JSONArray(inputs(key).map { runtime.deliverVerifiedGuestText(generation, it).name })

        private fun retire(runtime: PortalHostRuntime, recorder: Recorder, entry: JSONObject) {
            runtime.retire()
            entry.put("retireCause", recorder.retired.get(WAIT_SECONDS, TimeUnit.SECONDS).name)
            entry.put("terminated", runtime.awaitTermination(WAIT_SECONDS, TimeUnit.SECONDS))
        }

        private fun finish(runtime: PortalHostRuntime, recorder: Recorder, entry: JSONObject) =
            entry.put("runtimeId", runtime.runtimeId)
                .put("phase", runtime.phase.name)
                .put("failure", runtime.failure)
                .put("counters", JSONObject(runtime.counters().let {
                    mapOf(
                        "refusedBeforeConfiguration" to it.refusedBeforeConfiguration,
                        "droppedAfterRetirement" to it.droppedAfterRetirement,
                        "staleGuestTexts" to it.staleGuestTexts,
                        "tooLongGuestTexts" to it.tooLongGuestTexts,
                        "guestTextsWithoutRoom" to it.guestTextsWithoutRoom,
                        "receiveEvaluations" to it.receiveEvaluations,
                        "hostTexts" to it.hostTexts,
                        "staleHostTexts" to it.staleHostTexts,
                        "lateMessagesDropped" to it.lateMessagesDropped,
                        "lateCompletionsDropped" to it.lateCompletionsDropped,
                        "closeFailures" to it.closeFailures,
                        "listenerFailures" to it.listenerFailures,
                    )
                }))
                .put("closeCheck", runtime.closeCheck?.let {
                    JSONObject()
                        .put("portAfterClose", it.portAfterClose)
                        .put("isolateAfterClose", it.isolateAfterClose)
                } ?: JSONObject.NULL)
                .put("texts", JSONArray(recorder.texts()))
                .put("textGenerations", JSONArray(recorder.generations()))
                .put("callbacks", recorder.threadReport())

        /** A05–A10 with two live runtimes. */
        private fun runAandB(engine: MoonpoolHostEngine) {
            stage = "A load"
            val (a, aRecorder) = start(engine)
            val aEntry = JSONObject().put("loadCheck", JSONObject(aRecorder.loaded.get()))
            aEntry.put("stateBeforeConfiguration", readState(a))
            aEntry.put("admissionBeforeConfiguration", a.admitDocument() ?: JSONObject.NULL)
            aEntry.put("beforeConfiguration",
                a.deliverVerifiedGuestText(firstGeneration, vectors.getString("beforeConfiguration")).name)
            Thread.sleep(QUIET_MS)
            aEntry.put("receiveEvaluationsBeforeConfiguration", a.counters().receiveEvaluations)
            aEntry.put("textsBeforeConfiguration", aRecorder.texts().size)
            stage = "A configure"
            aEntry.put("admitted", configure(a, aRecorder, "a"))
            stage = "A vectors"
            aEntry.put("deliveries", deliver(a, "a"))
            aRecorder.awaitTexts(outputCount("a"))
            aEntry.put("stateAfterVectors", readState(a))

            stage = "B load and configure"
            val (b, bRecorder) = start(engine)
            val bEntry = JSONObject()
            configure(b, bRecorder, "b")
            bEntry.put("deliveries", deliver(b, "b"))
            bRecorder.awaitTexts(outputCount("b"))

            stage = "A retirement"
            retire(a, aRecorder, aEntry)
            aEntry.put("afterRetirement", a.deliverVerifiedGuestText(firstGeneration, inputs("a")[1]).name)
            aEntry.put("admissionAfterRetirement", a.admitDocument() ?: JSONObject.NULL)
            aEntry.put("stateAfterRetirement", readState(a))

            bEntry.put("deliveriesAfterARetired", deliver(b, "bAfterARetired"))
            bRecorder.awaitTexts(outputCount("b") + outputCount("bAfterARetired"))
            retire(b, bRecorder, bEntry)

            report.put("a", finish(a, aRecorder, aEntry))
            report.put("b", finish(b, bRecorder, bEntry))
        }

        /** A07: a configuration the kernel rejects retires the runtime before any document. */
        private fun unusableConfiguration(engine: MoonpoolHostEngine): JSONObject {
            val (runtime, recorder) = start(engine)
            val entry = JSONObject()
            runtime.configure(documents.getJSONObject("otherProfile"))
            entry.put("retireCause", recorder.retired.get(WAIT_SECONDS, TimeUnit.SECONDS).name)
            entry.put("terminated", runtime.awaitTermination(WAIT_SECONDS, TimeUnit.SECONDS))
            entry.put("configured", recorder.configured.isDone && !recorder.configured.isCompletedExceptionally)
            entry.put("afterFailure", runtime.deliverVerifiedGuestText(firstGeneration, inputs("a")[0]).name)
            return finish(runtime, recorder, entry)
        }

        /** A14: an environment change before configuration, and one the kernel does not know. */
        private fun unusableChange(engine: MoonpoolHostEngine): JSONObject {
            val (runtime, recorder) = start(engine)
            val early = runCatching { runtime.notifyEnvironment("{\"locale\":\"en-GB\"}") }
            val entry = JSONObject().put("beforeConfiguration", early.exceptionOrNull()?.javaClass?.simpleName ?: "accepted")
            runtime.configure(config("a"))
            recorder.configured.get(WAIT_SECONDS, TimeUnit.SECONDS)
            // Without a document nothing is sent, but the change would be in every later handshake.
            runtime.notifyEnvironment("{\"colorScheme\":\"blue\"}")
            entry.put("retireCause", recorder.retired.get(WAIT_SECONDS, TimeUnit.SECONDS).name)
            entry.put("terminated", runtime.awaitTermination(WAIT_SECONDS, TimeUnit.SECONDS))
            return finish(runtime, recorder, entry)
        }

        /**
         * A13: replaces the document inside its first host-text callback. By
         * then its other guest texts wait, and one more joins them before the
         * admission and one comes after it.
         */
        private fun replacement(engine: MoonpoolHostEngine): JSONObject {
            val late = inputs("a").last()
            val replaced = CompletableFuture<JSONObject>()
            val recorder = Recorder(onFirstText = { runtime ->
                replaced.complete(JSONObject()
                    .put("queuedBefore", runtime.deliverVerifiedGuestText(firstGeneration, late).name)
                    .put("second", runtime.admitDocument())
                    .put("sentAfter", runtime.deliverVerifiedGuestText(firstGeneration, late).name))
            })
            val runtime = engine.createPortalRuntime(recorder)
            recorder.loaded.get(WAIT_SECONDS, TimeUnit.SECONDS)
            val entry = JSONObject().put("first", configure(runtime, recorder, "a"))
            entry.put("deliveries", deliver(runtime, "a"))
            entry.put("replacing", replaced.get(WAIT_SECONDS, TimeUnit.SECONDS))
            entry.put("stateOfSecond", readState(runtime))
            entry.put("secondDeliveries", deliver(runtime, "secondDocument", "2"))
            recorder.awaitTexts(1 + outputCount("secondDocument"))
            runtime.endDocument()
            entry.put("sentToEnded", runtime.deliverVerifiedGuestText("2", inputs("secondDocument").last()).name)
            entry.put("stateAfterEnd", readState(runtime))
            retire(runtime, recorder, entry)
            return finish(runtime, recorder, entry)
        }

        /** A11: a fresh runtime accepts request id 1 again. */
        private fun cycle(engine: MoonpoolHostEngine): JSONObject {
            val (runtime, recorder) = start(engine)
            val entry = JSONObject()
            configure(runtime, recorder, "a")
            entry.put("deliveries", deliver(runtime, "cycle"))
            recorder.awaitTexts(outputCount("cycle"))
            retire(runtime, recorder, entry)
            return finish(runtime, recorder, entry)
        }

        /**
         * A10: retiring inside the first host-text callback drops the other
         * vector deliveries, which wait, and lets no later host text reach the listener.
         */
        private fun retireWhileBusy(engine: MoonpoolHostEngine): JSONObject {
            val recorder = Recorder(onFirstText = { it.retire() })
            val runtime = engine.createPortalRuntime(recorder)
            recorder.loaded.get(WAIT_SECONDS, TimeUnit.SECONDS)
            configure(runtime, recorder, "a")
            val entry = JSONObject().put("deliveries", deliver(runtime, "a"))
            entry.put("retireCause", recorder.retired.get(WAIT_SECONDS, TimeUnit.SECONDS).name)
            entry.put("terminated", runtime.awaitTermination(WAIT_SECONDS, TimeUnit.SECONDS))
            Thread.sleep(QUIET_MS)
            return finish(runtime, recorder, entry)
        }

        /** A15: what a runtime holds for its document, in texts and in code units (SPEC §4.8.1). */
        private fun limits(engine: MoonpoolHostEngine): JSONObject {
            val recorder = Recorder(keeps = true)
            val runtime = engine.createPortalRuntime(recorder)
            recorder.loaded.get(WAIT_SECONDS, TimeUnit.SECONDS)
            // No document here initializes, so each request gets its error, and nothing else happens.
            fun send(generation: String, id: Int, length: Int = 0): String {
                val text = """{"jsonrpc":"2.0","id":$id,"method":"portal.ping","documentGeneration":"$generation"}"""
                return runtime.deliverVerifiedGuestText(generation, text.padEnd(length)).name
            }
            val longest = PortalHostRuntime.LONGEST_GUEST_TEXT
            val entry = JSONObject().put("first", configure(runtime, recorder, "a"))

            entry.put("texts sent", JSONArray(List(HELD_TEXTS + 1) { send("1", 1 + it) }))
            recorder.awaitTexts(HELD_TEXTS)
            entry.put("none has gone", send("1", HELD_TEXTS + 2))
            repeat(2) { recorder.gone(7) }
            entry.put("one has gone", JSONArray(List(2) { send("1", HELD_TEXTS + 3 + it) }))
            recorder.awaitTexts(HELD_TEXTS + 1)

            entry.put("second", runtime.admitDocument())
            // What was held has ended with its document. This must not make room a second time.
            repeat(HELD_TEXTS) { recorder.gone(it) }
            val replaced = CompletableFuture<String?>()
            // The runtime reads nothing while this runs on its executor. It reads the first of the long texts when it
            // has asked for its state again, and the document is replaced with that answer, long before the text is read.
            runtime.readState {
                runtime.readState { replaced.complete(runtime.admitDocument()) }
                val lengths = listOf(longest + 1, longest, longest, HELD_UNITS - 2 * longest, 0)
                entry.put("units sent", JSONArray(lengths.mapIndexed { index, length -> send("2", 1 + index, length) }))
            }
            entry.put("third", replaced.get(WAIT_SECONDS, TimeUnit.SECONDS))
            entry.put("longest", send("3", 1, longest))
            recorder.awaitTexts(HELD_TEXTS + 2)
            retire(runtime, recorder, entry)
            return finish(runtime, recorder, entry).put("texts", recorder.texts().size)
                .put("lastText", recorder.texts().last()).put("textGenerations", JSONArray(recorder.generations().distinct()))
        }

        /**
         * A12: closing the engine retires a live runtime first, then closes the
         * sandbox. A closed engine refuses runtimes; a new engine can connect.
         */
        private fun closeEngine(engine: MoonpoolHostEngine): JSONObject {
            val (live, liveRecorder) = start(engine)
            configure(live, liveRecorder, "a")
            live.deliverVerifiedGuestText(firstGeneration, inputs("a")[0])
            liveRecorder.awaitTexts(1)
            val closed = CompletableFuture<String>()
            engine.close { closed.complete(Thread.currentThread().name) }
            val entry = JSONObject()
            entry.put("closedOn", closed.get(WAIT_SECONDS, TimeUnit.SECONDS))
            val liveEntry = JSONObject()
                .put("retireCause", liveRecorder.retired.get(WAIT_SECONDS, TimeUnit.SECONDS).name)
                .put("terminated", live.awaitTermination(WAIT_SECONDS, TimeUnit.SECONDS))
            entry.put("live", finish(live, liveRecorder, liveEntry))
            val created = try {
                engine.createPortalRuntime(Recorder())
                "created"
            } catch (error: IllegalStateException) {
                error.javaClass.simpleName
            }
            entry.put("createAfterClose", created)
            entry.put("reconnect", describe(connect()))
            return entry
        }
    }

    private class RetiredException(message: String) : IllegalStateException(message)

    /**
     * Escapes every non-ASCII UTF-16 code unit. Non-ASCII characters can only
     * occur inside JSON strings, so the report keeps exact code units, even an
     * unpaired surrogate that a UTF-8 file write would replace.
     */
    private fun asciiJson(json: String) = buildString(json.length) {
        for (unit in json) {
            if (unit.code < 0x7f) append(unit) else append(String.format(Locale.ROOT, "\\u%04x", unit.code))
        }
    }

    private companion object {
        const val REPORT = "t36-report.json"
        const val CYCLES = 5
        const val WAIT_SECONDS = 20L
        const val QUIET_MS = 300L
        const val HOLD_MS = 500L

        /** SPEC §4.8.1. */
        const val HELD_TEXTS = 1_100
        const val HELD_UNITS = 9_437_184
    }
}
