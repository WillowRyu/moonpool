import CryptoKit
import Foundation
import MoonpoolPortalWeb
import WebKit

/// Every request one Portal's scheme handler received, with each call its task
/// got back. It outlives the handler, so late calls are still counted.
@MainActor
final class RequestLog {
    struct Entry {
        let url: String
        let method: String
        let headers: [String: String]
        var status: Int?
        var calls: [String] = []
        var chunks = 0
        var firstChunkBytes = 0
        /// How the task ended: `finish`, `fail …` or `stop`.
        var ending: String?
        var callsAfterEnd = 0
    }

    private(set) var entries: [Entry] = []
    private(set) var unfinished = 0
    private(set) var mostUnfinished = 0

    func start(_ task: any WKURLSchemeTask) -> Int {
        let url = task.request.url.flatMap(PackageLoader.text(of:)) ?? "unreadable"
        entries.append(Entry(url: url, method: task.request.httpMethod ?? "none", headers: task.request.allHTTPHeaderFields ?? [:]))
        unfinished += 1
        mostUnfinished = max(mostUnfinished, unfinished)
        return entries.count - 1
    }

    func call(_ index: Int, _ name: String, status: Int? = nil, bytes: Int = 0, ends: Bool = false) {
        if entries[index].ending != nil { entries[index].callsAfterEnd += 1 }
        entries[index].calls.append(name)
        if let status { entries[index].status = status }
        if bytes > 0 {
            if entries[index].chunks == 0 { entries[index].firstChunkBytes = bytes }
            entries[index].chunks += 1
        }
        if ends { end(index, name) }
    }

    func stop(_ index: Int) {
        end(index, "stop")
    }

    private func end(_ index: Int, _ ending: String) {
        if entries[index].ending == nil { unfinished -= 1 }
        entries[index].ending = ending
    }

    var calls: Int { entries.reduce(0) { $0 + $1.calls.count } }

    var requests: [[String: Any]] {
        entries.map { ["url": $0.url, "method": $0.method, "status": $0.status ?? NSNull()] }
    }

    func entry(endingWith path: String) -> Entry? {
        entries.last { $0.url.hasSuffix(path) }
    }
}

func describe(_ error: any Error) -> String {
    let error = error as NSError
    return "fail \(error.domain) \(error.code)"
}

/// Passes every call on to WebKit's task and records it.
@MainActor
final class RecordingTask: NSObject, @MainActor WKURLSchemeTask {
    private let task: any WKURLSchemeTask
    private let log: RequestLog
    private let index: Int
    private let removesPolicy: Bool

    init(_ task: any WKURLSchemeTask, log: RequestLog, removesPolicy: Bool) {
        self.task = task
        self.log = log
        self.removesPolicy = removesPolicy
        index = log.start(task)
    }

    var request: URLRequest { task.request }

    func didReceive(_ response: URLResponse) {
        let http = response as? HTTPURLResponse
        log.call(index, "response", status: http?.statusCode)
        task.didReceive(removesPolicy ? http.flatMap(withoutPolicy) ?? response : response)
    }

    func didReceive(_ data: Data) {
        log.call(index, "data", bytes: data.count)
        task.didReceive(data)
    }

    func didFinish() {
        log.call(index, "finish", ends: true)
        task.didFinish()
    }

    func didFailWithError(_ error: any Error) {
        log.call(index, describe(error), ends: true)
        task.didFailWithError(error)
    }

    func stopped() {
        log.stop(index)
    }

    private func withoutPolicy(_ response: HTTPURLResponse) -> HTTPURLResponse? {
        var headers = response.allHeaderFields as? [String: String] ?? [:]
        headers["Content-Security-Policy"] = nil
        guard let url = response.url else { return nil }
        return HTTPURLResponse(url: url, statusCode: response.statusCode, httpVersion: nil, headerFields: headers)
    }
}

/// The library's scheme handler with every task recorded. With `removesPolicy`
/// it is the control of IL09 and IL10: the same answers without the policy.
///
/// One page of IL06 to IL11 tries everything that the policy forbids, but in a Portal
/// the first frame or form that leaves the app ends it (T45). So the Portal does not
/// hear of WebKit's reports here, and `PageWatcher` takes the place of its guard.
@MainActor
final class RecordingHandler: PortalSchemeHandler {
    private let log: RequestLog
    private let removesPolicy: Bool
    /// Weak, because WebKit's tasks keep their handler. The library keeps a task until it ends.
    private let tasks = NSMapTable<AnyObject, RecordingTask>.weakToWeakObjects()

    init(loader: PackageLoader, log: RequestLog, removesPolicy: Bool = false) {
        self.log = log
        self.removesPolicy = removesPolicy
        super.init(loader: loader)
    }

    override func webView(_ webView: WKWebView, start urlSchemeTask: any WKURLSchemeTask) {
        let task = RecordingTask(urlSchemeTask, log: log, removesPolicy: removesPolicy)
        guard task.request.url?.path() != "/.moonpool/navigation" else {
            return task.didFailWithError(URLError(.cancelled))
        }
        tasks.setObject(task, forKey: urlSchemeTask)
        super.webView(webView, start: task)
    }

