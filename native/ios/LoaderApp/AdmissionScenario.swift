import MoonpoolPortalWeb
import WebKit

/// WebKit's network process, which answers every question about cookies for all stores of the app. Its
/// identifier is not public API: only the tests look for it.
@MainActor
private enum NetworkProcess {
    static func send(_ signal: Int32) -> Bool {
        let id = (WKWebsiteDataStore.default().value(forKey: "_networkProcessIdentifier") as? NSNumber)?.int32Value ?? 0
        return id > 0 && kill(id, signal) == 0
    }
}

/// How the check of one opening is disturbed.
private struct Fault {
    /// Runs before the named question is put to WebKit.
    var before: @MainActor (_ question: String) async -> Void = { _ in }
    var ignoresDeny = false
}

/// The real cookie operations of one opening, noted in order with their answers.
@MainActor
private final class RecordedCookies: StoreCookies {
    private let real: any StoreCookies
    private let fault: Fault
    private let note: (String) -> Void

    init(_ real: any StoreCookies, _ fault: Fault, note: @escaping (String) -> Void) {
        self.real = real
        self.fault = fault
        self.note = note
    }

    private func answer(_ question: String, _ ask: () async -> Bool) async -> Bool {
        await fault.before(question)
        let answer = await ask()
        note("\(question) \(answer)")
        return answer
    }

    func markProcess() async {
        note("mark")
        await real.markProcess()
    }

    func deny() async {
        note("deny")
        if !fault.ignoresDeny { await real.deny() }
    }

    func isDenied() async -> Bool { await answer("denied", real.isDenied) }
    func hasRecords() async -> Bool { await answer("records", real.hasRecords) }
    func hasCookies() async -> Bool { await answer("cookies", real.hasCookies) }
    func isSameProcess() async -> Bool { await answer("same", real.isSameProcess) }
}

/// The library's scheme handler with the path of every request noted.
private final class NotingHandler: PortalSchemeHandler {
    private let note: (String) -> Void

    init(loader: PackageLoader, note: @escaping (String) -> Void) {
        self.note = note
        super.init(loader: loader)
    }

    override func webView(_ webView: WKWebView, start urlSchemeTask: any WKURLSchemeTask) {
        note("request \(urlSchemeTask.request.url?.path() ?? "none")")
        super.webView(webView, start: urlSchemeTask)
    }
}

/// The real records as a damaged file would show them. The file itself stays as it is.
private struct ChangedRecords: RegistrationStore {
    let change: (StoredBinding) throws -> StoredBinding?

    func bindings() throws -> [StoredBinding] { try FileRegistrationStore().bindings().compactMap(change) }
    func record(_ binding: StoredBinding) throws { throw CocoaError(.fileWriteNoPermission) }
    func erasings() throws -> Set<Erasing> { [] }
    func begin(_ erasing: Erasing) throws { throw CocoaError(.fileWriteNoPermission) }
    func end(_ erasing: Erasing) throws { throw CocoaError(.fileWriteNoPermission) }
}

/// A list without any store.
private struct NoStores: StoreDirectory {
    func identifiers() async -> Set<UUID> { [] }
    func create(_ id: UUID) async -> Bool { false }
    func remove(_ id: UUID) async {}
}

/// T39 part 2 (IL15–IL21) and IL28: the store gate in real WebViews. Every guest is opened through `PortalWeb`. The
/// scenario reaches the apps' stores and WebKit's processes itself only to stand in for a breach or a failure,
/// to read what a store holds and to clean up.
///
/// Each stage keeps one journal: every operation of a gate, every result of an opening, every request and every
/// retirement, in order and under the label of the opening.
@MainActor
final class AdmissionScenario {
    /// One opening of an app.
    @MainActor
    private final class Guest {
        let label: String
        let app: String
        let life = SignsOfLife()
        var portal: Portal?
        weak var webView: WKWebView?
        var handler: PortalSchemeHandler?
        /// The page's own `token`, and the marker it found in and left in its storage.
        var page: Any = NSNull()

        init(label: String, app: String) {
            self.label = label
            self.app = app
        }
    }

    /// One `PortalWeb`, which opens one app at a time here.
    @MainActor
    private final class Host {
        var label = ""
        var fault = Fault()
        var web: PortalWeb!
    }

    /// What each stage found. After a failure it still holds the finished stages and the journal of the last.
    private(set) var report: [String: Any] = [:]

