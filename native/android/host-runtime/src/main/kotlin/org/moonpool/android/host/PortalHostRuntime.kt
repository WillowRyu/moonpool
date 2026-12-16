package org.moonpool.android.host

import android.annotation.SuppressLint
import androidx.javascriptengine.JavaScriptIsolate
import androidx.javascriptengine.Message
import androidx.javascriptengine.MessagePort
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executor
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference
import org.json.JSONException
import org.json.JSONObject

/**
 * Receives one runtime's events, always on that runtime's own executor.
 * [PortalHostRuntime.retire] waits for a callback that is already running, so
 * a callback must not block on a thread that may retire the runtime. A
 * callback that throws retires the runtime; the exception is not rethrown.
 */
interface PortalHostListener {
    /** [loadCheck] is public JSON text from the adapter's load check. */
    fun onLoaded(runtime: PortalHostRuntime, loadCheck: String)

    fun onConfigured(runtime: PortalHostRuntime)

    /** Exact host JSON-RPC text for the guest bound to this runtime. */
    fun onHostText(runtime: PortalHostRuntime, text: String)

    fun onRetired(runtime: PortalHostRuntime, cause: PortalHostRuntime.RetireCause)
}

/**
 * One Portal's private host runtime: a JavaScriptSandbox isolate running the
 * shared host bundle, driven by one serial executor (ADR 0025).
 *
 * Phases only move forward: LOADING, LOADED, CONFIGURING, CONFIGURED, then
 * RETIRED, which is terminal. Guest text has no effect before CONFIGURED.
 */
