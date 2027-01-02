import CryptoKit
import Foundation
import MoonpoolGuestBridge
import MoonpoolPortalWeb
import WebKit

struct ScenarioFailure: Error {
    let detail: String
}

typealias Section = [String: Any]

/// Waits until `read` gives a value.
@MainActor
func wait<Value>(
    for what: String, seconds: Double = 10, every pause: Duration = .milliseconds(10), _ read: () async throws -> Value?
) async throws -> Value {
    let deadline = ContinuousClock.now + .seconds(seconds)
    while true {
        if let value = try await read() { return value }
        guard ContinuousClock.now < deadline else { throw ScenarioFailure(detail: "timed out waiting for \(what)") }
        try await Task.sleep(for: pause)
    }
}

/// Fails if `work` takes longer, and then lets it go on: nothing can end a question that WebKit does not answer.
@MainActor
func within(_ seconds: Double, _ work: @escaping @MainActor () async throws -> Section) async throws -> Section {
    @MainActor final class Outcome { var result: Result<Section, any Error>? }
    let outcome = Outcome()
    Task {
        do { outcome.result = .success(try await work()) } catch { outcome.result = .failure(error) }
    }
    return try await wait(for: "the stage", seconds: seconds) { outcome.result }.get()
}

/// Long enough for something that must not arrive to have arrived.
func settle() async throws { try await Task.sleep(for: .milliseconds(300)) }

/// Over the UTF-16LE code units, so nothing is replaced before hashing.
func sha256(units: [UInt16]) -> String {
    units.withUnsafeBytes { SHA256.hash(data: $0) }.map { String(format: "%02x", $0) }.joined()
}

func file(_ name: String) throws -> String {
    try String(contentsOf: Bundle.main.bundleURL.appendingPathComponent(name), encoding: .utf8)
}

func registration(
    _ app: String, images: RemoteImageRegistration = RemoteImageRegistration(), services: [String] = []
) -> MiniAppRegistration {
    MiniAppRegistration(
        id: app, packageRoot: Bundle.main.bundleURL.appendingPathComponent("Packages/\(app)"), images: images, services: services
    )
}

/// Replaces a page with a main document that WebKit does not report, although it has a window of its own.
let toMade = "location.href = \"javascript:'<!doctype html><title>Made by script</title>'\""

/// Replaces a page with a main document that has the app's origin and that the loader did not serve.
/// The library's guard ends the Portal for it (T45), so this needs an `Unguarded` one.
let toBlob = "location.href = URL.createObjectURL(new Blob(['<!doctype html><title>blob</title>'], { type: 'text/html' }))"

extension Portal {
    /// The library keeps the WebView to itself. The tests take it from the view tree.
    var webView: WKWebView { subviews[0] as! WKWebView }
}

/// Runs `action` at the WebView's first request. The library starts it right after it
/// has prepared the WebView, and no script of the page runs before it is answered.
@MainActor
final class WatchingHandler: PortalSchemeHandler {
    private var action: ((WKWebView) -> Void)?
    private var held: (webView: WKWebView, task: any WKURLSchemeTask)?

    /// Whether the next request gets no answer before `release`.
    var holdsNext = false
    var isHolding: Bool { held != nil }

    init(loader: PackageLoader, atFirstRequest action: @escaping (WKWebView) -> Void) {
        self.action = action
        super.init(loader: loader)
    }

    override func webView(_ webView: WKWebView, start urlSchemeTask: any WKURLSchemeTask) {
        action?(webView)
        action = nil
        if holdsNext {
            holdsNext = false
            held = (webView, urlSchemeTask)
        } else {
            super.webView(webView, start: urlSchemeTask)
        }
    }

    func release() {
        if let held { super.webView(held.webView, start: held.task) }
        held = nil
    }
}

/// The library's handler, except that it puts the test script in front of the library's own.
@MainActor
func hooked(_ loader: PackageLoader) -> WatchingHandler {
    WatchingHandler(loader: loader) { hook($0, "t41-hook.js") }
}

/// Puts these test scripts in front of the library's own.
@MainActor
func hook(_ webView: WKWebView, _ names: String...) {
    let controller = webView.configuration.userContentController
    // WebKit's list changes with every script that is added, so the loop needs its own.
    let scripts = controller.userScripts.map { $0 }
    controller.removeAllUserScripts()
    for name in names {
        controller.addUserScript(
            WKUserScript(source: try! file(name), injectionTime: .atDocumentStart, forMainFrameOnly: true, in: .page)
        )
    }
    scripts.forEach(controller.addUserScript)
}

