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

    /// Exact host JSON-RPC text for the guest bound to this runtime.
    func portalHostRuntime(_ runtime: PortalHostRuntime, didEmit text: String)

    func portalHostRuntime(_ runtime: PortalHostRuntime, didRetire cause: PortalHostRuntime.RetireCause)
}

/// One Portal's private host runtime: its own JavaScriptCore virtual machine
/// and context running the shared host bundle (ADR 0025).
///
/// The actor's executor is the runtime's own serial dispatch queue, so the
/// compiler rejects any use of the context from another thread. Public entry
/// points are synchronous and `nonisolated`: they append work to one ordered
/// stream that the actor consumes. Phases only move forward: loading, loaded,
/// configuring, configured, then retired, which is terminal. Guest text has no
/// effect before the configured phase.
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
        case droppedRetired = "DROPPED_RETIRED"
    }

    public enum RetireCause: String, Sendable {
        case requested = "REQUESTED"
        case loadFailed = "LOAD_FAILED"
        case configureFailed = "CONFIGURE_FAILED"
        case inboundFailed = "INBOUND_FAILED"
        case outboundFailed = "OUTBOUND_FAILED"
        case engineClosed = "ENGINE_CLOSED"
    }

    public enum ConfigureError: Error, Sendable {
        /// `configure` is allowed once, after the runtime has loaded.
        case notLoaded
    }

    /// Observations for verification. They hold counts, never message text.
    public struct Counters: Sendable, Equatable {
        public var refusedBeforeConfiguration = 0
        public var droppedAfterRetirement = 0
        public var receiveEvaluations = 0
        public var hostTexts = 0
        /// Host texts that reached the native side after retirement began.
        public var lateTextsDropped = 0
    }

    /// I10 evidence: whether the closed context and virtual machine were freed.
    /// Absent for a runtime that retired before it created them.
    public struct Release: Sendable, Equatable {
        public let context: Bool
        public let virtualMachine: Bool
    }

    private enum Work: Sendable {
        case load
        case configure(config: String, documentGeneration: String)
        case receive(String)
        case readState(@Sendable (String?) -> Void)
        case close(RetireCause)
    }

    private struct Status: Sendable {
        var phase = Phase.loading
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
    /// Held while a phase check and the listener call it guards run together,
    /// and while retirement takes effect. Recursive, so a callback may retire
    /// its own runtime. After `retire` returns, no callback other than
    /// `didRetire` starts.
    private nonisolated let fence = NSRecursiveLock()
    /// Host text the adapter sent during the current call; nil marks a text
    /// the adapter refused to send.
    private nonisolated let outbox = OSAllocatedUnfairLock<[String?]>(initialState: [])
    private nonisolated let running = DispatchGroup()
    private nonisolated let onRetired: @Sendable (PortalHostRuntime) -> Void

    private var listener: (any PortalHostListener)?
    private var virtualMachine: JSVirtualMachine?
    private var context: JSContext?
    private var adapter: JSValue?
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

    /// Binds this runtime to one admitted guest document. `config` is public
    /// JSON text from the trusted registration; `documentGeneration` is the
    /// fresh generation the native owner assigned (SPEC §5.2). Allowed once,
    /// after `didLoad`. Failure retires the runtime.
    public nonisolated func configure(config: String, documentGeneration: String) throws(ConfigureError) {
        let moved = status.withLock { status -> Bool in
            guard status.phase == .loaded else { return false }
            status.phase = .configuring
            return true
        }
        guard moved else { throw .notLoaded }
        inbox.yield(.configure(config: config, documentGeneration: documentGeneration))
    }

    /// Delivers text the native transport already verified for this runtime's
    /// document (T41). I06: before configuration nothing is evaluated.
    public nonisolated func deliverVerifiedGuestText(_ text: String) -> Delivery {
        let delivery = status.withLock { status -> Delivery in
            switch status.phase {
            case .configured:
                return .queued
            case .retired:
                status.counters.droppedAfterRetirement += 1
                return .droppedRetired
            case .loading, .loaded, .configuring:
                status.counters.refusedBeforeConfiguration += 1
                return .refusedNotConfigured
            }
        }
        guard delivery == .queued else { return delivery }
        if case .terminated = inbox.yield(.receive(text)) {
            // Retired between the check and the append.
            count { $0.droppedAfterRetirement += 1 }
            return .droppedRetired
        }
        return .queued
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
        case let .configure(config, documentGeneration):
            configureNow(config: config, documentGeneration: documentGeneration)
        case let .receive(text):
            receiveNow(text)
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

    private func configureNow(config: String, documentGeneration: String) {
        guard isPhase(.configuring), let context else { return }
        let outbox = self.outbox
        let sink: @convention(block) (JSValue) -> Void = { value in
            let text: String? = value.isString ? value.toString() : nil
            outbox.withLock { $0.append(text) }
        }
        let result = call("configure", [config, documentGeneration, JSValue(object: sink, in: context) as Any])
        guard result?.isString == true, result?.toString() == "configured" else {
            retire(.configureFailed, failure: lastErrorName ?? "UnexpectedResult")
            return
        }
        handOverHostText()
        advance(from: .configuring, to: .configured) { $0.portalHostRuntimeDidConfigure(self) }
    }

    private func receiveNow(_ text: String) {
        guard isPhase(.configured) else {
            count { $0.droppedAfterRetirement += 1 }
            return
        }
        count { $0.receiveEvaluations += 1 }
        let result = call("receive", [text])
        if result?.isString != true || result?.toString() != "delivered" {
            retire(.inboundFailed, failure: lastErrorName ?? "UnexpectedResult")
        }
        handOverHostText()
    }

    /// Gives the listener each host text from the last call, in order, after
    /// JavaScript has returned. No listener code runs inside JavaScript.
    private func handOverHostText() {
        let texts = outbox.withLock { outbox in
            defer { outbox.removeAll() }
            return outbox
        }
        for text in texts {
            guard let text else {
                retire(.outboundFailed, failure: "NotWellFormedHostText")
                continue
            }
            fence.withLock {
                guard isPhase(.configured), let listener else {
                    count { $0.lateTextsDropped += 1 }
                    return
                }
                count { $0.hostTexts += 1 }
                listener.portalHostRuntime(self, didEmit: text)
            }
        }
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

    /// The fulfilled text of a Promise that has already settled, or nil.
    private func settledText(_ promise: JSValue) -> String? {
        guard let context else { return nil }
        var text: String?
        let fulfilled: @convention(block) (JSValue) -> Void = { value in
            text = value.isString ? value.toString() : nil
        }
        let rejected: @convention(block) (JSValue) -> Void = { _ in }
        _ = promise.invokeMethod("then", withArguments: [
            JSValue(object: fulfilled, in: context) as Any,
            JSValue(object: rejected, in: context) as Any,
        ])
        return takeException() == nil ? text : nil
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
