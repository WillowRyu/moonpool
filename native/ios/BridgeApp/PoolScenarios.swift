import Foundation
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import UIKit
import WebKit

private let appA = "com.example.provider.a"
private let appB = "com.example.bridge.b"

/// T55: how many Portals stay open, and which of them end for others or when memory is short (ADR 0060).
@MainActor
final class PoolScenarios: PortalScenarios {
    /// What the hosts of all Portals have heard, in this order.
    private var ends: [String] = []

    /// The host is just opening, showing or hiding a Portal.
    fileprivate var isCalling = false

    init(stage: StageController, engine: MoonpoolHostEngine) {
        super.init(stage: stage, engine: engine, host: .bridge(granting: ["storage"]))
    }

    /// Opens a bridged Portal that is called `name` here. No other may be about to end.
    private func kept(_ name: String, _ app: String = appA, hiddenAtOnce: Bool = false) async throws -> Kept {
        let web = PortalWeb(registry: registry, onRetire: { [unowned self] _, refusal in
            ends.append("\(name) \(refusal)\(isCalling ? " too early" : "")")
        })
        isCalling = true
        defer { isCalling = false }
        let bridged = try await BridgedPortals(engine: engine, web: web, storage: nil).open(registration(app), for: .noAccounts, host) { hooked($0) }
        if hiddenAtOnce { bridged.notifyLifecycle(.paused) }
        return Kept(name, show(bridged), self)
    }

    private func started(_ name: String, _ app: String = appA) async throws -> Kept {
        let kept = try await kept(name, app)
        try await kept.page.next()
        return kept
    }

    private func opened(_ name: String, _ app: String = appA) async throws -> Kept {
        let kept = try await started(name, app)
        try await kept.listen()
        return kept
    }

    /// Waits for `count` ends in all, and a little longer to see that it is not more.
    private func awaitEnds(_ count: Int) async throws -> [String] {
        _ = try await wait(for: "\(count) ends") { ends.count >= count ? true : nil }
        try await settle()
        return ends
    }

    private func limit(_ number: Int) {
        isCalling = true
        OpenPortals.limit = number
        isCalling = false
    }

    /// Closes what is left, so that the next scenario begins with nothing.
    private func finish(_ portals: Kept...) {
        for portal in portals { portal.opened.close() }
        ends = []
        OpenPortals.limit = 3
    }

    private func states(_ portals: Kept...) async throws -> [Section] {
        var states: [Section] = []
        for portal in portals { states.append(try await portal.state()) }
        return states
    }

    private func alive(_ portals: Kept...) async throws -> [Section] {
        var states: [Section] = []
        for portal in portals { states.append(try await portal.alive()) }
        return states
    }

    /// IE02: which one ends, in the order of hiding and not of opening, whichever mini app it has.
    func order() async throws -> Section {
        var result: Section = ["limit": OpenPortals.limit]
        let one = try await opened("one"), two = try await opened("two", appB)
        one.hide()
        let three = try await opened("three")
        two.hide()
        one.show()
        three.hide()
        // Two has been hidden longest, and hiding it again changes nothing. Then comes three.
        two.hide()
        result["three"] = try await awaitEnds(0)
        let four = try await opened("four", appB)
        result["fourth"] = try await awaitEnds(1)
        one.hide()
        let five = try await opened("five")
        result["fifth"] = try await awaitEnds(2)
        five.opened.close()
        let six = try await opened("six", appB)
        result["after one is closed"] = try await awaitEnds(2)
        result["ended"] = try await states(two, three, five)
        result["open"] = try await alive(one, four, six)
        finish(one, four, six)
        return result
    }

    /// IE03: a screen with five of them, of which the host hides one after the other.
    func visible() async throws -> Section {
        var result: Section = [:]
        let one = try await opened("one"), two = try await opened("two", appB), three = try await opened("three")
        let four = try await opened("four"), five = try await opened("five")
        result["five"] = try await awaitEnds(0)
        two.hide()
        result["one hidden"] = try await awaitEnds(1)
        four.hide()
        result["two hidden"] = try await awaitEnds(2)
        five.hide()
        result["three hidden"] = try await awaitEnds(2)
        result["ended"] = try await states(two, four)
        result["open"] = try await alive(one, three, five)
        finish(one, three, five)
        return result
    }

