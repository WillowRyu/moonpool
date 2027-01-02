import Foundation
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import Network
import UIKit
import WebKit

private let appA = "com.example.bridge.a"
private let appB = "com.example.bridge.b"
private let provider = "com.example.provider.a"
private let initialize = "return (await window.moonpool.connect()).initialize()"
private let ping = "return (await window.moonpool.connect()).call('portal.ping')"

/// The way a page tries, as `t45-ways.json` lists it.
private struct Way: Decodable {
    let name: String
    let code: String
    let tap: Bool?
}

/// The library's handler, with the test scripts and a list of what the page asked for.
@MainActor
private final class LoggedHandler: PortalSchemeHandler {
    struct Request {
        let url: String
        let method: String
        let isMain: Bool

        var report: [String] { [method, url, isMain ? "main" : "other"] }
    }

    private(set) var requests: [Request] = []

    override func webView(_ webView: WKWebView, start urlSchemeTask: any WKURLSchemeTask) {
        if requests.isEmpty { hook(webView, "t41-hook.js", "t45-page.js") }
        let request = urlSchemeTask.request
        requests.append(Request(
            url: request.url?.absoluteString ?? "", method: request.httpMethod ?? "",
            isMain: request.url == request.mainDocumentURL
        ))
        super.webView(webView, start: urlSchemeTask)
    }
}

/// The other site. It runs in this app and knows who asked it for what: WebKit does not tell the
/// app of requests with `http`.
@MainActor
private final class OtherSite {
    private let listener = try! NWListener(using: .tcp)
    private(set) var requests: [String] = []
    private var visitors = 0

    func start() async throws {
        guard listener.stateUpdateHandler == nil else { return }
        listener.stateUpdateHandler = { _ in }
        listener.newConnectionHandler = { [weak self] connection in
            MainActor.assumeIsolated { self?.answer(connection) }
        }
        listener.start(queue: .main)
        _ = try await wait(for: "the other site") { listener.port.flatMap { $0 == 0 ? nil : $0 } }
    }

    /// An address that nobody else has, and that is not the beginning of another.
    func away() -> String {
        visitors += 1
        return "http://127.0.0.1:\(listener.port!.rawValue)/away/\(1000 + visitors)"
    }

    private func answer(_ connection: NWConnection) {
        connection.start(queue: .main)
        connection.receive(minimumIncompleteLength: 1, maximumLength: 1 << 16) { [weak self] data, _, _, _ in
            let line = String(decoding: data ?? Data(), as: UTF8.self).prefix { $0 != "\r\n" }
            MainActor.assumeIsolated { if !line.isEmpty { self?.requests.append(String(line)) } }
            let page = "HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 1\r\nConnection: close\r\n\r\nx"
            connection.send(content: Data(page.utf8), completion: .contentProcessed { _ in connection.cancel() })
        }
    }
}

/// A request for a page of the package that the loader refuses, as a page could make it with `fetch`.
@MainActor
private final class RefusedRequest: NSObject, @MainActor WKURLSchemeTask {
    let request: URLRequest
    private(set) var isAnswered = false

    init(_ url: URL) {
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.mainDocumentURL = url
        self.request = request
    }

    func didReceive(_ response: URLResponse) { isAnswered = true }
    func didReceive(_ data: Data) {}
    func didFinish() {}
    func didFailWithError(_ error: any Error) {}
}

/// Passes WebKit's questions on to the library's guard, and does something right after one, or
/// answers it itself.
@MainActor
private final class Between: NSObject, WKNavigationDelegate {
    private let guardian: any WKNavigationDelegate
    private let after: () -> Void
    private let allowsAll: Bool
    private let beforeResponse: () async throws -> Void

    init(
        _ webView: WKWebView, allowsAll: Bool = false, beforeResponse: @escaping () async throws -> Void = {},
        after: @escaping () -> Void = {}
    ) {
        guardian = webView.navigationDelegate!
        self.allowsAll = allowsAll
        self.beforeResponse = beforeResponse
        self.after = after
        super.init()
        webView.navigationDelegate = self
    }

    func webView(
        _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
        decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void
    ) {
        guard !allowsAll else { return decisionHandler(.allow) }
        guardian.webView?(webView, decidePolicyFor: action, decisionHandler: decisionHandler)
        after()
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        guardian.webView?(webView, didStartProvisionalNavigation: navigation)
    }

    func webView(
        _ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
        decisionHandler: @escaping @MainActor (WKNavigationResponsePolicy) -> Void
    ) {
        Task {
            try? await beforeResponse()
            guardian.webView?(webView, decidePolicyFor: response, decisionHandler: decisionHandler)
        }
    }

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        guardian.webView?(webView, didCommit: navigation)
    }
}

/// T45: mini apps that try to leave, links that the host opens elsewhere, mini apps that ask to be
/// closed, and new stores.
@MainActor
final class NavigationScenarios: PortalScenarios {
    let groups = ["moves", "leaves", "addresses", "embeds", "stays"]
    private let ways = try! JSONDecoder().decode([String: [Way]].self, from: Data(file("t45-ways.json").utf8))
    private let site = OtherSite()

    init(stage: StageController, engine: MoonpoolHostEngine) {
        super.init(stage: stage, engine: engine, host: .bridge(granting: ["profile", "storage"]))
    }

