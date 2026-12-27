import MoonpoolPortalWeb
import Network
import WebKit
import os

private let appA = "com.example.images.a"
private let appB = "com.example.images.b"

/// The addresses of `t39_image_fixture.py`.
struct ImageFixture {
    let ports: [String: Int]

    init?(_ json: String) {
        guard let ports = try? JSONDecoder().decode([String: Int].self, from: Data(json.utf8)) else { return nil }
        self.ports = ports
    }

    func origin(_ name: String) -> String {
        switch name {
        case "alias": "https://127.0.0.1:\(ports["main"]!)"
        case "plain": "http://localhost:\(ports["plain"]!)"
        default: "https://localhost:\(ports[name]!)"
        }
    }

    func fill(_ template: String) -> String {
        ["main", "alias", "port", "plain", "stranger", "misnamed", "incomplete", "old", "goodbye"].reduce(template) { $0.replacingOccurrences(of: "{\($1)}", with: origin($1)) }
    }
}

/// The result of what a page that this app shares with T38 was last told to do.
@MainActor
func finishedTask(on page: WKWebView) async throws -> Answer {
    try await ask(page, """
        while (!window.__t38?.done) await new Promise((resolve) => setTimeout(resolve, 10));
        return window.__t38.result;
        """)
}

/// T39 part 3 (IL22–IL27): the remote images of two apps against the HTTPS fixture.
///
/// Each registration names its stage and each target its case in the query, so the fixture's receipts tell which
/// request they belong to.
@MainActor
final class ImageScenario {
    /// What each stage found. After a failure it still holds the finished ones.
    private(set) var report: [String: Any] = [:]

    private let fixture: ImageFixture
    private let stage: StageController
    private let folder: URL
    private let web = PortalWeb()

    init(fixture: ImageFixture, stage: StageController, folder: URL) {
        self.fixture = fixture
        self.stage = stage
        self.folder = folder
    }

    func execute() async throws {
        report["registrations"] = try await registrations()
        let credentials = try HostCredentials(fixture)
        credentials.install()
        defer { credentials.remove() }
        report["advertised"] = try await advertised()
        credentials.setProxies()
        report["control"] = await credentials.control()
        // While URLSession reads its header fields, no other request of the app moves on.
        report["alone"] = try await timed("many-headers", from: loader("alone"))
        // As long as the longest limit, so they run beside the other stages.
        let limits = Task { report["limits"] = try await self.limits() }
        let queued = Task { report["queued"] = try await self.queued() }
        let stages: [(String, () async throws -> Any)] = [
            ("direct", direct), ("variants", variants), ("again", again), ("abandoned", abandoned), ("calls", calls),
            ("pageA", pageA), ("pageB", pageB), ("lanes", lanes), ("endings", endings),
        ]
        for (name, body) in stages {
            stage.show("T39 / images / \(name)")
            report[name] = try await body()
        }
        stage.show("T39 / images / limits")
        try await limits.value
        try await queued.value
        report["stores"] = await cookies()
        report["kept"] = try kept()
        report["watched"] = Watcher.seen.withLock { $0.sorted() }
    }

    // MARK: Registrations

    private typealias Entry = [String: Any]

    private func contents(_ file: String) throws -> Entry {
        let data = try Data(contentsOf: Bundle.main.resourceURL!.appending(path: file))
        return try JSONSerialization.jsonObject(with: data) as! Entry
    }

    private func vectors(_ file: String, _ list: String) throws -> [Entry] { try contents(file)[list] as! [Entry] }

    private func image(_ entry: Entry, _ query: String = "") -> RemoteImage {
        RemoteImage(path: entry["path"] as! String, target: fixture.fill(entry["target"] as! String) + query, type: entry["type"] as! String)
    }