    private let run: String
    private let hostPage: String
    private let partitioningPage: String
    private let stage: StageController
    private let folder: URL
    private var journal: [String] = []
    private var guests: [Guest] = []

    /// `partitioningPage` is an HTTPS page that sets a partitioned cookie.
    init(run: String, hostPage: String, partitioningPage: String, stage: StageController, folder: URL) {
        self.run = run
        self.hostPage = hostPage
        self.partitioningPage = partitioningPage
        self.stage = stage
        self.folder = folder
    }

    /// The refusals of a new process come first, before anything else has asked about those stores.
    func execute() async throws {
        let stages: [(String, () async throws -> [String: Any])] = [
            ("unrelated", unrelated), ("own", own), ("partitioned", partitioned), ("order", order), ("cancelling", cancelling),
            ("effects", effects), ("shared", shared), ("policy", policy), ("binding", binding),
            ("closing", closing), ("unknown", unknown), ("dying", dying), ("silent", silent),
        ]
        for (name, run) in stages {
            stage.show("T39 / \(self.run) / admission / \(name)")
            do {
                var result = try await run()
                // Time for a request that should not come.
                try await Task.sleep(for: .milliseconds(200))
                result["journal"] = journal
                report[name] = result
            } catch {
                report[name] = ["journal": journal]
                throw error
            }
            for guest in guests {
                guest.portal?.close()
                guest.portal?.removeFromSuperview()
            }
            journal = []
            guests = []
        }
        report["defaultDenies"] = await WKWebsiteDataStore.default().httpCookieStore.cookiePolicy == .disallow
    }

    // MARK: Openings

    private func note(_ event: String) { journal.append(event) }

    private func id(_ app: String) -> String { "com.example.admission.\(app)" }

    private func store(_ app: String) -> WKWebsiteDataStore {
        WKWebsiteDataStore(forIdentifier: MiniAppIdentity(id(app))!.storeID)
    }

    /// The directory of the app's package: the shared page under the app's own manifest.
    private func package(_ app: String) throws -> URL {
        let root = folder.appending(path: app)
        guard !FileManager.default.fileExists(atPath: root.path) else { return root }
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        try Data(manifest(id(app)).utf8).write(to: root.appending(path: "moonpool.json"))
        try FileManager.default.copyItem(
            at: Bundle.main.resourceURL!.appending(path: "admission.html"), to: root.appending(path: "index.html"))
        // Sparse, so it costs no disk space.
        try Data().write(to: root.appending(path: "huge.txt"))
        truncate(root.appending(path: "huge.txt").path, 16 << 30)
        return root
    }

    private func host(_ name: String, _ registry: PortalRegistry = PortalRegistry()) -> Host {
        let host = Host()
        host.web = PortalWeb(
            registry: registry,
            cookies: { [unowned self, unowned host] real in
                let label = host.label
                return RecordedCookies(real, host.fault) { [unowned self] in note("\(label) \($0)") }
            },
            onRetire: { [unowned self] portal, refusal in
                let retired = guests.first { $0.portal === portal }
                let shown = guests.filter { $0.app == retired?.app && $0.portal?.subviews.isEmpty == false }.map(\.label)
                note("\(retired?.label ?? "unknown") reported to \(name) as \(refusal), still shown: \(shown)")
            }
        )
        return host
    }

    /// Opens an app that must not be refused, and waits until its page runs.
    private func open(
        _ label: String, _ app: String, in host: Host? = nil, isShown: Bool = true, _ fault: Fault = Fault()
    ) async throws -> Guest {
        let guest = try await attempt(label, app, in: host, fault)
        guard let portal = guest.portal else { throw ScenarioFailure(detail: "\(label) was refused") }
        let webView = portal.webView
        guest.webView = webView
        webView.configuration.userContentController.add(guest.life, name: "alive")
        if isShown { stage.add(portal) }
        try await wait("\(label) to run") { guest.life.count > 0 }
        guest.page = try await ask(webView, "return { token, previous, marker };").value
        return guest
    }

    /// Asks the library for a Portal. The journal says whether it gave one.
    @discardableResult
    private func attempt(
        _ label: String, _ app: String, in given: Host? = nil, package: String? = nil, _ fault: Fault = Fault()
    ) async throws -> Guest {
        let host = given ?? host("its own")
        host.label = label
        host.fault = fault
        let guest = Guest(label: label, app: app)
        guests.append(guest)
        let registration = MiniAppRegistration(id: id(app), packageRoot: try self.package(package ?? app))
        do throws(Refusal) {
            let portal = try await host.web.open(registration, for: .noAccounts) { loader in
                let handler = NotingHandler(loader: loader) { [unowned self] in note("\(label) \($0)") }
                guest.handler = handler
                return handler
            }
            note("\(label) \(portal.created ? "created" : "verified")")
            guest.portal = portal
        } catch {
            note("\(label) \(error)")
        }
        return guest
    }