    /// What a host does with a link, and what it was asked.
    @MainActor
    private final class Policy {
        private let answer: () async -> Bool
        private(set) var calls: [Section] = []
        weak var watched: Watched?

        init(_ answer: @escaping () async -> Bool = { true }) { self.answer = answer }

        var handler: ExternalLinks { { portal, url in await self.open(portal, url) } }

        private func open(_ portal: Portal, _ url: URL) async -> Bool {
            calls.append([
                "url": url.absoluteString, "same": portal === watched?.bridged.portal, "active": portal.isActive,
                // The library calls from a task of its own, not out of WebKit's question.
                "asked": Thread.callStackSymbols.contains { $0.contains("decidePolicy") },
            ])
            return await answer()
        }
    }

    /// What a host does with a request to close, and which it got.
    @MainActor
    private final class Asked {
        private let then: (Portal) -> Void
        private(set) var requests: [Section] = []

        /// When each came, as `Date.now()` has it in a page.
        private(set) var times: [Double] = []
        weak var watched: Watched?

        init(_ then: @escaping (Portal) -> Void = { _ in }) { self.then = then }

        var handler: CloseRequestHandler { { portal, reason in self.requested(portal, reason) } }

        private func requested(_ portal: Portal, _ reason: String?) {
            requests.append([
                "reason": reason.map { $0.count > 1000 ? "\($0.count) letters" : $0 } ?? NSNull(),
                "same": portal === watched?.bridged.portal, "sent": watched?.bridged.observations().channel[.sent] ?? 0,
            ])
            times.append(Date.now.timeIntervalSince1970 * 1000)
            then(portal)
        }
    }

    /// One bridged Portal with everything that its host can see of it.
    @MainActor
    private final class Watched {
        let bridged: BridgedPortal
        let handler: LoggedHandler
        private(set) var page: Page!
        let away: String
        private let site: OtherSite
        private let told: Told
        private weak var webView: WKWebView?

        @MainActor
        final class Told {
            var list: [Section] = []
            weak var watched: Watched?
        }

        init(_ bridged: BridgedPortal, _ handler: LoggedHandler, _ site: OtherSite, _ told: Told) {
            self.bridged = bridged
            self.handler = handler
            self.site = site
            away = site.away()
            self.told = told
            page = Page(bridged.portal)
            webView = page.webView
            told.watched = self
        }

        var isActive: Bool { bridged.portal.isActive }

        func state() -> Section {
            ["active": isActive, "shown": bridged.portal.subviews.count, "runtime": bridged.observations().phase.rawValue]
        }

        /// How the Portal is, what its host was told, and what the page asked for elsewhere. An ended
        /// Portal keeps no WebView.
        func report() -> Section {
            if !isActive { page = nil }
            let path = URL(string: away)!.path()
            let elsewhere = handler.requests.map(\.report).filter { !$0[1].hasPrefix(bridged.portal.identity.origin + "/") }
            return state().merging([
                "told": told.list, "webView": webView != nil, "away": away,
                "elsewhere": elsewhere + site.requests.filter { $0.contains(path) }.map { [$0] },
            ]) { $1 }
        }

        /// Whether the document that is shown can still use its host, and how many there have been.
        func alive() async throws -> Section {
            let seen: Section = [
                "page": try await page.describe(), "session": try await page.run(initialize), "ping": try await page.run(ping),
                "channel": counts(),
            ]
            return report().merging(seen) { $1 }
        }

        func counts() -> [String: Int] {
            Dictionary(uniqueKeysWithValues: bridged.observations().channel.map { ($0.key.rawValue, $0.value) })
        }

        /// Runs `code` as the page's own task, or as its reaction to a tap of the user.
        func take(_ code: String, tap: Bool = false) async throws {
            let code = String(decoding: try JSONEncoder().encode(filled(code)), as: UTF8.self)
            guard tap else {
                _ = try await page.read("(__t45.next = \(code), null)")
                return
            }
            _ = try await page.read("(__t45.onTap(\(code)), null)")
            _ = try await wait(for: "a tap that the page has heard", every: .milliseconds(300)) {
                guard isActive else { return true }
                Finger.tap(page.webView)
                try await Task.sleep(for: .milliseconds(200))
                guard isActive else { return true }
                // Another document may be there by now, or none that answers.
                return (try? await page.read("window.__t45?.awaitsTap === true")) as? Bool == true ? nil : true
            }
        }

        private func filled(_ code: String) -> String {
            code.replacing("{away}", with: away).replacing("{host}", with: appA).replacing("{other}", with: appB)
        }

        func ended(_ what: String) async throws {
            _ = try await wait(for: "the end of the Portal: \(what)") { isActive ? nil : true }
        }

        func close() {
            bridged.close()
            bridged.portal.removeFromSuperview()
        }
    }

