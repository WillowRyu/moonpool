import Foundation
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import UIKit
import WebKit

private let appA = "com.example.provider.a"
private let appB = "com.example.provider.b"
private let initialize = "return (await window.moonpool.connect()).initialize()"
private let ping = "return (await window.moonpool.connect()).call('portal.ping')"
private let readKept = "return (await window.moonpool.connect()).call('storage.get', { key: 'kept' })"

/// Page code: writes down whether the page is seen, what its host says of that, and how often its timer runs.
private let listen = """
    window.seen = [document.visibilityState];
    window.beats = 0;
    setInterval(() => { window.beats += 1 }, 50);
    document.addEventListener('visibilitychange', () => { window.seen.push(document.visibilityState) });
    const client = await window.moonpool.connect();
    client.onNotification(({ method, params }) => { window.seen.push(`${method} ${params.state}`) });
    return client.initialize();
    """

/// WebKit has no public name for its processes.
private func processID(_ name: String, of object: NSObject) -> Int32 { (object.value(forKey: name) as? NSNumber)?.int32Value ?? 0 }

/// Ends a process of WebKit as the system does when it needs the memory. Returns false if there is none.
private func end(_ process: Int32) -> Bool { process > 0 && kill(process, SIGKILL) == 0 }

private extension WKWebView {
    /// The process that runs its page, or 0.
    var process: Int32 { processID("_webProcessIdentifier", of: self) }

    @discardableResult
    func endProcess() -> Bool { end(process) }
}

/// The library's handler with the test script. It counts what WebKit asks for and what it takes back.
@MainActor
private final class CountingHandler: PortalSchemeHandler {
    private(set) var started = 0
    private(set) var stopped = 0
    private(set) weak var webView: WKWebView?

    /// Whether the first document gets no answer.
    var holdsFirst = false

    /// Runs once so many requests have come, before the last of them is passed on.
    var atRequest: (number: Int, action: () -> Void)?

    override func webView(_ webView: WKWebView, start urlSchemeTask: any WKURLSchemeTask) {
        started += 1
        if started == 1 {
            self.webView = webView
            hook(webView, "t41-hook.js")
            if holdsFirst { return }
        }
        if let atRequest, atRequest.number == started { atRequest.action() }
        super.webView(webView, start: urlSchemeTask)
    }

    override func webView(_ webView: WKWebView, stop urlSchemeTask: any WKURLSchemeTask) {
        stopped += 1
        super.webView(webView, stop: urlSchemeTask)
    }
}

/// T47: WebKit's processes end or hang under a Portal, and Portals that nobody sees.
@MainActor
final class ProcessScenarios: PortalScenarios {
    init(stage: StageController, engine: MoonpoolHostEngine) {
        super.init(stage: stage, engine: engine, host: .bridge(granting: ["profile", "storage"]))
    }

    /// What the host of one Portal was told, and how the Portal was then.
    @MainActor
    private final class Told {
        var list: [Section] = []
        weak var living: Living?
    }

    /// One bridged Portal with everything that its host can see of it.
    @MainActor
    private final class Living {
        let bridged: BridgedPortal
        let host: WatchedHost
        let handler: CountingHandler
        private let told: Told

        /// Nil once the Portal has ended, or the test would keep the WebView.
        private var shown: Page?

        init(_ bridged: BridgedPortal, _ host: WatchedHost, _ handler: CountingHandler, _ told: Told) {
            self.bridged = bridged
            self.host = host
            self.handler = handler
            self.told = told
            shown = Page(bridged.portal)
            told.living = self
        }

        var isActive: Bool { bridged.portal.isActive }

        var page: Page {
            get throws {
                guard let shown else { throw ScenarioFailure(detail: "the Portal has ended") }
                return shown
            }
        }

        func state() -> Section {
            ["active": isActive, "shown": bridged.portal.subviews.count, "runtime": bridged.observations().phase.rawValue]
        }

        func report() -> Section {
            if !isActive { shown = nil }
            return state().merging(["told": told.list, "webView": handler.webView != nil]) { $1 }
        }

        func ended() async throws { _ = try await wait(for: "the end of the Portal") { isActive ? nil : true } }

        func connect() async throws -> Section { try await page.run(initialize) }

        /// Whether its page can use its host, and how many documents there have been.
        func alive() async throws -> Section {
            let channel = bridged.observations().channel
            return report().merging([
                "page": try await page.describe(), "session": try await connect(), "ping": try await page.run(ping),
                "documents": channel[.admitted] ?? 0,
            ]) { $1 }
        }

        /// Starts a call whose provider answers when the test says so.
        func hold() async throws -> String {
            let before = host.calls.count
            host.hold()
            let name = try await page.start(readKept)
            try await host.awaitCalls(before + 1)
            return name
        }

