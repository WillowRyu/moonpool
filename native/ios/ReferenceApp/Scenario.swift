import Dispatch
import Foundation
import JavaScriptCore
import MoonpoolHostRuntime
import os

private let waitSeconds = 20.0
private let quietSeconds = 0.3
private let holdSeconds = 0.5
private let cycleCount = 5

/// The label of the dispatch queue running the caller, if any.
func currentQueueLabel() -> String {
    String(cString: __dispatch_queue_get_label(nil))
}

struct ScenarioFailure: Error {
    let detail: String
}

private extension PortalHostRuntime {
    nonisolated func deliver(_ text: String, from documentGeneration: String) -> String {
        deliverVerifiedGuestText(documentGeneration: documentGeneration, text: text as NSString).rawValue
    }
}

/// A value that one thread completes once and others wait for.
final class Future<Value: Sendable>: Sendable {
    private let value = OSAllocatedUnfairLock<Value?>(initialState: nil)
    private let ready = DispatchSemaphore(value: 0)

    func complete(_ newValue: Value) {
        let first = value.withLock { value -> Bool in
            guard value == nil else { return false }
            value = newValue
            return true
        }
        if first { ready.signal() }
    }

    var isDone: Bool { value.withLock { $0 != nil } }

    func wait(_ what: String) throws -> Value {
        guard ready.wait(timeout: .now() + waitSeconds) == .success else {
            throw ScenarioFailure(detail: "timed out waiting for \(what)")
        }
        // Leave it signalled for any later wait.
        ready.signal()
        return value.withLock { $0! }
    }
}

/**
 * Collects one runtime's events and where each callback ran. `onFirstText` runs
 * inside the first host-text callback (I10 and I13), after the runtime's queue was
 * held for `holdSeconds`, so the remaining deliveries are already queued behind it.
 */
final class Recorder: PortalHostListener {
    private struct State: Sendable {
        var texts: [String] = []
        var generations: [String] = []
        var queues: [String] = []
        var mainThreadCallbacks = 0
        var foreignQueueCallbacks = 0

        /// What tells the runtime that a text has left the host.
        var gone: [@Sendable () -> Void] = []

        /// Each request to close with its document, and what tells the runtime that the host has it.
        var reasons: [String] = []
        var taken: [@Sendable () -> Void] = []
    }

    /// The load check text, or nil if the runtime retired first.
    let loaded = Future<String?>()
    /// Whether configuration succeeded before the runtime retired.
    let configured = Future<Bool>()
    let retired = Future<PortalHostRuntime.RetireCause>()
    private let onFirstText: (@Sendable (PortalHostRuntime) -> Void)?
    private let keeps: Bool
    private let state = OSAllocatedUnfairLock(initialState: State())
    private let textArrived = DispatchSemaphore(value: 0)
    private let reasonArrived = DispatchSemaphore(value: 0)

    /// One that `keeps` the texts has them leave the host only with `gone`. Requests to close need `taken` in any case.
    init(keeps: Bool = false, onFirstText: (@Sendable (PortalHostRuntime) -> Void)? = nil) {
        self.keeps = keeps
        self.onFirstText = onFirstText
    }

    private func observe(_ runtime: PortalHostRuntime) {
        let label = currentQueueLabel()
        let main = Thread.isMainThread
        state.withLock { state in
            if !state.queues.contains(label) { state.queues.append(label) }
            if main { state.mainThreadCallbacks += 1 }
            if label != runtime.queueLabel { state.foreignQueueCallbacks += 1 }
        }
    }

    func portalHostRuntime(_ runtime: PortalHostRuntime, didLoad loadCheck: String) {
        observe(runtime)
        loaded.complete(loadCheck)
    }

    func portalHostRuntimeDidConfigure(_ runtime: PortalHostRuntime) {
        observe(runtime)
        configured.complete(true)
    }

    func portalHostRuntime(
        _ runtime: PortalHostRuntime, didEmit text: String, to documentGeneration: String, gone: @escaping @Sendable () -> Void
    ) {
        defer { if !keeps { gone() } }
        observe(runtime)
        let first = state.withLock { state -> Bool in
            state.gone.append(gone)
            state.texts.append(text)
            state.generations.append(documentGeneration)
            return state.texts.count == 1
        }
        textArrived.signal()
        if first, let onFirstText {
            Thread.sleep(forTimeInterval: holdSeconds)
            onFirstText(runtime)
        }
    }