    private func watched(
        _ app: String = appA, links: Policy? = nil, providers: Providers = Providers(), asked: Asked? = nil,
        whenTold: @escaping () -> Any = { NSNull() }
    ) async throws -> Watched {
        try await site.start()
        let told = Watched.Told()
        let web = PortalWeb(registry: registry, links: links?.handler, onRetire: { portal, refusal in
            guard let watched = told.watched else { return }
            let seen: Section = ["refusal": "\(refusal)", "same": portal === watched.bridged.portal, "seen": whenTold()]
            told.list.append(watched.state().merging(seen) { $1 })
        })
        var handler: LoggedHandler!
        let bridged = try await BridgedPortals(engine: engine, web: web, storage: providers.storage).open(
            registration(app), for: .noAccounts, host, profile: providers.profile,
            handler: { loader in
                handler = LoggedHandler(loader: loader)
                return handler
            },
            onCloseRequested: asked?.handler
        )
        stage.add(bridged.portal)
        let watched = Watched(bridged, handler, site, told)
        links?.watched = watched
        asked?.watched = watched
        try await watched.page.next()
        return watched
    }

    /// Takes every way of `group` in a Portal of its own, next to another Portal of the same app and one of
    /// another. Four run at once, except those with a tap.
    func each(_ group: String) async throws -> Section {
        let sameApp = try await watched(), otherApp = try await watched(appB)
        for bystander in [sameApp, otherApp] { _ = try await bystander.page.run(initialize) }
        var results: Section = [:], failures: [String] = []
        func take(_ way: Way) async {
            do {
                let portal = try await watched()
                var result = try await outcome(of: way, group, in: portal)
                result["bystanders"] = sameApp.isActive && otherApp.isActive
                results[way.name] = result
                portal.close()
            } catch {
                failures.append("\(way.name): \(error)")
            }
        }
        var together = ways[group]!.filter { $0.tap != true }[...]
        let lanes = (0..<4).map { _ in
            Task { while let way = together.popFirst() { await take(way) } }
        }
        for lane in lanes { await lane.value }
        for way in ways[group]! where way.tap == true { await take(way) }
        guard failures.isEmpty else { throw ScenarioFailure(detail: failures.joined(separator: "; ")) }
        var bystanders: Section = [:]
        for (name, bystander) in [("sameApp", sameApp), ("otherApp", otherApp)] {
            bystanders[name] = try await bystander.alive()
            bystander.close()
        }
        return ["ways": results, "bystanders": bystanders]
    }

    private func outcome(of way: Way, _ group: String, in portal: Watched) async throws -> Section {
        switch group {
        case "moves":
            // IN01: pages of the package replace each other.
            _ = try await portal.page.run(initialize)
            try await portal.take(way.code, tap: way.tap ?? false)
            try await portal.page.next()
            let log = try await portal.page.log(0)
            let early = try await portal.page.run("return (await window.moonpool.connect()).call('profile.get')")
            return try await portal.alive().merging(["log": log, "early": early]) { $1 }
        case "stays":
            // IN04: ways that stay in the document, or that WebKit itself refuses.
            let before = try await portal.page.describe(), shown = try await portal.page.read("__t41.shown")
            try await portal.take(way.code, tap: way.tap ?? false)
            try await settle()
            try await settle()
            // The code ran to its end, and its frames asked for these pages of the package.
            let pages = portal.handler.requests.filter { !$0.isMain }.map(\.url).filter { $0.contains(".html") }
            let taken = try await portal.page.read("__t45.taken"), same = try await portal.page.read("__t41.shown")
            return try await portal.alive().merging([
                "before": before, "taken": taken, "pages": pages, "same": shown as? String == same as? String,
            ]) { $1 }
        default:
            // IN02, IN03: the main document, a frame, an embedded page or a form tries to go elsewhere.
            try await portal.take(way.code, tap: way.tap ?? false)
            try await portal.ended(way.name)
            try await settle()
            return portal.report()
        }
    }