    /// IE04: what the documents of hidden Portals hear before their end.
    func told() async throws -> Section {
        var result: Section = [:]
        limit(9)
        let front = try await started("front")
        _ = try await front.page.read("(localStorage.clear(), null)")
        try await front.listen()
        let hidden = try await opened("hidden")
        hidden.hide()
        let late = try await started("late")
        late.hide()
        try await late.listen()
        let silent = try await started("silent")
        silent.hide()
        let twice = try await opened("twice")
        twice.set(.paused, .resumed, .paused)
        result["room for nine"] = try await awaitEnds(0)
        limit(1)
        result["room for one"] = try await awaitEnds(4)
        let atOnce = try await opened("at once")
        atOnce.hide()
        result["no room"] = try await awaitEnds(5)
        // Its first document has not begun yet.
        let early = try await kept("early", hiddenAtOnce: true)
        result["before the document"] = try await awaitEnds(6)
        result["heard"] = try await front.page.read("localStorage")
        result["ended"] = try await states(hidden, late, silent, twice, atOnce, early)
        result["open"] = try await front.alive()
        finish(front)
        return result
    }

    /// IE05: one that is shown again before its end, one whose kernel is busy, and one whose page is.
    func between() async throws -> Section {
        var result: Section = [:]
        limit(1)
        let front = try await started("front")
        _ = try await front.page.read("(localStorage.clear(), null)")
        let back = try await opened("back")
        back.set(.paused, .resumed)
        // After a second a Portal ends whether its document knows or not.
        try await Task.sleep(for: .seconds(1))
        result["shown again"] = try await awaitEnds(0)
        result["back"] = try await back.alive()
        result["heard"] = try await front.page.read("localStorage")

        for (name, work, states) in [
            // The kernel needs some seconds for so many objects, because it has no compiler in this process.
            ("kernel", #"""
                const { generation } = __t41.sessions.at(-1);
                const frame = `"jsonrpc":"2.0","documentGeneration":"${generation}","id":2,"method":"storage.set"`;
                __t41.send(`{${frame},"params":{"key":"k","value":[${'{},'.repeat(1_390_000)}{}]}}`).catch(() => {});
                """#, [.paused]),
            // The page has asked for one more text before this, so only the second one waits for it.
            ("page", "setTimeout(() => { const end = performance.now() + 4000; while (performance.now() < end); }, 50);", [.paused, .resumed, .paused]),
        ] as [(String, String, [LifecycleState])] {
            let busy = try await opened(name), before = ends.count
            _ = try await busy.page.read("(() => { \(work) })() ?? null")
            try await Task.sleep(for: .milliseconds(200))
            busy.set(states)
            let start = ContinuousClock.now
            _ = try await wait(for: "the end") { ends.count > before ? true : nil }
            result[name] = ["milliseconds": (ContinuousClock.now - start) / .milliseconds(1), "ended": try await busy.state()] as Section
        }
        result["ends"] = ends.sorted()
        finish(front, back)
        return result
    }

    /// IE06: the number that the host chooses.
    func number() async throws -> Section {
        var result: Section = [:]
        limit(5)
        var portals: [Kept] = []
        for name in ["one", "two", "three", "four", "five"] {
            portals.append(try await opened(name))
            portals.last!.hide()
        }
        result["five hidden"] = try await awaitEnds(0)
        limit(2)
        result["room for two"] = try await awaitEnds(3)
        result["open"] = try await alive(portals[3], portals[4])
        finish(portals[3], portals[4])
        return result
    }

    /// IE07: the system's memory warnings. This is how the simulator makes them: UIKit then tells the app as it does on a device.
    func warnings() async throws -> Section {
        var result: Section = [:], count = 0
        let observer = NotificationCenter.default.addObserver(
            forName: UIApplication.didReceiveMemoryWarningNotification, object: nil, queue: .main
        ) { _ in MainActor.assumeIsolated { count += 1 } }
        defer { NotificationCenter.default.removeObserver(observer) }
        func warn(_ name: String, _ number: Int) async throws {
            let before = count
            UIApplication.shared.perform(Selector(("_performMemoryWarning")))
            _ = try await wait(for: "the warning \(name)") { count > before ? true : nil }
            result[name] = try await awaitEnds(number)
        }
        let front = try await opened("front")
        try await warn("nothing hidden", 0)
        let one = try await opened("one"), two = try await opened("two", appB)
        one.hide()
        two.hide()
        try await warn("two hidden", 2)
        result["in front"] = try await front.alive()

        // The host hides what was visible when the user leaves.
        let three = try await opened("three"), four = try await opened("four", appB)
        three.hide()
        four.hide()
        front.hide()
        result["left"] = try await awaitEnds(2)
        try await warn("all hidden", 4)
        try await warn("one hidden", 4)
        front.show()
        result["front"] = try await front.alive()
        result["ended"] = try await states(one, two, three, four)
        result["warnings"] = count
        finish(front)
        return result
    }

    /// IE08: the host lets go of a hidden Portal without closing it. Nothing of it is left, and it takes up no place.
    func letGo() async throws -> Section {
        limit(2)
        let front = try await opened("front")
        var hidden: Kept? = try await opened("hidden")
        hidden!.hide()
        weak let portal = hidden!.opened.bridged.portal
        weak let webView = hidden!.opened.page.webView
        let runtime = runtime(of: hidden!.opened.bridged)
        portal?.removeFromSuperview()
        hidden = nil
        _ = try await wait(for: "the end of the Portal") { portal == nil && webView == nil && runtime.phase == .retired ? true : nil }
        let next = try await opened("next", appB)
        next.hide()
        let result: Section = ["ends": try await awaitEnds(0), "open": try await alive(front, next)]
        finish(front, next)
        return result
    }

    /// IE09: the empty view that a host can ask for, before this process has opened any Portal.
    func warmUp() async throws -> Section {
        for _ in 0..<3 { PortalWeb.warmUp() }
        try await settle()
        let portal = try await opened("one")
        let result: Section = ["ends": try await awaitEnds(0), "open": try await portal.alive()]
        finish(portal)
        return result
    }
}

/// One open Portal of these scenarios.
@MainActor
private final class Kept {
    let name: String
    let opened: PortalScenarios.Opened
    private unowned let scenarios: PoolScenarios
    private weak var webView: WKWebView?
    var page: Page { opened.page }

    init(_ name: String, _ opened: PortalScenarios.Opened, _ scenarios: PoolScenarios) {
        self.name = name
        self.opened = opened
        self.scenarios = scenarios
        webView = opened.page.webView
    }

    /// Its page writes down what it hears of being hidden and shown, for whoever asks later.
    func listen() async throws {
        _ = try await page.run("""
            const client = await window.moonpool.connect();
            client.onNotification(({ params }) => localStorage.setItem('\(name)', (localStorage.getItem('\(name)') ?? '') + params.state + ' '));
            return client.initialize();
            """)
    }

    func set(_ states: LifecycleState...) { set(states) }

    func set(_ states: [LifecycleState]) {
        scenarios.isCalling = true
        states.forEach(opened.bridged.notifyLifecycle)
        scenarios.isCalling = false
    }

    func hide() { set(.paused) }

    func show() { set(.resumed) }

    /// What is left of it. An ended Portal has let go of its page, which then goes as soon as this test does the same.
    func state() async throws -> Section {
        let portal = opened.bridged.portal, seen = opened.bridged.observations()
        if !portal.isActive {
            page.letGo()
            _ = try await wait(for: "the end of the page of \(name)") { webView == nil ? true : nil }
        }
        return [
            "active": portal.isActive, "views": portal.subviews.count, "runtime": seen.phase.rawValue,
            "documents": seen.channel[.admitted] ?? 0,
        ]
    }

    /// A Portal that is open also has a page that can use its host.
    func alive() async throws -> Section {
        let ping = try await page.run("return (await window.moonpool.connect()).call('portal.ping')")
        return try await state().merging(["ping": ping]) { $1 }
    }
}