    func portalHostRuntime(
        _ runtime: PortalHostRuntime, didRequestClose reason: String?, from documentGeneration: String,
        taken: @escaping @Sendable () -> Void
    ) {
        observe(runtime)
        state.withLock { state in
            state.reasons.append("\(documentGeneration): \(reason ?? "none")")
            state.taken.append(taken)
        }
        reasonArrived.signal()
    }

    func portalHostRuntime(_ runtime: PortalHostRuntime, didRetire cause: PortalHostRuntime.RetireCause) {
        observe(runtime)
        retired.complete(cause)
        // A later phase wait ends at once instead of timing out.
        loaded.complete(nil)
        configured.complete(false)
    }

    var texts: [String] { state.withLock { $0.texts } }

    var generations: [String] { state.withLock { $0.generations } }

    /// The text with this index has left the host.
    func gone(_ index: Int) { state.withLock { $0.gone[index] }() }

    /// The host has the request to close with this index.
    func taken(_ index: Int) { state.withLock { $0.taken[index] }() }

    /// Waits for `count` texts, then a quiet period that would expose extras.
    func awaitTexts(_ count: Int) throws -> [String] { try wait(for: count, "host texts", textArrived) { texts } }

    /// The same for the requests to close.
    func awaitReasons(_ count: Int) throws -> [String] {
        try wait(for: count, "requests to close", reasonArrived) { state.withLock { $0.reasons } }
    }

    private func wait(for count: Int, _ what: String, _ arrived: DispatchSemaphore, _ seen: () -> [String]) throws -> [String] {
        let deadline = DispatchTime.now() + waitSeconds
        while seen().count < count {
            guard arrived.wait(timeout: deadline) == .success else {
                throw ScenarioFailure(detail: "expected \(count) \(what), got \(seen().count)")
            }
        }
        Thread.sleep(forTimeInterval: quietSeconds)
        return seen()
    }

    func threadReport() -> [String: Any] {
        let state = self.state.withLock { $0 }
        return [
            "queues": state.queues,
            "mainThreadCallbacks": state.mainThreadCallbacks,
            "foreignQueueCallbacks": state.foreignQueueCallbacks,
        ]
    }
}

/**
 * The vectors T36 retained, with those for a second document. A separate scratch
 * context reads them, because
 * config B holds an unpaired surrogate that a Swift string cannot represent:
 * `JSON.stringify` turns the config back into text that escapes it, exactly as
 * Node does.
 */
final class Vectors {
    private let context = JSContext()!

    init() throws {
        let texts = try ["t36-documents.json", "t36-vectors.json"].map { name in
            try String(contentsOf: Bundle.main.bundleURL.appendingPathComponent(name), encoding: .utf8)
        }
        context.setObject(texts, forKeyedSubscript: "vectorTexts" as NSString)
        _ = context.evaluateScript("var vectors = Object.assign({}, ...vectorTexts.map((text) => JSON.parse(text)));")
        if context.exception != nil { throw ScenarioFailure(detail: "unreadable vectors") }
    }

    private func string(_ expression: String) -> String {
        context.evaluateScript(expression)!.toString()
    }

    /// The generation of a runtime's first document.
    var documentGeneration: String { string("vectors.documentGeneration") }
    var beforeConfiguration: String { string("vectors.beforeConfiguration") }

    /// A configuration for the browser's profile, which the native kernel refuses.
    var otherProfile: String { string("JSON.stringify(vectors.otherProfile)") }

    /// One app's configuration, and the id that the host registered the app under.
    func config(_ key: String) -> (id: String, text: String) {
        ("com.example.\(key)", string("JSON.stringify(vectors.configs.\(key))"))
    }

    func inputs(_ key: String) -> [String] {
        context.evaluateScript("vectors.\(key).map((vector) => vector.input)")!.toArray() as! [String]
    }

    func outputCount(_ key: String) -> Int {
        Int(context.evaluateScript("vectors.\(key).flatMap((vector) => vector.outputs).length")!.toInt32())
    }
}

/// The T37 scenarios. They use only the library's public API.
final class Scenario {
    private let run: String
    private let device: [String: String]
    private let show: @Sendable (String) -> Void
    private var report: [String: Any] = [:]
    private var stage = "start"

    init(run: String, device: [String: String], show: @escaping @Sendable (String) -> Void) {
        self.run = run
        self.device = device
        self.show = show
    }