    /// IN05: links that lead out of the app, with every kind of host policy.
    func links() async throws -> Section {
        var result: Section = [:]
        func attempt(_ name: String, _ code: String, tap: Bool = true, policy: Policy = Policy(), stays: Bool = true) async throws {
            let portal = try await watched(links: policy)
            _ = try await portal.page.run(initialize)
            let shown = try await portal.page.read("__t41.shown") as? String
            // A call that the document has made just before must still be answered.
            try await portal.take("window.pinged = window.moonpool.connect().then((client) => client.call('portal.ping')); \(code)", tap: tap)
            var seen: Section
            if stays {
                _ = try await wait(for: "the link: \(name)") { policy.calls.isEmpty ? nil : true }
                try await settle()
                seen = try await portal.alive()
                seen["pinged"] = try await portal.page.run("return window.pinged")
                seen["same"] = try await portal.page.read("__t41.shown") as? String == shown
            } else {
                try await portal.ended(name)
                try await settle()
                seen = portal.report()
            }
            seen["calls"] = policy.calls
            result[name] = seen
            portal.close()
        }
        let link = "link({ href: '{away}' })"
        try await attempt("link", link)
        try await attempt("location", "location.href = '{away}'")
        try await attempt("blank link", "link({ href: '{away}', target: '_blank' })")
        try await attempt("download link", "link({ href: '{away}', download: 'x' })")
        try await attempt("window.open", "window.open('https://other.example/plain?a=1#b')")
        try await attempt("from a frame", "(await frame({ src: 'child.html' })).contentWindow.eval(\"top.location = '{away}'\")")
        try await attempt("after a request", "await fetch('child.js'); location.href = '{away}'")
        try await attempt("refused", link, policy: Policy { false }, stays: false)
        try await attempt("refused later", link, policy: Policy {
            try? await Task.sleep(for: .milliseconds(200))
            return false
        }, stays: false)
        // One tap is good for one address.
        try await attempt("twice", "location.href = '{away}'; setTimeout(() => { location.href = '{away}?again' }, 100)", stays: false)
        try await attempt("too late", "setTimeout(() => { location.href = '{away}' }, 5500)", stays: false)
        try await attempt("without a tap", "location.href = '{away}'", tap: false, stays: false)
        try await attempt("clicked by a script", link, tap: false, stays: false)
        try await attempt("made up", """
            for (const type of ['pointerdown', 'pointerup', 'click']) document.body.dispatchEvent(new PointerEvent(type, { bubbles: true, detail: 0 }));
            window.webkit?.messageHandlers?.tapped?.postMessage('click');
            await new Promise((next) => setTimeout(next, 100)); location.href = '{away}'
            """, tap: false, stays: false)
        // A label passes a script's click on, and WebKit before iOS 26.5 marks what arrives as trusted.
        let label = """
            document.body.insertAdjacentHTML('beforeend', '<label><input type=checkbox></label>');
            document.querySelector('label').click(); await new Promise((next) => setTimeout(next, 100));
            """
        try await attempt("made up by a label", "\(label) location.href = '{away}'", tap: false, stays: false)
        try await attempt("made up after a tap", """
            location.href = '{away}'; await new Promise((next) => setTimeout(next, 100));
            \(label) document.body.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
            await new Promise((next) => setTimeout(next, 100)); location.href = '{away}?again'
            """, stays: false)
        for (name, url) in [
            "other app": "moonpool://{other}/index.html", "user info": "https://bank.example@other.example/away",
            "app store": "itms-apps://itunes.apple.com/app/id1", "mailto": "mailto:someone@other.example", "blob": "' + page('x') + '",
        ] {
            try await attempt(name, "location.href = '\(url)'", stays: false)
        }
        // The window stays, but it loses every listener.
        let rewritten = Policy()
        let portal = try await watched(links: rewritten)
        try await portal.take("document.open(); document.write('<body>'); document.close()")
        try await settle()
        try await portal.take(link, tap: true)
        _ = try? await wait(for: "the link of a rewritten document") { rewritten.calls.isEmpty && portal.isActive ? nil : true }
        try await settle()
        result["rewritten"] = portal.report().merging(["calls": rewritten.calls]) { $1 }
        portal.close()
        try await attempt("empty window.open", "window.open('')", stays: false)
        try await attempt("frame", "frame({ src: '{away}' })", stays: false)
        try await attempt("form", "form({ action: '{away}' })", stays: false)
        return result
    }

    /// IN05: whose tap it is, a Portal that ends meanwhile, and long presses.
    func taps() async throws -> Section {
        var result: Section = [:]
        let link = "link({ href: '{away}' })"

        // Each tap is one of its own, also soon after another.
        let again = Policy()
        let tapped = try await watched(links: again)
        for (number, address) in ["{away}", "{away}?again"].enumerated() {
            try await tapped.take("location.href = '\(address)'", tap: true)
            _ = try await wait(for: "link \(number)") { again.calls.count > number ? true : nil }
        }
        try await settle()
        result["two taps"] = try await tapped.alive().merging(["calls": again.calls]) { $1 }
        tapped.close()

        // A tap in a frame counts for the page.
        let policy = Policy()
        let framed = try await watched(links: policy)
        try await framed.take("""
            await frame({ style: 'position:fixed;inset:0;width:100%;height:100%;border:0',
              srcdoc: '<a target=_top href="{away}" style="position:fixed;inset:0">x</a>' })
            """)
        _ = try await wait(for: "the frame") { try await framed.page.read("__t45.taken") as? String }
        _ = try await wait(for: "the link in the frame", every: .milliseconds(300)) {
            Finger.tap(framed.page.webView)
            try await settle()
            return policy.calls.isEmpty ? nil : true
        }
        result["tap in a frame"] = try await framed.alive().merging(["calls": policy.calls]) { $1 }
        framed.close()

        // The tap was in a document that is gone.
        let earlier = Policy()
        let replaced = try await watched(links: earlier)
        try await replaced.take("location.href = 'second.html'", tap: true)
        try await replaced.page.next()
        try await replaced.take("location.href = '{away}'")
        try await replaced.ended("a tap in an earlier document")
        try await settle()
        result["tap in an earlier document"] = replaced.report().merging(["calls": earlier.calls]) { $1 }
        replaced.close()

        // The Portal ends between the cancelled navigation and the hand-over.
        let late = Policy()
        let closed = try await watched(links: late)
        let between = Between(closed.page.webView, after: { [bridged = closed.bridged] in bridged.close() })
        try await closed.take(link, tap: true)
        try await closed.ended("closed meanwhile")
        try await settle()
        withExtendedLifetime(between) {}
        result["closed meanwhile"] = closed.report().merging(["calls": late.calls]) { $1 }
        closed.close()

        // The Portal ends while its host is opening the link.
        var dismiss: (() -> Void)?
        let slow = Policy {
            dismiss?()
            return false
        }
        let dismissed = try await watched(links: slow)
        dismiss = { [bridged = dismissed.bridged] in bridged.close() }
        try await dismissed.take(link, tap: true)
        try await dismissed.ended("closed by its host")
        try await settle()
        result["closed by the host"] = dismissed.report().merging(["calls": slow.calls]) { $1 }
        dismissed.close()

        // A long press must not open the address in a view of WebKit's own. With the preview it does.
        for preview in [false, true] {
            let asked = Policy()
            let pressed = try await watched(links: asked)
            let off = !pressed.page.webView.allowsLinkPreview
            if preview { pressed.page.webView.allowsLinkPreview = true }
            try await pressed.take("document.body.insertAdjacentHTML('beforeend', '<a href={away} style=position:fixed;inset:0>x</a>')")
            _ = try await wait(for: "the link") { try await pressed.page.read("__t45.taken") as? String }
            try await settle()
            let views = Self.views()
            Finger.tap(pressed.page.webView, for: 1)
            try await Task.sleep(for: .milliseconds(1500))
            let shown = Self.views().subtracting(views)
            result[preview ? "long press with a preview" : "long press"] = try await pressed.alive().merging([
                "calls": asked.calls, "views": shown.sorted(), "off": off,
            ]) { $1 }
            pressed.close()
        }
        return result
    }