    /// Every image of A, the timed ones included, for the receipts of one stage.
    private func images(_ stage: String, _ lists: [(String, String)] = [
        ("t38-images.json", "cases"), ("t39-images.json", "cases"), ("t39-images.json", "alone"),
        ("t39-images.json", "timed"),
    ]) throws -> RemoteImageRegistration {
        let redirectTargets = try ["t38-images.json", "t39-images.json"].flatMap { try contents($0)["redirectTargets"] as! [String] }
        return RemoteImageRegistration(
            images: try lists.flatMap { try vectors($0.0, $0.1) }.map {
                image($0, "?stage=\(stage)&case=\(($0["path"] as! String).split(separator: "/").last!)")
            },
            redirectTargets: redirectTargets.map(fixture.fill)
        )
    }

    private func cases() throws -> [Entry] { try vectors("t38-images.json", "cases") + vectors("t39-images.json", "cases") }

    private func bundled(_ app: String) -> URL { Bundle.main.resourceURL!.appending(path: "moonpool-apps/\(app)") }

    /// A package of A's with what its own does not have: a huge file, a link to nothing and one to a directory.
    private func package() throws -> URL {
        let root = folder.appending(path: "a")
        guard !FileManager.default.fileExists(atPath: root.path) else { return root }
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        for (name, text) in ["moonpool.json": manifest(appA), "index.html": "<!doctype html><title>a</title>", "small.txt": "small", "huge.txt": ""] {
            try Data(text.utf8).write(to: root.appending(path: name))
        }
        // Sparse, so it costs no disk space.
        truncate(root.appending(path: "huge.txt").path, 16 << 30)
        guard symlink("none.gif", root.appending(path: "link.gif").path) == 0,
              symlink("/tmp", root.appending(path: "pictures").path) == 0 else { throw ScenarioFailure(detail: "links") }
        return root
    }

    // MARK: IL22

    private func registrations() async throws -> [String: Any] {
        let identity = MiniAppIdentity(appA)!
        let records = FileRegistrationStore(), stores = WebKitStores()
        /// Whether the app has a record, and whether it has a store.
        func state() async throws -> [Bool] {
            [try records.bindings().contains { $0.id == appA }, try await stores.identifiers().contains(identity.storeID)]
        }
        func one(_ name: String, _ package: String, _ path: String) -> (String, URL, RemoteImageRegistration) {
            (name, folder.appending(path: package), RemoteImageRegistration(images: [
                RemoteImage(path: path, target: "https://cdn.example/x", type: "image/gif"),
            ]))
        }
        _ = try package()
        let bare = folder.appending(path: "bare")
        try FileManager.default.createDirectory(at: bare, withIntermediateDirectories: true)
        try Data(manifest(appA).utf8).write(to: bare.appending(path: "moonpool.json"))
        let shared = try (vectors("t38-images.json", "registrations") + vectors("t39-images.json", "registrations")).map {
            ($0["name"] as! String, bundled(appA), RemoteImageRegistration(
                images: ($0["images"] as! [Entry]).map { image($0) }, redirectTargets: $0["redirectTargets"] as! [String]
            ))
        }
        var results: [String: Any] = [:]
        let onlyHere = [
            one("package link", "a", "link.gif"), one("below a package link", "a", "pictures/x.gif"),
            one("entry that the package lacks", "bare", "index.html"),
        ]
        for (name, root, images) in shared + onlyHere {
            let before = try await state()
            var outcome = "opened", madeHandler = false
            do {
                try await web.open(MiniAppRegistration(id: appA, packageRoot: root, images: images), for: .noAccounts) {
                    madeHandler = true
                    return PortalSchemeHandler(loader: $0)
                }.close()
            } catch { outcome = String(describing: error) }
            results[name] = ["outcome": outcome, "madeHandler": madeHandler, "before": before, "after": try await state()]
        }
        let accepted = RemoteImageRegistration(images: try vectors("t39-images.json", "accepted").map { image($0) })
        var outcome = "opened"
        do {
            try await web.open(MiniAppRegistration(id: appA, packageRoot: bundled(appA), images: accepted), for: .noAccounts).close()
        } catch { outcome = String(describing: error) }
        results["accepted"] = ["outcome": outcome]
        return results
    }

    // MARK: IL23