    func execute() {
        do {
            report["platform"] = "ios"
            report["engine"] = "JavaScriptCore"
            report["device"] = device
            stage = "vectors"
            let vectors = try Vectors()
            stage = "connect"
            let engine: MoonpoolHostEngine
            switch MoonpoolHostEngine.connect() {
            case let .connected(connected):
                engine = connected
            case let .refused(reason):
                report["connection"] = ["result": "refused", "reason": reason.rawValue]
                throw ScenarioFailure(detail: "connection refused")
            }
            report["connection"] = ["result": "connected"]
            stage = "second connection"
            report["secondConnection"] = describe(MoonpoolHostEngine.connect())
            stage = "runtimes A and B"
            try runAandB(engine, vectors)
            stage = "unusable configuration"
            report["unusableConfiguration"] = try unusableConfiguration(engine, vectors)
            stage = "unusable change"
            report["unusableChange"] = try unusableChange(engine, vectors)
            stage = "replacement"
            report["replacement"] = try replacement(engine, vectors)
            stage = "cycles"
            var cycles: [[String: Any]] = []
            for _ in 0..<cycleCount {
                cycles.append(try cycle(engine, vectors))
            }
            report["cycles"] = cycles
            stage = "retire while busy"
            report["retireWhileBusy"] = try retireWhileBusy(engine, vectors)
            stage = "limits"
            report["limits"] = try limits(engine, vectors)
            stage = "requests to close"
            report["closeRequests"] = try closeRequests(engine, vectors)
            stage = "answers before their calls"
            report["answeredEarly"] = try answeredEarly(engine, vectors)
            stage = "engine close"
            report["engineClose"] = try closeEngine(engine, vectors)
        } catch {
            let detail = (error as? ScenarioFailure)?.detail ?? String(describing: type(of: error))
            report["error"] = ["stage": stage, "detail": detail]
        }
        report["run"] = run
        report["complete"] = true
        write()
        show("T37 / \(run) / " + (report["error"] == nil ? "complete" : "stopped at \(stage)"))
    }

    private func write() {
        let documents = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        let target = documents.appendingPathComponent("t37-report.json")
        let temporary = documents.appendingPathComponent("t37-report.json.tmp")
        do {
            let data = try JSONSerialization.data(
                withJSONObject: report,
                options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
            )
            try data.write(to: temporary, options: .atomic)
            _ = try FileManager.default.replaceItemAt(target, withItemAt: temporary)
        } catch {
            show("T37 / \(run) / report not written")
        }
    }

    private func describe(_ connection: MoonpoolHostEngine.Connection) -> [String: Any] {
        switch connection {
        case let .refused(reason):
            return ["result": "refused", "reason": reason.rawValue]
        case let .connected(engine):
            let closed = Future<Bool>()
            engine.close { closed.complete(true) }
            _ = try? closed.wait("the extra engine to close")
            return ["result": "connected"]
        }
    }

    private func start(_ engine: MoonpoolHostEngine, _ recorder: Recorder = Recorder()) throws -> PortalHostRuntime {
        let runtime = try engine.createPortalRuntime(listener: recorder)
        guard try recorder.loaded.wait("load") != nil else {
            throw ScenarioFailure(detail: "retired while loading: \(runtime.failure ?? "unknown")")
        }
        return runtime
    }

    /// Configures the runtime and admits its first document, whose generation it returns.
    @discardableResult
    private func configure(
        _ runtime: PortalHostRuntime, _ recorder: Recorder, _ config: (id: String, text: String), service: HostService? = nil,
        dismisses: Bool = false
    ) throws -> String? {
        try runtime.configure(
            config: config.text, partition: StoragePartition(miniAppId: config.id, account: "none"), service: service, dismisses: dismisses
        )
        guard try recorder.configured.wait("configuration") else {
            throw ScenarioFailure(detail: "configuration failed: \(runtime.failure ?? "unknown")")
        }
        return runtime.admitDocument()
    }

    private func deliver(_ runtime: PortalHostRuntime, _ inputs: [String], from generation: String = "1") -> [String] {
        inputs.map { runtime.deliver($0, from: generation) }
    }

    private func readState(_ runtime: PortalHostRuntime) throws -> Any {
        let result = Future<String?>()
        runtime.readState { result.complete($0) }
        guard let text = try result.wait("state") else { return NSNull() }
        return try JSONSerialization.jsonObject(with: Data(text.utf8))
    }