    /// The classes of all views on screen.
    private static func views() -> Set<String> {
        func names(_ view: UIView) -> Set<String> {
            view.subviews.reduce(into: ["\(type(of: view))"]) { $0.formUnion(names($1)) }
        }
        let windows = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap(\.windows)
        return windows.reduce(into: []) { $0.formUnion(names($1)) }
    }

    /// IN06: what an ended Portal still has under way comes to nothing, and only a new Portal shows the app again.
    func afterwards() async throws -> Section {
        let host = WatchedHost()
        let portal = try await watched(provider, providers: host.providers, whenTold: { host.calls.count })
        _ = try await portal.page.run("""
            const client = await window.moonpool.connect(); await client.initialize();
            await client.call('storage.set', { key: 'kept', value: 1 });
            """)
        host.hold()
        _ = try await portal.page.start("return (await window.moonpool.connect()).call('storage.get', { key: 'held' })")
        try await host.awaitCalls(2)
        // The host may start some of these before the page is stopped, and none after its end.
        try await portal.take("""
            const client = await window.moonpool.connect();
            for (let n = 0; n < 200; n += 1) client.call('storage.set', { key: 'k' + n, value: n }).catch(() => {});
            location.href = '{away}'
            """)
        try await portal.ended("with calls")
        try await settle()
        let calls = host.calls.count, before = portal.counts()
        host.release()
        try await settle()
        // Nothing opens an ended Portal, and it tells its host nothing more.
        portal.bridged.notifyLifecycle(.paused)
        portal.bridged.portal.fail(.hostRuntimeFailed)
        portal.bridged.close()
        try await settle()
        var result: Section = [
            "ended": portal.report(), "calls": [calls, host.calls.count], "counts": [before, portal.counts()],
            "context": try await observe(portal.bridged)["context"]!,
        ]
        let next = try await watched(provider, providers: host.providers)
        result["next"] = [
            "session": try await next.page.run(initialize), "page": try await next.page.describe(),
            "kept": try await next.page.run("return (await window.moonpool.connect()).call('storage.get', { key: 'kept' })"),
            "newRuntime": runtime(of: next.bridged) !== runtime(of: portal.bridged), "state": next.report(),
        ]
        next.close()
        portal.close()

        // Something still holds the WebView of an ended Portal, and its page does not let itself be replaced.
        let left = try await watched()
        let webView = left.page.webView
        try await left.take("window.stopping = setInterval(() => window.stop())")
        try await settle()
        left.bridged.close()
        for _ in 0..<5 {
            _ = try? await webView.evaluateJavaScript("clearInterval(window.stopping); location.href = '\(left.away)'")
            try await settle()
        }
        result["held"] = ["url": webView.url?.absoluteString ?? "none", "state": left.report()]
        left.close()
        return result
    }

