import Dispatch
import Foundation
import JavaScriptCore
import os

/// Receives one runtime's events, always on that runtime's own serial queue and
/// never on the main thread. A callback holds the runtime's fence:
/// `PortalHostRuntime.retire()` and `MoonpoolHostEngine.close()` wait for a
/// callback that is already running. A callback may retire its own runtime. It
/// must not retire another runtime, close the engine, block on a thread that may
/// do either, or wait for its own runtime's work (`readState`,
/// `awaitTermination`): that stalls or deadlocks the runtimes involved. Swift
/// cannot catch a trap, so unlike Android a failing callback ends the process.
public protocol PortalHostListener: AnyObject, Sendable {
    /// `loadCheck` is public JSON text from the adapter's load check.
    func portalHostRuntime(_ runtime: PortalHostRuntime, didLoad loadCheck: String)

    func portalHostRuntimeDidConfigure(_ runtime: PortalHostRuntime)

    /// Exact host JSON-RPC text for the document admitted as `documentGeneration`, which is
    /// still the current one (SPEC §5.2). Call `gone`, on any thread, once the text has been
    /// handed to the document. Until then it takes up a place (SPEC §4.8.1). A document that
    /// has ended gets no text and needs no call.
    func portalHostRuntime(
        _ runtime: PortalHostRuntime, didEmit text: String, to documentGeneration: String,
        gone: @escaping @Sendable () -> Void
    )

    /// SPEC §6.2: the document admitted as `documentGeneration`, which is the current one,
    /// asks for its Portal to be dismissed. Its answer has been through `didEmit`. A Swift
    /// string cannot hold half of a surrogate pair, so one in `reason` arrives replaced.
    /// Only for a runtime that was configured so. Call `taken`, on any thread, once the host
    /// app has it: the runtime reads no other text before that, so that a page cannot pile up
    /// long reasons.
    func portalHostRuntime(
        _ runtime: PortalHostRuntime, didRequestClose reason: String?, from documentGeneration: String,
        taken: @escaping @Sendable () -> Void
    )

    func portalHostRuntime(_ runtime: PortalHostRuntime, didRetire cause: PortalHostRuntime.RetireCause)
}

extension PortalHostListener {
    public func portalHostRuntime(
        _ runtime: PortalHostRuntime, didRequestClose reason: String?, from documentGeneration: String,
        taken: @escaping @Sendable () -> Void
    ) {
        taken()
    }
}

/// SPEC §6.4: what `portal.lifecycle` can say of a Portal.
public enum LifecycleState: String, Sendable {
    case paused, resumed
}