    private func loader(_ stage: String) throws -> PackageLoader {
        try PackageLoader(identity: MiniAppIdentity(appA)!, packageRoot: bundled(appA), images: images(stage))
    }

    private func get(_ path: String, from loader: PackageLoader) async -> LoaderResponse {
        await loader.respond(method: "GET", url: "moonpool://\(appA)/\(path)?guest=secret")
    }

    private func describe(_ response: LoaderResponse) async -> [String: Any] {
        var entry: [String: Any] = [
            "status": response.status, "headers": response.headers,
            "failure": response.imageFailure.map { String(describing: $0) } ?? NSNull(),
        ]
        do {
            let bytes = try await response.bytes()
            entry.merge(["length": bytes.count, "sha256": sha256(bytes)]) { $1 }
        } catch { entry["broken"] = String(describing: error) }
        return entry
    }

    private func timed(_ name: String, from loader: PackageLoader) async -> [String: Any] {
        let start = ContinuousClock.now
        let answer = await describe(get("images/\(name)", from: loader))
        return answer.merging(["ms": Int((ContinuousClock.now - start) / .milliseconds(1))]) { $1 }
    }

    private func direct() async throws -> Any {
        let loader = try loader("direct")
        var answers: [[String: Any]] = []
        for entry in try cases() {
            answers.append(await describe(get(entry["path"] as! String, from: loader)).merging(["name": entry["name"]!]) { $1 })
        }
        return answers
    }

    /// An image whose target has no query, also with other methods and at other origins, and one whose target has a
    /// query and is redirected to the first without one.
    private func variants() async throws -> [String: Any] {
        let targets = ["images/plain": "/static/plain", "images/bare": "/hop/bare?signature=1"]
        let loader = try PackageLoader(identity: MiniAppIdentity(appA)!, packageRoot: bundled(appA), images: RemoteImageRegistration(
            images: targets.map { RemoteImage(path: $0, target: fixture.origin("main") + $1, type: "image/gif") }))
        var elsewhere: [Int] = []
        for origin in ["moonpool://\(appB)", "moonpool://\(appA):443", "moonpool://guest@\(appA)", "https://\(appA)", ""] {
            elsewhere.append(await loader.respond(method: "GET", url: origin + "/images/plain").status)
        }
        var methods: [Int] = []
        for method in ["HEAD", "POST", "PUT", "OPTIONS", "get", ""] {
            methods.append(await loader.respond(method: method, url: "moonpool://\(appA)/images/plain").status)
        }
        return [
            "elsewhere": elsewhere, "methods": methods,
            "withoutQuery": [await describe(get("images/plain", from: loader)), await describe(get("images/bare", from: loader))],
        ]
    }

    /// Two images twice. Their server allows an hour of caching, and one is redirected for good.
    private func again() async throws -> Any {
        let loader = try loader("again")
        var answers: [[String: Any]] = []
        for name in ["direct", "direct", "redirect-301", "redirect-301"] { answers.append(await describe(get("images/\(name)", from: loader))) }
        return answers
    }

    private func limits() async throws -> [String: Any] {
        let loader = try loader("limits")
        var results: [String: Any] = [:]
        let requests = ["held", "held-late", "held-redirect", "drip", "drip-late", "crawl", "chunks"].map { name in
            Task { results[name] = await timed(name, from: loader) }
        }
        // So that a missing limit is reported.
        let end = Task {
            try await Task.sleep(for: .seconds(40))
            requests.forEach { $0.cancel() }
        }
        for request in requests { await request.value }
        end.cancel()
        return results
    }

    /// An image that waits three seconds for its place. Its 30 seconds start only then, as its server sees.
    private func queued() async throws -> [String] {
        let handler = PortalSchemeHandler(loader: try loader("queued"))
        let webView = WKWebView()
        let held = (0..<16).map { _ in ScriptedTask("moonpool://\(appA)/images/held") }
        let image = ScriptedTask("moonpool://\(appA)/images/drip")
        for task in held + [image] { handler.webView(webView, start: task) }
        try await Task.sleep(for: .seconds(3))
        for task in held { handler.webView(webView, stop: task) }
        try await wait("the image that waited for its place", seconds: 40) { image.calls.last == "finish" }
        return image.calls
    }