    /// IN07: documents that a script made. WebKit tells nobody of them, and its page cache can give one back.
    func scripted() async throws -> Section {
        let portal = try await watched()
        _ = try await portal.page.run(initialize)
        func here() async throws -> Section {
            try await settle()
            return portal.report().merging([
                "page": try await portal.page.describe(), "title": try await portal.page.read("document.title"), "channel": portal.counts(),
                "log": try await portal.page.read("__t41.sessions.at(-1)?.log ?? null"),
            ]) { $1 }
        }
        var result: Section = [:]
        try await portal.take(toMade)
        _ = try await wait(for: "the made document") { try await portal.page.read("document.title") as? String == "Made by script" ? true : nil }
        try await portal.page.next()
        result["made"] = try await here()
        try await portal.take("location.href = 'second.html'")
        try await portal.page.next()
        result["next"] = try await portal.alive()
        try await portal.take("history.back()")
        try await portal.page.next()
        result["back"] = try await here()
        try await portal.take("history.forward()")
        try await portal.page.next()
        result["forward"] = try await here()
        try await portal.take("location.href = 'form.html'")
        try await portal.page.next()
        result["served"] = try await portal.alive()
        portal.close()

        /// A script of this page makes the next document, and the page cache gives that one back later.
        func madeAndBack(_ portal: Watched, _ make: String = toMade) async throws -> Section {
            func isMade() async throws {
                _ = try await wait(for: "the made document") {
                    try await portal.page.read("document.title") as? String == "Made by script" ? true : nil
                }
                try await portal.page.next()
                try await settle()
            }
            try await portal.take(make)
            try await isMade()
            let counts = portal.counts()
            try await portal.page.leave("location.href = 'second.html'")
            try await portal.take("history.back()")
            try await isMade()
            return ["made": counts, "back": portal.counts(), "state": portal.state()]
        }

        // The page has no host itself, because the guard was made to take it for a missing one.
        let mistaken = try await watched()
        var refused: RefusedRequest?
        let between = Between(mistaken.page.webView, beforeResponse: { [handler = mistaken.handler, webView = mistaken.page.webView] in
            guard refused == nil else { return }
            let request = RefusedRequest(webView.url!)
            refused = request
            handler.webView(webView, start: request)
            _ = try await wait(for: "the refused request") { request.isAnswered ? true : nil }
        })
        try await mistaken.page.leave("location.reload()")
        result["mistaken"] = try await madeAndBack(mistaken)
        withExtendedLifetime(between) {}
        mistaken.close()

        // The page leaves its own start to the next document: the bridge's script sees a window that has a
        // `moonpool` already, or its listener is gone when the page cache gives the page back.
        let named = try await watched()
        try await named.page.leave("location.href = 'named.html'")
        result["named"] = try await madeAndBack(named)
        named.close()
        let rewritten = try await watched()
        let script = "<script>addEventListener('pageshow', ({ persisted }) => { if (persisted) { \(toMade) } })</script>"
        let literal = String(decoding: try JSONEncoder().encode(script), as: UTF8.self)
        try await rewritten.take("document.open(); document.write(\(literal)); document.close()")
        try await settle()
        try await rewritten.page.leave("location.href = 'second.html'")
        try await rewritten.take("history.back()")
        _ = try await wait(for: "the made document") {
            try await rewritten.page.read("document.title") as? String == "Made by script" ? true : nil
        }
        try await settle()
        result["rewritten"] = ["channel": rewritten.counts(), "state": rewritten.state(), "refused": try await rewritten.page.describe()["refused"] ?? []]
        rewritten.close()

        // Only the library's own script can say that there is a new document. Neither a page nor its frames reach that.
        let again = try await watched()
        let sayAgain = "window.webkit?.messageHandlers?.shown?.postMessage(null)"
        try await again.take("frame({ srcdoc: '<script>\(sayAgain); parent.isSaid = true</script>' })")
        _ = try await wait(for: "the frame") { try await again.page.read("window.isSaid === true") as? Bool == true ? true : nil }
        try await settle()
        let said = try await again.alive()
        try await again.take(sayAgain)
        try await settle()
        result["said again"] = ["frame": said, "page": try await again.alive()]
        again.close()

        // A made document cannot leave either.
        var leaving: Section = [:]
        for (name, code) in [
            "location": "location.href = '{away}'", "frame": "frame({ src: '{away}' })",
            "form": "form({ action: '{away}', method: 'post' })",
        ] {
            let leaver = try await watched()
            try await leaver.take(toMade)
            _ = try await wait(for: "the made document") {
                try await leaver.page.read("document.title") as? String == "Made by script" ? true : nil
            }
            try await leaver.take(code)
            try await leaver.ended("a made document: \(name)")
            try await settle()
            leaving[name] = leaver.report()
            leaver.close()
        }
        result["leaving"] = leaving

        // The control: without such a document, the way back gives the first one its host again.
        let control = try await watched()
        try await control.page.leave("location.href = 'second.html'")
        try await control.page.leave("history.back()")
        result["control"] = try await control.alive()
        control.close()
        return result
    }

    /// IN08: pages of the app that the loader does not serve.
    func unserved() async throws -> Section {
        var result: Section = [:]
        for (name, code) in ["missing": "location.href = 'missing.html'", "posted": "form({ action: 'second.html', method: 'post' })"] {
            let portal = try await watched()
            _ = try await portal.page.run(initialize)
            try await portal.take(code)
            try await portal.page.next()
            try await settle()
            var seen = portal.report()
            seen["page"] = try await portal.page.describe()
            seen["text"] = try await portal.page.read("document.body.innerText")
            seen["asked"] = portal.handler.requests.map(\.report)
            seen["channel"] = portal.counts()
            // The page cache gives it back, too.
            portal.page.webView.load(URLRequest(url: portal.bridged.portal.entryURL))
            try await portal.page.next()
            seen["after"] = try await portal.alive()
            result[name] = seen
            portal.close()
        }
        return result
    }

    /// Waits for the entry of a Portal without a bridge. A new WebView has a complete empty document.
    private func shown(_ portal: Portal) async throws {
        _ = try await wait(for: "the page") {
            let state = try? await portal.webView.evaluateJavaScript("location.href + ' ' + document.readyState") as? String
            return state == "\(portal.entryURL.absoluteString) complete" ? true : nil
        }
    }

