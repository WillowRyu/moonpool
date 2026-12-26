import MoonpoolPortalWeb
import UIKit
import WebKit

/// One opening of a mini app. It prepares the page as a bridge does, and still hears it once its Portal has ended.
@MainActor
final class Guest: NSObject, PortalBridge, WKScriptMessageHandler {
    var portal: Portal?
    private(set) weak var webView: WKWebView?
    private(set) var messages = 0
    private(set) var reading: String?
    private let setup: String

    /// `setup` is the JSON text that the page finds as `probe`.
    init(setup: String) { self.setup = setup }

    /// Not public API: only the probe asks WebKit which process runs a page.
    var process: Int32 { (webView?.value(forKey: "_webProcessIdentifier") as? NSNumber)?.int32Value ?? 0 }

    func install(_ portal: Portal, in webView: WKWebView) {
        self.webView = webView
        let content = webView.configuration.userContentController
        content.add(self, name: "probe")
        content.addUserScript(
            WKUserScript(source: "window.probe = \(setup)", injectionTime: .atDocumentStart, forMainFrameOnly: true))
    }

    func documentDidCommit(_ document: MainDocument) {}

    func retire() {}

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        messages += 1
        reading = message.body as? String ?? reading
    }
}

struct Failure: Error { let detail: String }

/// Opens and closes real Portals by itself, one case after the other, and writes `Documents/phone.json`.
/// An iPhone lets nobody else look at its processes, so the app asks the kernel and the pages write down
/// when they ran.
@MainActor
final class Phone {
    private let show: (String, UIView?) -> Void
    private var refusals: [String] = []
    private lazy var web = PortalWeb(onRetire: { [weak self] _, refusal in self?.refusals.append("\(refusal)") })
    private var report: [String: Any] = [:]
    private(set) var moments: [[String: Any]] = []

    init(show: @escaping (String, UIView?) -> Void) { self.show = show }

    func note(_ event: String) { moments.append(["event": event, "at": Date.now.timeIntervalSince1970]) }

    func run() async {
        report["device"] = [
            "os": UIDevice.current.systemVersion, "machine": machine(), "started": Date.now.timeIntervalSince1970,
        ]
        let cases: [(String, () async throws -> [String: Any])] = [
            ("returning", { try await self.end("returning") }), ("slow", { try await self.end("slow", 8) }),
            ("leaving", { try await self.end("leaving", 5) }), ("stuck", { try await self.end("stuck", 35) }),
            ("several", several), ("ways", ways), ("background", background),
        ]
        for (name, body) in cases {
            show(name, nil)
            do { report[name] = try await body() } catch { report[name] = ["error": "\(error)"] }
            save()
        }
        report["complete"] = true
        save()
        show("Finished.", nil)
    }

    private func save() {
        report["moments"] = moments
        let data = try? JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
        try? data?.write(to: .documentsDirectory.appending(path: "phone.json"), options: .atomic)
    }

    /// Opens a page with this role and closes its Portal a second later. Looks for so many seconds
    /// whether its process goes, and then what the app's next page finds.
    private func end(_ role: String, _ seconds: Double = 3) async throws -> [String: Any] {
        let page = try await open(role, app: role, label: "A")
        try await Task.sleep(for: .seconds(1))
        let closed = Date.now.timeIntervalSince1970, process = page.process, wasThere = exists(process)
        let messages = close(page)
        let ended = try await goes(process, within: seconds)
        return [
            "wasThere": wasThere, "closed": closed, "ended": ended ?? NSNull(), "messagesAfterEnd": page.messages - messages,
            "released": page.webView == nil, "found": try await read(role),
        ]
    }

    /// Five Portals of one app with a script that never returns.
    private func several() async throws -> [String: Any] {
        var processes: [Int32] = []
        for label in ["A", "B", "C", "D", "E"] {
            let page = try await open("stuck", app: "several", label: label)
            processes.append(page.process)
            _ = close(page)
        }
        try await Task.sleep(for: .seconds(3))
        return ["left": processes.filter(exists).count]
    }

    /// SPEC §9.2 on a real device: each way ends its Portal.
    private func ways() async throws -> [String: Any] {
        var found: [String: Any] = [:]
        for way in ["location", "frame", "form"] {
            refusals = []
            let page = try await open(way, app: "ways", label: way, speaks: false)
            try? await wait("the end", seconds: 5) { !self.refusals.isEmpty && page.webView == nil }
            found[way] = ["told": refusals, "active": page.portal?.isActive ?? true, "released": page.webView == nil]
        }
        return found
    }

