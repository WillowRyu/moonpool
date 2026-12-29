import Darwin
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import os
import UIKit
import WebKit

struct Failure: Error { let detail: String }

private func milliseconds(since start: ContinuousClock.Instant) -> Double { (ContinuousClock.now - start) / .milliseconds(1) }

/// The memory that iOS counts against an app's limit, in megabytes.
private func footprint() -> Double {
    var info = task_vm_info_data_t()
    var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<integer_t>.size)
    let result = withUnsafeMutablePointer(to: &info) {
        $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count) }
    }
    precondition(result == KERN_SUCCESS)
    return Double(info.phys_footprint) / 1_048_576
}

/// Processor time of one thread, in milliseconds.
private func processorTime(of thread: thread_act_t) -> Double {
    var info = thread_basic_info_data_t()
    var count = mach_msg_type_number_t(MemoryLayout<thread_basic_info_data_t>.size / MemoryLayout<integer_t>.size)
    let result = withUnsafeMutablePointer(to: &info) {
        $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { thread_info(thread, thread_flavor_t(THREAD_BASIC_INFO), $0, &count) }
    }
    precondition(result == KERN_SUCCESS)
    return Double(info.user_time.seconds + info.system_time.seconds) * 1000
        + Double(info.user_time.microseconds + info.system_time.microseconds) / 1000
}

/// Watches the host app from threads of its own while something happens: its highest memory, and how long its main thread
/// was not there for anybody else.
private final class Watch: Sendable {
    private struct Seen { var highest = 0.0, longest = 0.0, isDone = false }

    private let seen = OSAllocatedUnfairLock(initialState: Seen())
    private let before = footprint()
    private let start = ContinuousClock.now
    private let main: thread_act_t
    private let used: Double

    @MainActor
    init() {
        main = pthread_mach_thread_np(pthread_self())
        used = processorTime(of: main)
        let seen = seen
        Thread.detachNewThread {
            while !seen.withLock({ $0.isDone }) {
                let now = footprint()
                seen.withLock { $0.highest = max($0.highest, now) }
                usleep(500)
            }
        }
        Thread.detachNewThread {
            let turn = DispatchSemaphore(value: 0)
            while !seen.withLock({ $0.isDone }) {
                let asked = ContinuousClock.now
                DispatchQueue.main.async { turn.signal() }
                turn.wait()
                let waited = milliseconds(since: asked)
                seen.withLock { $0.longest = max($0.longest, waited) }
                usleep(500)
            }
        }
    }

    @MainActor
    func end() -> [String: Any] {
        let last = seen.withLock { seen in
            seen.isDone = true
            return seen
        }
        return ["before": before, "highest": max(last.highest, before), "after": footprint(), "milliseconds": milliseconds(since: start),
                "mainBusy": processorTime(of: main) - used, "mainLongest": last.longest]
    }
}

/// Keeps nothing. Answers `plain:<n>` and `control:<n>` with a text whose value has n units, and never answers `never`.
private final class Storage: StorageProvider {
    let waiting = OSAllocatedUnfairLock(initialState: 0)
    private let held = OSAllocatedUnfairLock<[Task<Void, any Error>]>(initialState: [])

    func get(_ partition: StoragePartition, key: StorageKey) -> Task<String?, any Error> {
        let parts = key.text.split(separator: ":")
        return Task {
            guard parts.count == 2, let length = Int(parts[1]) else { return nil }
            return "\"" + String(repeating: parts[0] == "plain" ? "a" : "\\u0001", count: length) + "\""
        }
    }

    func set(_ partition: StoragePartition, key: StorageKey, value: String) -> Task<Void, any Error> {
        guard key.text == "never" else { return Task {} }
        let work = Task {
            // The value stays with whoever has not finished with it.
            try await Task.sleep(for: .seconds(3600))
            _ = value.utf8.count
        }
        held.withLock { $0.append(work) }
        waiting.withLock { $0 += 1 }
        return work
    }

    /// Gives up what has waited. What stays in memory then is the library's.
    func forget() {
        let work = held.withLock { held in
            defer { held = [] }
            return held
        }
        for task in work { task.cancel() }
    }

    func delete(_ partition: StoragePartition, key: StorageKey) -> Task<Void, any Error> { Task {} }
    func eraseApp(_ miniAppId: String) async {}
    func eraseAccount(_ account: String) async {}
}