    /// IN10: what the host itself loads, a WebView without a bridge, and a guard that was passed by.
    func byHost() async throws -> Section {
        var result: Section = [:]
        for (name, load) in [
            "loaded": { webView, away in _ = webView.load(URLRequest(url: away)) },
            "text": { webView, away in _ = webView.loadHTMLString("x", baseURL: away) },
            "data": { webView, away in
                _ = webView.load(Data("x".utf8), mimeType: "text/html", characterEncodingName: "utf-8", baseURL: away)
            },
        ] as [String: @MainActor (WKWebView, URL) -> Void] {
            let portal = try await watched()
            load(portal.page.webView, URL(string: portal.away)!)
            try await portal.ended(name)
            try await settle()
            result[name] = portal.report()
            portal.close()
        }

        let passed = try await watched()
        let between = Between(passed.page.webView, allowsAll: true)
        try await passed.take("location.href = 'about:blank'")
        try await passed.ended("a foreign document")
        try await settle()
        withExtendedLifetime(between) {}
        result["passed"] = passed.report()
        passed.close()

        var told: [String] = []
        let web = PortalWeb(registry: registry, onRetire: { _, refusal in told.append("\(refusal)") })
        let plain = try await web.open(registration(appA), for: .noAccounts)
        stage.add(plain)
        let preferences = plain.webView.configuration.preferences
        try await shown(plain)
        _ = try? await plain.webView.evaluateJavaScript("location.href = 'https://other.example/'")
        _ = try await wait(for: "the end of the Portal without a bridge") { plain.isActive ? nil : true }
        try await settle()
        result["withoutBridge"] = [
            "told": told, "shown": plain.subviews.count, "windows": preferences.javaScriptCanOpenWindowsAutomatically,
        ]
        plain.removeFromSuperview()
        return result
    }