/// Stands in for the library's guard and lets a page go anywhere. So the bridge meets documents that
/// the loader did not serve, as if the guard had missed them.
@MainActor
final class Unguarded: NSObject, WKNavigationDelegate {
    private let bridge: any PortalBridge
    private let origin: String
    private var isLoaded = false

    /// The caller keeps the result, because the WebView does not.
    init(_ portal: Portal, _ bridge: any PortalBridge) {
        self.bridge = bridge
        origin = portal.identity.origin
        super.init()
        portal.webView.navigationDelegate = self
        portal.webView.configuration.userContentController.removeScriptMessageHandler(forName: "shown", contentWorld: .portal)
    }

    func webView(
        _ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
        decisionHandler: @escaping @MainActor (WKNavigationResponsePolicy) -> Void
    ) {
        if response.isForMainFrame { isLoaded = true }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        let isOwn = webView.url?.absoluteString.hasPrefix("\(origin)/") == true
        bridge.documentDidCommit(isOwn ? isLoaded ? .served : .restored : .failure)
        isLoaded = false
    }
}

/// The documents of one WebView, one after the other, as `t41-hook.js` lets the scenarios see them.
@MainActor
final class Page {
    private var view: WKWebView?
    var webView: WKWebView { view! }
    private var shown: String?
    private var runs = 0

    init(_ portal: Portal) { view = portal.webView }

    /// WebKit deletes no store whose view somebody still holds.
    func letGo() { view = nil }

    /// Waits until another document has loaded, or until the page cache has given one back,
    /// and until its start text has been answered.
    @discardableResult
    func next() async throws -> Page {
        let next: String = try await wait(for: "the next document") {
            let now = try? await read("document.readyState === 'complete' ? (window.__t41?.shown ?? null) : null") as? String
            return now == shown ? nil : now
        }
        shown = next
        return self
    }

    /// Runs `code`, the body of an async function, and returns its `value` or `error`.
    /// The document must outlive it, or WebKit does not answer.
    func run(_ code: String, _ arguments: [String: Any] = [:]) async throws -> Section {
        try parse(await webView.callAsyncJavaScript(
            """
            const outcome = await (async () => { \(code) })().then(
              (value) => ({ value }), (error) => ({ error: { name: error.name, code: error.code ?? null } }));
            return JSON.stringify(outcome);
            """, arguments: arguments, contentWorld: .page
        ))
    }

    /// The JSON value of an expression in whatever document is there. Throws if there is none.
    func read(_ expression: String) async throws -> Any {
        let answer = try await webView.evaluateJavaScript("JSON.stringify({ value: \(expression) })", contentWorld: .page)
        guard let value = try parse(answer)["value"] else { throw ScenarioFailure(detail: "cannot read \(expression)") }
        return value
    }

    private func parse(_ answer: Any?) throws -> Section {
        guard let json = answer as? String, let value = try JSONSerialization.jsonObject(with: Data(json.utf8)) as? Section
        else { throw ScenarioFailure(detail: "no answer from the page") }
        return value
    }

    /// Starts `code` and returns the name of its later `outcome`.
    func start(_ code: String) async throws -> String {
        runs += 1
        _ = try await read("(__t41.start('run\(runs)', async () => { \(code) }), null)")
        return "run\(runs)"
    }

    func outcome(_ name: String) async throws -> Section? {
        try await read("__t41.outcomes.\(name) ?? null") as? Section
    }

    /// Runs `code` as a task of its own.
    func begin(_ code: String) async throws { _ = try await read("(setTimeout(() => { \(code) }), null)") }

    /// Runs `code`, which replaces this document, and waits for the next one.
    @discardableResult
    func leave(_ code: String) async throws -> Page {
        try await begin(code)
        return try await next()
    }

    /// Every host text since the host last admitted this document, once there are `count`.
    func log(_ count: Int) async throws -> [String] {
        try await wait(for: "\(count) host texts") {
            let log = try await read("__t41.sessions.at(-1)?.log ?? null") as? [String]
            return log.flatMap { $0.count >= count ? $0 : nil }
        }
    }

    /// `describe`, as soon as the adapter was refused something.
    func refused() async throws -> Section {
        try await wait(for: "a refusal") {
            let seen = try await describe()
            return (seen["refused"] as? [String])?.isEmpty == false ? seen : nil
        }
    }

    /// What the document is, each answer to its start texts, and what its adapter was refused.
    func describe() async throws -> Section {
        let seen = try await read(
            "{ ...__t41.describe(), starts: __t41.sessions.map(({ answer }) => answer), refused: __t41.refused }"
        )
        return seen as! Section
    }
}

/// Stands in for the host runtime behind a real channel. It records each call and
/// never answers a text. It has read each text at once.
@MainActor
final class RecordingHost: GuestHost {
    private(set) var calls: [String] = []
    private(set) var texts: [(from: String, text: NSString)] = []