    private func cookie(_ name: String, domain: String, _ more: [HTTPCookiePropertyKey: Any] = [:]) -> HTTPCookie {
        HTTPCookie(properties: [.name: name, .value: "1", .domain: domain, .path: "/", .expires: Date.now + 30 * 86400]
            .merging(more) { $1 })!
    }

    /// A cookie that no store of an app may hold.
    private var breach: HTTPCookie { cookie("t39-breach", domain: "unrelated.example") }

    /// Writes into the app's store as careless host code could. WebKit loses a cookie that is written into a
    /// session that ends at once, so this holds the store object and makes a policy call after the write.
    private func plant(_ cookie: HTTPCookie, in app: String) async {
        let store = store(app)
        await store.httpCookieStore.setCookie(cookie)
        await store.httpCookieStore.setCookiePolicy(.disallow)
    }

    /// The fixture's own cleanup, after which the repeat run starts from a store without cookies again. It reads
    /// the policy first, because a deletion does nothing as the first operation of a new session.
    private func remove(_ cookie: HTTPCookie, from app: String) async {
        let store = store(app)
        _ = await store.httpCookieStore.cookiePolicy
        await store.httpCookieStore.deleteCookie(cookie)
        await store.httpCookieStore.setCookiePolicy(.disallow)
    }

    /// Reads the policy first, because WebKit's first list in a new session or network process is empty otherwise.
    private func cookies(in store: WKWebsiteDataStore) async -> [HTTPCookie] {
        _ = await store.httpCookieStore.cookiePolicy
        return await store.httpCookieStore.allCookies().sorted { $0.name < $1.name }
    }

    /// What the app's store holds, read without the library: its cookies in both of WebKit's sources, and the
    /// marker that a page of the test's own finds at the app's origin.
    private func contents(_ app: String) async throws -> [String: Any] {
        let store = store(app)
        let page = try await testPage(app, in: store)
        let marker = try await ask(page, "return previous;").value
        let cookies = await cookies(in: store)
        return [
            "marker": marker, "cookies": cookies.map(\.name), "httpOnly": cookies.filter(\.isHTTPOnly).map(\.name),
            "records": await store.dataRecords(ofTypes: [WKWebsiteDataTypeCookies]).count,
        ]
    }

    /// The app's page and loader in a WebView of the test's own.
    private func testPage(_ app: String, in store: WKWebsiteDataStore) async throws -> WKWebView {
        let identity = MiniAppIdentity(id(app))!
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = store
        let loader = try PackageLoader(identity: identity, packageRoot: try package(app))
        configuration.setURLSchemeHandler(PortalSchemeHandler(loader: loader), forURLScheme: "moonpool")
        return try await loaded(identity.origin + "/index.html", configuration)
    }

    private func loaded(_ url: String, _ configuration: WKWebViewConfiguration) async throws -> WKWebView {
        let webView = WKWebView(frame: .zero, configuration: configuration)
        let watcher = PageWatcher()
        webView.navigationDelegate = watcher
        webView.load(URLRequest(url: URL(string: url)!))
        try await wait(url) { watcher.isFinished }
        return webView
    }

    // MARK: IL17

    private func unrelated() async throws -> [String: Any] {
        try await present("unrelated") { await plant(breach, in: "unrelated") }
    }

    private func own() async throws -> [String: Any] {
        try await present("own") {
            await plant(cookie("t39-own", domain: id("own"), [.secure: "TRUE", .init("HttpOnly"): "TRUE"]), in: "own")
        }
    }

    /// In the first run `plant` writes a cookie after the app was closed. In the repeat run it is already there.
    private func present(_ app: String, _ plant: () async throws -> Void) async throws -> [String: Any] {
        guard run == "first" else {
            try await attempt("X1", app)
            return ["contents": try await contents(app)]
        }
        let x1 = try await open("X1", app)
        x1.portal?.close()
        try await plant()
        try await attempt("X2", app)
        return ["page": x1.page, "contents": try await contents(app)]
    }

    // MARK: IL28

