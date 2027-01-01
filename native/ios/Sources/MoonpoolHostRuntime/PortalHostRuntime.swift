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

    /// Exact host JSON-RPC text for the document admitted as `documentGeneration`,
    /// which is still the current one (SPEC §5.2).
    func portalHostRuntime(_ runtime: PortalHostRuntime, didEmit text: String, to documentGeneration: String)

    /// SPEC §6.2: the document admitted as `documentGeneration`, which is the current one,
    /// asks for its Portal to be dismissed. Its answer has been through `didEmit`. A Swift
    /// string cannot hold half of a surrogate pair, so one in `reason` arrives replaced.
    /// Only for a runtime that was configured so.
    func portalHostRuntime(
        _ runtime: PortalHostRuntime, didRequestClose reason: String?, from documentGeneration: String
    )

    func portalHostRuntime(_ runtime: PortalHostRuntime, didRetire cause: PortalHostRuntime.RetireCause)
}

extension PortalHostListener {
    public func portalHostRuntime(
        _ runtime: PortalHostRuntime, didRequestClose reason: String?, from documentGeneration: String
    ) {}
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
/// stream that the actor consumes. Phases only move forward: loading, loaded,
/// configuring, configured, then retired, which is terminal. Guest text has no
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
        case droppedStale = "DROPPED_STALE"
        case droppedRetired = "DROPPED_RETIRED"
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
    /// ended meanwhile. A request to close is stale like a call: the listener does not
    /// hear of it.
    public struct Counters: Sendable, Equatable {
        public var refusedBeforeConfiguration = 0
        public var droppedAfterRetirement = 0
        public var staleGuestTexts = 0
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
        case receive(documentGeneration: String, text: GuestText)
        case answer(ProviderCall, text: String?)
        case notifyLifecycle(documentGeneration: String, state: LifecycleState)
        case notifyEnvironment(String)
        case readState(@Sendable (String?) -> Void)
        case close(RetireCause)
    }

    private struct Status: Sendable {
        var phase = Phase.loading
        var admissions = 0

        /// The current document's generation, or nil.
        var document: String?
        var counters = Counters()
        var failure: String?
        var release: Release?
    }

    public nonisolated let runtimeId: Int
    public nonisolated let queueLabel: String
    private nonisolated let queue: DispatchSerialQueue
    private nonisolated let scripts: HostScripts
    private nonisolated let work: AsyncStream<Work>
    private nonisolated let inbox: AsyncStream<Work>.Continuation
    private nonisolated let status = OSAllocatedUnfairLock(initialState: Status())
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
        (work, inbox) = AsyncStream.makeStream(of: Work.self)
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

    /// I05: one consumer reads the work stream in order on this actor's queue.
    nonisolated func start() {
        running.enter()
        Task { await self.run() }
        inbox.yield(.load)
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
        inbox.yield(.configure(Configuration(
            config: config, partition: partition, providers: providers, service: service, dismisses: dismisses
        )))
    }

    /// SPEC §5.2: ends the previous document at once and admits a new one, which
    /// starts uninitialized. Returns its generation, which this runtime has never
    /// used before, or nil unless the runtime is configured.
    public nonisolated func admitDocument() -> String? {
        let generation = fence.withLock {
            status.withLock { status -> String? in
                guard status.phase == .configured else { return nil }
                status.admissions += 1
                status.document = String(status.admissions)
                return status.document
            }
        }
        if let generation { inbox.yield(.admitDocument(generation)) }
        return generation
    }

    /// Ends the current document at once, without a successor. The runtime stays configured.
    public nonisolated func endDocument() {
        let ended = fence.withLock {
            status.withLock { status -> Bool in
                defer { status.document = nil }
                return status.document != nil
            }
        }
        if ended { inbox.yield(.endDocument) }
    }

    /// Delivers text the guest bridge verified as sent by the document admitted
    /// as `documentGeneration`. The text is dropped, here or when its turn comes,
    /// unless that is still the current document. I06: before configuration
    /// nothing is evaluated.
    public nonisolated func deliverVerifiedGuestText(documentGeneration: String, text: NSString) -> Delivery {
        let delivery = status.withLock { status -> Delivery in
            switch status.phase {
            case .configured where status.document == documentGeneration:
                return .queued
            case .configured:
                status.counters.staleGuestTexts += 1
                return .droppedStale
            case .retired:
                status.counters.droppedAfterRetirement += 1
                return .droppedRetired
            case .loading, .loaded, .configuring:
                status.counters.refusedBeforeConfiguration += 1
                return .refusedNotConfigured
            }
        }
        guard delivery == .queued else { return delivery }
        if case .terminated = inbox.yield(.receive(documentGeneration: documentGeneration, text: GuestText(text))) {
            // Retired between the check and the append.
            count { $0.droppedAfterRetirement += 1 }
            return .droppedRetired
        }
        return .queued
    }

    /// SPEC §6.4: tells the document admitted as `documentGeneration` that its
    /// Portal is shown or hidden. Nothing is sent unless that is the current
    /// document and it has initialized.
    public nonisolated func notifyLifecycle(documentGeneration: String, state: LifecycleState) {
        inbox.yield(.notifyLifecycle(documentGeneration: documentGeneration, state: state))
    }

    /// SPEC §6.4: `changes` is JSON text with the environment fields that changed.
    /// The environment is the Portal's, not a document's: the current document is
    /// told if it has initialized, and every later handshake answers the change.
    /// Until the runtime is configured, its configuration says all of it.
    public nonisolated func notifyEnvironment(changes: String) throws(ConfigureError) {
        guard phase == .configured || phase == .retired else { throw .notConfigured }
        inbox.yield(.notifyEnvironment(changes))
    }