/// One Portal's private host runtime: its own JavaScriptCore virtual machine
/// and context running the shared host bundle (ADR 0025). It serves one guest
/// document at a time.
///
/// The actor's executor is the runtime's own serial dispatch queue, so the
/// compiler rejects any use of the context from another thread. Public entry
/// points are synchronous and `nonisolated`: they append work to one ordered
/// list, and the actor does one after the other. Phases only move forward: loading,
/// loaded, configuring, configured, then retired, which is terminal. Guest text has no
/// effect unless its document is the one admitted last.
public actor PortalHostRuntime {
    public enum Phase: String, Sendable {
        case loading = "LOADING"
        case loaded = "LOADED"
        case configuring = "CONFIGURING"
        case configured = "CONFIGURED"
        case retired = "RETIRED"
    }

    public enum Delivery: String, Sendable {
        case queued = "QUEUED"
        case refusedNotConfigured = "REFUSED_NOT_CONFIGURED"

        /// For a document that is not the current one.
        case droppedStale = "DROPPED_STALE"
        case droppedRetired = "DROPPED_RETIRED"

        // SPEC §4.8.1: longer than any text may be, or more than the host holds for one Portal. Nobody gets an answer.
        case droppedTooLong = "DROPPED_TOO_LONG"
        case droppedNoRoom = "DROPPED_NO_ROOM"
    }

    public enum RetireCause: String, Sendable {
        case requested = "REQUESTED"
        case loadFailed = "LOAD_FAILED"
        case configureFailed = "CONFIGURE_FAILED"

        /// SPEC §7: the app's manifest breaks a rule. Nothing is wrong with the host.
        case manifestInvalid = "MANIFEST_INVALID"
        case admissionFailed = "ADMISSION_FAILED"
        case inboundFailed = "INBOUND_FAILED"
        case notificationFailed = "NOTIFICATION_FAILED"
        case outboundFailed = "OUTBOUND_FAILED"
        case engineClosed = "ENGINE_CLOSED"
    }

    public enum ConfigureError: Error, Sendable {
        /// `configure` is allowed once, after the runtime has loaded.
        case notLoaded

        /// The environment changes only after configuration.
        case notConfigured
    }

    /// Observations for verification. They hold counts, never message text. A
    /// provider call is stale if its document ended before it reached Swift: no
    /// provider hears of it. An answer is stale if its document, or its runtime,
    /// ended meanwhile, and so is a call that waited for its place until then. A request
    /// to close is stale like a call: the listener does not hear of it.
    public struct Counters: Sendable, Equatable {
        public var refusedBeforeConfiguration = 0
        public var droppedAfterRetirement = 0
        public var staleGuestTexts = 0
        public var tooLongGuestTexts = 0
        public var guestTextsWithoutRoom = 0
        public var receiveEvaluations = 0
        public var hostTexts = 0
        public var staleHostTexts = 0
        public var providerCalls = 0
        public var staleProviderCalls = 0
        public var failedProviderCalls = 0
        public var staleProviderAnswers = 0
        public var closeRequests = 0
        public var staleCloseRequests = 0
        /// Host texts, provider calls and requests to close that reached the native side after retirement began.
        public var lateTextsDropped = 0
    }

    /// I10 evidence: whether the closed context and virtual machine were freed.
    /// Absent for a runtime that retired before it created them.
    public struct Release: Sendable, Equatable {
        public let context: Bool
        public let virtualMachine: Bool
    }

    /// One guest text exactly as the page sent it: an immutable copy. A Swift
    /// string would replace an unpaired surrogate, which SPEC §4.8 forbids.
    private struct GuestText: @unchecked Sendable {
        let value: NSString

        init(_ text: NSString) { value = text.copy() as! NSString }
    }

    /// What the adapter sent, for the document it named.
    private enum Outbound: Sendable {
        /// No text marks one that the adapter refused to send.
        case hostText(documentGeneration: String, text: String?)
        case providerCall(ProviderCall)

        /// The kernel has accepted `portal.close`, and its answer came before this.
        case closeRequest(documentGeneration: String, reason: String?)
    }

    /// The kernel asks a provider. `id` names the call in the answer.
    private struct ProviderCall: @unchecked Sendable {
        let documentGeneration: String
        let id: String
        let method: String
        /// Immutable strings that JavaScriptCore made for this call. A key can hold half
        /// of a surrogate pair, which a Swift string would replace.
        let arguments: [NSString]
    }

    /// A provider call until its answer has left the host. `room` is for the time in which it has no place.
    private struct AskedCall: Sendable {
        let documentGeneration: String
        let id: String
        let room: HeldTexts.Room
    }

    /// An `AskedCall` that waits for its place (SPEC §4.8.1).
    private struct WaitingCall: CountedCall {
        let asked: AskedCall
        let units: Int
        let isRequest: Bool
        let call: HostCall
        var id: String { asked.id }
    }

    /// What the kernel answers during one call of the adapter.
    private enum Answered {
        case guestText(HeldTexts.Room)
        case call(AskedCall)
    }

    /// What `configure` gives a runtime.
    private struct Configuration: Sendable {
        let config: String
        let partition: StoragePartition
        let providers: HostProviders
        let service: HostService?
        let dismisses: Bool
    }

    private enum Work: Sendable {
        case load
        case configure(Configuration)
        case admitDocument(String)
        case endDocument
        case receive(documentGeneration: String, text: GuestText, room: HeldTexts.Room, taken: @Sendable () -> Void)
        case answer(AskedCall, texts: [String]?)
        case notifyLifecycle(documentGeneration: String, state: LifecycleState)
        case tellHidden(documentGeneration: String, told: @Sendable () -> Void)
        case notifyEnvironment(String)
        case readState(@Sendable (String?) -> Void)
        case close(RetireCause)

        /// The document for which it is done, or nil if it is for the whole Portal.
        var documentGeneration: String? {
            switch self {
            case let .admitDocument(generation), let .receive(generation, _, _, _), let .notifyLifecycle(generation, _),
                 let .tellHidden(generation, _): generation
            case let .answer(call, _): call.documentGeneration
            case .load, .configure, .endDocument, .notifyEnvironment, .readState, .close: nil
            }
        }

        /// Tells whoever waits for it that nobody will do it.
        func drop() {
            switch self {
            case let .receive(_, _, _, taken): taken()
            case let .tellHidden(_, told): told()
            default: break
            }
        }
    }

    private struct Status: Sendable {
        var phase = Phase.loading
        var admissions = 0

        /// The current document's generation, or nil.
        var document: String?
        var counters = Counters()
        var failure: String?
        var release: Release?

        /// What the kernel has to do, in order.
        var queue: [Work] = []
        var calls = ProviderCalls<WaitingCall>()

        /// The number of what has to leave the host before the kernel does anything else: a long answer, or a request to
        /// close. So at most one of them is in memory besides the texts that wait for the kernel.
        var leaving: Int?
        var departures = 0

        /// What the documents store and where, once the runtime is configured.
        var values: (storage: any StorageProvider, partition: StoragePartition)?

        mutating func countDropped(_ work: Work) {
            switch work {
            case .receive where phase == .retired: counters.droppedAfterRetirement += 1
            case .receive: counters.staleGuestTexts += 1
            case let .answer(call, _):
                // It still waits if a reset of the app's session has answered it.
                calls.withdraw(call.id)
                counters.staleProviderAnswers += 1
            default: break
            }
        }
    }

    public nonisolated let runtimeId: Int
    public nonisolated let queueLabel: String
    private nonisolated let queue: DispatchSerialQueue
    private nonisolated let scripts: HostScripts

    /// Says that there may be something to do. One signal is enough for everything before it.
    private nonisolated let signals: AsyncStream<Void>
    private nonisolated let signal: AsyncStream<Void>.Continuation
    private nonisolated let status = OSAllocatedUnfairLock(initialState: Status())
    private nonisolated let held = HeldTexts()
    /// Held while a check of the phase or document and the listener or provider
    /// call it guards run together, and while retirement or the end of a document
    /// takes effect. Recursive, so a callback may retire its own runtime. After
    /// `retire` returns, no callback other than `didRetire` starts, and after
    /// `admitDocument` or `endDocument` returns, none starts for the document
    /// that ended.
    private nonisolated let fence = NSRecursiveLock()
    /// What the adapter sent during the current call.
    private nonisolated let outbox = OSAllocatedUnfairLock<[Outbound]>(initialState: [])
    private nonisolated let running = DispatchGroup()
    private nonisolated let onRetired: @Sendable (PortalHostRuntime) -> Void

    private var listener: (any PortalHostListener)?
    private let machineThread = MachineThread()
    private var virtualMachine: JSVirtualMachine?
    private var context: JSContext?
    private var adapter: JSValue?
    private var partition: StoragePartition?
    private var providers = HostProviders()
    private var service: HostService?
    /// The JavaScript error name of the last failed call, never its message.
    private var lastErrorName: String?

    public nonisolated var unownedExecutor: UnownedSerialExecutor {
        queue.asUnownedSerialExecutor()
    }

    init(
        runtimeId: Int,
        scripts: HostScripts,
        listener: any PortalHostListener,
        onRetired: @escaping @Sendable (PortalHostRuntime) -> Void
    ) {
        self.runtimeId = runtimeId
        queueLabel = "org.moonpool.host.portal.\(runtimeId)"
        // Each work item drains its own autorelease pool, so released
        // JavaScriptCore objects do not wait for a later item.
        queue = DispatchSerialQueue(label: queueLabel, autoreleaseFrequency: .workItem)
        self.scripts = scripts
        self.listener = listener
        self.onRetired = onRetired
        (signals, signal) = AsyncStream.makeStream(of: Void.self, bufferingPolicy: .bufferingNewest(1))
    }

    public nonisolated var phase: Phase {
        status.withLock { $0.phase }
    }

    public nonisolated var counters: Counters {
        status.withLock { $0.counters }
    }

    /// Why a failed runtime retired: a JavaScript error name or a fixed reason.
    public nonisolated var failure: String? {
        status.withLock { $0.failure }
    }

    /// Set once a runtime that created its context has closed.
    public nonisolated var release: Release? {
        status.withLock { $0.release }
    }

    nonisolated var values: (storage: any StorageProvider, partition: StoragePartition)? {
        status.withLock { $0.values }
    }

    /// I05: one consumer does the work in order on this actor's queue.
    nonisolated func start() {
        running.enter()
        Task { await self.run() }
        enqueue(.load)
    }

    private nonisolated func enqueue(_ work: Work) {
        status.withLock { $0.queue.append(work) }
        signal.yield()
    }

    /// Does nothing for a document that is not the current one.
    private nonisolated func enqueue(_ work: Work, for documentGeneration: String) {
        let isCurrent = status.withLock { status in
            guard status.phase == .configured, status.document == documentGeneration else { return false }
            status.queue.append(work)
            return true
        }
        if isCurrent { signal.yield() } else { work.drop() }
    }

    /// Gives this runtime its host configuration: public JSON text from the
    /// trusted registration. Allowed once, after `didLoad`. A configuration the
    /// kernel cannot use retires the runtime, and so does a manifest that breaks
    /// SPEC §7. `partition` names the registered app and the account for which the storage
    /// provider acts. `service` knows its app already. If the host `dismisses` this Portal when the
    /// mini app asks, the listener hears of it; otherwise the kernel answers
    /// `portal.close` with -32001 (SPEC §6.2).
    public nonisolated func configure(
        config: String, partition: StoragePartition, providers: HostProviders = HostProviders(), service: HostService? = nil,
        dismisses: Bool = false
    ) throws(ConfigureError) {
        let moved = status.withLock { status -> Bool in
            guard status.phase == .loaded else { return false }
            status.phase = .configuring
            return true
        }
        guard moved else { throw .notLoaded }
        enqueue(.configure(Configuration(
            config: config, partition: partition, providers: providers, service: service, dismisses: dismisses
        )))
    }

    /// SPEC §5.2: ends the previous document at once and admits a new one, which
    /// starts uninitialized. Returns its generation, which this runtime has never
    /// used before, or nil unless the runtime is configured.
    public nonisolated func admitDocument() -> String? {
        let admission = replaceDocument { status in
            guard status.phase == .configured else { return nil }
            status.admissions += 1
            let generation = String(status.admissions)
            status.document = generation
            return .admitDocument(generation)
        }
        return admission?.documentGeneration
    }

    /// Ends the current document at once, without a successor. The runtime stays configured.
    public nonisolated func endDocument() {
        replaceDocument { status in
            guard status.document != nil else { return nil }
            status.document = nil
            return .endDocument
        }
    }

    /// Delivers text the guest bridge verified as sent by the document admitted
    /// as `documentGeneration`. The text is dropped, here or when its turn comes,
    /// unless that is still the current document, and if it is beyond the limits of
    /// SPEC §4.8.1. I06: before configuration nothing is evaluated.
    ///
    /// After `.queued`, `taken` runs once and on any thread: when the kernel has read
    /// the text, or when the document has ended first.
    public nonisolated func deliverVerifiedGuestText(
        documentGeneration: String, text: NSString, taken: @escaping @Sendable () -> Void = {}
    ) -> Delivery {
        let length = text.length
        let kept = length <= Self.longestGuestText ? GuestText(text) : nil
        let delivery = status.withLock { status -> Delivery in
            switch status.phase {
            case .configured:
                break
            case .retired:
                status.counters.droppedAfterRetirement += 1
                return .droppedRetired
            case .loading, .loaded, .configuring:
                status.counters.refusedBeforeConfiguration += 1
                return .refusedNotConfigured
            }
            guard let kept else {
                status.counters.tooLongGuestTexts += 1
                return .droppedTooLong
            }
            guard status.document == documentGeneration else {
                status.counters.staleGuestTexts += 1
                return .droppedStale
            }
            guard let room = held.take(length) else {
                status.counters.guestTextsWithoutRoom += 1
                return .droppedNoRoom
            }
            status.queue.append(.receive(documentGeneration: documentGeneration, text: kept, room: room, taken: taken))
            return .queued
        }
        if delivery == .queued { signal.yield() }
        return delivery
    }

    /// SPEC §6.4: tells the document admitted as `documentGeneration` that its
    /// Portal is shown or hidden. Nothing is sent unless that is the current
    /// document and it has initialized.
    public nonisolated func notifyLifecycle(documentGeneration: String, state: LifecycleState) {
        enqueue(.notifyLifecycle(documentGeneration: documentGeneration, state: state), for: documentGeneration)
    }

    /// SPEC §4.9: as `notifyLifecycle` with `.paused`, but only if this is not what the document has heard last. `told`
    /// runs once and on any thread: after the `didEmit` for that, if there was nothing to tell, or if the document has ended.
    public nonisolated func tellHidden(documentGeneration: String, told: @escaping @Sendable () -> Void) {
        enqueue(.tellHidden(documentGeneration: documentGeneration, told: told), for: documentGeneration)
    }

    /// SPEC §6.4: `changes` is JSON text with the environment fields that changed.
    /// The environment is the Portal's, not a document's: the current document is
    /// told if it has initialized, and every later handshake answers the change.
    /// Until the runtime is configured, its configuration says all of it.
    public nonisolated func notifyEnvironment(changes: String) throws(ConfigureError) {
        let phase = status.withLock { status in
            if status.phase == .configured { status.queue.append(.notifyEnvironment(changes)) }
            return status.phase
        }
        guard phase == .configured || phase == .retired else { throw .notConfigured }
        signal.yield()
    }

    /// Reads the adapter's public state JSON, after the work before it. `answer` always runs
    /// exactly once: with nil after retirement, on the calling thread if the runtime had
    /// retired already. Like a listener callback, it runs under the fence, so no state is
    /// answered once `retire()` has returned.
    public nonisolated func readState(_ answer: @escaping @Sendable (String?) -> Void) {
        let isRetired = status.withLock { status in
            guard status.phase != .retired else { return true }
            status.queue.append(.readState(answer))
            return false
        }
        if isRetired { answer(nil) } else { signal.yield() }
    }

    /// I10: terminal. Takes effect immediately; the context is released on
    /// the runtime's queue after the work already queued is dropped.
    public nonisolated func retire() {
        retire(.requested)
    }

    nonisolated func retire(_ cause: RetireCause, failure: String? = nil) {
        replaceDocument { status in
            guard status.phase != .retired else { return nil }
            status.phase = .retired
            status.document = nil
            status.failure = failure
            return .close(cause)
        }
    }

    /// `change` ends the current document, and returns the work that follows from that, or nil if it has changed nothing.
    /// SPEC §4.8.1: everything that the host holds for the document is dropped at once, and counts no more. The calls that
    /// run keep their places until their provider has ended.
    @discardableResult
    private nonisolated func replaceDocument(_ change: @Sendable (inout Status) -> Work?) -> Work? {
        let (next, dropped, calls) = fence.withLock {
            status.withLock { status -> (Work?, [Work], [WaitingCall]) in
                guard let next = change(&status) else { return (nil, [], []) }
                status.leaving = nil
                held.clear()
                let dropped = status.queue.filter { $0.documentGeneration != nil }
                status.queue.removeAll { $0.documentGeneration != nil }
                for work in dropped { status.countDropped(work) }
                let calls = status.calls.endDocument()
                status.counters.staleProviderAnswers += calls.count
                status.queue.append(next)
                return (next, dropped, calls)
            }
        }
        signal.yield()
        // Others hear of it, so this comes after the locks.
        for work in dropped { work.drop() }
        for waiting in calls { waiting.call.drop() }
        return next
    }

    /// Waits until the runtime has finished all of its work after retiring.
    public nonisolated func awaitTermination(timeout: DispatchTime) -> Bool {
        running.wait(timeout: timeout) == .success
    }

    private nonisolated func count(_ change: @Sendable (inout Counters) -> Void) {
        status.withLock { change(&$0.counters) }
    }

    private nonisolated func isPhase(_ phase: Phase) -> Bool {
        status.withLock { $0.phase == phase }
    }

    /// Whether the runtime is configured and serves this document, or none if nil.
    private nonisolated func isServing(_ documentGeneration: String?) -> Bool {
        status.withLock { $0.phase == .configured && $0.document == documentGeneration }
    }

    private func run() async {
        for await _ in signals {
            while autoreleasepool(invoking: doNext) {}
        }
        running.leave()
    }

    /// Returns false if there is nothing to do for now.
    private func doNext() -> Bool {
        beginCalls()
        let next = status.withLock { status -> Work? in
            guard status.leaving == nil, !status.queue.isEmpty else { return nil }
            return status.queue.removeFirst()
        }
        guard let next else { return false }
        handle(next)
        return true
    }

    private func handle(_ item: Work) {
        switch item {
        case .load:
            load()
        case let .configure(configuration):
            configureNow(configuration)
        case let .admitDocument(generation):
            perform("admitDocument", [generation], expecting: "admitted", or: .admissionFailed)
        case .endDocument:
            // Retirement or a later admission closes the document's endpoint itself.
            guard isServing(nil) else { return }
            perform("endDocument", [], expecting: "ended", or: .admissionFailed)
        case let .receive(generation, text, room, taken):
            count { $0.receiveEvaluations += 1 }
            perform("receive", [generation, text.value], expecting: "delivered", or: .inboundFailed, answering: .guestText(room))
            taken()
        case let .answer(call, texts):
            // It still waits if a reset of the app's session has answered it.
            status.withLock { $0.calls.withdraw(call.id) }
            perform("answerCall", [call.documentGeneration, call.id] + (texts ?? []), expecting: "answered", or: .inboundFailed, answering: .call(call))
        case let .notifyLifecycle(generation, state):
            perform("notifyLifecycle", [generation, state.rawValue], expecting: "notified", or: .notificationFailed)
        case let .tellHidden(generation, told):
            perform("tellHidden", [generation], expecting: "told", or: .notificationFailed)
            told()
        case let .notifyEnvironment(changes):
            guard isPhase(.configured) else { return }
            perform("notifyEnvironment", [changes], expecting: "notified", or: .notificationFailed)
        case let .readState(answer):
            fence.withLock {
                answer(isPhase(.retired) ? nil : call("state", [])?.toString())
            }
        case let .close(cause):
            close(cause)
        }
    }

    /// I05: evaluate the adapter, then the bundle, then the load check.
    private func load() {
        guard isPhase(.loading) else { return }
        guard let machine = machineThread.makeMachine(), let context = JSContext(virtualMachine: machine) else {
            retire(.loadFailed, failure: "JSContext")
            return
        }
        virtualMachine = machine
        self.context = context
        guard
            evaluate(scripts.adapter, name: "host-adapter.js"),
            evaluate(scripts.bundle, name: "host.js")
        else {
            retire(.loadFailed, failure: lastErrorName ?? "UnexpectedResult")
            return
        }
        adapter = context.objectForKeyedSubscript("__moonpoolIosHost")
        guard let promise = call("loadCheck", []) else {
            retire(.loadFailed, failure: lastErrorName ?? "UnexpectedResult")
            return
        }
        // I02: Promise jobs must finish before the evaluating call returns.
        guard let report = settledText(promise), isExpectedLoad(report) else {
            retire(.loadFailed, failure: "LoadCheck")
            return
        }
        advance(from: .loading, to: .loaded) { $0.portalHostRuntime(self, didLoad: report) }
    }

    private func configureNow(_ configuration: Configuration) {
        guard isPhase(.configuring), let context else { return }
        partition = configuration.partition
        providers = configuration.providers
        service = configuration.service
        status.withLock { $0.values = configuration.providers.storage.map { ($0, configuration.partition) } }
        let outbox = self.outbox
        let send: @convention(block) (JSValue, JSValue) -> Void = { generation, text in
            let sent = Outbound.hostText(
                documentGeneration: generation.toString(), text: text.isString ? text.toString() : nil
            )
            outbox.withLock { $0.append(sent) }
        }
        let ask: @convention(block) (JSValue, JSValue, JSValue, JSValue) -> Void = { generation, id, method, arguments in
            let asked = ProviderCall(
                documentGeneration: generation.toString(), id: id.toString(), method: method.toString(),
                arguments: arguments.toArray().map { $0 as! NSString }
            )
            outbox.withLock { $0.append(.providerCall(asked)) }
        }
        let dismiss: @convention(block) (JSValue, JSValue) -> Void = { generation, reason in
            var text = reason.isString ? reason.toString() : nil
            // Until it is copied, a string of JavaScriptCore keeps the half of a surrogate
            // pair, and Foundation's JSON classes then fail in the host.
            text?.makeContiguousUTF8()
            let request = Outbound.closeRequest(documentGeneration: generation.toString(), reason: text)
            outbox.withLock { $0.append(request) }
        }
        let has = providers.names + (service == nil ? [] : ["nativeService"])
        let names = "[" + has.map { "\"\($0)\"" }.joined(separator: ",") + "]"
        var arguments: [Any] = [
            configuration.config, names, JSValue(object: send, in: context) as Any, JSValue(object: ask, in: context) as Any,
        ]
        if configuration.dismisses { arguments.append(JSValue(object: dismiss, in: context) as Any) }
        let result = call("configure", arguments)
        switch result?.isString == true ? result?.toString() : nil {
        case "configured":
            advance(from: .configuring, to: .configured) { $0.portalHostRuntimeDidConfigure(self) }
        case "invalid manifest":
            retire(.manifestInvalid)
        default:
            retire(.configureFailed, failure: lastErrorName ?? "UnexpectedResult")
        }
    }

    /// One call of the configured adapter, whose answer may be a Promise. Any
    /// other answer than the expected one retires the runtime. `answered` is what the
    /// kernel answers with a host text, if anything.
    private func perform(
        _ method: String, _ arguments: [Any], expecting expected: String, or cause: RetireCause, answering answered: Answered? = nil
    ) {
        let result = call(method, arguments)
        let answer = result.flatMap { $0.isString ? $0.toString() : settledText($0) }
        if answer != expected {
            retire(cause, failure: lastErrorName ?? "UnexpectedResult")
        }
        handOver(answered)
    }

    /// Gives the listener each host text and each request to close and takes each provider
    /// call of the last call, in order, after JavaScript has returned. No code of the host
    /// app runs inside JavaScript.
    private func handOver(_ answered: Answered?) {
        let sent = outbox.withLock { outbox in
            defer { outbox.removeAll() }
            return outbox
        }
        // A guest text leads to one answer or one provider call at most, which take its room over.
        var answered = answered
        for item in sent {
            switch item {
            case .hostText(_, nil):
                retire(.outboundFailed, failure: "NotWellFormedHostText")
            case let .hostText(generation, text?):
                whileServing(generation, \.hostTexts, \.staleHostTexts) {
                    let gone = countUntilGone(text.utf16.count, answered.take())
                    listener?.portalHostRuntime(self, didEmit: text, to: generation, gone: gone)
                }
            case let .providerCall(call):
                whileServing(call.documentGeneration, \.providerCalls, \.staleProviderCalls) {
                    guard case let .guestText(room) = answered.take() else { return retire(.outboundFailed, failure: "UnexpectedCall") }
                    take(call, room)
                }
            case let .closeRequest(generation, reason):
                whileServing(generation, \.closeRequests, \.staleCloseRequests) {
                    listener?.portalHostRuntime(self, didRequestClose: reason, from: generation, taken: waitForDeparture())
                }
            }
        }
        // Nothing is on its way if the kernel has not answered, as for a guest text that asks for nothing.
        countUntilGone(0, answered)()
    }

    /// Runs `body` under the fence if this document is still the current one, and counts either way.
    private func whileServing(
        _ documentGeneration: String, _ served: WritableKeyPath<Counters, Int> & Sendable,
        _ stale: WritableKeyPath<Counters, Int> & Sendable, _ body: () -> Void
    ) {
        fence.withLock {
            let isCurrent = status.withLock { status -> Bool in
                guard status.phase == .configured else {
                    status.counters.lateTextsDropped += 1
                    return false
                }
                let isCurrent = status.document == documentGeneration
                status.counters[keyPath: isCurrent ? served : stale] += 1
                return isCurrent
            }
            if isCurrent { body() }
        }
    }

    /// SPEC §4.8.1: an answer takes up the room of its guest text, or the place of its call, until it has left the host.
    /// Returns what has to happen then.
    private func countUntilGone(_ length: Int, _ answered: Answered?) -> @Sendable () -> Void {
        switch answered {
        case nil:
            // The host itself has asked for a notification.
            return {}
        case let .guestText(room):
            room.keep(length)
            return { room.free() }
        case let .call(call):
            // A call that has its place has no room any more, and then this does nothing.
            call.room.keep(length)
            let left = length < Self.longText ? nil : waitForDeparture()
            return { [weak self] in
                call.room.free()
                self?.change { $0.calls.responseGone(call.id) }
                left?()
            }
        }
    }

    /// With the fence: the kernel does nothing more for this document before the returned closure has run.
    private func waitForDeparture() -> @Sendable () -> Void {
        let departure = status.withLock { status in
            status.departures += 1
            status.leaving = status.departures
            return status.departures
        }
        return { [weak self] in
            self?.change { if $0.leaving == departure { $0.leaving = nil } }
        }
    }

    /// For what may let the next work or the next provider call begin.
    private nonisolated func change(_ change: @Sendable (inout Status) -> Void) {
        status.withLock(change)
        signal.yield()
    }

    /// With the fence: a provider call waits in the room of its guest text until it has a place.
    private func take(_ sent: ProviderCall, _ room: HeldTexts.Room) {
        let asked = AskedCall(documentGeneration: sent.documentGeneration, id: sent.id, room: room)
        let answer: @Sendable ([String]?) -> Void = { [weak self] texts in self?.answer(asked, texts) }
        let call: HostCall?
        if let service, sent.method.hasPrefix("http.") || sent.method.hasPrefix("cookies.") {
            let isCurrent = { @Sendable [weak self] in self?.isServing(asked.documentGeneration) ?? false }
            call = service(sent.method, sent.arguments[0] as String, sent.arguments.dropFirst().first as String?, isCurrent, answer)
        } else {
            call = providers.take(partition!, method: sent.method, arguments: sent.arguments, answer: answer)
        }
        // What has its answer already needs no place.
        guard let call else { return }
        let waiting = WaitingCall(asked: asked, units: room.length, isRequest: sent.method == "http.request", call: call)
        status.withLock { $0.calls.add(waiting) }
    }

    /// SPEC §5.2: the document that asked cannot end while the work for its call begins.
    private func beginCalls() {
        let beginNext = { [self] in
            guard let next = status.withLock({ $0.calls.next() }) else { return false }
            next.asked.room.free()
            next.call.begin { [weak self, id = next.id] in self?.change { $0.calls.providerEnded(id) } }
            return true
        }
        while fence.withLock(beginNext) {}
    }

    /// The outcome of a call, from any thread. If the document has ended nobody hears it, and what the provider did
    /// stays done.
    private nonisolated func answer(_ call: AskedCall, _ texts: [String]?) {
        let isCurrent = status.withLock { status in
            guard status.phase == .configured, status.document == call.documentGeneration else {
                status.counters.staleProviderAnswers += 1
                return false
            }
            if texts == nil { status.counters.failedProviderCalls += 1 }
            status.queue.append(.answer(call, texts: texts))
            return true
        }
        if isCurrent { signal.yield() }
    }

    private func close(_ cause: RetireCause) {
        let created = virtualMachine != nil
        weak let closedContext = context
        weak let closedMachine = virtualMachine
        autoreleasepool {
            // The adapter drops its endpoint and the native sink.
            _ = adapter?.invokeMethod("retire", withArguments: [])
            context?.exception = nil
        }
        adapter = nil
        context = nil
        virtualMachine = nil
        machineThread.end()
        let dropped = outbox.withLock { outbox in
            defer { outbox.removeAll() }
            return outbox.count
        }
        let release = created
            ? Release(context: closedContext == nil, virtualMachine: closedMachine == nil)
            : nil
        status.withLock { status in
            status.counters.lateTextsDropped += dropped
            status.release = release
        }
        let listener = self.listener
        self.listener = nil
        listener?.portalHostRuntime(self, didRetire: cause)
        onRetired(self)
        signal.finish()
    }

    /// Moves the phase forward and runs `callback` only if retirement did not win.
    private func advance(from: Phase, to: Phase, _ callback: (any PortalHostListener) -> Void) {
        fence.withLock {
            let moved = status.withLock { status -> Bool in
                guard status.phase == from else { return false }
                status.phase = to
                return true
            }
            if moved, let listener {
                callback(listener)
            }
        }
    }

    private func evaluate(_ source: String, name: String) -> Bool {
        guard let context else { return false }
        lastErrorName = nil
        _ = context.evaluateScript(source, withSourceURL: URL(string: "moonpool-host://trusted/\(name)"))
        return takeException() == nil
    }

    private func call(_ method: String, _ arguments: [Any]) -> JSValue? {
        guard let adapter else { return nil }
        lastErrorName = nil
        let result = adapter.invokeMethod(method, withArguments: arguments)
        return takeException() == nil ? result : nil
    }

    /// Clears a pending JavaScript exception and keeps only its error name.
    private func takeException() -> String? {
        guard let context, let exception = context.exception else { return nil }
        context.exception = nil
        let name = exception.objectForKeyedSubscript("name")?.toString() ?? "exception"
        // Reading the name can run a getter; drop anything it threw.
        context.exception = nil
        lastErrorName = name
        return name
    }

    /// The fulfilled text of a Promise that has already settled, or nil. A
    /// rejection leaves its error name like a thrown error.
    private func settledText(_ promise: JSValue) -> String? {
        guard let context else { return nil }
        var text: String?
        var failure: String?
        let fulfilled: @convention(block) (JSValue) -> Void = { value in
            text = value.isString ? value.toString() : nil
        }
        let rejected: @convention(block) (JSValue) -> Void = { error in
            failure = error.isObject ? error.forProperty("name")?.toString() : "exception"
        }
        _ = promise.invokeMethod("then", withArguments: [
            JSValue(object: fulfilled, in: context) as Any,
            JSValue(object: rejected, in: context) as Any,
        ])
        guard takeException() == nil else { return nil }
        lastErrorName = failure
        return text
    }

    private func isExpectedLoad(_ report: String) -> Bool {
        guard
            let data = report.data(using: .utf8),
            let check = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else {
            return false
        }
        return check["protocolVersion"] as? String == Self.protocolVersion
            && check["endpointFactory"] as? String == "function"
            && check["wellFormedText"] as? Bool == true
    }

    private static let protocolVersion = "0.2"

    /// SPEC §4.8.1, in UTF-16 code units.
    public static let longestGuestText = 4_194_304

    /// From so many units on, an answer has to leave the host before the kernel makes the next one.
    private static let longText = 16_384
}