    /// One hung page whose Portal has ended and one whose Portal is open, while the app is in the background.
    private func background() async throws -> [String: Any] {
        let ended = try await open("stuck", app: "background", label: "ended")
        let open = try await open("stuck", app: "background", label: "open")
        let processes = [ended.process, open.process]
        _ = close(ended)
        show("Now put another app in front for a minute, then come back.", nil)
        note("waiting for the background")
        save()
        try await wait("the return", seconds: 600) {
            self.moments.last?["event"] as? String == "active" && self.moments.contains { $0["event"] as? String == "background" }
        }
        try await Task.sleep(for: .seconds(3))
        let left = processes.map(exists)
        let found = try await read("background")
        _ = close(open)
        return ["endedPageIsThere": left[0], "openPageIsThere": left[1], "found": found]
    }

    // MARK: Portals

    private func open(_ role: String, app: String, label: String, speaks: Bool = true) async throws -> Guest {
        let setup = try JSONSerialization.data(withJSONObject: ["role": role, "label": label])
        let guest = Guest(setup: String(decoding: setup, as: UTF8.self)), id = "com.example.phone.\(app)"
        let package = try await web.inspect(MiniAppRegistration(id: id, packageRoot: try root(id)))
        let portal = try await web.open(package, bridge: guest)
        guest.portal = portal
        show("\(app) \(label)", portal)
        if speaks { try await wait("the page") { guest.messages > 0 } }
        return guest
    }

    /// Returns how many messages had come by then.
    private func close(_ guest: Guest) -> Int {
        guest.portal?.close()
        guest.portal?.removeFromSuperview()
        guest.portal = nil
        return guest.messages
    }

    /// What the app's next page finds in the store, twice: a page that still runs has written more by the second time.
    private func read(_ app: String) async throws -> [String: Any] {
        var found: [Any] = []
        for label in ["first", "second"] {
            let page = try await open("read", app: app, label: label)
            found.append(["at": Date.now.timeIntervalSince1970, "store": page.reading ?? "nothing"])
            _ = close(page)
            try await Task.sleep(for: .seconds(2))
        }
        return ["readings": found]
    }

    private func root(_ id: String) throws -> URL {
        let root = URL.temporaryDirectory.appending(path: "packages/\(id)")
        guard !FileManager.default.fileExists(atPath: root.path) else { return root }
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        let manifest = """
            {"manifestVersion": 1, "id": "\(id)", "name": "Probe", "version": "1.0.0", "entry": "index.html", \
            "protocolVersion": "0.2", "permissions": []}
            """
        try Data(manifest.utf8).write(to: root.appending(path: "moonpool.json"))
        try FileManager.default.copyItem(
            at: Bundle.main.url(forResource: "page", withExtension: "html")!, to: root.appending(path: "index.html"))
        return root
    }

    // MARK: Processes

    /// The kernel looks for a process before it asks whether this app may signal it.
    private func exists(_ process: Int32) -> Bool { kill(process, 0) == 0 || errno != ESRCH }

    /// After how many seconds the process was gone, or nil.
    private func goes(_ process: Int32, within seconds: Double) async throws -> Double? {
        let start = ContinuousClock.now
        while ContinuousClock.now - start < .seconds(seconds) {
            if !exists(process) { return (ContinuousClock.now - start) / .seconds(1) }
            try await Task.sleep(for: .milliseconds(20))
        }
        return nil
    }

    private func wait(_ what: String, seconds: Double = 10, until done: () -> Bool) async throws {
        let deadline = ContinuousClock.now + .seconds(seconds)
        while !done() {
            guard ContinuousClock.now < deadline else { throw Failure(detail: "timed out waiting for \(what)") }
            try await Task.sleep(for: .milliseconds(5))
        }
    }

    private func machine() -> String {
        var system = utsname()
        uname(&system)
        return withUnsafeBytes(of: system.machine) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) }
    }
}

@main
@MainActor
final class PhoneApp: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    private var phone: Phone?

    func application(
        _ application: UIApplication, didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]?
    ) -> Bool {
        let window = UIWindow(frame: UIScreen.main.bounds), controller = UIViewController()
        let label = UILabel(), stage = UIView()
        controller.view.backgroundColor = .systemBackground
        label.numberOfLines = 0
        label.frame = CGRect(x: 20, y: 70, width: window.bounds.width - 40, height: 60)
        stage.frame = CGRect(x: 0, y: 140, width: window.bounds.width, height: window.bounds.height - 140)
        [label, stage].forEach(controller.view.addSubview)
        window.rootViewController = controller
        window.makeKeyAndVisible()
        self.window = window
        application.isIdleTimerDisabled = true
        let phone = Phone { text, portal in
            label.text = text
            guard let portal else { return }
            portal.frame = stage.bounds
            stage.addSubview(portal)
        }
        self.phone = phone
        for (name, event) in [
            UIApplication.didEnterBackgroundNotification: "background", UIApplication.didBecomeActiveNotification: "active",
        ] {
            NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { _ in
                MainActor.assumeIsolated { phone.note(event) }
            }
        }
        Task { await phone.run() }
        return true
    }
}