class PortalHostRuntime internal constructor(
    val runtimeId: Int,
    private val isolate: JavaScriptIsolate,
    private val scripts: HostScripts,
    private val listener: PortalHostListener,
    private val onRetired: (PortalHostRuntime) -> Unit,
) {
    enum class Phase { LOADING, LOADED, CONFIGURING, CONFIGURED, RETIRED }

    enum class Delivery { QUEUED, REFUSED_NOT_CONFIGURED, DROPPED_RETIRED }

    enum class RetireCause {
        REQUESTED,
        LOAD_FAILED,
        CONFIGURE_FAILED,
        INBOUND_FAILED,
        OUTBOUND_FAILED,
        LISTENER_FAILED,
        ENGINE_CLOSED,
    }

    /**
     * Observations for verification. They hold counts, never message text.
     * [lateCompletionsDropped] also counts work of either kind that reaches
     * the executor after it stopped, including port messages.
     */
    data class Counters(
        val refusedBeforeConfiguration: Int,
        val droppedAfterRetirement: Int,
        val receiveEvaluations: Int,
        val hostTexts: Int,
        val lateMessagesDropped: Int,
        val lateCompletionsDropped: Int,
        val closeFailures: Int,
        val listenerFailures: Int,
    )

    /** A10 evidence: what the closed port and isolate did when used again. */
    data class CloseCheck(val portAfterClose: String, val isolateAfterClose: String)

    val workerThreadName = "MoonpoolPortalHost-$runtimeId"
    private val worker: ExecutorService =
        Executors.newSingleThreadExecutor { task -> Thread(task, workerThreadName) }
    private val phaseRef = AtomicReference(Phase.LOADING)
    private var port: MessagePort? = null

    /**
     * Held while a phase check and the listener call it guards run together,
     * and while retirement takes effect. After [retire] returns, no callback
     * other than [PortalHostListener.onRetired] starts.
     */
    private val fence = Any()

    @Volatile
    var closeCheck: CloseCheck? = null
        private set

    /** The class name of the exception that retired this runtime, if any. */
    @Volatile
    var failure: String? = null
        private set

    private val refusedBeforeConfiguration = AtomicInteger()
    private val droppedAfterRetirement = AtomicInteger()
    private val receiveEvaluations = AtomicInteger()
    private val hostTexts = AtomicInteger()
    private val lateMessagesDropped = AtomicInteger()
    private val lateCompletionsDropped = AtomicInteger()
    private val closeFailures = AtomicInteger()
    private val listenerFailures = AtomicInteger()

    /** Work arriving after the worker stops is counted, not run. */
    private val executor = Executor { task ->
        try {
            worker.execute(task)
        } catch (_: RejectedExecutionException) {
            lateCompletionsDropped.incrementAndGet()
        }
    }

    val phase: Phase
        get() = phaseRef.get()

    fun counters() = Counters(
        refusedBeforeConfiguration.get(),
        droppedAfterRetirement.get(),
        receiveEvaluations.get(),
        hostTexts.get(),
        lateMessagesDropped.get(),
        lateCompletionsDropped.get(),
        closeFailures.get(),
        listenerFailures.get(),
    )

    /** A05: evaluate the adapter, then the bundle, then the load check. */
    internal fun start() = executor.execute {
        evaluate(scripts.adapter, RetireCause.LOAD_FAILED) {
            evaluate(scripts.bundle, RetireCause.LOAD_FAILED) {
                evaluate("__moonpoolAndroidHost.loadCheck()", RetireCause.LOAD_FAILED) { report ->
                    if (!isExpectedLoad(report)) {
                        retire(RetireCause.LOAD_FAILED, null)
                        return@evaluate
                    }
                    advance(Phase.LOADING, Phase.LOADED) { listener.onLoaded(this, report) }
                }
            }
        }
    }

    /**
     * Binds this runtime to one admitted guest document. [config] is public
     * JSON text from the trusted registration; [documentGeneration] is the
     * fresh generation the native owner assigned (SPEC §5.2). Allowed once,
     * after [PortalHostListener.onLoaded]. Failure retires the runtime.
     */
    // MoonpoolHostEngine.connect refuses a sandbox without JS_FEATURE_MESSAGE_PORTS,
    // and only a connected engine creates runtimes, so the feature is present here.
    @SuppressLint("RequiresFeature")
    fun configure(config: String, documentGeneration: String) {
        check(phaseRef.compareAndSet(Phase.LOADED, Phase.CONFIGURING)) {
            "configure is allowed once, after loading"
        }
        executor.execute {
            if (phaseRef.get() != Phase.CONFIGURING) return@execute
            // Besides IllegalStateException, a failed binder call surfaces as
            // another RuntimeException after the engine closes the sandbox.
            port = try {
                isolate.createMessageChannel(PORT_NAME, executor, ::onPortMessage)
            } catch (error: RuntimeException) {
                retire(RetireCause.CONFIGURE_FAILED, error)
                return@execute
            }
            val script = "__moonpoolAndroidHost.configure(${jsStringLiteral(config)}, " +
                "${jsStringLiteral(documentGeneration)}, ${jsStringLiteral(PORT_NAME)})"
            evaluate(script, RetireCause.CONFIGURE_FAILED) { result ->
                if (result != "configured") {
                    retire(RetireCause.CONFIGURE_FAILED, null)
                } else {
                    advance(Phase.CONFIGURING, Phase.CONFIGURED) { listener.onConfigured(this) }
                }
            }
        }
    }

    /**
     * Delivers text the native transport already verified for this runtime's
     * document (T40). A06: before configuration nothing is evaluated.
     */
    fun deliverVerifiedGuestText(text: String): Delivery {
        when (phaseRef.get()) {
            Phase.CONFIGURED -> Unit
            Phase.RETIRED -> {
                droppedAfterRetirement.incrementAndGet()
                return Delivery.DROPPED_RETIRED
            }
            else -> {
                refusedBeforeConfiguration.incrementAndGet()
                return Delivery.REFUSED_NOT_CONFIGURED
            }
        }
        val script = "__moonpoolAndroidHost.receive(${jsStringLiteral(text)})"
        executor.execute {
            if (phaseRef.get() != Phase.CONFIGURED) {
                droppedAfterRetirement.incrementAndGet()
                return@execute
            }
            receiveEvaluations.incrementAndGet()
            evaluate(script, RetireCause.INBOUND_FAILED) { result ->
                if (result != "delivered") retire(RetireCause.INBOUND_FAILED, null)
            }
        }
        return Delivery.QUEUED
    }

    /**
     * Reads the adapter's public state JSON. [callback] always runs exactly
     * once: with null after retirement, on the calling thread if this
     * runtime's executor has already stopped.
     */
    fun readState(callback: (String?) -> Unit) {
        // Unlike the counted drops above, a dropped read still answers its caller.
        val answer = { state: String? -> notify { callback(state) } }
        val orNull = Executor { task ->
            try {
                worker.execute(task)
            } catch (_: RejectedExecutionException) {
                answer(null)
            }
        }
        orNull.execute {
            if (phaseRef.get() == Phase.RETIRED) {
                answer(null)
                return@execute
            }
            val future = try {
                isolate.evaluateJavaScriptAsync("__moonpoolAndroidHost.state()")
            } catch (_: RuntimeException) {
                answer(null)
                return@execute
            }
            future.addListener({ answer(runCatching { future.get() }.getOrNull()) }, orNull)
        }
    }

    /** A10: terminal. Fences new work immediately, then closes on the executor. */
    fun retire() = retire(RetireCause.REQUESTED, null)

    internal fun retire(cause: RetireCause, error: Throwable? = null) {
        synchronized(fence) {
            if (phaseRef.getAndSet(Phase.RETIRED) == Phase.RETIRED) return
        }
        if (error != null) failure = error.javaClass.simpleName
        val closing = Runnable {
            try {
                val closedPort = port
                closeQuietly { closedPort?.close() }
                port = null
                closeQuietly { isolate.close() }
                closeCheck = CloseCheck(
                    portAfterClose = closedPort?.let {
                        outcome { it.postMessage(Message.createStringMessage("{}")) }
                    } ?: "none",
                    isolateAfterClose = outcome { isolate.evaluateJavaScriptAsync("0") },
                )
                notify { listener.onRetired(this, cause) }
            } finally {
                onRetired(this)
                worker.shutdown()
            }
        }
        try {
            worker.execute(closing)
        } catch (_: RejectedExecutionException) {
            // Unreachable: only this task shuts the worker down. Kept fail-safe.
            closing.run()
        }
    }

    /** Moves the phase forward and runs [callback] only if retirement did not win. */
    private fun advance(from: Phase, to: Phase, callback: () -> Unit) {
        synchronized(fence) {
            if (phaseRef.compareAndSet(from, to)) notify(callback)
        }
    }

    /** Runs one listener callback; a throwing listener retires this runtime. */
    private fun notify(callback: () -> Unit) {
        try {
            callback()
        } catch (error: RuntimeException) {
            listenerFailures.incrementAndGet()
            retire(RetireCause.LISTENER_FAILED, error)
        }
    }

    private fun outcome(action: () -> Unit): String = try {
        action()
        "accepted"
    } catch (error: RuntimeException) {
        error.javaClass.simpleName
    }

    private fun isExpectedLoad(report: String): Boolean = try {
        val check = JSONObject(report)
        check.optString("protocolVersion") == PROTOCOL_VERSION &&
            check.optString("endpointFactory") == "function" &&
            check.optBoolean("namedPorts")
    } catch (_: JSONException) {
        false
    }

    fun awaitTermination(timeout: Long, unit: TimeUnit): Boolean = worker.awaitTermination(timeout, unit)

    private fun closeQuietly(action: () -> Unit) {
        try {
            action()
        } catch (_: RuntimeException) {
            closeFailures.incrementAndGet()
        }
    }

    private fun onPortMessage(message: Message) {
        if (phaseRef.get() != Phase.CONFIGURED) {
            lateMessagesDropped.incrementAndGet()
            return
        }
        val text = try {
            check(message.type == Message.TYPE_STRING) { "host text must be a string message" }
            JSONObject(message.string).getString("text")
        } catch (error: RuntimeException) {
            retire(RetireCause.OUTBOUND_FAILED, error)
            return
        } catch (error: JSONException) {
            retire(RetireCause.OUTBOUND_FAILED, error)
            return
        }
        synchronized(fence) {
            if (phaseRef.get() != Phase.CONFIGURED) {
                lateMessagesDropped.incrementAndGet()
                return
            }
            hostTexts.incrementAndGet()
            notify { listener.onHostText(this, text) }
        }
    }

    private fun evaluate(script: String, failure: RetireCause, onResult: (String) -> Unit) {
        val future = try {
            isolate.evaluateJavaScriptAsync(script)
        } catch (error: RuntimeException) {
            retire(failure, error)
            return
        }
        future.addListener({
            if (phaseRef.get() == Phase.RETIRED) {
                lateCompletionsDropped.incrementAndGet()
                return@addListener
            }
            val result = try {
                future.get()
            } catch (error: ExecutionException) {
                retire(failure, error.cause ?: error)
                return@addListener
            }
            onResult(result)
        }, executor)
    }

    private companion object {
        const val PORT_NAME = "moonpool.host.outbound"
        const val PROTOCOL_VERSION = "0.2"
    }
}