    /// Only a server can set this cookie. The store accepts cookies while its page is loaded, and denies them again
    /// before the app is opened.
    private func partitioned() async throws -> [String: Any] {
        var answer: Any = NSNull()
        var result = try await present("partitioned") {
            let configuration = WKWebViewConfiguration()
            configuration.websiteDataStore = store("partitioned")
            await configuration.websiteDataStore.httpCookieStore.setCookiePolicy(.allow)
            let page = try await loaded(partitioningPage, configuration)
            answer = try await finishedTask(on: page).value
            await configuration.websiteDataStore.httpCookieStore.setCookiePolicy(.disallow)
        }
        result["server"] = answer
        return result
    }

    // MARK: IL15

    private func order() async throws -> [String: Any] {
        // The last answer of C1's check waits until D1's page runs. C2 is opened meanwhile, through another PortalWeb.
        async let c1 = open("C1", "c", Fault(before: { [unowned self] question in
            guard question == "same" else { return }
            try? await wait("D1 to run") { self.guests.contains { $0.label == "D1" && $0.life.count > 0 } }
        }))
        try await wait("C1's check") { self.journal.contains("C1 cookies false") }
        async let c2 = open("C2", "c")
        let d1 = try await open("D1", "d")
        _ = try await [c1, c2]
        return ["page": d1.page]
    }

    private func cancelling() async throws -> [String: Any] {
        let k1 = try await open("K1", "k")
        // K3 comes during K2's check and waits for its turn. Both are cancelled at the last question of that check.
        var openings: [Task<Guest, any Error>] = []
        openings.append(Task {
            try await attempt("K2", "k", Fault(before: { question in
                if question == "records" {
                    openings.append(Task { try await self.attempt("K3", "k") })
                    try? await Task.sleep(for: .milliseconds(200))
                }
                if question == "same" { openings.forEach { $0.cancel() } }
            }))
        })
        _ = try await openings[0].value
        for opening in openings { _ = try await opening.value }
        let isActive = k1.portal?.isActive

        // The gate still knows K1 after that and after the end of K4. A cookie counts although K5 is cancelled.
        try await open("K4", "k").portal?.close()
        await plant(breach, in: "k")
        var k5: Task<Guest, any Error>?
        k5 = Task { try await attempt("K5", "k", Fault(before: { _ in k5?.cancel() })) }
        _ = try await k5?.value
        await remove(breach, from: "k")
        return ["page": k1.page, "k1IsActive": isActive ?? NSNull()]
    }

    // MARK: IL16

    private func effects() async throws -> [String: Any] {
        let e1 = try await open("E1", "effects")
        let gated = store("effects"), ungated = WKWebsiteDataStore.nonPersistent()
        let pages = [e1.portal!.webView, try await testPage("effects", in: ungated)]
        func write(_ name: String) async throws -> [String: [String]] {
            for page in pages { _ = try await ask(page, "await writeCookies(name); return 0;", ["name": name]) }
            return ["gated": await cookies(in: gated).map(\.name), "ungated": await cookies(in: ungated).map(\.name)]
        }
        let live = try await write("live")
        let isKilled = NetworkProcess.send(SIGKILL)
        try await Task.sleep(for: .milliseconds(300))
        // The next network process first hears from this gate.
        _ = try await open("E2", "effects")
        let later = try await write("later")

        // Without the deny the same page does store a cookie there, and this test finds it.
        await gated.httpCookieStore.setCookiePolicy(.allow)
        let allowed = try await write("allowed")
        for cookie in await cookies(in: gated) { await remove(cookie, from: "effects") }

        let hostView = try await loaded(hostPage, WKWebViewConfiguration())
        let host = try await ask(hostView, "document.cookie = 't39-host=' + run + '; Max-Age=600'; return document.cookie;", ["run": run])
        return ["live": live, "networkProcessKilled": isKilled, "later": later, "allowed": allowed, "hostPage": try host.value]
    }

    // MARK: IL19

    /// The page's document and how many messages it has sent.
    private func state(_ guest: Guest) async throws -> [String: Any] {
        guard let webView = guest.webView else { throw ScenarioFailure(detail: "\(guest.label) has no page") }
        return ["token": try await ask(webView, "return token;").value, "messages": guest.life.count]
    }

    /// Gives the guest a request that ends only with its Portal, and notes who is active at that moment.
    private func startEndless(_ guest: Guest) {
        let url = "moonpool://\(id(guest.app))/huge.txt"
        guard let webView = guest.webView else { return }
        guest.handler?.webView(webView, start: ScriptedTask(url) { [unowned self] call, _ in
            guard call.hasPrefix("fail") else { return }
            let active = guests.filter { $0.app == guest.app && $0.portal?.isActive == true }.map(\.label)
            note("\(guest.label) cleaned up, still active: \(active)")
        })
    }