/// Configures its runtime and says when that is done.
private final class Listener: PortalHostListener {
    let config: String
    let configured = OSAllocatedUnfairLock(initialState: false)

    init(config: String) { self.config = config }

    func portalHostRuntime(_ runtime: PortalHostRuntime, didLoad loadCheck: String) {
        try! runtime.configure(config: config, partition: StoragePartition(miniAppId: "com.example.capacity.a", account: "none"))
    }

    func portalHostRuntimeDidConfigure(_ runtime: PortalHostRuntime) { configured.withLock { $0 = true } }
    func portalHostRuntime(_ runtime: PortalHostRuntime, didEmit text: String, to documentGeneration: String) {}
    func portalHostRuntime(_ runtime: PortalHostRuntime, didRetire cause: PortalHostRuntime.RetireCause) {}
}

/// Does what `run_ios.py` asks for in `Documents/commands/<n>.json` and answers in `Documents/answers/<n>.json`.
@MainActor
final class Commands {
    private struct Guest {
        let bridged: BridgedPortal
        let webView: WKWebView
    }

    private final class Released {
        weak var webView: WKWebView?

        init(_ webView: WKWebView) { self.webView = webView }
    }

    private let documents = URL.documentsDirectory
    private let stage: StageController
    private let storage = Storage()
    private var engine: MoonpoolHostEngine?
    private var portals: BridgedPortals?
    private var guests: [String: Guest] = [:]
    private var kernels: [(PortalHostRuntime, Listener)] = []
    private var blank: WKWebView?
    private var warnings = 0

    init(stage: StageController) {
        self.stage = stage
        NotificationCenter.default.addObserver(forName: UIApplication.didReceiveMemoryWarningNotification, object: nil, queue: .main) { _ in
            MainActor.assumeIsolated { self.warnings += 1 }
        }
    }