    /// The host side has ended, and its Portal does not know yet.
    var hasEnded = false
    private var admissions = 0

    func admitDocument() -> String? {
        guard !hasEnded else { return nil }
        admissions += 1
        calls.append("admit \(admissions)")
        return "\(admissions)"
    }

    func endDocument() { calls.append("end") }

    func deliver(_ text: NSString, from documentGeneration: String, taken: @escaping @MainActor () -> Void) -> Bool {
        texts.append((documentGeneration, text.copy() as! NSString))
        taken()
        return true
    }

    func tellHidden(_ documentGeneration: String, told: @escaping @MainActor () -> Void) { told() }

    func retire() { calls.append("retire") }
}

/// What the channel answered to one message, now and later.
@MainActor
final class Answers { var values: [Any] = [] }

/// Installs the real channel, then puts itself between WebKit and the channel's
/// handler. It passes every message on unchanged and keeps it, so that a scenario can
/// repeat it with one detail changed, and it records what came in which order.
@MainActor
final class Relay: NSObject, PortalBridge, WKScriptMessageHandlerWithReply {
    /// As in GuestChannel.swift, which keeps them private.
    static let name = "moonpool"
    static let started = "moonpool:document-started"

    /// What happened after a new document was reported, or after one started.
    struct Phase {
        let event: String

        /// The generation that the channel serves from then on.
        let generation: String?

        /// How many texts, and requests for host text, came from each document since,
        /// and how many start texts that started none.
        var messages: [String: Int] = [:]
    }

    private let channel: GuestChannel
    private(set) var received: [GuestMessage] = []
    private(set) var phases: [Phase] = []

    /// The generation of each key that the channel has given away.
    private(set) var keys: [String: String] = [:]

    init(_ channel: GuestChannel) { self.channel = channel }

    func install(_ portal: Portal, in webView: WKWebView) {
        channel.install(portal, in: webView)
        let controller = webView.configuration.userContentController
        controller.removeScriptMessageHandler(forName: Self.name, contentWorld: .portal)
        controller.addScriptMessageHandler(self, contentWorld: .portal, name: Self.name)
    }

    func documentDidCommit(_ document: MainDocument) {
        channel.documentDidCommit(document)
        phases.append(Phase(event: "commit", generation: channel.generation))
    }

    func tellHidden(_ told: @escaping @MainActor () -> Void) { channel.tellHidden(told) }

    func retire() { channel.retire() }

    func userContentController(
        _ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
        replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void
    ) {
        let body = message.body as? String ?? ""
        received.append(GuestMessage(message))
        let documents = keys.count
        channel.userContentController(userContentController, didReceive: message) { [weak self] value, refusal in
            if body == Self.started, let answer = value as? [String] { self?.keys[answer[1]] = answer[0] }
            replyHandler(value, refusal)
        }
        if keys.count > documents {
            phases.append(Phase(event: "start", generation: channel.generation))
        } else if body == Self.started {
            phases[phases.count - 1].messages["start", default: 0] += 1
        } else if let key = keys.keys.first(where: body.hasPrefix) {
            phases[phases.count - 1].messages["\(body == key ? "request" : "text") \(keys[key]!)", default: 0] += 1
        }
    }
}

/// Stands around a real bridge and reports when it is installed and when it is about to end.
@MainActor
final class Observed: PortalBridge {
    private let bridge: any PortalBridge
    private let onInstall: (WKWebView) -> Void
    private let onRetire: () -> Void

    init(_ bridge: any PortalBridge, onInstall: @escaping (WKWebView) -> Void = { _ in }, onRetire: @escaping () -> Void = {}) {
        self.bridge = bridge
        self.onInstall = onInstall
        self.onRetire = onRetire
    }

    func install(_ portal: Portal, in webView: WKWebView) {
        bridge.install(portal, in: webView)
        onInstall(webView)
    }

    func documentDidCommit(_ document: MainDocument) { bridge.documentDidCommit(document) }

    func tellHidden(_ told: @escaping @MainActor () -> Void) { bridge.tellHidden(told) }

    func retire() {
        onRetire()
        bridge.retire()
    }
}

extension GuestChannel {
    /// The counts under the names that the report uses.
    var report: [String: Int] {
        Dictionary(uniqueKeysWithValues: counts.map { ($0.key.rawValue, $0.value) })
    }
}

/// Stands in for a breach: something changes the cookie policy of the app's store.
@MainActor
func breakPolicy(_ app: String) async {
    let store = WKWebsiteDataStore(forIdentifier: MiniAppIdentity(app)!.storeID)
    await store.httpCookieStore.setCookiePolicy(.allow)
}