        /// Whether the page answers within a second. One that hangs does not, and an open question of a
        /// `Page` would keep its WebView.
        func answers() async throws -> Bool {
            var hasAnswered = false
            ask { hasAnswered = true }
            return (try? await wait(for: "the page", seconds: 1) { hasAnswered ? true : nil }) ?? false
        }

        private func ask(_ then: @escaping () -> Void) {
            handler.webView?.evaluateJavaScript("0") { _, _ in then() }
        }

        func close() {
            bridged.close()
            bridged.portal.removeFromSuperview()
        }
    }

    /// Opens `app` and shows it. `whenTold` is what the host does when it hears of the Portal's end.
    private func opened(
        _ app: String = appA, host: WatchedHost? = nil, holdsFirst: Bool = false, whenTold: @escaping () -> Void = {}
    ) async throws -> Living {
        let host = host ?? WatchedHost()
        let told = Told()
        let web = PortalWeb(registry: registry, onRetire: { portal, refusal in
            defer { whenTold() }
            guard let living = told.living else { return }
            let seen: Section = ["refusal": "\(refusal)", "same": portal === living.bridged.portal, "calls": living.host.calls.count]
            told.list.append(living.state().merging(seen) { $1 })
        })
        var handler: CountingHandler!
        let bridged = try await BridgedPortals(engine: engine, web: web).open(
            registration(app), self.host, providers: host.providers,
            handler: { loader in
                handler = CountingHandler(loader: loader)
                handler.holdsFirst = holdsFirst
                return handler
            }
        )
        stage.add(bridged.portal)
        return Living(bridged, host, handler, told)
    }

    /// The same with its first document.
    private func living(
        _ app: String = appA, host: WatchedHost? = nil, whenTold: @escaping () -> Void = {}
    ) async throws -> Living {
        let living = try await opened(app, host: host, whenTold: whenTold)
        try await living.page.next()
        return living
    }

    /// IQ02, IQ03: the process of one Portal ends with calls, answers and requests under way.
    func lost() async throws -> Section {
        let hostPage = WKWebView(frame: .zero)
        stage.add(hostPage)
        hostPage.loadHTMLString("<!doctype html><title>Host</title>", baseURL: nil)
        var next: Task<Living, any Error>?
        let kept = WatchedHost()
        // The host opens the app again while it is told.
        let first = try await living(host: kept, whenTold: { next = Task { try await self.living(host: kept) } })
        let second = try await living(), other = try await living(appB)
        var result: Section = [:]
        result["processes"] = Set([first, second, other].compactMap { $0.handler.webView?.process } + [hostPage.process]).count
        result["kept"] = try await first.page.run("""
            localStorage.setItem('kept', 'by the page');
            const client = await window.moonpool.connect(); await client.initialize();
            return client.call('storage.set', { key: 'kept', value: 1 });
            """)
        _ = try await second.connect()
        _ = try await other.connect()
        let pending = try await second.hold()
        _ = try await first.hold()
        // The host may start some of these calls before the process ends, and none after the end of the Portal.
        // Of the requests some are being answered and others wait for their turn.
        first.handler.atRequest = (100, { [weak webView = first.handler.webView] in webView?.endProcess() })
        try await first.page.begin("""
            window.moonpool.connect().then((client) => {
              for (let n = 0; n < 200; n += 1) client.call('storage.set', { key: 'k' + n, value: n }).catch(() => {});
              for (let n = 0; n < 200; n += 1) fetch('index.html?' + n).catch(() => {});
            });
            """)
        try await first.ended()
        try await settle()
        let calls = kept.calls.count, channel = first.bridged.observations().channel
        kept.release()
        second.host.release()
        // Nothing opens an ended Portal, and it tells its host nothing more.
        first.bridged.notifyLifecycle(.paused)
        first.bridged.portal.fail(.hostRuntimeFailed)
        for _ in 0..<2 { first.bridged.close() }
        try await settle()
        result["first"] = first.report()
        result["calls"] = [calls, kept.calls.count]
        result["takenBack"] = first.handler.stopped
        result["sentLater"] = first.bridged.observations().channel != channel
        result["context"] = try await observe(first.bridged)["context"]!
        result["answer"] = try await wait(for: "the answer") { try await second.page.outcome(pending) }
        result["second"] = try await second.alive()
        result["other"] = try await other.alive()
        result["host"] = try await hostPage.evaluateJavaScript("document.title")

        guard let again = try await next?.value else { throw ScenarioFailure(detail: "the host was not told") }
        result["next"] = [
            "log": try await again.page.log(0), "early": try await again.page.run("""
                return (await window.moonpool.connect()).call('profile.get')
                """),
            "alive": try await again.alive(), "kept": try await again.page.run(readKept),
            "keptByPage": try await again.page.read("localStorage.getItem('kept')"),
            "newRuntime": runtime(of: again.bridged) !== runtime(of: first.bridged),
        ]
        for portal in [again, first, second, other] { portal.close() }
        hostPage.removeFromSuperview()

        // Something else holds the WebView. WebKit must not start another process for it.
        let left = try await living()
        let webView = try left.page.webView
        webView.endProcess()
        try await left.ended()
        for _ in 0..<3 { try await settle() }
        result["held"] = ["process": webView.process > 0, "url": webView.url?.absoluteString ?? "none", "shown": webView.window != nil]
        left.close()
        return result
    }