    // MARK: IL27

    /// Long enough for a request to reach the server. The receipts show whether it was.
    private func untilSent() async throws { try await Task.sleep(for: .milliseconds(500)) }

    /// A caller that drops an answer unread, and two that are cancelled: before the response and within the body.
    private func abandoned() async throws -> Any {
        let loader = try loader("abandoned")
        let status = await get("images/held-late", from: loader).status
        var cancelled: [String: Any] = [:]
        let callers = ["held", "held-late"].map { name in
            Task { cancelled[name] = await describe(get("images/\(name)", from: loader)) }
        }
        try await untilSent()
        for caller in callers {
            caller.cancel()
            await caller.value
        }
        return ["dropped": status, "cancelled": cancelled]
    }

    /// The exact calls that a task for an image gets.
    private func calls() async throws -> Any {
        var handler: PortalSchemeHandler!
        let portal = try await web.open(MiniAppRegistration(id: appA, packageRoot: package(), images: images("calls")), for: .noAccounts) {
            handler = PortalSchemeHandler(loader: $0)
            return handler
        }
        let webView = portal.webView
        func start(
            _ path: String, _ method: String = "GET", at other: PortalSchemeHandler? = nil,
            act: @escaping (String, ScriptedTask) -> Void = { _, _ in }
        ) -> ScriptedTask {
            let task = ScriptedTask("moonpool://\(appA)/\(path)", method: method, act: act)
            (other ?? handler).webView(webView, start: task)
            return task
        }
        func finished(_ what: String, _ task: ScriptedTask) async throws -> [String] {
            try await wait(what) { task.calls.last.map { $0 == "finish" || $0.hasPrefix("fail") } ?? false }
            return task.calls
        }
        func stopping(at call: String) -> ScriptedTask {
            start("images/direct") { received, task in
                if received.hasPrefix(call) { handler.webView(webView, stop: task) }
            }
        }
        var results: [String: Any] = [
            "image": try await finished("an image", start("images/direct")),
            "refused": try await finished("a refused image", start("images/refused-path")),
            "broken": try await finished("an image that breaks off", start("images/cut-late")),
            "post": try await finished("a POST", start("images/direct", "POST")),
        ]
        let stopped = [stopping(at: "response"), stopping(at: "data")]
        try await wait("both stops") { stopped.map(\.calls.count) == [1, 2] }
        try await untilSent()
        results["stopped"] = stopped.map(\.calls)

        // Files that never end take every place for files.
        let huge = (0..<16).map { _ in start("huge.txt") }
        results["besideFiles"] = try await finished("an image beside 16 files", start("images/direct"))
        results["stillReading"] = huge.count { $0.calls.last == "data" }
        for task in huge { handler.webView(webView, stop: task) }

        // Images that the server holds take every place for images, half of them within the body.
        let held = (0..<16).map { start($0.isMultiple(of: 2) ? "images/held" : "images/held-late") }
        var order: [Int] = []
        let waiting = (0..<3).map { number in
            start("images/direct") { received, _ in
                if received == "finish" { order.append(number) }
            }
        }
        let dropped = start("images/typed")
        // With these, as many wait as may.
        let crowd = (0..<996).map { _ in start("images/typed") }
        let refused = start("images/typed")
        handler.webView(webView, stop: crowd[0])
        let accepted = start("images/typed")
        results["crowded"] = [refused.calls, accepted.calls]
        results["besideImages"] = try await finished("a file beside 16 images", start("small.txt"))
        results["otherPortal"] = try await finished(
            "an image of another Portal beside 16 images", start("images/direct", at: PortalSchemeHandler(loader: loader("calls"))))
        try await untilSent()
        results["waiting"] = waiting.map(\.calls)
        for task in crowd.dropFirst() + [accepted, dropped] { handler.webView(webView, stop: task) }
        handler.webView(webView, stop: held[0])
        try await wait("the waiting images") { order.count == 3 }
        results["order"] = order

        // One of these takes the free place, and the other still waits when the Portal closes.
        let last = (0..<2).map { _ in start("images/held") }
        try await untilSent()
        portal.close()
        let late = start("images/direct")
        try await untilSent()
        results["closed"] = (held.dropFirst() + last + [late]).map(\.calls)
        results["stoppedWhileWaiting"] = (crowd + [accepted, dropped]).flatMap(\.calls)
        return results
    }

