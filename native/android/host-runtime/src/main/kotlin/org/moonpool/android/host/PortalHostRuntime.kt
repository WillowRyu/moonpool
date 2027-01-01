package org.moonpool.android.host

import android.annotation.SuppressLint
import androidx.javascriptengine.IsolateStartupParameters
import androidx.javascriptengine.JavaScriptIsolate
import androidx.javascriptengine.MemoryLimitExceededException
import androidx.javascriptengine.Message
import androidx.javascriptengine.MessagePort
import androidx.javascriptengine.SandboxDeadException
import androidx.javascriptengine.TerminationInfo
import com.google.common.util.concurrent.ListenableFuture
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executor
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * Receives one runtime's events, always on that runtime's own executor.
 * Retiring the runtime, and admitting or ending a document, waits for a
 * callback that is already running, so a callback must not block on a thread
 * that may do so. A callback that throws retires the runtime; the exception is
 * not rethrown.
 */
interface PortalHostListener {
    /** [loadCheck] is public JSON text from the adapter's load check. */
    fun onLoaded(runtime: PortalHostRuntime, loadCheck: String)

    fun onConfigured(runtime: PortalHostRuntime)

    /**
     * Exact host JSON-RPC text for the document admitted as [documentGeneration], while it is the current one. Call
     * [gone], on any thread, once the text has been handed to the document. Until then it takes up a place (SPEC
     * §4.8.1). A document that has ended gets no text and needs no call.
     */
    fun onHostText(runtime: PortalHostRuntime, documentGeneration: String, text: String, gone: () -> Unit)

    /**
     * SPEC §6.2: the document admitted as [documentGeneration], which is the current one, asks
     * for its Portal to be dismissed, with the exact [reason] if it gave one. The answer has
     * been through [onHostText]. Only for a runtime whose host [PortalHostRuntime.configure]d it so.
     * Call [taken], on any thread, once the host app has it: the runtime reads no other text before that, so that a page
     * cannot pile up long reasons.
     */
    fun onCloseRequested(runtime: PortalHostRuntime, documentGeneration: String, reason: String?, taken: () -> Unit) = taken()

    fun onRetired(runtime: PortalHostRuntime, cause: PortalHostRuntime.RetireCause)
}

/** SPEC §6.4: the states a host can report to its mini app. */
enum class LifecycleState(internal val value: String) { RESUMED("resumed"), PAUSED("paused") }

/**
 * One Portal's private host runtime: a JavaScriptSandbox isolate running the
 * shared host bundle, driven by one serial executor (ADR 0025).
 *
 * Phases only move forward: LOADING, LOADED, CONFIGURING, CONFIGURED, then
 * RETIRED, which is terminal. A configured runtime serves one guest document at
 * a time. It outlives them: [admitDocument] ends the previous document and
 * numbers the next one (SPEC §5.2). Nothing is served before the first.
 */