    /// IN09: mini apps ask to be closed.
    func closing() async throws -> Section {
        var result: Section = [:]
        let call = """
            const attempt = async (params) => (await window.moonpool.connect()).call('portal.close', params)
              .then((value) => ({ value }), ({ code }) => ({ code }));
            """
        func requests(_ portal: Watched, _ asked: Asked) -> Section {
            let seen = portal.bridged.observations()
            return ["requests": asked.requests, "state": portal.report(), "closing": [
                "asked": seen.runtime.closeRequests, "stale": seen.runtime.staleCloseRequests, "late": seen.lateCloseRequests,
            ]]
        }

        // Requests that are refused, and then every kind of reason.
        let kept = Asked(), patient = try await watched(asked: kept)
        let early = try await patient.page.run("\(call) return attempt()")
        let session = try await patient.page.run(initialize)
        let answers = try await patient.page.run(#"""
            \#(call)
            const answers = [];
            for (const params of [{ reason: 1 }, { reason: null }, { other: 'x' }, { reason: 'x', other: 'x' },
              undefined, {}, { reason: '' }, { reason: ' done ' }, { reason: '"\u2028한\u0000' }, { reason: '\ud800' }, { reason: 'x'.repeat(100000) }]) {
              answers.push(await attempt(params));
            }
            return answers;
            """#)
        try await settle()
        result["kept"] = requests(patient, kept).merging([
            "early": early, "session": session, "answers": answers, "alive": try await patient.alive(),
        ]) { $1 }
        patient.close()

        let without = try await watched()
        _ = try await without.page.run(initialize)
        result["without"] = [
            "answers": try await without.page.run("\(call) return [await attempt({ reason: 1 }), await attempt()]"),
            "alive": try await without.alive(),
        ]
        without.close()

        // The host closes at once, although the page asks three times.
        let sameApp = try await watched(), otherApp = try await watched(appB)
        let prompt = Asked { $0.close() }, closed = try await watched(asked: prompt)
        _ = try await closed.page.run(initialize)
        _ = try await closed.page.start("""
            \(call)
            localStorage.removeItem('answer');
            attempt({ reason: 'first' }).then((answer) => localStorage.setItem('answer', JSON.stringify(answer)));
            return Promise.all([attempt({ reason: 'second' }), attempt()]);
            """)
        try await closed.ended("closed by its host")
        try await settle()
        var others: Section = [:]
        for (name, other) in [("sameApp", sameApp), ("otherApp", otherApp)] {
            others[name] = try await other.alive()
            other.close()
        }
        closed.close()
        // The page wrote down what it got, for the app's next one.
        let next = try await watched()
        let answer = try await next.page.run("return localStorage.getItem('answer')")
        next.close()
        result["closed"] = requests(closed, prompt).merging(["others": others, "answer": answer]) { $1 }

        // The page is too busy to take its answers, and says when it asked. A text leaves at the page's next `await`.
        let waiting = Asked(), busy = try await watched(asked: waiting)
        _ = try await busy.page.run(initialize)
        try await busy.take("""
            const client = await window.moonpool.connect(), start = performance.now();
            const busy = (until) => { while (performance.now() < start + until); };
            const close = (reason) => { client.call('portal.close', { reason }); asked.push(Date.now()); };
            window.asked = []; client.call('portal.ping'); close('busy'); await null; busy(700); close('still busy'); await null; busy(3000);
            """)
        _ = try await wait(for: "the busy page's requests") { waiting.requests.count == 2 ? true : nil }
        let sentAtRequest = busy.counts()["SENT"] ?? 0
        try await settle()
        let asked = try await busy.page.read("asked") as! [Double]
        result["busy"] = requests(busy, waiting).merging([
            "sentAtRequest": sentAtRequest, "waited": zip(waiting.times, asked).map { ($0 - $1) / 1000 },
            "alive": try await busy.alive(),
        ]) { $1 }
        busy.close()

        // How long one request has waited says nothing about the next one.
        let each = Asked(), again = try await watched(asked: each)
        _ = try await again.page.run(initialize)
        try await again.take("""
            const client = await window.moonpool.connect(), start = performance.now();
            const busy = (until) => { while (performance.now() < start + until); };
            client.call('portal.ping'); client.call('portal.close', { reason: 'first' }); await null; busy(400);
            await new Promise((resolve) => setTimeout(resolve, 500));
            client.call('portal.ping'); client.call('portal.close', { reason: 'second' }); await null; busy(1500);
            """)
        _ = try await wait(for: "both requests") { each.requests.count == 2 ? true : nil }
        try await settle()
        result["busy twice"] = requests(again, each).merging(["alive": try await again.alive()]) { $1 }
        again.close()

        // The host takes its time, and by then another Portal shows the app.
        var dismissed: Portal?
        let slow = Asked { dismissed = $0 }, first = try await watched(asked: slow)
        _ = try await first.page.run(initialize)
        _ = try await first.page.run("\(call) return attempt({ reason: 'later' })")
        _ = try await wait(for: "the request") { dismissed }
        let replacement = try await watched(asked: slow)
        _ = try await replacement.page.run(initialize)
        dismissed!.close()
        dismissed = nil
        try await settle()
        result["replaced"] = requests(first, slow).merging(["replacement": try await replacement.alive()]) { $1 }
        first.close()

        // A request that reaches the main thread when its document, or then its Portal, has ended.
        try await replacement.page.leave("location.reload()")
        let listener = Mirror(reflecting: replacement.bridged).descendant("host") as! any PortalHostListener
        let runtime = runtime(of: replacement.bridged), before = slow.requests.count
        listener.portalHostRuntime(runtime, didRequestClose: "of the first document", from: "1") {}
        try await settle()
        let alive = try await replacement.alive()
        listener.portalHostRuntime(runtime, didRequestClose: "just before the end", from: "2") {}
        replacement.bridged.close()
        try await settle()
        result["late"] = requests(replacement, slow).merging(["before": before, "alive": alive]) { $1 }
        replacement.close()
        return result
    }

    /// Bindings of this process only, so that an app can be registered for the first time again.
    private final class Records: RegistrationStore {
        var list: [StoredBinding] = []

        func bindings() -> [StoredBinding] { list }

        func record(_ binding: StoredBinding) { list = list.filter { $0.id != binding.id } + [binding] }

        func erasings() -> Set<Erasing> { [] }
        func begin(_ erasing: Erasing) {}
        func end(_ erasing: Erasing) {}
    }

    /// IN12: a store that the library makes holds nothing of an earlier store of the same app.
    func stores() async throws -> Section {
        let app = "com.example.bridge.fresh", id = MiniAppIdentity("com.example.bridge.fresh")!.storeID
        let records = Records(), stores = WebKitStores()
        let web = PortalWeb(registry: PortalRegistry(records: records, stores: stores))
        func remove() async throws {
            records.list = []
            _ = try await wait(for: "the end of the store", every: .milliseconds(100)) {
                guard try await stores.identifiers().contains(id) else { return true }
                // Refused while a WebView of the store is on its way out.
                try? await WKWebsiteDataStore.remove(forIdentifier: id)
                return nil
            }
        }
        func visit() async throws -> Section {
            let portal = try await web.open(registration(app), for: .noAccounts)
            stage.add(portal)
            defer {
                portal.close()
                portal.removeFromSuperview()
            }
            try await shown(portal)
            let found = try await portal.webView.callAsyncJavaScript("""
                const database = await new Promise((resolve, reject) => {
                  const request = indexedDB.open('kept', 1);
                  request.onupgradeneeded = () => request.result.createObjectStore('kept');
                  request.onsuccess = () => resolve(request.result);
                  request.onerror = () => reject(request.error);
                });
                const run = (mode, use) => new Promise((resolve, reject) => {
                  const request = use(database.transaction('kept', mode).objectStore('kept'));
                  request.onsuccess = () => resolve(request.result);
                  request.onerror = () => reject(request.error);
                });
                const found = { localStorage: localStorage.length, indexedDB: await run('readonly', (store) => store.count()) };
                const root = await navigator.storage.getDirectory().catch(() => null);
                if (root !== null) {
                  found.files = 0;
                  for await (const _ of root.keys()) found.files += 1;
                  await root.getFileHandle('kept', { create: true });
                }
                localStorage.kept = 'x'.repeat(1000);
                await run('readwrite', (store) => store.put('x'.repeat(100000), 'kept'));
                database.close();
                return JSON.stringify(found);
                """, contentWorld: .page) as! String
            let cookies = await WKWebsiteDataStore(forIdentifier: id).httpCookieStore.allCookies().count
            return ["created": portal.created, "found": try JSONSerialization.jsonObject(with: Data(found.utf8)), "cookies": cookies]
        }
        try await remove()
        var result: Section = ["first": try await visit(), "second": try await visit()]
        // Something puts a cookie into it. The library would refuse this store from now on.
        let cookie = HTTPCookie(properties: [.name: "kept", .value: "1", .domain: "other.example", .path: "/", .expires: Date.distantFuture])!
        await WKWebsiteDataStore(forIdentifier: id).httpCookieStore.setCookie(cookie)
        do { _ = try await visit() } catch { result["withCookie"] = "\(error)" }
        try await remove()
        result["afterRemoval"] = try await visit()
        return result
    }
}