    private func open(_ app: String, _ images: RemoteImageRegistration) async throws -> Opened {
        try await web.open(MiniAppRegistration(id: app, packageRoot: bundled(app), images: images), on: stage)
    }

    /// Runs one of the functions of the page that T38 has as well.
    private func run(_ script: String, _ arguments: [String: Any] = [:], on opened: Opened) async throws -> Any {
        _ = try await ask(opened.portal.webView, "\(script); return 0;", arguments)
        return try await finishedTask(on: opened.portal.webView).value
    }

    /// More images than there are places, each held for a second, and a package file.
    private func lanes() async throws -> Any {
        let opened = try await open(appA, images("lanes"))
        defer { opened.dismiss() }
        return try await run("window.__race('images/lane', 40, 'data.json')", on: opened)
    }

    /// The ways in which a page can lose its images while the server holds one before its response and one after it.
    private func endings() async throws -> Any {
        var results: [String: Any] = [:]
        for how in ["aborted", "closed", "released", "retired"] {
            let (log, remove) = try await end(how)
            try await wait("the \(how) images to end") { log.unfinished == 0 }
            // Longer than the receipts may say that the images were held.
            try await Task.sleep(for: .milliseconds(how == "aborted" ? 2500 : 200))
            remove()
            results[how] = log.entries.filter { $0.url.contains("/images/") }.map {
                ["ending": $0.ending ?? "none", "callsAfterEnd": $0.callsAfterEnd]
            }
        }
        return results
    }

    /// Its own scope, so that no local value keeps a released Portal. The others are kept until the test removes them.
    private func end(_ how: String) async throws -> (RequestLog, () -> Void) {
        let images = try images(how)
        let opened = try await open(appA, images)
        let page = opened.portal.webView
        _ = try await ask(page, """
            window.controller = new AbortController();
            for (const name of ['held', 'held-late']) {
                fetch('/images/' + name, { signal: window.controller.signal }).then((response) => response.arrayBuffer()).catch(() => {});
            }
            return 0;
            """)
        try await wait("both images") { opened.log.unfinished == 2 }
        try await untilSent()
        switch how {
        case "aborted":
            _ = try await ask(page, "window.controller.abort(); return 0;")
        case "closed":
            opened.portal.close()
        case "retired":
            await page.configuration.websiteDataStore.httpCookieStore.setCookiePolicy(.allow)
            do {
                try await open(appA, images).dismiss()
                throw ScenarioFailure(detail: "opened without its policy")
            } catch Refusal.policyLost {}
        default:
            opened.portal.removeFromSuperview()
            return (opened.log, {})
        }
        return (opened.log, opened.dismiss)
    }

    // MARK: IL25, IL26

    private func pageA() async throws -> Any {
        let opened = try await open(appA, images("page"))
        defer { opened.dismiss() }
        let reads: [[String: Any]] = [
            ["path": "images/direct", "options": ["headers": [
                "Accept-Language": "guest", "Authorization": "guest", "Range": "bytes=0-9", "X-Guest": "1",
            ]]],
            ["path": "images/direct", "options": ["method": "HEAD"]],
            ["path": "images/direct", "options": ["method": "POST", "body": "guest"]],
        ] + [
            "images/refused-path", "images/cut-late", "images/unregistered", "images/%64irect", "images//direct",
            "images/direct/", "Images/direct", "images/x/../direct",
        ].map { ["path": $0, "options": [String: String]()] }
        return [
            "images": try await run("window.__images(paths)", ["paths": cases().map { $0["path"]! }], on: opened),
            "reads": try await run("window.__reads(requests)", ["requests": reads], on: opened),
            "execute": try await run("window.__execute('images/disguised')", on: opened),
            "redirected": try await ask(opened.portal.webView, """
                const response = await fetch('/images/redirect-alias');
                return { url: response.url, redirected: response.redirected };
                """).value,
            "requests": opened.log.requests,
            "guestHeaders": opened.log.entries.map(\.headers).first { $0["X-Guest"] != nil } ?? [:],
        ]
    }