class PortalHostRuntime internal constructor(
    val runtimeId: Int,
    private val isolate: JavaScriptIsolate,
    private val scripts: HostScripts,
    private val listener: PortalHostListener,
    private val onRetired: (PortalHostRuntime) -> Unit,
    /** The process of all runtimes has ended. May be called more than once. */
    private val onSandboxDead: () -> Unit,
) {
    enum class Phase { LOADING, LOADED, CONFIGURING, CONFIGURED, RETIRED }

    enum class Delivery {
        QUEUED,
        REFUSED_NOT_CONFIGURED,

        /** For a document that is not the current one. */
        DROPPED_STALE,
        DROPPED_RETIRED,

        /** SPEC §4.8.1: longer than any text may be, or more than the host holds for one Portal. Nobody gets an answer. */
        DROPPED_TOO_LONG,
        DROPPED_NO_ROOM,
    }

    enum class RetireCause {
        REQUESTED,
        LOAD_FAILED,
        CONFIGURE_FAILED,

        /** SPEC §7: the app's manifest breaks a rule. Nothing is wrong with the host. */
        MANIFEST_INVALID,
        ADMISSION_FAILED,
        INBOUND_FAILED,
        NOTIFICATION_FAILED,
        OUTBOUND_FAILED,
        LISTENER_FAILED,
        ENGINE_CLOSED,

        /** The engine ended this isolate and gave no reason that concerns the others. */
        ISOLATE_TERMINATED,

        /** The process of the engine has ended, and with it every runtime. */
        ENGINE_LOST,

        /** This runtime used too much memory. The engine then ends its whole process, so the others are lost too. */
        MEMORY_EXCEEDED,
    }

    /**
     * Observations for verification. They hold counts, never message text.
     * [lateCompletionsDropped] also counts work of either kind that reaches
     * the executor after it stopped, including port messages. A provider call is
     * stale if its document ended before it reached Kotlin: no provider hears of
     * it. An answer is stale if its document ended meanwhile, and so is a call that waited
     * for its place until then. A request to close is stale like a call: the listener does not hear of it.
     */
    data class Counters(
        val refusedBeforeConfiguration: Int,
        val droppedAfterRetirement: Int,
        val staleGuestTexts: Int,
        val tooLongGuestTexts: Int,
        val guestTextsWithoutRoom: Int,
        val receiveEvaluations: Int,
        val hostTexts: Int,
        val staleHostTexts: Int,
        val providerCalls: Int,
        val staleProviderCalls: Int,
        val failedProviderCalls: Int,
        val staleProviderAnswers: Int,
        val closeRequests: Int,
        val staleCloseRequests: Int,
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

    /** Set on the executor by [configure]. */
    private lateinit var partition: StoragePartition
    private var providers = HostProviders()
    private var service: HostService? = null

    /** What its documents store and where, once it is configured. */
    @Volatile
    internal var values: Pair<StorageProvider, StoragePartition>? = null
        private set

    /**
     * Held while a check of the phase or document and the listener or provider
     * call it guards run together, and while retirement or the end of a document
     * takes effect. After [retire] returns, no callback other than
     * [PortalHostListener.onRetired] starts, and after [admitDocument] or
     * [endDocument] returns, none starts for the document that ended.
     */
    private val fence = Any()

    /** Written under [fence]. */
    private var admissions = 0L

    /** The current document's generation, or null. Written under [fence] and the lock of [queue]. */
    @Volatile
    private var document: String? = null

    /**
     * What the engine has to do once the runtime is configured, in order. In the engine and on the way from it a text can
     * need several times its memory. So the next one begins only when the last one is done. It guards itself, and nobody
     * waits for anything with this lock.
     */
    private val queue = ArrayDeque<Work>()

    /** What has to happen before the next [Work]. Only on the executor, like [answering], [reading] and [incomplete]. */
    private var unfinished = 0

    /**
     * The call whose answer the engine has to make, until that answer is here. A long one counts until it has left the
     * host: the next ones wait as [LongTexts], and not in the heap.
     */
    private var answering: Call? = null

    /** The room of the guest text that the kernel reads, until a call or an answer takes it. */
    private var reading: HeldTexts.Room? = null

    /** The adapter's message whose text the next messages bring. */
    private var incomplete: Incomplete? = null

    /** What has to run once the kernel is done: with a guest text, or with what [tellHidden] has to tell. */
    private var whenDone: (() -> Unit)? = null
    private val held = HeldTexts()

    /** Guarded by [fence], and so are the calls whose answer the kernel has. */
    private val calls = ProviderCalls<Call>()
    private val answered = HashMap<String, Call>()

    @Volatile
    var closeCheck: CloseCheck? = null
        private set

    /** The class name of the exception that retired this runtime, if any. */
    @Volatile
    var failure: String? = null
        private set

    private val refusedBeforeConfiguration = AtomicInteger()
    private val droppedAfterRetirement = AtomicInteger()
    private val staleGuestTexts = AtomicInteger()
    private val tooLongGuestTexts = AtomicInteger()
    private val guestTextsWithoutRoom = AtomicInteger()
    private val receiveEvaluations = AtomicInteger()
    private val hostTexts = AtomicInteger()
    private val staleHostTexts = AtomicInteger()
    private val providerCalls = AtomicInteger()
    private val staleProviderCalls = AtomicInteger()
    private val failedProviderCalls = AtomicInteger()
    private val staleProviderAnswers = AtomicInteger()
    private val closeRequests = AtomicInteger()
    private val staleCloseRequests = AtomicInteger()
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
        staleGuestTexts.get(),
        tooLongGuestTexts.get(),
        guestTextsWithoutRoom.get(),
        receiveEvaluations.get(),
        hostTexts.get(),
        staleHostTexts.get(),
        providerCalls.get(),
        staleProviderCalls.get(),
        failedProviderCalls.get(),
        staleProviderAnswers.get(),
        closeRequests.get(),
        staleCloseRequests.get(),
        lateMessagesDropped.get(),
        lateCompletionsDropped.get(),
        closeFailures.get(),
        listenerFailures.get(),
    )

    /** A05: evaluate the adapter, then the bundle, then the load check. */
    internal fun start() {
        // Otherwise a runtime with nothing to do would not notice.
        isolate.addOnTerminatedCallback(executor) { info ->
            retire(
                when (info.status) {
                    TerminationInfo.STATUS_SANDBOX_DEAD -> RetireCause.ENGINE_LOST
                    TerminationInfo.STATUS_MEMORY_LIMIT_EXCEEDED -> RetireCause.MEMORY_EXCEEDED
                    else -> RetireCause.ISOLATE_TERMINATED
                },
            )
        }
        executor.execute(::load)
    }

    private fun load() {
        evaluate(scripts.adapter, RetireCause.LOAD_FAILED) {
            evaluate(scripts.bundle, RetireCause.LOAD_FAILED) {
                evaluate(AdapterCall("loadCheck"), RetireCause.LOAD_FAILED) { report ->
                    if (!isExpectedLoad(report)) {
                        retire(RetireCause.LOAD_FAILED)
                        return@evaluate
                    }
                    advance(Phase.LOADING, Phase.LOADED) { listener.onLoaded(this, report) }
                }
            }
        }
    }

    /**
     * Gives this runtime its host configuration: public JSON text from the
     * trusted registration. Allowed once, after [PortalHostListener.onLoaded].
     * A configuration the kernel cannot use retires the runtime, and so does a
     * manifest that breaks SPEC §7. [partition] names the registered app and the
     * account, for which the [providers] act. So does [service], which knows the app already. If the host
     * [dismisses] this Portal when the mini app asks, the listener hears of it;
     * otherwise the kernel answers `portal.close` with -32001 (SPEC §6.2).
     */
    // MoonpoolHostEngine.connect refuses a sandbox without JS_FEATURE_MESSAGE_PORTS,
    // and only a connected engine creates runtimes, so the feature is present here.
    @SuppressLint("RequiresFeature")
    fun configure(
        config: String,
        partition: StoragePartition,
        providers: HostProviders = HostProviders(),
        service: HostService? = null,
        dismisses: Boolean = false,
    ) {
        check(phaseRef.compareAndSet(Phase.LOADED, Phase.CONFIGURING)) {
            "configure is allowed once, after loading"
        }
        executor.execute {
            if (phaseRef.get() != Phase.CONFIGURING) return@execute
            this.partition = partition
            this.providers = providers
            this.service = service
            values = providers.storage?.to(partition)
            // Besides IllegalStateException, a failed binder call surfaces as
            // another RuntimeException after the engine closes the sandbox.
            port = try {
                isolate.createMessageChannel(PORT_NAME, executor, ::onPortMessage)
            } catch (error: RuntimeException) {
                retire(RetireCause.CONFIGURE_FAILED, error)
                return@execute
            }
            val names = JSONArray(providers.names + listOfNotNull("nativeService".takeIf { service != null })).toString()
            val call = AdapterCall("configure", config, PORT_NAME, names, LONGEST_TEXT, "$dismisses")
            evaluate(call, RetireCause.CONFIGURE_FAILED) { result ->
                when (result) {
                    "configured" -> advance(Phase.CONFIGURING, Phase.CONFIGURED) { listener.onConfigured(this) }
                    "invalid manifest" -> retire(RetireCause.MANIFEST_INVALID)
                    else -> retire(RetireCause.CONFIGURE_FAILED)
                }
            }
        }
    }

    /** One evaluation for the document [generation], or for the Portal if that is null. [stale] counts it if it never comes. */
    private class Work(val generation: String?, val stale: AtomicInteger?, val begin: () -> Unit)

    /** [begin] has to lead to one [finish]. Does nothing for a document that is not the current one. */
    private fun enqueue(generation: String?, stale: AtomicInteger? = null, begin: () -> Unit) {
        synchronized(queue) {
            if (generation != null && generation != document) {
                stale?.incrementAndGet()
                return
            }
            queue += Work(generation, stale, begin)
        }
        executor.execute(::next)
    }

    private fun next() {
        if (unfinished > 0 || phaseRef.get() != Phase.CONFIGURED) return
        // A document that has ended gets no answer.
        if (answering?.let { isCurrent(it.generation) } == true) return
        val work = synchronized(queue) { queue.removeFirstOrNull() } ?: return
        unfinished = 1
        work.begin()
    }

    private fun finish() {
        unfinished -= 1
        next()
    }

    /** Calls [function] of the adapter, which has to answer [expected]. */
    private fun callAdapter(failure: RetireCause, expected: String, function: String, vararg arguments: CharSequence) =
        evaluate(AdapterCall(function, *arguments), failure) { result ->
            if (result == expected) finish() else retire(failure)
        }

    /**
     * With the [fence]. SPEC §4.8.1: everything that the host holds for the document that ends here is dropped at once.
     * The calls that run keep their places until their provider has ended.
     */
    private fun replaceDocument(generation: String?) {
        synchronized(queue) {
            document = generation
            queue.forEach { if (it.generation != null) it.stale?.incrementAndGet() }
            queue.removeAll { it.generation != null }
            held.clear()
        }
        answered.clear()
        calls.endDocument().forEach { it.asked?.outcome?.cancel(false) }
    }

    /**
     * SPEC §5.2: ends the previous document at once and admits a new one, which
     * starts uninitialized. Returns its generation, which this runtime has never
     * used before, or null unless the runtime is configured.
     */
    fun admitDocument(): String? {
        val generation = synchronized(fence) {
            if (phaseRef.get() != Phase.CONFIGURED) return null
            admissions += 1
            admissions.toString().also(::replaceDocument)
        }
        // A document that has already been replaced by then is never started.
        enqueue(generation) { callAdapter(RetireCause.ADMISSION_FAILED, "admitted", "admitDocument", generation) }
        return generation
    }

    /** Ends the current document at once, without a successor. The runtime stays configured. */
    fun endDocument() {
        synchronized(fence) {
            if (document == null) return
            replaceDocument(null)
        }
        enqueue(null) { callAdapter(RetireCause.ADMISSION_FAILED, "ended", "endDocument") }
    }

    /**
     * Delivers text the guest bridge verified as sent by the document admitted
     * as [documentGeneration]. The text is dropped unless that is the current
     * document and stays so until the text's turn comes, and if it is beyond the
     * limits of SPEC §4.8.1. A06: before configuration nothing is evaluated.
     * After [Delivery.QUEUED], [taken] runs on this runtime's executor once the
     * kernel has read the text, unless the document ends first.
     */
    fun deliverVerifiedGuestText(documentGeneration: String, text: String, taken: () -> Unit = {}): Delivery {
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
        if (text.length > LONGEST_GUEST_TEXT) {
            tooLongGuestTexts.incrementAndGet()
            return Delivery.DROPPED_TOO_LONG
        }
        val kept = LongTexts.of(text)
        synchronized(queue) {
            if (document != documentGeneration) {
                staleGuestTexts.incrementAndGet()
                return Delivery.DROPPED_STALE
            }
            val room = held.take(text.length)
            if (room == null) {
                guestTextsWithoutRoom.incrementAndGet()
                return Delivery.DROPPED_NO_ROOM
            }
            queue += Work(documentGeneration, staleGuestTexts) { read(documentGeneration, kept, room, taken) }
        }
        executor.execute(::next)
        return Delivery.QUEUED
    }

    /** The adapter's message that it is done finishes this. Its result can come before its other messages do. */
    private fun read(generation: String, text: CharSequence, room: HeldTexts.Room, taken: () -> Unit) {
        receiveEvaluations.incrementAndGet()
        reading = room
        whenDone = taken
        evaluate(AdapterCall("receive", generation, text), RetireCause.INBOUND_FAILED) { result ->
            if (result != "delivered") retire(RetireCause.INBOUND_FAILED)
        }
    }

    /**
     * SPEC §6.4: tells the document admitted as [documentGeneration] that its
     * Portal is shown or hidden. Nothing is sent unless that is the current
     * document and it has initialized.
     */
    fun notifyLifecycle(documentGeneration: String, state: LifecycleState) = enqueue(documentGeneration) {
        callAdapter(RetireCause.NOTIFICATION_FAILED, "notified", "notifyLifecycle", documentGeneration, state.value)
    }

    /**
     * SPEC §4.9: as [notifyLifecycle] with [LifecycleState.PAUSED], but only if this is not what the document has heard last.
     * [told] runs on this runtime's executor after the [PortalHostListener.onHostText] for that, and also if there was
     * nothing to tell. It never runs if the document ends before its turn.
     */
    fun tellHidden(documentGeneration: String, told: () -> Unit) = enqueue(documentGeneration) {
        whenDone = told
        evaluate(AdapterCall("tellHidden", documentGeneration), RetireCause.NOTIFICATION_FAILED) { result ->
            if (result != "told") retire(RetireCause.NOTIFICATION_FAILED)
        }
    }

    /**
     * SPEC §6.4: [changes] is JSON text with the environment fields that changed.
     * The environment is the Portal's, not a document's: the current document is
     * told if it has initialized, and every later handshake answers the change.
     * Until the runtime is configured, its configuration says all of it.
     */
    fun notifyEnvironment(changes: String) {
        check(phaseRef.get() >= Phase.CONFIGURED) { "the environment changes only after configuration" }
        enqueue(null) { callAdapter(RetireCause.NOTIFICATION_FAILED, "notified", "notifyEnvironment", changes) }
    }

    private fun isCurrent(generation: String) = phaseRef.get() == Phase.CONFIGURED && document == generation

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
                isolate.evaluate(AdapterCall("state"))
            } catch (_: Exception) {
                answer(null)
                return@execute
            }
            future.addListener({ answer(runCatching { future.get() }.getOrNull()) }, orNull)
        }
    }

    /** A10: terminal. Fences new work immediately, then closes on the executor. */
    fun retire() = retire(RetireCause.REQUESTED)

    internal fun retire(asked: RetireCause, error: Throwable? = null) {
        // A failed evaluation can bring this news before the isolate's own callback does.
        val cause = when (error) {
            is SandboxDeadException -> RetireCause.ENGINE_LOST
            is MemoryLimitExceededException -> RetireCause.MEMORY_EXCEEDED
            else -> asked
        }
        // The engine closes first, so that whoever hears of this end can connect a new one.
        if (cause == RetireCause.ENGINE_LOST || cause == RetireCause.MEMORY_EXCEEDED) onSandboxDead()
        synchronized(fence) {
            if (phaseRef.getAndSet(Phase.RETIRED) == Phase.RETIRED) return
            replaceDocument(null)
        }
        if (error != null) failure = error.javaClass.simpleName
        val closing = Runnable {
            try {
                val closedPort = port
                closeQuietly { closedPort?.close() }
                port = null
                // Half of a long text, which a host app would keep with its Portal.
                incomplete = null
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
        } catch (error: Exception) {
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

    /** What the adapter sends for the document admitted as [generation]. */
    private sealed interface Outbound {
        val generation: String

        /** [call] is the provider call that it answers. Otherwise the kernel answers a guest text on its [own], or nothing. */
        class HostText(override val generation: String, val text: String, val call: String?, val own: Boolean) : Outbound

        /** The kernel asks a provider. [id] names the call in the answer. */
        class ProviderCall(
            override val generation: String,
            val id: String,
            val method: String,
            /** JSON text or a key, and behind that what can be long: a value, or the body of a request. */
            val arguments: List<CharSequence>,
        ) : Outbound

        /** The kernel has accepted `portal.close`, and its answer came before this. */
        class CloseRequest(override val generation: String, val reason: String?) : Outbound

        /** The isolate is done with a guest text or with [tellHidden], and all that this has led to came before. */
        class Done(override val generation: String) : Outbound
    }

    /** A [Outbound.ProviderCall] until its response has gone. [room] is for the time that it waits. */
    private class Call(
        val generation: String,
        val id: String,
        /** Null once it has begun or has its answer. Then only the provider holds what it works with, such as a long body. */
        var asked: HostCall?,
        val room: HeldTexts.Room,
        isRequest: Boolean,
    ) : ProviderCalls.Call(room.length, isRequest)

    /** A message of the adapter whose text comes after it: that of a provider call in pieces, which [room] takes. */
    private class Incomplete(val message: JSONObject) {
        val length = message.getInt("follows")
        val room = if (message.has("method")) LongTexts.room(length) else null
    }

    /**
     * What the adapter's `post` sends, or null if some of the text is still to come. Throws [JSONException] or a
     * [RuntimeException] for anything that the adapter does not send.
     */
    private fun outbound(message: Message): Outbound? {
        check(message.type == Message.TYPE_STRING) { "the adapter sends string messages" }
        val begun = incomplete
        if (begun == null) {
            val sent = JSONObject(message.string)
            if (!sent.has("follows")) return outbound(sent, if (sent.has("text")) sent.getString("text") else null)
            incomplete = Incomplete(sent)
            return null
        }
        begun.room?.let { room ->
            LongTexts.add(message.string, room)
            if (room.hasRemaining()) return null
            room.flip()
        }
        incomplete = null
        val text = begun.room ?: message.string
        check(text.length == begun.length) { "the text belongs to its message" }
        return outbound(begun.message, text)
    }

    private fun outbound(sent: JSONObject, text: CharSequence?): Outbound {
        val generation = sent.getString("documentGeneration")
        val call = if (sent.has("call")) sent.getString("call") else null
        return when {
            sent.has("close") -> Outbound.CloseRequest(generation, text?.toString())
            sent.has("done") -> Outbound.Done(generation)
            sent.has("method") -> {
                val others = sent.getJSONArray("arguments")
                val arguments = List(others.length(), others::getString) + listOfNotNull(text)
                Outbound.ProviderCall(
                    generation, checkNotNull(call), sent.getString("method"), arguments.map { LongTexts.of(it, WAITING_TEXT) },
                )
            }
            else -> Outbound.HostText(generation, checkNotNull(text).toString(), call, sent.optBoolean("own"))
        }
    }

    private fun onPortMessage(message: Message) {
        if (phaseRef.get() != Phase.CONFIGURED) {
            lateMessagesDropped.incrementAndGet()
            return
        }
        try {
            when (val sent = outbound(message)) {
                null -> Unit
                is Outbound.Done -> {
                    takeRoom()?.free()
                    whenDone.also { whenDone = null }?.invoke()
                    finish()
                }
                else -> pass(sent)
            }
        } catch (error: Exception) {
            retire(RetireCause.OUTBOUND_FAILED, error)
        }
    }

    /** The room of the guest text that the kernel reads, for what the text has led to. */
    private fun takeRoom() = reading.also { reading = null }

    private fun pass(sent: Outbound): Unit = synchronized(fence) {
        if (phaseRef.get() != Phase.CONFIGURED) {
            lateMessagesDropped.incrementAndGet()
            return
        }
        // SPEC §5.2: the isolate may still evaluate text of a document that has ended here.
        val current = document == sent.generation
        when (sent) {
            is Outbound.HostText -> if (current) {
                hostTexts.incrementAndGet()
                val gone = countUntilGone(sent)
                notify { listener.onHostText(this, sent.generation, sent.text, gone) }
            } else {
                staleHostTexts.incrementAndGet()
            }
            is Outbound.ProviderCall -> if (current) {
                providerCalls.incrementAndGet()
                take(sent)
            } else {
                staleProviderCalls.incrementAndGet()
            }
            is Outbound.CloseRequest -> if (current) {
                closeRequests.incrementAndGet()
                unfinished += 1
                notify { listener.onCloseRequested(this, sent.generation, sent.reason) { executor.execute(::finish) } }
            } else {
                staleCloseRequests.incrementAndGet()
            }
            is Outbound.Done -> Unit
        }
    }

    /** SPEC §4.8.1: an answer takes up a room or a place until it has left the host. Returns what has to happen then. */
    private fun countUntilGone(sent: Outbound.HostText): () -> Unit {
        if (sent.call != null) {
            val call = checkNotNull(answered.remove(sent.call)) { "the kernel answers a call once" }
            // A call that has its place has no room any more, and then this does nothing.
            call.room.keep(sent.text.length)
            if (sent.text.length < LongTexts.LONG) executor.execute { endAnswer(call) }
            return {
                call.room.free()
                executor.execute {
                    responseGone(call)
                    endAnswer(call)
                }
            }
        }
        // The host itself has asked for a notification.
        if (!sent.own) return { }
        val room = takeRoom()?.also { it.keep(sent.text.length) } ?: held.add(sent.text.length)
        return room::free
    }

    /**
     * With the [fence]: a provider call waits in the room of its guest text until it has a place. An exception of the
     * provider, now or through its stage, is a failed call. This runtime goes on.
     */
    private fun take(sent: Outbound.ProviderCall) {
        // What holds [sent] holds its long argument too.
        val generation = sent.generation
        val asked = try {
            when (sent.method.substringBefore('.')) {
                "http", "cookies" ->
                    checkNotNull(service).take(sent.method, sent.arguments[0], sent.arguments.getOrNull(1)) { isCurrent(generation) }
                else -> providers.take(partition, sent.method, sent.arguments)
            }
        } catch (failure: Exception) {
            HostCall(CompletableFuture.failedFuture(failure), begin = { error("this call has failed") })
        }
        val room = checkNotNull(takeRoom()) { "a guest text makes one call at most" }
        val call = Call(generation, sent.id, asked, room, sent.method == "http.request")
        // What has its answer already needs no place.
        if (!asked.outcome.isDone) calls.add(call)
        asked.outcome.whenComplete { texts, failure -> executor.execute { answer(call, texts.takeIf { failure == null }) } }
        beginCalls()
    }

    /** With the [fence]: SPEC §5.2, the document that asked cannot end while the work for its call begins. */
    private fun beginCalls() {
        while (true) {
            val call = calls.next() ?: return
            call.room.free()
            val asked = checkNotNull(call.asked) { "a call begins once" }
            call.asked = null
            val end = try {
                asked.begin()
            } catch (failure: Exception) {
                asked.outcome.completeExceptionally(failure)
                CompletableFuture.completedFuture(null)
            }
            end.whenComplete { _, _ -> executor.execute { providerEnded(call) } }
        }
    }

    /** The engine has no more to do with the answer to [call]. */
    private fun endAnswer(call: Call) {
        if (answering === call) answering = null
        next()
    }

    private fun providerEnded(call: Call) = synchronized(fence) {
        calls.providerEnded(call)
        beginCalls()
    }

    private fun responseGone(call: Call) = synchronized(fence) {
        calls.responseGone(call)
        beginCalls()
    }

    /**
     * Hands the [texts] of the provider's answer to the kernel; null is a failure. If the
     * document has ended nobody hears it, and what the provider did stays done.
     */
    private fun answer(call: Call, texts: List<CharSequence>?): Unit = synchronized(fence) {
        call.asked = null
        if (!isCurrent(call.generation)) {
            staleProviderAnswers.incrementAndGet()
            return
        }
        if (texts == null) failedProviderCalls.incrementAndGet()
        // It still waits if a reset of the app's session has answered it.
        calls.withdraw(call)
        answered[call.id] = call
        enqueue(call.generation, staleProviderAnswers) {
            answering = call
            val arguments = listOf(call.generation, call.id) + texts.orEmpty()
            callAdapter(RetireCause.INBOUND_FAILED, "answered", "answerCall", *arguments.toTypedArray())
        }
    }

    private fun evaluate(script: String, failure: RetireCause, onResult: (String) -> Unit) =
        evaluate(failure, onResult) { isolate.evaluateJavaScriptAsync(script) }

    private fun evaluate(call: AdapterCall, failure: RetireCause, onResult: (String) -> Unit) =
        evaluate(failure, onResult) { isolate.evaluate(call) }

    private fun evaluate(failure: RetireCause, onResult: (String) -> Unit, begin: () -> ListenableFuture<String>) {
        val future = try {
            begin()
        } catch (error: Exception) {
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

    companion object {
        /** SPEC §4.8.1, in UTF-16 code units. */
        const val LONGEST_GUEST_TEXT = 4_194_304
        private const val PORT_NAME = "moonpool.host.outbound"
        private const val PROTOCOL_VERSION = "0.2"

        /** The engine limits the port's texts like the results of an evaluation: in bytes of UTF-8. */
        private const val LONGEST_TEXT = "${IsolateStartupParameters.DEFAULT_MAX_EVALUATION_RETURN_SIZE_BYTES}"

        /** From so many units on, what a call brings lies outside of the heap: fewer than for others, as 1,100 calls can wait. */
        private const val WAITING_TEXT = 1024
    }
}