    /// IQ04: a process that ends before the first document, and under a Portal without a bridge.
    func moments() async throws -> Section {
        let starting = try await opened(holdsFirst: true)
        _ = try await wait(for: "the first request") { starting.handler.started == 1 ? true : nil }
        let ended = starting.handler.webView?.endProcess()
        try await starting.ended()
        try await settle()
        var result: Section = ["starting": starting.report().merging([
            "ended": ended ?? false, "documents": starting.bridged.observations().channel[.admitted] ?? 0,
            "requests": [starting.handler.started, starting.handler.stopped],
        ]) { $1 }]
        starting.close()

        var told: [String] = []
        let bare = try await PortalWeb(registry: registry, onRetire: { told.append("\($1)") }).open(registration(appA))
        stage.add(bare)
        _ = try await wait(for: "the page") { bare.webView.isLoading ? nil : true }
        bare.webView.endProcess()
        _ = try await wait(for: "the end of the Portal") { bare.isActive ? nil : true }
        try await settle()
        result["bare"] = ["told": told, "shown": bare.subviews.count]
        bare.removeFromSuperview()

        let next = try await living()
        result["next"] = try await next.alive()
        next.close()
        return result
    }

    /// IQ05: Portals that end more than once, and that end while the host is told of an end.
    func closing() async throws -> Section {
        var result: Section = [:]

        // The process is gone, and WebKit has not said so yet.
        let closed = try await living()
        try closed.page.webView.endProcess()
        closed.close()
        try await settle()
        result["closed first"] = closed.report()

        // The host has let go of the Portal, and only the test still has the WebView when its process ends.
        var isTold = false
        var released: Living? = try await living(whenTold: { isTold = true })
        let ended = runtime(of: released!.bridged), webView = try released!.page.webView
        weak let portal = released?.bridged.portal
        released?.bridged.portal.removeFromSuperview()
        released = nil
        _ = try await wait(for: "the release of the Portal") { portal == nil && webView.window == nil ? true : nil }
        try await settle()
        let hadProcess = webView.endProcess()
        try await settle()
        result["released"] = [
            "told": isTold, "hadProcess": hadProcess, "process": webView.process > 0, "runtime": ended.phase.rawValue,
        ]

        // The host closes everything of the app while it is told.
        var all: [Living] = []
        let closeAll = {
            for living in all { living.bridged.close() }
            all.first?.bridged.portal.fail(.hostRuntimeFailed)
        }
        all = [try await living(whenTold: closeAll), try await living(whenTold: closeAll)]
        try all[0].page.webView.endProcess()
        try await all[0].ended()
        try await settle()
        result["closes all"] = all.map { $0.report() }
        for living in all { living.close() }

        // Both are gone at once, so the host has closed the second before it can be told of that one.
        all = [try await living(whenTold: closeAll), try await living(whenTold: closeAll)]
        for living in all { try living.page.webView.endProcess() }
        for living in all { try await living.ended() }
        try await settle()
        result["both at once"] = all.map { $0.report() }
        for living in all { living.close() }

        // An app that fails again and again, and a host that opens it each time.
        var rounds: [Section] = []
        var current = try await living()
        for round in 0..<5 {
            let session = try await current.connect()
            try current.page.webView.endProcess()
            try await current.ended()
            let next = try await living()
            rounds.append(["round": round, "session": session, "report": current.report(),
                           "newRuntime": runtime(of: next.bridged) !== runtime(of: current.bridged)])
            current.close()
            current = next
        }
        result["again and again"] = ["rounds": rounds, "last": try await current.alive()] as Section
        current.close()
        return result
    }

    /// IQ06: a page that never comes back. Its Portal closes, and the app opens again.
    func hung() async throws -> Section {
        let sibling = try await living(), other = try await living(appB), stuck = try await living()
        _ = try await stuck.connect()
        let process = try stuck.page.webView.process
        try await stuck.page.begin("while (true) {}")
        try await settle()
        var result: Section = ["answers": try await stuck.answers(), "sibling": try await sibling.alive()]
        result["open"] = stuck.state()
        stuck.close()
        let next = try await living()
        result["next"] = try await next.alive()
        result["other"] = try await other.alive()
        result["closed"] = stuck.report()
        // What WebKit does with the page then differs between versions (docs/ios-ended-page-verification.md).
        result["processEnded"] = (try? await wait(for: "the process to end", seconds: 5) { kill(process, 0) == 0 ? nil : true }) ?? false
        for living in [sibling, other, next] { living.close() }
        return result
    }