    /// B has an image of its own at one of A's paths, and one that leads to a redirect target that only A has.
    private func pageB() async throws -> Any {
        let images = try images("page-b", [("t38-images.json", "b"), ("t39-images.json", "b")]).images
        let opened = try await open(appB, RemoteImageRegistration(images: images))
        defer { opened.dismiss() }
        return [
            "images": try await run("window.__images(['images/direct', 'images/typed', 'images/foreign'])", on: opened),
            "reads": try await run("window.__reads([{ path: 'images/typed', options: {} }])", on: opened),
            "requests": opened.log.requests,
        ]
    }

    // MARK: IL24

    /// Asks a server that advertises HTTP/3 at another port: the host before and after two images. A new session of
    /// the host's knows what an earlier one was told, and a session that is kept uses what it was told itself after
    /// about a second. While the process has a proxy, `URLSession` uses no HTTP/3, so this comes before the proxies.
    private func advertised() async throws -> [Int] {
        let loader = try loader("advertised")
        let url = URL(string: fixture.origin("main") + "/alt-svc/control?stage=control&case=altSvc")!
        var statuses: [Int] = []
        for isImage in [false, true, true, false] {
            if isImage {
                statuses.append(await describe(get("images/alt-svc", from: loader))["status"] as! Int)
            } else {
                let session = URLSession(configuration: .default)
                statuses.append((try await session.data(from: url).1 as! HTTPURLResponse).statusCode)
                session.finishTasksAndInvalidate()
            }
            try await Task.sleep(for: .milliseconds(1200))
        }
        return statuses
    }

    /// Whether the host's cache has an answer, and which files of this app contain its address or its body: for an
    /// answer to the host itself and for an image. The app has the body of that image in its bundle too.
    private func kept() throws -> [String: Any] {
        let files = FileManager.default.enumerator(at: .homeDirectory, includingPropertiesForKeys: [.fileSizeKey])?.compactMap { $0 as? URL } ?? []
        let contents = files.compactMap { file -> (String, Data)? in
            guard let size = try? file.resourceValues(forKeys: [.fileSizeKey]).fileSize, size < 32 << 20 else { return nil }
            return (try? Data(contentsOf: file)).map { (file.lastPathComponent, $0) }
        }
        func copies(of target: String, _ body: Data?) -> [String: Any] {
            func names(with bytes: Data) -> [String] { contents.filter { $0.1.range(of: bytes) != nil }.map(\.0).sorted() }
            let cached = URLCache.shared.cachedResponse(for: URLRequest(url: URL(string: fixture.origin("main") + target)!))
            return ["cached": cached != nil, "address": names(with: Data(target.utf8)), "body": (body ?? cached?.data).map(names) ?? []]
        }
        return [
            "control": copies(of: "/static/b?stage=control&case=cached", nil),
            "image": copies(of: "/body/disguised?stage=direct&case=disguised", try Data(contentsOf: bundled(appA).appending(path: "payload.js"))),
        ]
    }

    /// The fixture's cookies in every store that an image response could have reached.
    private func cookies() async -> [String: [String]] {
        func names(_ cookies: [HTTPCookie]) -> [String] { cookies.filter { $0.domain == "localhost" }.map(\.name).sorted() }
        var result = ["shared": names(HTTPCookieStorage.shared.cookies ?? [])]
        let stores = [
            "default": WKWebsiteDataStore.default(), "a": WKWebsiteDataStore(forIdentifier: MiniAppIdentity(appA)!.storeID),
            "b": WKWebsiteDataStore(forIdentifier: MiniAppIdentity(appB)!.storeID),
        ]
        for (name, store) in stores {
            // The first list of a new session is empty without this.
            _ = await store.httpCookieStore.cookiePolicy
            result[name] = names(await store.httpCookieStore.allCookies())
        }
        return result
    }
}