    func execute() async {
        for number in 1... {
            let url = documents.appending(path: "commands/\(number).json")
            while !FileManager.default.fileExists(atPath: url.path) { try? await Task.sleep(for: .milliseconds(5)) }
            var answer: [String: Any]
            do {
                answer = try await perform(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any] ?? [:])
            } catch {
                answer = ["error": "\(error)"]
            }
            let data = try! JSONSerialization.data(withJSONObject: answer)
            try! data.write(to: documents.appending(path: "answers/\(number).json"), options: .atomic)
        }
    }

    private func perform(_ command: [String: Any]) async throws -> [String: Any] {
        let app = command["app"] as? String ?? ""
        let what = command["do"] as? String ?? ""
        stage.show("\(what) \(app)")
        switch what {
        case "describe":
            return deviceDescription()
        case "memory":
            return ["host": footprint(), "warnings": warnings]
        case "warm":
            // Starts the processes of WebKit without anything of a mini app.
            let view = WKWebView(frame: .zero)
            blank = view
            view.loadHTMLString("<!doctype html><title>Blank</title>", baseURL: nil)
            try await wait("the blank page") { !view.isLoading }
            if command["engine"] as? Bool == true { _ = try connected() }
            return [:]
        case "open":
            return try await open(app)
        case "run":
            // The body of an async function, with everything of the page's `capacity` at hand.
            let guest = try guest(app), watch = Watch()
            let value = try await call(guest, command["code"] as! String)
            return ["value": value, "host": watch.end()]
        case "waiting":
            return try await waiting(app, command)
        case "hide":
            let guest = try guest(app)
            guest.bridged.portal.removeFromSuperview()
            if command["told"] as? Bool == true { guest.bridged.notifyLifecycle(.paused) }
            return [:]
        case "close":
            let released = Released(try guest(app).webView)
            guests.removeValue(forKey: app)!.bridged.close()
            storage.forget()
            try? await wait("the release") { released.webView == nil }
            return ["released": released.webView == nil]
        case "kernels":
            return try await startKernels(command["count"] as! Int)
        case "warn":
            // What the Simulator's menu does. An app has no public way to it.
            UIApplication.shared.perform(Selector(("_performMemoryWarning")))
            return [:]
        default:
            throw Failure(detail: "unknown command")
        }
    }

    private func connected() throws -> MoonpoolHostEngine {
        if let engine { return engine }
        guard case let .connected(engine) = MoonpoolHostEngine.connect() else { throw Failure(detail: "no engine") }
        self.engine = engine
        return engine
    }

    /// The times are those of the wall clock, in milliseconds since the command began.
    private func open(_ app: String) async throws -> [String: Any] {
        let began = Date().timeIntervalSince1970 * 1000, start = ContinuousClock.now
        let engine = try connected()
        let portals = portals ?? BridgedPortals(engine: engine, web: PortalWeb(), storage: storage)
        self.portals = portals
        let registration = MiniAppRegistration(id: app, packageRoot: Bundle.main.bundleURL.appending(path: "Packages/\(app)"))
        let bridged = try await portals.open(registration, for: .noAccounts, HostConfiguration(
            hostName: "Capacity", hostVersion: "1.0.0", grantedScopes: ["storage"], locale: "ko-KR", colorScheme: .light))
        let opened = milliseconds(since: start)
        stage.add(bridged.portal)
        let guest = Guest(bridged: bridged, webView: bridged.portal.subviews[0] as! WKWebView)
        guests[app] = guest
        try await wait("the page") { try await guest.webView.evaluateJavaScript("typeof capacity") as? String == "object" }
        let marks = try await call(guest, "return capacity.ready") as? [String: Double] ?? [:]
        return ["created": bridged.portal.created, "opened": opened, "process": process(of: guest.webView)]
            .merging(marks.mapValues { $0 - began }) { $1 }
    }

    /// Sends calls that nobody answers, in groups.
    private func waiting(_ app: String, _ command: [String: Any]) async throws -> [String: Any] {
        let guest = try guest(app), count = command["count"] as! Int, length = command["length"] as! Int
        let before = storage.waiting.withLock { $0 }, watch = Watch()
        var sent = 0
        while sent < count {
            let group = min(100, count - sent)
            _ = try await call(guest, "capacity.wait(\(group), \(length)); return null")
            sent += group
            try await wait("the calls") { self.storage.waiting.withLock { $0 } == before + sent }
        }
        return watch.end()
    }

    private func startKernels(_ count: Int) async throws -> [String: Any] {
        let manifest = try String(contentsOf: Bundle.main.bundleURL.appending(path: "Packages/com.example.capacity.a/moonpool.json"), encoding: .utf8)
        let config = """
            {"manifest":\(manifest),"hostInfo":{"name":"Capacity","version":"1.0.0","platform":"ios"},"grantedScopes":["storage"],\
            "environment":{"locale":"ko-KR","colorScheme":"light"}}
            """
        let engine = try connected(), start = ContinuousClock.now
        for _ in kernels.count..<count {
            let listener = Listener(config: config)
            kernels.append((try engine.createPortalRuntime(listener: listener), listener))
        }
        try await wait("the kernels") { self.kernels.allSatisfy { $0.1.configured.withLock { $0 } } }
        return ["milliseconds": milliseconds(since: start), "host": footprint()]
    }

    private func guest(_ app: String) throws -> Guest {
        guard let guest = guests[app] else { throw Failure(detail: "\(app) is not open") }
        return guest
    }

    private func call(_ guest: Guest, _ code: String) async throws -> Any {
        try await guest.webView.callAsyncJavaScript(code, contentWorld: .page) ?? NSNull()
    }

    /// Not public API: only the probe asks WebKit which process runs a page.
    private func process(of webView: WKWebView) -> Int { (webView.value(forKey: "_webProcessIdentifier") as? NSNumber)?.intValue ?? 0 }

    private func wait(_ what: String, seconds: Double = 20, _ isDone: () async throws -> Bool) async throws {
        let deadline = ContinuousClock.now + .seconds(seconds)
        while try await !isDone() {
            guard ContinuousClock.now < deadline else { throw Failure(detail: "timed out waiting for \(what)") }
            try await Task.sleep(for: .milliseconds(1))
        }
    }
}

@main
@MainActor
final class CapacityApp: UIResponder, UIApplicationDelegate {}

@objc(CapacitySceneDelegate)
@MainActor
final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
        guard let scene = scene as? UIWindowScene else { return }
        let stage = StageController()
        window = stage.window(in: scene)
        let commands = Commands(stage: stage)
        Task { await commands.execute() }
    }
}