    private func shared() async throws -> [String: Any] {
        let (one, two, three) = (host("one"), host("two"), host("three"))
        let a1 = try await open("A1", "a", in: one)
        // The host has not put A2 on the screen.
        let a2 = try await open("A2", "a", in: two, isShown: false)
        let b1 = try await open("B1", "b", in: one)
        let before = try await state(b1)
        [a1, a2].forEach(startEndless)
        await plant(breach, in: "a")

        // A4 already waits when A3 is refused.
        async let a3 = attempt("A3", "a", in: three, Fault(before: { question in
            if question == "records" { try? await Task.sleep(for: .milliseconds(300)) }
        }))
        try await wait("A3's check") { self.journal.suffix(2) == ["A3 deny", "A3 denied true"] }
        note("A4 asked for")
        async let a4 = attempt("A4", "a", in: one)
        _ = try await [a3, a4]
        try? await wait("release", seconds: 5) { a1.webView == nil && a2.webView == nil }
        let released = [a1, a2].map { $0.webView == nil }
        try await Task.sleep(for: .milliseconds(300))
        let after = try await state(b1)
        _ = try await open("B2", "b", in: three)
        let contents = try await contents("a")
        await remove(breach, from: "a")
        return ["pages": [a1.page, a2.page], "released": released, "b1": [before, after], "contents": contents]
    }

    // MARK: IL20

    private func policy() async throws -> [String: Any] {
        let one = host("one")
        let p1 = try await open("P1", "p", in: one)
        let held = p1.portal!.webView
        await store("p").httpCookieStore.setCookiePolicy(.allow)
        try await attempt("P2", "p", in: one)
        let kept = try await kept(held, of: p1)
        _ = try await open("P3", "p", in: one)

        let m1 = try await open("M1", "m", in: one)
        try await attempt("M2", "m", in: one, package: "p")
        return ["kept": kept, "m1IsActive": m1.portal?.isActive ?? NSNull()]
    }

    /// Every refusal of an existing binding, each time with a live Portal.
    private func binding() async throws -> [String: Any] {
        let app = id("r")
        func changed(_ change: @escaping (StoredBinding) throws -> StoredBinding?) -> PortalRegistry {
            PortalRegistry(records: ChangedRecords(change: { $0.id == app ? try change($0) : $0 }))
        }
        let registries = [
            changed { _ in nil },
            PortalRegistry(stores: NoStores()),
            changed { StoredBinding(id: $0.id, origin: $0.origin, store: UUID(), rule: $0.rule, stage: $0.stage, account: $0.account) },
            changed { _ in throw CocoaError(.fileReadCorruptFile) },
            changed { StoredBinding(id: $0.id, origin: $0.origin, store: $0.store, rule: "", stage: $0.stage, account: $0.account) },
        ]
        let one = host("one")
        for (number, registry) in registries.enumerated() {
            _ = try await open("R\(number)", "r", in: one)
            try await attempt("Q\(number)", "r", in: host("two", registry))
        }
        return [:]
    }

    // MARK: IL21

    /// How the page of `guest` ends when `end` runs: whether its WebView and handler are released, and its messages
    /// from then on, for at least 300 ms. It sends one every 20 ms, so a few may still be on their way.
    private func ending(_ guest: Guest, _ end: () -> Void) async throws -> [String: Any] {
        weak let handler = guest.handler
        guest.handler = nil
        let messages = guest.life.count
        end()
        try? await wait("release", seconds: 1) { guest.webView == nil && handler == nil }
        try await Task.sleep(for: .milliseconds(300))
        return [
            "webViewReleased": guest.webView == nil, "handlerReleased": handler == nil,
            "laterMessages": guest.life.count - messages,
        ]
    }

    /// What becomes of a page whose Portal has ended although the test still holds the WebView.
    private func kept(_ webView: WKWebView, of guest: Guest) async throws -> [String: Any] {
        try await wait("the blank document of \(guest.label)") { webView.url?.absoluteString == "about:blank" && !webView.isLoading }
        let messages = guest.life.count
        try await Task.sleep(for: .milliseconds(300))
        return ["laterMessages": guest.life.count - messages, "isShown": webView.window != nil, "canGoBack": webView.canGoBack]
    }