    private func retire(_ runtime: PortalHostRuntime, _ recorder: Recorder, _ entry: inout [String: Any]) throws {
        runtime.retire()
        entry["retireCause"] = try recorder.retired.wait("retirement").rawValue
        entry["terminated"] = runtime.awaitTermination(timeout: .now() + waitSeconds)
    }

    private func finish(_ runtime: PortalHostRuntime, _ recorder: Recorder, _ entry: inout [String: Any]) {
        let counters = runtime.counters
        entry["runtimeId"] = runtime.runtimeId
        entry["queueLabel"] = runtime.queueLabel
        entry["phase"] = runtime.phase.rawValue
        entry["failure"] = runtime.failure.map { $0 as Any } ?? NSNull()
        entry["counters"] = [
            "refusedBeforeConfiguration": counters.refusedBeforeConfiguration,
            "droppedAfterRetirement": counters.droppedAfterRetirement,
            "staleGuestTexts": counters.staleGuestTexts,
            "tooLongGuestTexts": counters.tooLongGuestTexts,
            "guestTextsWithoutRoom": counters.guestTextsWithoutRoom,
            "receiveEvaluations": counters.receiveEvaluations,
            "hostTexts": counters.hostTexts,
            "staleHostTexts": counters.staleHostTexts,
            "lateTextsDropped": counters.lateTextsDropped,
        ]
        entry["release"] = runtime.release.map {
            ["context": $0.context, "virtualMachine": $0.virtualMachine] as Any
        } ?? NSNull()
        entry["texts"] = recorder.texts
        entry["textGenerations"] = recorder.generations
        entry["callbacks"] = recorder.threadReport()
    }

    /// I11: once nothing else holds a retired runtime, the object is freed.
    private func released(_ runtime: inout PortalHostRuntime?) -> Bool {
        weak let weakRuntime = runtime
        runtime = nil
        let deadline = Date().addingTimeInterval(2)
        while weakRuntime != nil, Date() < deadline {
            Thread.sleep(forTimeInterval: 0.02)
        }
        return weakRuntime == nil
    }

