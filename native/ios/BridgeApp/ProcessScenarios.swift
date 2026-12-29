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

/// The gate's real questions, the last of which waits until the test lets it go.
@MainActor
private final class HeldCookies: StoreCookies {
    private let real: any StoreCookies
    private var held: CheckedContinuation<Void, Never>?
    var isHolding: Bool { held != nil }

    init(_ real: any StoreCookies) { self.real = real }

    func markProcess() async { await real.markProcess() }
    func deny() async { await real.deny() }
    func isDenied() async -> Bool { await real.isDenied() }
    func hasRecords() async -> Bool { await real.hasRecords() }
    func hasCookies() async -> Bool { await real.hasCookies() }

    func isSameProcess() async -> Bool {
        await withCheckedContinuation { held = $0 }
        return await real.isSameProcess()
    }

    func release() {
        held?.resume()
        held = nil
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
        _ app: String = appA, host: WatchedHost? = nil, holdsFirst: Bool = false,
        cookies: @escaping (any StoreCookies) -> any StoreCookies = { $0 }, links: ExternalLinks? = nil,
        onCloseRequested: CloseRequestHandler? = nil, whenTold: @escaping () -> Void = {}
    ) async throws -> Living {
        let host = host ?? WatchedHost()
        let told = Told()
        let web = PortalWeb(registry: registry, cookies: cookies, links: links, onRetire: { portal, refusal in
            defer { whenTold() }
            guard let living = told.living else { return }
            let seen: Section = ["refusal": "\(refusal)", "same": portal === living.bridged.portal, "calls": living.host.calls.count]
            told.list.append(living.state().merging(seen) { $1 })
        })
        var handler: CountingHandler!
        let bridged = try await BridgedPortals(engine: engine, web: web, storage: host).open(
            registration(app), for: .noAccounts, self.host, profile: host,
            handler: { loader in
                handler = CountingHandler(loader: loader)
                handler.holdsFirst = holdsFirst
                return handler
            },
            onCloseRequested: onCloseRequested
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
        let kept = WatchedHost(), meanwhile = WKWebView(frame: .zero)
        // The host begins to open the app again while it is told, and shows a page of its own right there.
        let first = try await living(host: kept, whenTold: {
            next = Task { try await self.living(host: kept) }
            self.stage.add(meanwhile)
            meanwhile.loadHTMLString("<!doctype html><title>Meanwhile</title>", baseURL: nil)
        })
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
        // The host starts some of these calls before the process ends, and none after the end of the Portal.
        kept.takeTime()
        // Of the requests some are being answered and others wait for their turn.
        first.handler.atRequest = (100, { [weak webView = first.handler.webView] in webView?.endProcess() })
        try await first.page.begin("""
            window.moonpool.connect().then(async (client) => {
              for (let n = 0; n < 200; n += 1) client.call('storage.set', { key: 'k' + n, value: n }).catch(() => {});
              await null;
              for (let n = 0; n < 200; n += 1) fetch('index.html?' + n).catch(() => {});
            });
            """)
        try await first.ended()
        try await settle()
        let calls = kept.calls.count, channel = first.bridged.observations().channel
        result["delivered"] = channel[.delivered] ?? 0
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
        result["host"] = [
            try await hostPage.evaluateJavaScript("document.title"), try await meanwhile.evaluateJavaScript("document.title"),
        ]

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
        for webView in [hostPage, meanwhile] { webView.removeFromSuperview() }

        let left = try await living()
        let webView = try left.page.webView
        webView.endProcess()
        try await left.ended()
        result["held"] = try await held(webView)
        left.close()
        return result
    }

    /// What becomes of a WebView whose Portal and process have ended, and which something else holds and even
    /// shows. WebKit would load a page again only once it is shown.
    private func held(_ webView: WKWebView) async throws -> Section {
        let wasShown = webView.window != nil
        stage.add(webView)
        for _ in 0..<3 { try await settle() }
        defer { webView.removeFromSuperview() }
        return ["process": webView.process > 0, "url": webView.url?.absoluteString ?? "none", "shown": wasShown]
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

        var told: [Section] = []
        let bare = try await PortalWeb(registry: registry, onRetire: { portal, refusal in
            told.append(["refusal": "\(refusal)", "active": portal.isActive, "shown": portal.subviews.count])
        }).open(registration(appA), for: .noAccounts)
        weak let webView = bare.webView
        stage.add(bare)
        _ = try await wait(for: "the page") { webView?.isLoading == true ? nil : true }
        webView?.endProcess()
        _ = try await wait(for: "the end of the Portal") { bare.isActive ? nil : true }
        try await settle()
        result["bare"] = ["told": told, "shown": bare.subviews.count, "webView": webView != nil]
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
        let hadOne = try closed.page.webView.endProcess()
        closed.close()
        try await settle()
        result["closed first"] = closed.report().merging(["hadProcess": hadOne]) { $1 }

        // The process ends once the Portal has closed. Only the test still has the WebView.
        let earlier = try await living()
        let kept = try earlier.page.webView
        earlier.close()
        try await settle()
        let hadAnother = kept.endProcess()
        result["closed before"] = earlier.state().merging([
            "told": earlier.report()["told"]!, "hadProcess": hadAnother, "held": try await held(kept),
        ]) { $1 }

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
        result["released"] = ["hadProcess": hadProcess, "held": try await held(webView), "told": isTold, "runtime": ended.phase.rawValue]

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

    /// IQ10: the process ends while the host still owes something: the answer about a link, the end that the page has
    /// asked for, or a second Portal of the app. None of it reaches the Portal that the host opens then.
    func owed() async throws -> Section {
        var answer: CheckedContinuation<Bool, Never>?
        var links = 0
        let linked = try await opened(links: { _, _ in
            links += 1
            return await withCheckedContinuation { answer = $0 }
        })
        try await linked.page.next()
        _ = try await linked.page.read("""
            (document.body.innerHTML = '<a href="https://other.example/" style="position: fixed; inset: 0">Away</a>', null)
            """)
        _ = try await wait(for: "the link", every: .milliseconds(300)) {
            if answer == nil { Finger.tap(try linked.page.webView) }
            return answer == nil ? nil : true
        }
        try linked.page.webView.endProcess()
        try await linked.ended()
        var next = try await living()
        answer?.resume(returning: false)
        try await settle()
        var result: Section = ["link": ["asked": links, "report": linked.report(), "next": try await next.alive()] as Section]
        for living in [linked, next] { living.close() }

        // The page is too busy to take the answers, so the host has not heard of the request yet.
        var requests = 0
        let leaving = try await opened(onCloseRequested: { _, _ in requests += 1 })
        try await leaving.page.next()
        _ = try await leaving.connect()
        try await leaving.page.begin("""
            window.moonpool.connect().then(async (client) => {
              client.call('portal.ping'); client.call('portal.close');
              await null;
              while (true) {}
            });
            """)
        _ = try await wait(for: "the request to close") { leaving.bridged.observations().runtime.closeRequests == 1 ? true : nil }
        leaving.handler.webView?.endProcess()
        try await leaving.ended()
        next = try await opened(onCloseRequested: { _, _ in requests += 1 })
        try await next.page.next()
        // The library would tell the host after a second at the most.
        try await Task.sleep(for: .seconds(1.2))
        result["close"] = [
            "heard": requests, "late": leaving.bridged.observations().lateCloseRequests, "report": leaving.report(),
            "next": try await next.alive(),
        ] as Section
        for living in [leaving, next] { living.close() }

        // The gate has asked all but its last question for another Portal of the app.
        let shown = try await living()
        var cookies: HeldCookies?
        let opening = Task {
            try await self.opened(cookies: { real in
                let held = HeldCookies(real)
                cookies = held
                return held
            })
        }
        _ = try await wait(for: "the last question") { cookies?.isHolding == true ? true : nil }
        try shown.page.webView.endProcess()
        try await shown.ended()
        cookies?.release()
        next = try await opening.value
        try await next.page.next()
        result["opening"] = ["report": shown.report(), "next": try await next.alive()] as Section
        for living in [shown, next] { living.close() }
        return result
    }

    /// IQ11: WebKit's GPU process, which draws for all pages of the host app, ends three times within half a minute.
    /// WebKit then ends the processes of all pages, whichever page was to blame.
    func graphics() async throws -> Section {
        let first = try await living(), other = try await living(appB)
        var rounds: [Section] = []
        for _ in 0..<3 {
            // The page needs the process, and so starts another one.
            let paints = try await first.page.read("Boolean(document.createElement('canvas').getContext('webgl'))")
            let process = try first.page.webView
            let id: Int32 = try await wait(for: "the GPU process") {
                let id = processID("_gpuProcessIdentifier", of: process)
                return id > 0 ? id : nil
            }
            rounds.append(["paints": paints, "active": [first.isActive, other.isActive], "ended": end(id)])
            try await settle()
        }
        for living in [first, other] { try await living.ended() }
        try await settle()
        var result: Section = ["rounds": rounds, "first": first.report(), "other": other.report()]
        let next = try await living(), nextOther = try await living(appB)
        result["next"] = [
            "first": try await next.alive(), "other": try await nextOther.alive(),
            "paints": try await next.page.read("Boolean(document.createElement('canvas').getContext('webgl'))"),
        ] as Section
        for living in [first, other, next, nextOther] { living.close() }
        return result
    }

    /// Asks the run script to open another app, or this one again. An app cannot do that by itself.
    private func go(_ way: String, _ state: UIApplication.State) async throws {
        try Data().write(to: .documentsDirectory.appending(path: "t47-\(way)"), options: .atomic)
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

    /// IQ08: the system suspends the host app in the background, and then ends the process of a page.
    func suspended() async throws -> Section {
        let portal = try await living(), lost = try await living(appB)
        for living in [portal, lost] { _ = try await living.connect() }
        let watch = Task {
            var last = ContinuousClock.now, longest = Duration.zero
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(50))
                longest = max(longest, last.duration(to: .now))
                last = .now
            }
            return longest / .seconds(1)
        }
        // The run script ends this process while the app is suspended, and then opens the app again.
        let process = try lost.page.webView.process
        try Data("\(process)".utf8).write(to: .documentsDirectory.appending(path: "t47-suspend"), options: .atomic)
        for state in [UIApplication.State.background, .active] {
            _ = try await wait(for: "the app to go and return", seconds: 40) { UIApplication.shared.applicationState == state ? true : nil }
        }
        try await lost.ended()
        try await settle()
        watch.cancel()
        var result: Section = ["secondsWithoutRunning": await watch.value, "lost": lost.report()]
        let next = try await living(appB)
        result["portal"] = try await portal.alive()
        result["next"] = try await next.alive()
        for living in [portal, lost, next] { living.close() }
        return result
    }
}
