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
 * Collects one runtime's events and where each callback ran. With
 * `retireOnFirstText`, it retires the runtime from inside its first host-text
 * callback (I10), after holding the runtime's queue for `holdSeconds` so the
 * remaining deliveries are already queued behind it.
 */
final class Recorder: PortalHostListener {
    private struct State: Sendable {
        var texts: [String] = []
        var queues: [String] = []
        var mainThreadCallbacks = 0
        var foreignQueueCallbacks = 0
        var retiredFromCallback = false
        var textsAfterRetiring = 0
    }

    /// The load check text, or nil if the runtime retired first.
    let loaded = Future<String?>()
    /// Whether configuration succeeded before the runtime retired.
    let configured = Future<Bool>()
    let retired = Future<PortalHostRuntime.RetireCause>()
    private let retireOnFirstText: Bool
    private let state = OSAllocatedUnfairLock(initialState: State())
    private let textArrived = DispatchSemaphore(value: 0)

    init(retireOnFirstText: Bool = false) {
        self.retireOnFirstText = retireOnFirstText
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

    func portalHostRuntime(_ runtime: PortalHostRuntime, didEmit text: String) {
        observe(runtime)
        let first = state.withLock { state -> Bool in
            if state.retiredFromCallback { state.textsAfterRetiring += 1 }
            state.texts.append(text)
            return state.texts.count == 1
        }
        textArrived.signal()
        if retireOnFirstText, first {
            Thread.sleep(forTimeInterval: holdSeconds)
            state.withLock { $0.retiredFromCallback = true }
            runtime.retire()
        }
    }

    func portalHostRuntime(_ runtime: PortalHostRuntime, didRetire cause: PortalHostRuntime.RetireCause) {
        observe(runtime)
        retired.complete(cause)
        // A later phase wait ends at once instead of timing out.
        loaded.complete(nil)
        configured.complete(false)
    }

    var textsAfterRetiring: Int { state.withLock { $0.textsAfterRetiring } }

    var texts: [String] { state.withLock { $0.texts } }

    /// Waits for `count` texts, then a quiet period that would expose extras.
    func awaitTexts(_ count: Int) throws -> [String] {
        let deadline = DispatchTime.now() + waitSeconds
        while texts.count < count {
            guard textArrived.wait(timeout: deadline) == .success else {
                throw ScenarioFailure(detail: "expected \(count) host texts, got \(texts.count)")
            }
        }
        Thread.sleep(forTimeInterval: quietSeconds)
        return texts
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
 * The vectors T36 retained. A separate scratch context reads them, because
 * config B holds an unpaired surrogate that a Swift string cannot represent:
 * `JSON.stringify` turns the config back into text that escapes it, exactly as
 * Node does.
 */
final class Vectors {
    private let context = JSContext()!

    init() throws {
        let url = Bundle.main.bundleURL.appendingPathComponent("t36-vectors.json")
        let text = try String(contentsOf: url, encoding: .utf8)
        context.setObject(text, forKeyedSubscript: "vectorText" as NSString)
        _ = context.evaluateScript("var vectors = JSON.parse(vectorText);")
        if context.exception != nil { throw ScenarioFailure(detail: "unreadable vectors") }
    }

    private func string(_ expression: String) -> String {
        context.evaluateScript(expression)!.toString()
    }

    var documentGeneration: String { string("vectors.documentGeneration") }
    var invalidDocumentGeneration: String { string("vectors.invalidDocumentGeneration") }
    var beforeConfiguration: String { string("vectors.beforeConfiguration") }

    func config(_ key: String) -> String { string("JSON.stringify(vectors.configs.\(key))") }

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
    private let device: DeviceDescription
    private let show: @Sendable (String) -> Void
    private var report: [String: Any] = [:]
    private var stage = "start"

    init(run: String, device: DeviceDescription, show: @escaping @Sendable (String) -> Void) {
        self.run = run
        self.device = device
        self.show = show
    }

    func execute() {
        do {
            report["platform"] = "ios"
            report["engine"] = "JavaScriptCore"
            report["os"] = device.os
            report["model"] = device.model
            report["deviceName"] = device.deviceName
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
            stage = "invalid generation"
            report["invalidGeneration"] = try invalidGeneration(engine, vectors)
            stage = "cycles"
            var cycles: [[String: Any]] = []
            for _ in 0..<cycleCount {
                cycles.append(try cycle(engine, vectors))
            }
            report["cycles"] = cycles
            stage = "retire while busy"
            report["retireWhileBusy"] = try retireWhileBusy(engine, vectors)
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

    private func configure(_ runtime: PortalHostRuntime, _ recorder: Recorder, _ config: String, _ vectors: Vectors) throws {
        try runtime.configure(config: config, documentGeneration: vectors.documentGeneration)
        guard try recorder.configured.wait("configuration") else {
            throw ScenarioFailure(detail: "configuration failed: \(runtime.failure ?? "unknown")")
        }
    }

    private func deliver(_ runtime: PortalHostRuntime, _ inputs: [String]) -> [String] {
        inputs.map { runtime.deliverVerifiedGuestText($0).rawValue }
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
            "receiveEvaluations": counters.receiveEvaluations,
            "hostTexts": counters.hostTexts,
            "lateTextsDropped": counters.lateTextsDropped,
        ]
        entry["release"] = runtime.release.map {
            ["context": $0.context, "virtualMachine": $0.virtualMachine] as Any
        } ?? NSNull()
        entry["texts"] = recorder.texts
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
        aEntry["beforeConfiguration"] = a!.deliverVerifiedGuestText(vectors.beforeConfiguration).rawValue
        Thread.sleep(forTimeInterval: quietSeconds)
        aEntry["receiveEvaluationsBeforeConfiguration"] = a!.counters.receiveEvaluations
        aEntry["textsBeforeConfiguration"] = aRecorder.texts.count
        stage = "A configure"
        try configure(a!, aRecorder, vectors.config("a"), vectors)
        stage = "A vectors"
        aEntry["deliveries"] = deliver(a!, vectors.inputs("a"))
        _ = try aRecorder.awaitTexts(vectors.outputCount("a"))
        aEntry["stateAfterVectors"] = try readState(a!)

        stage = "B load and configure"
        let bRecorder = Recorder()
        var b: PortalHostRuntime? = try start(engine, bRecorder)
        var bEntry: [String: Any] = [:]
        try configure(b!, bRecorder, vectors.config("b"), vectors)
        bEntry["deliveries"] = deliver(b!, vectors.inputs("b"))
        _ = try bRecorder.awaitTexts(vectors.outputCount("b"))

        stage = "A retirement"
        try retire(a!, aRecorder, &aEntry)
        aEntry["afterRetirement"] = a!.deliverVerifiedGuestText(vectors.inputs("a")[1]).rawValue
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

    /// I07: a generation the kernel rejects retires the runtime.
    private func invalidGeneration(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let recorder = Recorder()
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        var entry: [String: Any] = [:]
        try runtime!.configure(config: vectors.config("a"), documentGeneration: vectors.invalidDocumentGeneration)
        entry["retireCause"] = try recorder.retired.wait("retirement").rawValue
        entry["terminated"] = runtime!.awaitTermination(timeout: .now() + waitSeconds)
        entry["configured"] = try recorder.configured.wait("configuration result")
        entry["afterFailure"] = runtime!.deliverVerifiedGuestText(vectors.inputs("a")[0]).rawValue
        finish(runtime!, recorder, &entry)
        entry["released"] = released(&runtime)
        return entry
    }

    /// I11: a fresh runtime accepts request id 1 again, and is freed after.
    private func cycle(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let recorder = Recorder()
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        var entry: [String: Any] = [:]
        try configure(runtime!, recorder, vectors.config("a"), vectors)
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
        let recorder = Recorder(retireOnFirstText: true)
        var runtime: PortalHostRuntime? = try start(engine, recorder)
        try configure(runtime!, recorder, vectors.config("a"), vectors)
        var entry: [String: Any] = ["deliveries": deliver(runtime!, vectors.inputs("a"))]
        entry["retireCause"] = try recorder.retired.wait("retirement").rawValue
        entry["terminated"] = runtime!.awaitTermination(timeout: .now() + waitSeconds)
        Thread.sleep(forTimeInterval: quietSeconds)
        entry["textsAfterRetiring"] = recorder.textsAfterRetiring
        finish(runtime!, recorder, &entry)
        entry["released"] = released(&runtime)
        return entry
    }

    /// I12: closing the engine retires a live runtime first, then gives up the
    /// process slot. A closed engine refuses runtimes; a new engine can connect.
    private func closeEngine(_ engine: MoonpoolHostEngine, _ vectors: Vectors) throws -> [String: Any] {
        let liveRecorder = Recorder()
        var live: PortalHostRuntime? = try start(engine, liveRecorder)
        try configure(live!, liveRecorder, vectors.config("a"), vectors)
        _ = live!.deliverVerifiedGuestText(vectors.inputs("a")[0])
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