    /// I05–I10 with two live runtimes.
    private func runAandB(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws {
        stage = "A load"
        let aRecorder = Recorder()
        var a: PortalHostRuntime? = try start(engine, aRecorder)
        var aEntry: [String: Any] = [:]
        let loadText = try aRecorder.loaded.wait("load")!
        aEntry["loadCheck"] = try JSONSerialization.jsonObject(with: Data(loadText.utf8))
        aEntry["stateBeforeConfiguration"] = try readState(a!)
        aEntry["admissionBeforeConfiguration"] = a!.admitDocument() ?? NSNull()
        aEntry["beforeConfiguration"] = a!.deliver(vectors.beforeConfiguration, from: vectors.documentGeneration)
        Thread.sleep(forTimeInterval: quietSeconds)
        aEntry["receiveEvaluationsBeforeConfiguration"] = a!.counters.receiveEvaluations
        aEntry["textsBeforeConfiguration"] = aRecorder.texts.count
        stage = "A configure"
        aEntry["admitted"] = try configure(a!, aRecorder, vectors.config("a"))
        stage = "A vectors"
        aEntry["deliveries"] = deliver(a!, vectors.inputs("a"))
        _ = try aRecorder.awaitTexts(vectors.outputCount("a"))
        aEntry["stateAfterVectors"] = try readState(a!)

        stage = "B load and configure"
        let bRecorder = Recorder()
        var b: PortalHostRuntime? = try start(engine, bRecorder)
        var bEntry: [String: Any] = [:]
        try configure(b!, bRecorder, vectors.config("b"))
        bEntry["deliveries"] = deliver(b!, vectors.inputs("b"))
        _ = try bRecorder.awaitTexts(vectors.outputCount("b"))

        stage = "A retirement"
        try retire(a!, aRecorder, &aEntry)
        aEntry["afterRetirement"] = a!.deliver(vectors.inputs("a")[1], from: vectors.documentGeneration)
        aEntry["admissionAfterRetirement"] = a!.admitDocument() ?? NSNull()
        aEntry["stateAfterRetirement"] = try readState(a!)

        bEntry["deliveriesAfterARetired"] = deliver(b!, vectors.inputs("bAfterARetired"))
        _ = try bRecorder.awaitTexts(vectors.outputCount("b") + vectors.outputCount("bAfterARetired"))
        try retire(b!, bRecorder, &bEntry)

        finish(a!, aRecorder, &aEntry)
        finish(b!, bRecorder, &bEntry)
        aEntry["released"] = released(&a)
        bEntry["released"] = released(&b)
        report["a"] = aEntry
        report["b"] = bEntry
    }

    /// I07: a configuration the kernel rejects retires the runtime before any document.
    private func unusableConfiguration(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let recorder = Recorder()
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        var entry: [String: Any] = [:]
        try runtime!.configure(config: vectors.otherProfile, partition: StoragePartition(miniAppId: "com.example.a", account: "none"))
        entry["retireCause"] = try recorder.retired.wait("retirement").rawValue
        entry["terminated"] = runtime!.awaitTermination(timeout: .now() + waitSeconds)
        entry["configured"] = try recorder.configured.wait("configuration result")
        entry["afterFailure"] = runtime!.deliver(vectors.inputs("a")[0], from: vectors.documentGeneration)
        finish(runtime!, recorder, &entry)
        entry["released"] = released(&runtime)
        return entry
    }

    /// I14: an environment change before configuration, and one the kernel does not know.
    private func unusableChange(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let recorder = Recorder()
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        var entry: [String: Any] = [:]
        do {
            try runtime!.notifyEnvironment(changes: #"{"locale":"en-GB"}"#)
            entry["beforeConfiguration"] = "accepted"
        } catch {
            entry["beforeConfiguration"] = String(describing: error)
        }
        let config = vectors.config("a")
        try runtime!.configure(config: config.text, partition: StoragePartition(miniAppId: config.id, account: "none"))
        entry["configured"] = try recorder.configured.wait("configuration")
        // Without a document nothing is sent, but the change would be in every later handshake.
        try runtime!.notifyEnvironment(changes: #"{"colorScheme":"blue"}"#)
        entry["retireCause"] = try recorder.retired.wait("retirement").rawValue
        entry["terminated"] = runtime!.awaitTermination(timeout: .now() + waitSeconds)
        finish(runtime!, recorder, &entry)
        entry["released"] = released(&runtime)
        return entry
    }

    /// I13: replaces the document inside its first host-text callback. By then its
    /// other guest texts wait in the runtime's queue; one more joins them before the
    /// admission, and one comes after it.
    private func replacement(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let first = vectors.documentGeneration
        let late = vectors.inputs("a").last!
        let replaced = Future<[String: String]>()
        let recorder = Recorder { runtime in
            let queuedBefore = runtime.deliver(late, from: first)
            let second = runtime.admitDocument()
            replaced.complete([
                "queuedBefore": queuedBefore,
                "second": second ?? "none",
                "sentAfter": runtime.deliver(late, from: first),
            ])
        }
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        var entry: [String: Any] = [:]
        entry["first"] = try configure(runtime!, recorder, vectors.config("a"))
        entry["deliveries"] = deliver(runtime!, vectors.inputs("a"))
        entry["replacing"] = try replaced.wait("the second document")
        entry["stateOfSecond"] = try readState(runtime!)
        entry["secondDeliveries"] = deliver(runtime!, vectors.inputs("secondDocument"), from: "2")
        _ = try recorder.awaitTexts(1 + vectors.outputCount("secondDocument"))
        entry["whileEvaluating"] = try replaceWhileEvaluating(runtime!)
        runtime!.endDocument()
        entry["sentToEnded"] = runtime!.deliver(vectors.inputs("secondDocument").last!, from: "3")
        entry["stateAfterEnd"] = try readState(runtime!)
        try retire(runtime!, recorder, &entry)
        finish(runtime!, recorder, &entry)
        entry["released"] = released(&runtime)
        return entry
    }

    /// I13: replaces the second document while its last text, nearly as long as one can be (SPEC §4.8.1), is evaluated.
    private func replaceWhileEvaluating(_ runtime: PortalHostRuntime) throws -> [String: Any] {
        let padding = String(repeating: "x", count: (4 << 20) - 200)
        let slow = #"{"jsonrpc":"2.0","id":9,"method":"portal.ping","documentGeneration":"2","params":{"padding":"\#(padding)"}}"#
        let before = runtime.counters.receiveEvaluations
        let sent = runtime.deliver(slow, from: "2")
        let deadline = ContinuousClock.now + .seconds(waitSeconds)
        while runtime.counters.receiveEvaluations == before {
            guard ContinuousClock.now < deadline else { throw ScenarioFailure(detail: "timed out waiting for the evaluation") }
        }
        let third = runtime.admitDocument() ?? "none"
        // The runtime answers this after the evaluation.
        return ["sent": sent, "third": third, "state": try readState(runtime)]
    }

    /// I11: a fresh runtime accepts request id 1 again, and is freed after.
    private func cycle(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let recorder = Recorder()
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        var entry: [String: Any] = [:]
        try configure(runtime!, recorder, vectors.config("a"))
        entry["deliveries"] = deliver(runtime!, vectors.inputs("cycle"))
        _ = try recorder.awaitTexts(vectors.outputCount("cycle"))
        try retire(runtime!, recorder, &entry)
        finish(runtime!, recorder, &entry)
        entry["released"] = released(&runtime)
        return entry
    }

    /// I10: retiring inside the first host-text callback, with the other
    /// vector deliveries queued, lets no later host text reach the listener.
    private func retireWhileBusy(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let recorder = Recorder { $0.retire() }
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        try configure(runtime!, recorder, vectors.config("a"))
        var entry: [String: Any] = ["deliveries": deliver(runtime!, vectors.inputs("a"))]
        entry["retireCause"] = try recorder.retired.wait("retirement").rawValue
        entry["terminated"] = runtime!.awaitTermination(timeout: .now() + waitSeconds)
        Thread.sleep(forTimeInterval: quietSeconds)
        finish(runtime!, recorder, &entry)
        entry["released"] = released(&runtime)
        return entry
    }

    /// I15: what a runtime holds for its document, in texts and in code units (SPEC §4.8.1).
    private func limits(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let recorder = Recorder(keeps: true), texts = 1_100, units = 9_437_184, longest = PortalHostRuntime.longestGuestText
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        // No document here initializes, so each request gets its error, and nothing else happens.
        @Sendable func send(_ runtime: PortalHostRuntime, _ generation: String, _ id: Int, _ length: Int = 0) -> String {
            let text = #"{"jsonrpc":"2.0","id":\#(id),"method":"portal.ping","documentGeneration":"\#(generation)"}"#
            return runtime.deliver(text + String(repeating: " ", count: max(length - text.utf16.count, 0)), from: generation)
        }
        var entry: [String: Any] = ["first": try configure(runtime!, recorder, vectors.config("a")) ?? "none"]

        entry["texts sent"] = (1...texts + 1).map { send(runtime!, "1", $0) }
        _ = try recorder.awaitTexts(texts)
        entry["none has gone"] = send(runtime!, "1", texts + 2)
        for _ in 0..<2 { recorder.gone(7) }
        entry["one has gone"] = [texts + 3, texts + 4].map { send(runtime!, "1", $0) }
        _ = try recorder.awaitTexts(texts + 1)

        entry["second"] = runtime!.admitDocument() ?? "none"
        // What was held has ended with its document. This must not make room a second time.
        for index in 0..<texts { recorder.gone(index) }
        let sent = Future<[String]>(), replaced = Future<String>()
        // The runtime reads nothing while this runs on its queue. Then it says its state once more, and the document
        // is replaced with that, before the first of the long texts is read.
        runtime!.readState { [unowned runtime = runtime!] _ in
            runtime.readState { _ in replaced.complete(runtime.admitDocument() ?? "none") }
            sent.complete([longest + 1, longest, longest, units - 2 * longest, 0].enumerated().map { send(runtime, "2", 1 + $0, $1) })
        }
        entry["units sent"] = try sent.wait("the long texts")
        entry["third"] = try replaced.wait("the third document")
        entry["longest"] = send(runtime!, "3", 1, longest)
        _ = try recorder.awaitTexts(texts + 2)
        try retire(runtime!, recorder, &entry)
        finish(runtime!, recorder, &entry)
        entry["texts"] = recorder.texts.count
        entry["lastText"] = recorder.texts.last
        entry["textGenerations"] = Set(recorder.generations).sorted()
        entry["released"] = released(&runtime)
        return entry
    }

    /// I16: the kernel reads nothing more until the host has a request to close. So a page cannot pile up long reasons.
    private func closeRequests(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let recorder = Recorder()
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        func send(_ id: Int, _ reason: String, from generation: String) -> String {
            runtime!.deliver(
                #"{"jsonrpc":"2.0","id":\#(id),"method":"portal.close","params":{"reason":"\#(reason)"},"documentGeneration":"\#(generation)"}"#,
                from: generation
            )
        }
        var entry: [String: Any] = ["first": try configure(runtime!, recorder, vectors.config("a"), dismisses: true) ?? "none"]
        var sent = deliver(runtime!, [vectors.inputs("a")[0]])
        sent += ["one", "two", "three"].enumerated().map { send(11 + $0, $1, from: "1") }
        var heard = [try recorder.awaitReasons(1)]
        recorder.taken(0)
        heard.append(try recorder.awaitReasons(2))
        // The second request is still on its way, and its document ends with that.
        entry["second"] = runtime!.admitDocument() ?? "none"
        sent += deliver(runtime!, [vectors.inputs("secondDocument")[2]], from: "2")
        sent += ["four", "five"].enumerated().map { send(11 + $0, $1, from: "2") }
        heard.append(try recorder.awaitReasons(3))
        recorder.taken(1)
        heard.append(try recorder.awaitReasons(3))
        recorder.taken(2)
        heard.append(try recorder.awaitReasons(4))
        entry["sent"] = sent
        entry["heard"] = heard
        try retire(runtime!, recorder, &entry)
        finish(runtime!, recorder, &entry)
        entry["released"] = released(&runtime)
        return entry
    }

    /// I17: a reset of the app's session answers a request that still waits for its place. If the document ends before the
    /// kernel has read that, it is one answer that nobody hears, and not two.
    private func answeredEarly(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let recorder = Recorder(), config = vectors.config("a")
        let calls = OSAllocatedUnfairLock<(begun: Int, answers: [@Sendable ([String]?) -> Void])>(initialState: (0, []))
        let service: HostService = { _, _, _, _, answer in
            calls.withLock { $0.answers.append(answer) }
            return HostCall { _ in calls.withLock { $0.begun += 1 } }
        }
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        let granted = (id: config.id, text: config.text.replacingOccurrences(of: #""profile""#, with: #""http""#))
        var entry: [String: Any] = ["first": try configure(runtime!, recorder, granted, service: service, dismisses: true) ?? "none"]
        let texts = (1...7).map { (10 + $0, "http.request", #"{"url":"https://example.com/"}"#) } + [(20, "portal.close", "{}")]
        entry["sent"] = deliver(runtime!, [vectors.inputs("a")[0]] + texts.map { id, method, params in
            #"{"jsonrpc":"2.0","id":\#(id),"method":"\#(method)","params":\#(params),"documentGeneration":"1"}"#
        })
        // The kernel reads nothing more before the host has this request to close.
        _ = try recorder.awaitReasons(1)
        let (begun, answers) = calls.withLock { $0 }
        for answer in answers { answer(nil) }
        entry["second"] = runtime!.admitDocument() ?? "none"
        let counters = runtime!.counters
        entry["calls"] = ["asked": counters.providerCalls, "begun": begun, "stale": counters.staleProviderAnswers]
        try retire(runtime!, recorder, &entry)
        finish(runtime!, recorder, &entry)
        entry["released"] = released(&runtime)
        return entry
    }

    /// I12: closing the engine retires a live runtime first, then gives up the
    /// process slot. A closed engine refuses runtimes; a new engine can connect.
    private func closeEngine(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let liveRecorder = Recorder()
        var live: PortalHostRuntime? = try start(engine, liveRecorder)
        try configure(live!, liveRecorder, vectors.config("a"))
        _ = live!.deliver(vectors.inputs("a")[0], from: vectors.documentGeneration)
        _ = try liveRecorder.awaitTexts(1)
        let closed = Future<String>()
        engine.close { closed.complete(currentQueueLabel()) }
        var entry: [String: Any] = ["closedOn": try closed.wait("engine close")]
        var liveEntry: [String: Any] = [
            "retireCause": try liveRecorder.retired.wait("retirement").rawValue,
            "terminated": live!.awaitTermination(timeout: .now() + waitSeconds),
        ]
        finish(live!, liveRecorder, &liveEntry)
        liveEntry["released"] = released(&live)
        entry["live"] = liveEntry
        do {
            _ = try engine.createPortalRuntime(listener: Recorder())
            entry["createAfterClose"] = "created"
        } catch {
            entry["createAfterClose"] = String(describing: error)
        }
        entry["reconnect"] = describe(MoonpoolHostEngine.connect())
        return entry
    }
}