/// A `URLProtocol` as monitoring libraries put it into every new configuration of the host app. This one only notes
/// the requests that it is offered.
private final class Watcher: URLProtocol, @unchecked Sendable {
    static let seen = OSAllocatedUnfairLock(initialState: Set<String>())

    override class func canInit(with request: URLRequest) -> Bool {
        seen.withLock { _ = $0.insert(request.url?.absoluteString ?? "none") }
        return false
    }
}

extension URLSessionConfiguration {
    /// Takes the place of `ephemeral`, or gives it back.
    fileprivate static func exchangeEphemeral() {
        method_exchangeImplementations(
            class_getClassMethod(self, #selector(getter: ephemeral))!, class_getClassMethod(self, #selector(getter: watched))!)
    }

    @objc fileprivate dynamic class var watched: URLSessionConfiguration {
        let configuration = self.watched // After the exchange, this is the system's getter.
        configuration.protocolClasses = [Watcher.self] + (configuration.protocolClasses ?? [])
        return configuration
    }
}

/// What the host app itself holds for the fixture, wherever `URLSession` could take it from. `control` shows that
/// each of these works.
@MainActor
private final class HostCredentials {
    /// Answers for the host's own requests: with its certificate, once with its password for the proxy, and with
    /// trust in two servers that nobody else trusts.
    private final class Delegate: NSObject, URLSessionTaskDelegate {
        let password: URLCredential
        let certificate: URLCredential
        let trustedPorts: [Int]

        init(_ password: URLCredential, _ certificate: URLCredential, trustedPorts: [Int]) {
            self.password = password
            self.certificate = certificate
            self.trustedPorts = trustedPorts
        }

        func urlSession(
            _ session: URLSession, task: URLSessionTask, didReceive challenge: URLAuthenticationChallenge
        ) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
            let space = challenge.protectionSpace
            if space.authenticationMethod == NSURLAuthenticationMethodClientCertificate { return (.useCredential, certificate) }
            if trustedPorts.contains(space.port), let trust = space.serverTrust { return (.useCredential, URLCredential(trust: trust)) }
            guard space.isProxy() else { return (.performDefaultHandling, nil) }
            return challenge.previousFailureCount == 0 ? (.useCredential, password) : (.cancelAuthenticationChallenge, nil)
        }
    }

    private let fixture: ImageFixture
    private let password = URLCredential(user: "host", password: "secret", persistence: .forSession)
    private let certificate: URLCredential
    private let cookie = HTTPCookie(properties: [
        .name: "t39-host-session", .value: "shared", .domain: "localhost", .path: "/", .secure: "TRUE",
    ])!

    init(_ fixture: ImageFixture) throws {
        self.fixture = fixture
        let file = try Data(contentsOf: .documentsDirectory.appending(path: "t39-client.p12"))
        var items: CFArray?
        let status = SecPKCS12Import(file as CFData, [kSecImportExportPassphrase: "t39-fixture"] as CFDictionary, &items)
        guard status == errSecSuccess, let item = (items as? [[String: Any]])?.first else {
            throw ScenarioFailure(detail: "the client certificate was not imported: \(status)")
        }
        certificate = URLCredential(
            identity: item[kSecImportItemIdentity as String] as! SecIdentity, certificates: nil, persistence: .forSession)
    }

    private var stored: [(URLCredential, URLProtectionSpace)] {
        let spaces = ["main", "port"].map {
            (password, URLProtectionSpace(
                host: "localhost", port: fixture.ports[$0]!, protocol: "https", realm: "t38",
                authenticationMethod: NSURLAuthenticationMethodHTTPBasic))
        }
        return spaces + [
            (certificate, URLProtectionSpace(
                host: "localhost", port: fixture.ports["port"]!, protocol: "https", realm: nil,
                authenticationMethod: NSURLAuthenticationMethodClientCertificate)),
            (password, URLProtectionSpace(
                proxyHost: "127.0.0.1", port: fixture.ports["proxy"]!, type: NSURLProtectionSpaceHTTPSProxy, realm: nil,
                authenticationMethod: NSURLAuthenticationMethodHTTPBasic)),
        ]
    }

    func install() {
        HTTPCookieStorage.shared.setCookie(cookie)
        for (credential, space) in stored { URLCredentialStorage.shared.setDefaultCredential(credential, for: space) }
        URLSessionConfiguration.exchangeEphemeral()
    }

    func setProxies() {
        func endpoint(_ name: String) -> NWEndpoint {
            .hostPort(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: UInt16(fixture.ports[name]!))!)
        }
        // One asks for a password that the host only stored, the other is given it with the setting itself.
        var asking = ProxyConfiguration(httpCONNECTProxy: endpoint("proxy"), tlsOptions: nil)
        asking.matchDomains = ["proxy.invalid"]
        var given = ProxyConfiguration(socksv5Proxy: endpoint("socks"))
        given.matchDomains = ["socks.invalid"]
        given.applyCredential(username: "host", password: "secret")
        NWParameters.PrivacyContext.default.proxyConfigurations = [asking, given]
    }

