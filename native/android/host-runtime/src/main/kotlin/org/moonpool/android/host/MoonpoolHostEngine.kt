package org.moonpool.android.host

import android.content.Context
import android.util.Log
import androidx.javascriptengine.JavaScriptSandbox
import java.util.concurrent.ExecutionException

/**
 * The app-wide owner of the private JavaScript sandbox connection (ADR 0025).
 * One engine is live per process. Each Portal gets its own isolate through
 * [createPortalRuntime]; guest code never runs in this sandbox.
 */
class MoonpoolHostEngine private constructor(
    private val sandbox: JavaScriptSandbox,
    private val scripts: HostScripts,
    /** A02: every known engine feature and whether this device supports it. */
    val features: Map<String, Boolean>,
) : AutoCloseable {

    sealed interface Connection {
        class Connected(val engine: MoonpoolHostEngine) : Connection

        /** [detail] is an exception class name at most, never a message. */
        class Refused(val reason: RefusalReason, val detail: String? = null) : Connection
    }

    enum class RefusalReason {
        UNSUPPORTED,
        ALREADY_CONNECTED,
        BUNDLE_INTEGRITY,
        CONNECTION_FAILED,
        MISSING_FEATURE,
    }

    private val lock = Any()
    private var closed = false
    private var nextRuntimeId = 1
    private val runtimes = mutableSetOf<PortalHostRuntime>()
    private val whenClosed = mutableListOf<() -> Unit>()
    private var finished = false

    /**
     * True once this engine starts no more runtimes. If nobody has called [close], its process has
     * ended: the system needed the memory, or one runtime used too much of it. Every runtime ends then, and a new
     * engine may [connect] at once. A listener that hears of such an end finds true here.
     */
    val isClosed: Boolean get() = synchronized(lock) { closed }

    /**
     * Starts loading a new Portal runtime. [listener] receives every event on
     * that runtime's own executor. Throws [IllegalStateException] after [close].
     */
    fun createPortalRuntime(listener: PortalHostListener): PortalHostRuntime = synchronized(lock) {
        check(!closed) { "the host engine is closed" }
        PortalHostRuntime(nextRuntimeId++, sandbox.createIsolate(), scripts, listener, ::forget, ::lost).also {
            runtimes += it
            // Before another thread can close the engine, and with it the isolate. This only queues work.
            it.start()
        }
    }

    /** Called by each runtime as the last step of its retirement. */
    private fun forget(runtime: PortalHostRuntime) {
        val unused: Pair<StorageProvider, StoragePartition>?
        val last = synchronized(lock) {
            runtimes -= runtime
            unused = runtime.values.takeIf { values -> runtimes.none { it.values == values } }
            closed && runtimes.isEmpty()
        }
        try {
            unused?.let { (storage, partition) -> storage.release(partition) }
        } catch (failure: Exception) {
            Log.e("Moonpool", "the host's storage failed to close", failure)
        }
        if (last) finishClose()
    }

    /**
     * The sandbox process has ended. Closing the connection tells every isolate, so each runtime
     * retires on its own thread and none waits for another. A new engine need not wait for them.
     */
    private fun lost() {
        val last = synchronized(lock) {
            sandbox.close()
            release(this)
            closed = true
            runtimes.isEmpty()
        }
        // Otherwise the last runtime does it. It may have gone before the news came.
        if (last) finishClose()
    }

    override fun close() = close(null)

    /**
     * Retires every live runtime. Each closes its own port and isolate first;
     * after the last one, the sandbox connection is closed and a new engine
     * may connect. [onClosed] runs then, on the thread that finished closing.
     */
    fun close(onClosed: (() -> Unit)?) {
        val live = synchronized(lock) {
            if (finished) {
                null
            } else {
                if (onClosed != null) whenClosed += onClosed
                if (closed) return
                closed = true
                runtimes.toList()
            }
        }
        if (live == null) {
            // Already closed: answer at once instead of never.
            onClosed?.invoke()
            return
        }
        if (live.isEmpty()) {
            finishClose()
            return
        }
        live.forEach { it.retire(PortalHostRuntime.RetireCause.ENGINE_CLOSED) }
    }

    private fun finishClose() {
        try {
            sandbox.close()
        } finally {
            release(this)
            val callbacks = synchronized(lock) {
                finished = true
                whenClosed.toList().also { whenClosed.clear() }
            }
            callbacks.forEach { it() }
        }
    }

    companion object {
        private val REQUIRED_FEATURES = listOf(
            JavaScriptSandbox.JS_FEATURE_PROMISE_RETURN,
            JavaScriptSandbox.JS_FEATURE_MESSAGE_PORTS,
            // The bundle goes in without it only while no other long text is on its way.
            JavaScriptSandbox.JS_FEATURE_EVALUATE_WITHOUT_TRANSACTION_LIMIT,
            JavaScriptSandbox.JS_FEATURE_EVALUATE_FROM_FD,
        )
        private val KNOWN_FEATURES = listOf(
            JavaScriptSandbox.JS_FEATURE_ISOLATE_TERMINATION,
            JavaScriptSandbox.JS_FEATURE_PROMISE_RETURN,
            JavaScriptSandbox.JS_FEATURE_PROVIDE_CONSUME_ARRAY_BUFFER,
            JavaScriptSandbox.JS_FEATURE_WASM_COMPILATION,
            JavaScriptSandbox.JS_FEATURE_ISOLATE_MAX_HEAP_SIZE,
            JavaScriptSandbox.JS_FEATURE_EVALUATE_WITHOUT_TRANSACTION_LIMIT,
            JavaScriptSandbox.JS_FEATURE_CONSOLE_MESSAGING,
            JavaScriptSandbox.JS_FEATURE_EVALUATE_FROM_FD,
            JavaScriptSandbox.JS_FEATURE_MESSAGE_PORTS,
        )

        /** The live engine, or a token while a connection is being made. */
        private var owner: Any? = null

        @JvmStatic
        fun isSupported(): Boolean = JavaScriptSandbox.isSupported()

        /**
         * Connects the process's single engine. [callback] runs on the main
         * thread. Every failure is a [Connection.Refused]: there is no fallback.
         */
        @JvmStatic
        fun connect(context: Context, callback: (Connection) -> Unit) {
            val app = context.applicationContext
            val main = app.mainExecutor
            fun refuse(reason: RefusalReason, detail: String? = null) =
                main.execute { callback(Connection.Refused(reason, detail)) }

            if (!JavaScriptSandbox.isSupported()) {
                refuse(RefusalReason.UNSUPPORTED)
                return
            }
            val token = Any()
            val reserved = synchronized(this) {
                (owner == null).also { if (it) owner = token }
            }
            if (!reserved) {
                refuse(RefusalReason.ALREADY_CONNECTED)
                return
            }
            val scripts = HostScripts.load(app)
            if (scripts == null) {
                release(token)
                refuse(RefusalReason.BUNDLE_INTEGRITY)
                return
            }
            val future = try {
                JavaScriptSandbox.createConnectedInstanceAsync(app)
            } catch (error: RuntimeException) {
                release(token)
                refuse(RefusalReason.CONNECTION_FAILED, error.javaClass.simpleName)
                return
            }
            future.addListener({
                var sandbox: JavaScriptSandbox? = null
                val connection = try {
                    val connected = future.get()
                    sandbox = connected
                    val features = KNOWN_FEATURES.associateWith { connected.isFeatureSupported(it) }
                    if (REQUIRED_FEATURES.any { features[it] != true }) {
                        Connection.Refused(RefusalReason.MISSING_FEATURE)
                    } else {
                        MoonpoolHostEngine(connected, scripts, features).also { engine ->
                            synchronized(this) { owner = engine }
                        }.let { Connection.Connected(it) }
                    }
                } catch (error: ExecutionException) {
                    Connection.Refused(RefusalReason.CONNECTION_FAILED, (error.cause ?: error).javaClass.simpleName)
                } catch (error: RuntimeException) {
                    Connection.Refused(RefusalReason.CONNECTION_FAILED, error.javaClass.simpleName)
                }
                // A refusal never keeps the reservation or the sandbox.
                if (connection is Connection.Refused) {
                    runCatching { sandbox?.close() }
                    release(token)
                }
                callback(connection)
            }, main)
        }

        private fun release(expected: Any) {
            synchronized(this) {
                if (owner === expected) owner = null
            }
        }
    }
}
