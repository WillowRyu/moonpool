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
     * [retireOnFirstText] retires the runtime from inside its first host-text
     * callback (A10). It first holds the runtime's executor for [HOLD_MS], so
     * the later host texts are already queued behind it when retirement starts.
     */
    private class Recorder(private val retireOnFirstText: Boolean = false) : PortalHostListener {
        val loaded = CompletableFuture<String>()
        val configured = CompletableFuture<Unit>()
        val retired = CompletableFuture<PortalHostRuntime.RetireCause>()
        private val lock = Object()
        private val texts = mutableListOf<String>()
        private val threads = linkedSetOf<String>()
        private var mainThreadCallbacks = 0
        private var foreignThreadCallbacks = 0
        private var retiredFromCallback = false
        var textsAfterRetiring = 0
            private set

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

        override fun onHostText(runtime: PortalHostRuntime, text: String) {
            observe(runtime)
            synchronized(lock) {
                if (retiredFromCallback) textsAfterRetiring++
                texts += text
                lock.notifyAll()
            }
            if (retireOnFirstText && !retiredFromCallback) {
                Thread.sleep(HOLD_MS)
                synchronized(lock) { retiredFromCallback = true }
                runtime.retire()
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

        fun threadReport() = synchronized(lock) {
            JSONObject()
                .put("threads", JSONArray(threads.toList()))
                .put("mainThreadCallbacks", mainThreadCallbacks)
                .put("foreignThreadCallbacks", foreignThreadCallbacks)
        }
    }

    private inner class Scenario(private val run: String) {
        private val report = JSONObject()
        private val vectors = JSONObject(assets.open("t36-vectors.json").use {
            it.readBytes().toString(Charsets.UTF_8)
        })
        private val generation = vectors.getString("documentGeneration")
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
                stage = "invalid generation"
                report.put("invalidGeneration", invalidGeneration(engine))
                stage = "cycles"
                val cycles = JSONArray()
                repeat(CYCLES) { cycles.put(cycle(engine)) }
                report.put("cycles", cycles)
                stage = "retire while busy"
                report.put("retireWhileBusy", retireWhileBusy(engine))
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

        private fun config(key: String) = vectors.getJSONObject("configs").getJSONObject(key).toString()

        private fun inputs(key: String): List<String> {
            val list = vectors.getJSONArray(key)
            return (0 until list.length()).map { list.getJSONObject(it).getString("input") }
        }

        private fun outputCount(key: String): Int {
            val list = vectors.getJSONArray(key)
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

        private fun configure(runtime: PortalHostRuntime, recorder: Recorder, key: String) {
            runtime.configure(config(key), generation)
            recorder.configured.get(WAIT_SECONDS, TimeUnit.SECONDS)
        }

        private fun deliver(runtime: PortalHostRuntime, key: String) =
            JSONArray(inputs(key).map { runtime.deliverVerifiedGuestText(it).name })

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
                        "receiveEvaluations" to it.receiveEvaluations,
                        "hostTexts" to it.hostTexts,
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
                .put("callbacks", recorder.threadReport())

        /** A05–A10 with two live runtimes. */
        private fun runAandB(engine: MoonpoolHostEngine) {
            stage = "A load"
            val (a, aRecorder) = start(engine)
            val aEntry = JSONObject().put("loadCheck", JSONObject(aRecorder.loaded.get()))
            aEntry.put("stateBeforeConfiguration", readState(a))
            aEntry.put("beforeConfiguration",
                a.deliverVerifiedGuestText(vectors.getString("beforeConfiguration")).name)
            Thread.sleep(QUIET_MS)
            aEntry.put("receiveEvaluationsBeforeConfiguration", a.counters().receiveEvaluations)
            aEntry.put("textsBeforeConfiguration", aRecorder.texts().size)
            stage = "A configure"
            configure(a, aRecorder, "a")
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
            aEntry.put("afterRetirement", a.deliverVerifiedGuestText(inputs("a")[1]).name)
            aEntry.put("stateAfterRetirement", readState(a))

            bEntry.put("deliveriesAfterARetired", deliver(b, "bAfterARetired"))
            bRecorder.awaitTexts(outputCount("b") + outputCount("bAfterARetired"))
            retire(b, bRecorder, bEntry)

            report.put("a", finish(a, aRecorder, aEntry))
            report.put("b", finish(b, bRecorder, bEntry))
        }

        /** A07: a generation the kernel rejects retires the runtime. */
        private fun invalidGeneration(engine: MoonpoolHostEngine): JSONObject {
            val (runtime, recorder) = start(engine)
            val entry = JSONObject()
            runtime.configure(config("a"), vectors.getString("invalidDocumentGeneration"))
            entry.put("retireCause", recorder.retired.get(WAIT_SECONDS, TimeUnit.SECONDS).name)
            entry.put("terminated", runtime.awaitTermination(WAIT_SECONDS, TimeUnit.SECONDS))
            entry.put("configured", recorder.configured.isDone && !recorder.configured.isCompletedExceptionally)
            entry.put("afterFailure", runtime.deliverVerifiedGuestText(inputs("a")[0]).name)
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
         * A10: retiring inside the first host-text callback, with the other
         * vector deliveries queued, lets no later host text reach the listener.
         */
        private fun retireWhileBusy(engine: MoonpoolHostEngine): JSONObject {
            val recorder = Recorder(retireOnFirstText = true)
            val runtime = engine.createPortalRuntime(recorder)
            recorder.loaded.get(WAIT_SECONDS, TimeUnit.SECONDS)
            configure(runtime, recorder, "a")
            val entry = JSONObject().put("deliveries", deliver(runtime, "a"))
            entry.put("retireCause", recorder.retired.get(WAIT_SECONDS, TimeUnit.SECONDS).name)
            entry.put("terminated", runtime.awaitTermination(WAIT_SECONDS, TimeUnit.SECONDS))
            Thread.sleep(QUIET_MS)
            entry.put("textsAfterRetiring", recorder.textsAfterRetiring)
            return finish(runtime, recorder, entry)
        }

        /**
         * A12: closing the engine retires a live runtime first, then closes the
         * sandbox. A closed engine refuses runtimes; a new engine can connect.
         */
        private fun closeEngine(engine: MoonpoolHostEngine): JSONObject {
            val (live, liveRecorder) = start(engine)
            configure(live, liveRecorder, "a")
            live.deliverVerifiedGuestText(inputs("a")[0])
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
    }
}