    /// IQ07: the host takes one Portal off the screen and shows it again.
    func hidden() async throws -> Section {
        let portal = try await living(), neighbour = try await living()
        for living in [portal, neighbour] { _ = try await living.page.run(listen) }
        let page = try portal.page
        let held = try await portal.hold()
        portal.bridged.notifyLifecycle(.paused)
        // UIKit does the same when another view controller covers the whole screen.
        portal.bridged.portal.removeFromSuperview()
        try await settle()
        var result: Section = ["pending": try await page.outcome(held) ?? NSNull()]
        let before = try await page.read("window.beats") as! Int
        try await Task.sleep(for: .seconds(3))
        result["beats"] = (try await page.read("window.beats") as! Int) - before
        portal.host.release()
        result["answer"] = try await wait(for: "the held answer") { try await page.outcome(held) }
        result["hidden"] = try await portal.alive()
        result["told"] = try await page.read("window.seen")
        // A document that starts while its Portal is hidden is hidden too.
        try await page.leave("location.reload()")
        _ = try await page.run(listen)
        result["reloaded"] = try await page.read("document.visibilityState")
        stage.add(portal.bridged.portal)
        portal.bridged.notifyLifecycle(.resumed)
        try await settle()
        result["seen"] = try await page.read("window.seen")
        result["shown"] = try await portal.alive()
        result["neighbour"] = try await neighbour.alive().merging(["seen": try await neighbour.page.read("window.seen")]) { $1 }
        // WebKit takes a view that is only hidden in its window for one that is seen.
        portal.bridged.portal.isHidden = true
        try await settle()
        result["onlyHidden"] = try await page.read("document.visibilityState")
        for living in [portal, neighbour] { living.close() }
        return result
    }

    /// IQ09: WebKit's network process ends, which all Portals share. No Portal ends with it.
    func network() async throws -> Section {
        let portal = try await living(), other = try await living(appB)
        for living in [portal, other] { _ = try await living.connect() }
        _ = try await portal.page.read("(localStorage.setItem('network', 'before'), null)")
        let held = try await portal.hold()
        // WebKit writes the page's storage down after half a second. What is newer is lost here.
        try await Task.sleep(for: .seconds(1))
        let ended = end(processID("_networkProcessIdentifier", of: WKWebsiteDataStore.default()))
        try await settle()
        portal.host.release()
        var result: Section = ["ended": ended, "answer": try await wait(for: "the held answer") { try await portal.page.outcome(held) }]
        result["portal"] = try await portal.alive()
        result["other"] = try await other.alive()
        try await portal.page.leave("location.reload()")
        result["reloaded"] = try await portal.alive()
        let next = try await living()
        result["next"] = try await next.alive()
        result["kept"] = try await next.page.read("localStorage.getItem('network')")
        for living in [portal, other, next] { living.close() }
        return result
    }

    /// Asks the run script to open another app, or this one again. An app cannot do that by itself.
    private func go(_ way: String, _ state: UIApplication.State) async throws {
        try Data().write(to: .documentsDirectory.appending(path: "t47-\(way)"))
        _ = try await wait(for: "the app to \(way)", seconds: 15) { UIApplication.shared.applicationState == state ? true : nil }
        try await settle()
    }

    /// IQ08: the user leaves the host app and comes back. Meanwhile the process of one Portal ends.
    func background() async throws -> Section {
        let portal = try await living(), lost = try await living(appB)
        let page = try portal.page
        _ = try await page.run(listen)
        _ = try await lost.connect()
        let held = try await portal.hold()
        // Without it the system would suspend this app.
        let task = UIApplication.shared.beginBackgroundTask()
        defer { UIApplication.shared.endBackgroundTask(task) }
        try await go("leave", .background)
        var result: Section = ["away": try await page.read("document.visibilityState")]
        portal.host.release()
        result["answer"] = try await wait(for: "the held answer") { try await page.outcome(held) }
        try lost.page.webView.endProcess()
        try await lost.ended()
        try await settle()
        result["lost"] = lost.report()
        let next = try await living(appB)
        result["nextAway"] = try await next.alive()
        try await go("return", .active)
        result["seen"] = try await page.read("window.seen")
        result["back"] = try await portal.alive()
        result["next"] = try await next.alive()
        result["nextShown"] = try await next.page.read("document.visibilityState")
        for living in [portal, lost, next] { living.close() }
        return result
    }
}