    override func webView(_ webView: WKWebView, stop urlSchemeTask: any WKURLSchemeTask) {
        guard let task = tasks.object(forKey: urlSchemeTask) else { return }
        task.stopped()
        super.webView(webView, stop: task)
    }
}

/// A scheme task without WebKit. It can act from inside a call it receives,
/// which pins the moments a real stop hits only by chance.
@MainActor
final class ScriptedTask: NSObject, @MainActor WKURLSchemeTask {
    let request: URLRequest
    private(set) var calls: [String] = []
    private let act: (_ call: String, _ task: ScriptedTask) -> Void

    init(_ url: String, method: String = "GET", act: @escaping (String, ScriptedTask) -> Void = { _, _ in }) {
        var request = URLRequest(url: URL(string: url)!)
        request.httpMethod = method
        self.request = request
        self.act = act
    }

    private func add(_ call: String) {
        calls.append(call)
        act(call, self)
    }

    func didReceive(_ response: URLResponse) { add("response \((response as? HTTPURLResponse)?.statusCode ?? 0)") }
    func didReceive(_ data: Data) { add("data") }
    func didFinish() { add("finish") }
    func didFailWithError(_ error: any Error) { add(describe(error)) }
}

/// Counts a page's messages: one every 20 ms for as long as it runs.
@MainActor
final class SignsOfLife: NSObject, WKScriptMessageHandler {
    private(set) var count = 0

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        count += 1
    }
}

/// Records one WebView's document responses and main-frame failures.
@MainActor
final class PageWatcher: NSObject, WKNavigationDelegate {
    private(set) var responses: [[String: Any]] = []
    private(set) var mainFailures: [String] = []
    private(set) var isFinished = false

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        isFinished = true
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: any Error) {
        mainFailures.append(describe(error))
    }

    func webView(
        _ webView: WKWebView,
        didFailProvisionalNavigation navigation: WKNavigation!,
        withError error: any Error
    ) {
        mainFailures.append(describe(error))
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationResponse: WKNavigationResponse
    ) async -> WKNavigationResponsePolicy {
        let url = navigationResponse.response.url
        responses.append([
            // A file URL would put a path of the host computer into the report.
            "url": url?.scheme == "file" ? "file:" : url?.absoluteString ?? "none",
            "main": navigationResponse.isForMainFrame,
        ])
        return .allow
    }
}

extension Portal {
    /// The library keeps the WebView to itself. The tests take it from the view tree.
    var webView: WKWebView { subviews[0] as! WKWebView }
}

/// A Portal on the screen whose page has loaded, with every request it made.
@MainActor
struct Opened {
    let portal: Portal
    let log: RequestLog
    let watcher: PageWatcher

    func dismiss() {
        portal.close()
        portal.removeFromSuperview()
    }
}

extension PortalWeb {
    func open(_ registration: MiniAppRegistration, for account: HostAccount = .noAccounts, on stage: StageController) async throws -> Opened {
        let log = RequestLog()
        let watcher = PageWatcher()
        let portal = try await open(registration, for: account) { RecordingHandler(loader: $0, log: log) }
        portal.webView.navigationDelegate = watcher
        stage.add(portal)
        try await wait("\(registration.id) to load") { watcher.isFinished }
        return Opened(portal: portal, log: log, watcher: watcher)
    }
}

extension LoaderResponse {
    /// The whole body; empty if there is none.
    func bytes() async throws -> Data {
        var bytes = Data()
        guard let body else { return bytes }
        for try await chunk in body { bytes += chunk }
        return bytes
    }
}

func sha256(_ data: Data) -> String {
    SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}

/// A page's answer as JSON text, which unlike its value may cross actors.
struct Answer: Sendable {
    let json: String
    var value: Any { get throws { try JSONSerialization.jsonObject(with: Data(json.utf8), options: .fragmentsAllowed) } }
}

@MainActor
func ask(_ webView: WKWebView, _ script: String, _ arguments: [String: Any] = [:]) async throws -> Answer {
    let answer = try await webView.callAsyncJavaScript(
        "return JSON.stringify(await (async () => { \(script) })())", arguments: arguments, contentWorld: .page
    )
    guard let json = answer as? String else { throw ScenarioFailure(detail: "no answer from the page") }
    return Answer(json: json)
}

@MainActor
func wait(_ what: String, seconds: Double = 15, until done: () -> Bool) async throws {
    let deadline = ContinuousClock.now + .seconds(seconds)
    while !done() {
        guard ContinuousClock.now < deadline else { throw ScenarioFailure(detail: "timed out waiting for \(what)") }
        try await Task.sleep(for: .milliseconds(10))
    }
}

func manifest(_ id: String, entry: String = "index.html") -> String {
    """
    {"manifestVersion": 1, "id": "\(id)", "name": "T39", "version": "1.0.0", "entry": "\(entry)", \
    "protocolVersion": "0.2", "permissions": []}
    """
}