    func remove() {
        HTTPCookieStorage.shared.deleteCookie(cookie)
        for (credential, space) in stored { URLCredentialStorage.shared.remove(credential, for: space) }
        URLSessionConfiguration.exchangeEphemeral()
        NWParameters.PrivacyContext.default.proxyConfigurations = []
    }

    /// The host's own requests: with its shared session, with one that also has the delegate and allows TLS 1.1, and
    /// with an ephemeral one.
    func control() async -> [String: Any] {
        let configuration = URLSessionConfiguration.default
        configuration.tlsMinimumSupportedProtocolVersion = tls_protocol_version_t(rawValue: 0x0302)!
        let delegate = Delegate(password, certificate, trustedPorts: ["stranger", "misnamed"].map { fixture.ports[$0]! })
        let session = URLSession(configuration: configuration, delegate: delegate, delegateQueue: nil)
        let ephemeral = URLSession(configuration: .ephemeral)
        defer { [session, ephemeral].forEach { $0.invalidateAndCancel() } }
        func status(_ session: URLSession, _ url: String) async -> Int {
            let answer = try? await session.data(from: URL(string: url)!)
            return (answer?.1 as? HTTPURLResponse)?.statusCode ?? 0
        }
        func url(_ listener: String, _ path: String, _ name: String) -> String {
            fixture.origin(listener) + "\(path)?stage=control&case=\(name)"
        }
        var results: [String: Any] = [
            "main": await status(.shared, url("main", "/control", "main")),
            "port": await status(session, url("port", "/control", "port")),
            "storedCertificate": await status(.shared, url("port", "/control", "stored-certificate")),
            "plain": await status(.shared, url("plain", "/static/b", "plain")),
            "stranger": await status(session, url("stranger", "/static/b", "stranger")),
            "misnamed": await status(session, url("misnamed", "/static/b", "misnamed")),
            "incomplete": await status(.shared, url("incomplete_control", "/static/b", "incomplete")),
            "old": await status(session, url("old", "/static/b", "old")),
            "proxy": await status(session, "https://control.proxy.invalid/"),
            "storedPassword": await status(.shared, "https://stored.proxy.invalid/"),
            "stored": await status(.shared, url("main", "/static/direct", "stored")),
            "watched": await status(ephemeral, url("main", "/static/b", "watched")),
            "cached": [await status(.shared, url("main", "/static/b", "cached")), await status(.shared, url("main", "/static/b", "cached"))],
        ]
        // An ordinary session keeps the cookie of an image.
        let kept = (HTTPCookieStorage.shared.cookies ?? []).filter { $0.name.hasPrefix("t38-") }
        results["cookies"] = kept.map(\.name)
        kept.forEach(HTTPCookieStorage.shared.deleteCookie)
        return results
    }
}