    private func closing() async throws -> [String: Any] {
        // The host still holds the Portal and still shows it.
        let z1 = try await open("Z1", "z")
        let portal = z1.portal!
        stage.view.layoutIfNeeded()
        let isFilled = !portal.bounds.isEmpty && portal.webView.frame == portal.bounds
        var closed = try await ending(z1) { portal.close() }
        closed["isFilled"] = isFilled
        closed["isActive"] = portal.isActive
        closed["isShown"] = portal.window != nil

        // A script that never returns.
        let z2 = try await open("Z2", "z")
        let process = (z2.webView?.value(forKey: "_webProcessIdentifier") as? NSNumber)?.int32Value ?? 0
        _ = try await z2.webView?.evaluateJavaScript("setTimeout(() => { for (;;) {} }, 0); 0")
        try await Task.sleep(for: .milliseconds(100))
        let messages = z2.life.count
        try await Task.sleep(for: .milliseconds(200))
        let isStuck = process > 0 && kill(process, 0) == 0 && z2.life.count == messages
        var stuck = try await ending(z2) { z2.portal?.close() }
        try? await wait("the web process to end", seconds: 5) { kill(process, 0) != 0 }
        stuck["isStuck"] = isStuck
        stuck["processEnded"] = kill(process, 0) != 0

        // The host releases the Portal without closing it.
        let z3 = try await open("Z3", "z")
        let released = try await ending(z3) {
            z3.portal?.removeFromSuperview()
            z3.portal = nil
        }

        // Something else holds the WebView of a Portal that is closed, and of one that is released.
        let z4 = try await open("Z4", "z"), z5 = try await open("Z5", "z")
        let held = [z4, z5].map { $0.portal!.webView }
        z4.portal?.close()
        z5.portal?.removeFromSuperview()
        z5.portal = nil
        let kept = [try await kept(held[0], of: z4), try await kept(held[1], of: z5)]

        // None of them is retired by a later refusal.
        await plant(breach, in: "z")
        try await attempt("Z6", "z")
        await remove(breach, from: "z")
        _ = try await open("Z7", "z")
        return ["closed": closed, "stuck": stuck, "released": released, "kept": kept]
    }

    // MARK: IL18

    private func unknown() async throws -> [String: Any] {
        try await attempt("V1", "ignored", Fault(ignoresDeny: true))
        _ = try await open("W1", "changing")
        try await attempt("W2", "changing", Fault(before: { [unowned self] question in
            if question == "cookies" { await store("changing").httpCookieStore.setCookiePolicy(.allow) }
        }))
        return [:]
    }

    /// The network process dies during a check: first at the first question about cookies, although the store
    /// holds one, then at the question about the policy of a live Portal.
    private func dying() async throws -> [String: Any] {
        func killed(_ label: String, at fatal: String, _ then: @escaping @MainActor (String) async -> Void = { _ in }) -> Fault {
            var isDone = false
            return Fault(before: { [unowned self] question in
                if question == fatal, !isDone {
                    isDone = true
                    note("\(label) network process killed \(NetworkProcess.send(SIGKILL))")
                }
                await then(question)
            })
        }
        try await open("N1", "dying").portal?.close()
        await plant(breach, in: "dying")
        // The cookie must outlive the process.
        try await Task.sleep(for: .milliseconds(500))
        // Another app passes its own check in the next process, before N2's ends.
        try await attempt("N2", "dying", killed("N2", at: "records") { [unowned self] question in
            if question == "same" { _ = try? await open("O1", "other") }
        })
        let contents = try await contents("dying")
        await remove(breach, from: "dying")

        _ = try await open("N3", "dying")
        try await attempt("N4", "dying", killed("N4", at: "denied"))
        _ = try await open("N5", "dying")
        return ["cookies": contents["cookies"]!, "records": contents["records"]!]
    }

    /// Two answers that take ten seconds only together. The last one comes after the refusal.
    private func silent() async throws -> [String: Any] {
        _ = try await open("S1", "silent")
        let start = ContinuousClock.now
        try await attempt("S2", "silent", Fault(before: { [unowned self] question in
            if question == "records" { try? await Task.sleep(for: .seconds(6)) }
            if question == "same" { try? await wait("the refusal") { self.journal.last == "S2 cookieCheckFailed" } }
        }))
        let seconds = (ContinuousClock.now - start) / .seconds(1)
        try await wait("the late answer") { self.journal.last == "S2 same true" }
        _ = try await open("S3", "silent")
        return ["seconds": Int(seconds)]
    }
}