    /// Reads the adapter's public state JSON. `answer` always runs exactly
    /// once: with nil after retirement, on the calling thread if the runtime
    /// has already finished its work. Like a listener callback, it runs under
    /// the fence, so no state is answered once `retire()` has returned.
    public nonisolated func readState(_ answer: @escaping @Sendable (String?) -> Void) {
        if case .terminated = inbox.yield(.readState(answer)) {
            answer(nil)
        }
    }

    /// I10: terminal. Takes effect immediately; the context is released on
    /// the runtime's queue after the work already queued is dropped.
    public nonisolated func retire() {
        retire(.requested)
    }

    nonisolated func retire(_ cause: RetireCause, failure: String? = nil) {
        let first = fence.withLock {
            status.withLock { status -> Bool in
                guard status.phase != .retired else { return false }
                status.phase = .retired
                status.document = nil
                status.failure = failure
                return true
            }
        }
        guard first else { return }
        inbox.yield(.close(cause))
        inbox.finish()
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
        for await item in work {
            autoreleasepool {
                handle(item)
            }
        }
        running.leave()
    }

    private func handle(_ item: Work) {
        switch item {
        case .load:
            load()
        case let .configure(configuration):
            configureNow(configuration)
        case let .admitDocument(generation):
            // A document that has already been replaced is never started.
            guard isServing(generation) else { return }
            perform("admitDocument", [generation], expecting: "admitted", or: .admissionFailed)
        case .endDocument:
            // Retirement or a later admission closes the document's endpoint itself.
            guard isServing(nil) else { return }
            perform("endDocument", [], expecting: "ended", or: .admissionFailed)
        case let .receive(generation, text):
            receiveNow(generation, text)
        case let .answer(call, text):
            answerNow(call, text)
        case let .notifyLifecycle(generation, state):
            guard isServing(generation) else { return }
            perform("notifyLifecycle", [generation, state.rawValue], expecting: "notified", or: .notificationFailed)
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
        guard let machine = JSVirtualMachine(), let context = JSContext(virtualMachine: machine) else {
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

    private func receiveNow(_ generation: String, _ text: GuestText) {
        let isCurrent = status.withLock { status -> Bool in
            guard status.phase == .configured else {
                status.counters.droppedAfterRetirement += 1
                return false
            }
            guard status.document == generation else {
                status.counters.staleGuestTexts += 1
                return false
            }
            status.counters.receiveEvaluations += 1
            return true
        }
        if isCurrent {
            perform("receive", [generation, text.value], expecting: "delivered", or: .inboundFailed)
        }
    }

    /// Hands the provider's answer to the kernel; no text is a failure. If the
    /// document has ended nobody hears it, and what the provider did stays done.
    private func answerNow(_ call: ProviderCall, _ text: String?) {
        guard isServing(call.documentGeneration) else {
            count { $0.staleProviderAnswers += 1 }
            return
        }
        if text == nil { count { $0.failedProviderCalls += 1 } }
        let arguments = [call.documentGeneration, call.id] + (text.map { [$0] } ?? [])
        perform("answerCall", arguments, expecting: "answered", or: .inboundFailed)
    }

    /// One call of the configured adapter, whose answer may be a Promise. Any
    /// other answer than the expected one retires the runtime.
    private func perform(_ method: String, _ arguments: [Any], expecting expected: String, or cause: RetireCause) {
        let result = call(method, arguments)
        let answer = result.flatMap { $0.isString ? $0.toString() : settledText($0) }
        if answer != expected {
            retire(cause, failure: lastErrorName ?? "UnexpectedResult")
        }
        handOver()
    }

    /// Gives the listener each host text and each request to close and starts each provider
    /// call of the last call, in order, after JavaScript has returned. No code of the host
    /// app runs inside JavaScript.
    private func handOver() {
        let sent = outbox.withLock { outbox in
            defer { outbox.removeAll() }
            return outbox
        }
        for item in sent {
            switch item {
            case .hostText(_, nil):
                retire(.outboundFailed, failure: "NotWellFormedHostText")
            case let .hostText(generation, text?):
                whileServing(generation, \.hostTexts, \.staleHostTexts) {
                    listener?.portalHostRuntime(self, didEmit: text, to: generation)
                }
            case let .providerCall(call):
                whileServing(call.documentGeneration, \.providerCalls, \.staleProviderCalls) { start(call) }
            case let .closeRequest(generation, reason):
                whileServing(generation, \.closeRequests, \.staleCloseRequests) {
                    listener?.portalHostRuntime(self, didRequestClose: reason, from: generation)
                }
            }
        }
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

    /// The provider begins before this returns. Its answer takes its turn like any other work.
    private func start(_ call: ProviderCall) {
        let answer = { @Sendable [inbox, status] (text: String?) in
            if case .terminated = inbox.yield(.answer(call, text: text)) {
                status.withLock { $0.counters.staleProviderAnswers += 1 }
            }
        }
        if let service, call.method.hasPrefix("http.") || call.method.hasPrefix("cookies.") {
            let isCurrent = { @Sendable [weak self] in self?.isServing(call.documentGeneration) ?? false }
            return service(call.method, call.arguments[0] as String, call.arguments.dropFirst().first as String?, isCurrent, answer)
        }
        guard let partition else { return answer(nil) }
        let work = providers.start(partition, method: call.method, arguments: call.arguments)
        Task.detached { answer(try? await work()) }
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
}
