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
    var process: Int { (webView?.value(forKey: "_webProcessIdentifier") as? NSNumber)?.intValue ?? 0 }

    func install(_ portal: Portal, in webView: WKWebView) {
        self.webView = webView
        let content = webView.configuration.userContentController
        content.add(self, name: "probe")
        content.addUserScript(
            WKUserScript(source: "window.probe = \(setup)", injectionTime: .atDocumentStart, forMainFrameOnly: true))
    }

    func documentDidCommit(_ url: URL?) {}

    func retire() {}

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        messages += 1
        reading = message.body as? String ?? reading
    }
}

/// Does what `run_probe.py` asks for in `Documents/commands/<n>.json` and answers in `Documents/answers/<n>.json`.
@MainActor
final class Commands {
    struct Failure: Error { let detail: String }

    private let documents = URL.documentsDirectory
    private let stage: StageController
    private let web = PortalWeb()
    private var guests: [String: Guest] = [:]

    init(stage: StageController) { self.stage = stage }

    func execute() async {
        for number in 1... {
            let url = documents.appending(path: "commands/\(number).json")
            while !FileManager.default.fileExists(atPath: url.path) { try? await Task.sleep(for: .milliseconds(10)) }
            var answer: [String: Any]
            do {
                let command = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: String] ?? [:]
                answer = try await perform(command)
            } catch {
                answer = ["error": "\(error)"]
            }
            let data = try? JSONSerialization.data(withJSONObject: answer)
            try? data?.write(to: documents.appending(path: "answers/\(number).json"), options: .atomic)
        }
    }

    private func perform(_ command: [String: String]) async throws -> [String: Any] {
        let label = command["label"] ?? ""
        let identity = MiniAppIdentity(command["app"] ?? "com.example.ended")!
        stage.show("\(command["do"] ?? "") \(label)")
        switch command["do"] {
        case "describe":
            return deviceDescription()
        case "open":
            let setup = try JSONSerialization.data(withJSONObject: command)
            let guest = Guest(setup: String(decoding: setup, as: UTF8.self))
            let start = ContinuousClock.now
            let app = try await web.inspect(MiniAppRegistration(id: identity.id, packageRoot: package(identity.id)))
            let portal = try await web.open(app, bridge: guest)
            guest.portal = portal
            guests[label] = guest
            stage.add(portal)
            try await wait("the page") { guest.messages > 0 }
            let milliseconds = Int((ContinuousClock.now - start) / .milliseconds(1))
            return ["process": guest.process, "milliseconds": milliseconds, "reading": guest.reading ?? NSNull()]
        case "close":
            guard let guest = guests[label] else { throw Failure(detail: "no guest") }
            guest.portal?.close()
            guest.portal?.removeFromSuperview()
            guest.portal = nil
            let messages = guest.messages
            try? await wait("the release") { guest.webView == nil }
            return ["released": guest.webView == nil, "messages": messages]
        case "messages":
            return ["messages": guests[label]?.messages ?? 0]
        case "try":
            guard let webView = guests[label]?.webView else { throw Failure(detail: "no page") }
            let before = webView.url
            try attempt(command["way"] ?? "", on: webView, server: command["server"] ?? "")
            try? await wait("another document", seconds: 2) { webView.url != before && !webView.isLoading }
            return ["leftPage": webView.url != before && !webView.isLoading]
        case "clear":
            let store = WKWebsiteDataStore(forIdentifier: identity.storeID)
            await store.removeData(ofTypes: WKWebsiteDataStore.allWebsiteDataTypes(), modifiedSince: .distantPast)
            return [:]
        case "remove":
            try await WKWebsiteDataStore.remove(forIdentifier: identity.storeID)
            return ["isListed": await WKWebsiteDataStore.allDataStoreIdentifiers.contains(identity.storeID)]
        default:
            throw Failure(detail: "unknown command")
        }
    }

    /// What a host could do to a WebView before it lets go of it.
    private func attempt(_ way: String, on webView: WKWebView, server: String) throws {
        switch way {
        case "nothing": break
        case "stopLoading": webView.stopLoading()
        case "blank document": webView.loadHTMLString("", baseURL: nil)
        case "data URL": webView.load(URLRequest(url: URL(string: "data:text/html,empty")!))
        case "another site": webView.load(URLRequest(url: URL(string: "\(server)/another-site")!))
        case "simulated site": webView.loadSimulatedRequest(URLRequest(url: URL(string: "https://other.example/")!), responseHTML: "")
        case "suspended when inactive": webView.configuration.preferences.inactiveSchedulingPolicy = .suspend
        // Not public API. It shows that WebKit can end the process, not that a host can.
        case "private call": webView.perform(NSSelectorFromString("_killWebContentProcessAndResetState"))
        default: throw Failure(detail: "unknown way")
        }
    }

    /// The app's package: the probe's page under the app's own manifest.
    private func package(_ id: String) throws -> URL {
        let root = documents.appending(path: "packages/\(id)")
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

    private func wait(_ what: String, seconds: Double = 10, until done: () -> Bool) async throws {
        let deadline = ContinuousClock.now + .seconds(seconds)
        while !done() {
            guard ContinuousClock.now < deadline else { throw Failure(detail: "timed out waiting for \(what)") }
            try await Task.sleep(for: .milliseconds(5))
        }
    }
}

@main
@MainActor
final class ProbeApp: UIResponder, UIApplicationDelegate {}

@objc(EndedPageSceneDelegate)
@MainActor
final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(
        _ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions
    ) {
        guard let scene = scene as? UIWindowScene else { return }
        let stage = StageController()
        window = stage.window(in: scene)
        let commands = Commands(stage: stage)
        Task { await commands.execute() }
    }
}
