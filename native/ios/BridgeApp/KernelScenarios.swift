import JavaScriptCore
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import WebKit

private let appA = "com.example.bridge.a"
private let appB = "com.example.bridge.b"
private let appP = "com.example.bridge.p"
private let initialize = "return (await window.moonpool.connect()).initialize()"

/// The document leaves calls behind that the host has not answered yet: it makes them as it goes.
private let callWhenLeaving = """
    const client = await window.moonpool.connect();
    addEventListener('pagehide', () => {
      for (let n = 0; n < 50; n += 1) client.call('portal.ping').catch(() => {});
    });
    """

/// Whole bridged Portals: the shared client in a real page, the channel, and a
/// real private host runtime each.
@MainActor
final class KernelScenarios {
    /// The name has what JSON must escape, and a character outside the Basic Multilingual Plane.
    private static let host = HostConfiguration(
        hostName: #"Moonpool "bridge" \ 🌊"#, hostVersion: "0.4.0", grantedScopes: ["profile", "storage"],
        locale: "ko-KR", colorScheme: .light
    )

    @MainActor
    private final class Opened {
        let bridged: BridgedPortal
        let page: Page

        init(_ bridged: BridgedPortal) {
            self.bridged = bridged
            page = Page(bridged.portal)
        }

        func close() {
            bridged.close()
            bridged.portal.removeFromSuperview()
        }
    }

    private let stage: StageController
    private let engine: MoonpoolHostEngine
    private let records = FileRegistrationStore()
    private let stores = WebKitStores()
    private var endings: [Section] = []
    private lazy var web = PortalWeb(registry: PortalRegistry(records: records, stores: stores), onRetire: { [unowned self] portal, refusal in
        endings.append(["app": portal.identity.id, "refusal": "\(refusal)", "active": portal.isActive])
    })
    private lazy var portals = BridgedPortals(engine: engine, web: web)

    init(stage: StageController, engine: MoonpoolHostEngine) {
        self.stage = stage
        self.engine = engine
    }

    private func open(_ app: String, _ host: HostConfiguration = KernelScenarios.host) async throws -> Opened {
        let bridged = try await portals.open(registration(app), host, handler: hooked)
        stage.add(bridged.portal)
        return Opened(bridged)
    }

    /// Opens `app` and waits for its first document.
    private func connected(_ app: String, _ host: HostConfiguration = KernelScenarios.host) async throws -> Opened {
        let opened = try await open(app, host)
        try await opened.page.next()
        return opened
    }

    /// The library keeps these to itself. Only a test has to look at a runtime or end it.
    private func channel(of portal: Portal) -> GuestChannel {
        Mirror(reflecting: portal).descendant("page", "some", "bridge", "some") as! GuestChannel
    }

    private func runtime(of channel: GuestChannel) -> PortalHostRuntime {
        Mirror(reflecting: channel).descendant("host", "runtime") as! PortalHostRuntime
    }

    private func runtime(of bridged: BridgedPortal) -> PortalHostRuntime {
        Mirror(reflecting: bridged).descendant("host", "runtime") as! PortalHostRuntime
    }

    /// What the library counted, and what the kernel's context itself says: null once it has ended.
    private func observe(_ bridged: BridgedPortal) async throws -> Section {
        let runtime = runtime(of: bridged)
        let state = await withCheckedContinuation { continuation in
            runtime.readState { continuation.resume(returning: $0) }
        }
        // Host texts take another way than this answer, so the last of them may still be coming.
        try await settle()
        let seen = bridged.observations()
        return [
            "runtimeId": seen.runtimeId, "phase": seen.phase.rawValue,
            "context": try state.map { try JSONSerialization.jsonObject(with: Data($0.utf8)) } ?? NSNull(),
            "runtime": [
                "staleGuestTexts": seen.runtime.staleGuestTexts, "staleHostTexts": seen.runtime.staleHostTexts,
                "receiveEvaluations": seen.runtime.receiveEvaluations, "hostTexts": seen.runtime.hostTexts,
            ],
            "channel": Dictionary(uniqueKeysWithValues: seen.channel.map { ($0.key.rawValue, $0.value) }),
        ]
    }

    private func refusal(_ app: String) async throws -> Section {
        func state() async throws -> Section {
            let listed = await stores.identifiers()
            return ["record": try records.bindings().contains { $0.id == app },
                    "store": listed.contains(MiniAppIdentity(app)!.storeID)]
        }
        let before = try await state()
        var outcome = "opened"
        var handlers = 0
        do {
            try await portals.open(registration(app), Self.host) { loader in
                handlers += 1
                return PortalSchemeHandler(loader: loader)
            }.close()
        } catch {
            outcome = "\(error)"
        }
        return ["outcome": outcome, "handlers": handlers, "before": before, "after": try await state()]
    }

    /// IG02: nothing is bound for an app the bridge cannot serve.
    func refusals() async throws -> Section {
        var result: Section = [:]
        for app in ["legacy", "unversioned", "unusable"] { result[app] = try await refusal("com.example.bridge.\(app)") }
        return result
    }

    /// IG03, IG04: a mini app's own script uses the bridge. The same package without a bridge is the control.
    func page() async throws -> Section {
        let app = registration("com.example.bridge.page")
        func result(_ portal: Portal) async throws -> Section {
            let page = Page(portal)
            return try await wait(for: "the page's result") {
                try? await page.read("window.t41page ?? null") as? Section
            }
        }
        var phase = "no request"
        let bridged = try await portals.open(app, Self.host) { loader in
            WatchingHandler(loader: loader) { [unowned self] webView in
                phase = runtime(of: channel(of: webView.superview as! Portal)).phase.rawValue
            }
        }
        stage.add(bridged.portal)
        var page = try await result(bridged.portal)
        let observed = try await observe(bridged)
        bridged.close()
        bridged.portal.removeFromSuperview()
        // The app is opened nowhere else, so only the first run can have made its store.
        let control = try await web.open(app)
        let created = [bridged.portal.created, control.created]
        stage.add(control)
        var plain = try await result(control)
        control.close()
        control.removeFromSuperview()

        let globals = Set(page.removeValue(forKey: "globals") as? [String] ?? [])
        let plainGlobals = Set(plain.removeValue(forKey: "globals") as? [String] ?? [])
        return [
            "created": created, "phaseAtFirstRequest": phase, "page": page, "control": plain, "observed": observed, "globals": globals.count,
            "added": globals.subtracting(plainGlobals).sorted(), "missing": plainGlobals.subtracting(globals).sorted(),
        ]
    }

    /// IG05: the shared vectors through the real kernel.
    func vectors() async throws -> Section {
        struct Config: Decodable {
            struct HostInfo: Decodable { let name: String, version: String }
            struct Environment: Decodable { let locale: String, colorScheme: String }
            let hostInfo: HostInfo
            let grantedScopes: [String]
            let environment: Environment
        }
        // Foundation refuses the whole file, because another of its texts has an unpaired surrogate.
        let shared = try file("t36-vectors.json")
        let read = JSContext()?.evaluateScript("(text) => JSON.stringify(JSON.parse(text).configs.a)")
        let config = try JSONDecoder().decode(Config.self, from: Data((read?.call(withArguments: [shared])?.toString() ?? "").utf8))
        let portal = try await connected("com.example.a", HostConfiguration(
            hostName: config.hostInfo.name, hostVersion: config.hostInfo.version, grantedScopes: config.grantedScopes,
            locale: config.environment.locale, colorScheme: ColorScheme(rawValue: config.environment.colorScheme)!
        ))
        // Silence would not tell a text that was dropped for its duplicate member from one that
        // never arrived. So two pings have two ids each, and the last answer is that of the last one.
        // The second has them after 10 MiB of letters, more than an engine reads with one pattern.
        // The names in the params of the third differ only if no unpaired surrogate was replaced.
        let log = try await portal.page.run(#"""
            const ping = (rest) => `{"jsonrpc":"2.0","method":"portal.ping","documentGeneration":"1",${rest}}`;
            const inputs = [...JSON.parse(vectors).a, ...JSON.parse(texts).text].map(({ input }) => input);
            const pings = ['"id":91,"\\u0069d":92', `"long":"${'a'.repeat(10 << 20)}","id":91,"id":92`,
              '"id":92,"params":{"\ud800":1,"\ud801":2}', '"id":93'].map(ping);
            for (const text of [...inputs, ...pings]) __t41.send(text);
            const { log } = __t41.sessions[0];
            while (!log.at(-1)?.includes('"id":93')) await new Promise((resolve) => setTimeout(resolve, 20));
            return log;
            """#, ["vectors": shared, "texts": try file("native-text-vectors.json")])
        let result: Section = ["log": log["value"] ?? NSNull(), "observed": try await observe(portal.bridged)]
        portal.close()
        return result
    }

    /// IG05: many calls at once are answered in the order they were made, and then one request of 4 MiB.
    func order() async throws -> Section {
        let portal = try await connected(appA)
        let result = try await portal.page.run("""
            const client = await window.moonpool.connect();
            await client.initialize();
            const settled = [];
            await Promise.all(Array.from({ length: 500 }, (_, index) =>
              client.call('portal.ping').then(() => settled.push(index))));
            // JSON allows any number of spaces before the last brace.
            const last = JSON.stringify({ jsonrpc: '2.0', id: 502, method: 'portal.ping', documentGeneration: '1' });
            __t41.send(`${last.slice(0, -1)}${' '.repeat(1 << 22)}}`);
            const { log } = __t41.sessions[0];
            while (log.length < 502) await new Promise((resolve) => setTimeout(resolve, 20));
            return { settled, answered: log.map((text) => JSON.parse(text).id) };
            """)
        portal.close()
        return result
    }

    /// IG08: every way a document of the package can replace another, and three that keep it.
    func documents() async throws -> Section {
        let portal = try await connected(appA)
        let page = portal.page
        var documents: [Section] = []

        /// What a new document finds: it is uninitialized, id 1 is free, and then it has the Portal's own session.
        func visit(_ how: String) async throws {
            let opening = try await page.run("""
                const client = await window.moonpool.connect();
                __t41.send('{bad');
                const first = await client.call('portal.ping').then(() => null, (error) => error.code);
                return { first, session: await client.initialize() };
                """)
            // By now the queues have passed everything that earlier documents left behind.
            let seen = portal.bridged.observations()
            let stale = seen.runtime.staleGuestTexts + seen.runtime.staleHostTexts + (seen.channel[.stale] ?? 0)
            documents.append(try await page.describe().merging(
                ["how": how, "opening": opening, "stale": stale, "log": try await page.log(3)]) { $1 })
            _ = try await page.run(callWhenLeaving)
        }
        try await visit("entry")
        for (how, leave) in [
            ("reload", "location.reload()"),
            ("link", "document.getElementById('link').click()"),
            ("replace", "location.replace('index.html?replaced')"),
            ("form", "document.getElementById('form').submit()"),
            ("back", "history.back()"),
        ] {
            try await page.leave(leave)
            try await visit(how)
        }
        page.webView.load(URLRequest(url: portal.bridged.portal.entryURL))
        try await page.next()
        try await visit("host")

        let before = try await observe(portal.bridged)
        let kept = try await page.run("""
            const client = await window.moonpool.connect();
            const moved = client.call('portal.ping');
            history.pushState({}, '', 'pushed.html');
            location.hash = 'part';
            await moved;
            // WebKit runs the start scripts again in the window that `open` keeps.
            const rewritten = client.call('portal.ping');
            document.open();
            document.write('<!doctype html><title>Rewritten</title>');
            document.close();
            return { moved: await moved, rewritten: await rewritten, title: document.title, url: location.href,
              same: client === await window.moonpool.connect() };
            """)
        let result: Section = [
            "documents": documents, "before": before, "kept": kept, "page": try await page.describe(),
            "generations": try await page.read("__t41.sessions.at(-1).log.map((text) => JSON.parse(text).documentGeneration)"),
            "after": try await observe(portal.bridged),
        ]
        portal.close()
        return result
    }

    /// IG09: the kernel has no document while the WebView shows one that the loader did not serve.
    func outside() async throws -> Section {
        let portal = try await connected(appA)
        var result: Section = ["before": try await portal.page.run(initialize)]
        _ = try await portal.page.run(callWhenLeaving)
        try await portal.page.leave(toBlob)
        result["start"] = try await portal.page.run("return __t41.attempt('\(Relay.started)')")["value"]
        result["outside"] = try await observe(portal.bridged)
        try await portal.page.leave("location.href = '\(portal.bridged.portal.entryURL.absoluteString)'")
        result["after"] = try await portal.page.run(initialize)
        result["back"] = try await observe(portal.bridged)
        try await portal.page.leave(toMade)
        result["made"] = try await observe(portal.bridged)
        portal.close()
        return result
    }

    /// IG10: the kernel's text is on its way to the main thread when the document is replaced.
    func emitted() async throws -> Section {
        let portal = try await connected(appA)
        let session = try await portal.page.run(initialize)
        let runtime = runtime(of: portal.bridged)
        let channel = channel(of: portal.bridged.portal)

        /// Keeps the main thread until the kernel has spoken, so nothing can be sent on before the end.
        func replaceDuringText() -> Bool {
            let count = runtime.counters.hostTexts
            portal.bridged.notifyLifecycle(.paused)
            let deadline = ContinuousClock.now + .seconds(5)
            while runtime.counters.hostTexts == count, ContinuousClock.now < deadline { usleep(1000) }
            channel.documentDidCommit(portal.bridged.portal.entryURL)
            return runtime.counters.hostTexts == count + 1
        }
        let result: Section = [
            "session": session, "emitted": replaceDuringText(), "observed": try await observe(portal.bridged),
            "log": try await portal.page.log(1), "page": try await portal.page.refused(),
        ]
        portal.close()
        return result
    }

    /// IG11, IG12: three live Portals, two of the same app. The third has a configuration of its own.
    func several() async throws -> Section {
        let another = HostConfiguration(
            hostName: "Another host", hostVersion: "5.0.0", grantedScopes: ["storage"], locale: "en-US", colorScheme: .dark
        )
        let open = [
            ("A1", try await connected(appA)), ("A2", try await connected(appA)), ("B1", try await connected(appB, another)),
        ]
        var seen: [String: Section] = [:]
        for (name, portal) in open {
            seen[name] = ["session": try await portal.page.run("""
                const client = await window.moonpool.connect();
                const session = await client.initialize();
                await client.call('portal.ping');
                return session;
                """), "page": try await portal.page.describe()]
        }
        open[0].1.close()
        for (name, portal) in open {
            if name != "A1" {
                seen[name]?["afterA1"] = try await portal.page.run("return (await window.moonpool.connect()).call('portal.ping')")
                seen[name]?["log"] = try await portal.page.log(3)
                seen[name]?["page"] = try await portal.page.describe()
            }
            seen[name]?["observed"] = try await observe(portal.bridged)
            seen[name]?["webView"] = !portal.bridged.portal.subviews.isEmpty
        }
        open[1].1.close()
        open[2].1.close()
        return seen
    }

    /// IG13: the runtime ends with its Portal, however that comes about.
    func leftovers() async throws -> Section {
        /// How many runtimes there are, after those that end have ended.
        func ended(_ what: String) async throws -> Int {
            _ = try await wait(for: "the end of the runtime of \(what)") { engine.liveRuntimeCount == 0 ? true : nil }
            return engine.liveRuntimeCount
        }
        var result: Section = ["earlier": try await ended("the earlier stages")]

        let closed = try await connected(appP)
        var live = engine.liveRuntimeCount
        closed.close()
        result["closed"] = ["during": live, "after": try await ended("a closed Portal"), "observed": try await observe(closed.bridged)]

        struct Left {
            weak var portal: Portal?
            weak var channel: GuestChannel?
            weak var runtime: PortalHostRuntime?
        }
        func letGo() async throws -> Left {
            let opened = try await connected(appP)
            opened.bridged.portal.removeFromSuperview()
            live = engine.liveRuntimeCount
            return Left(portal: opened.bridged.portal, channel: channel(of: opened.bridged.portal), runtime: runtime(of: opened.bridged))
        }
        let left = try await letGo()
        result["let go"] = [
            "during": live, "after": try await ended("a Portal that was let go"),
            "released": try await wait(for: "the release of a bridge that was let go", seconds: 5) {
                left.portal == nil && left.channel == nil && left.runtime == nil ? true : nil
            },
        ]

        let cancelled = await Task {
            do {
                try await portals.open(registration(appP), Self.host) { loader in
                    live = engine.liveRuntimeCount
                    withUnsafeCurrentTask { $0?.cancel() }
                    return PortalSchemeHandler(loader: loader)
                }.close()
                return "opened"
            } catch {
                return "\(error)"
            }
        }.value
        result["cancelled"] = ["outcome": cancelled, "during": live, "after": try await ended("a cancelled opening")]

        let retired = try await connected(appP)
        await breakPolicy(appP)
        var refused = "opened"
        do {
            try await portals.open(registration(appP), Self.host) { loader in
                live = engine.liveRuntimeCount
                return PortalSchemeHandler(loader: loader)
            }.close()
        } catch {
            refused = "\(error)"
        }
        result["refused"] = ["outcome": refused, "during": live, "after": try await ended("a refused opening"),
                             "observed": try await observe(retired.bridged)]
        retired.bridged.portal.removeFromSuperview()
        return result
    }

    /// IG15: changes before there is a document, before one initializes and after; the third document starts without news.
    func notifications() async throws -> Section {
        let portal = try await open(appB)
        let bridged = portal.bridged
        var result: Section = ["before": Dictionary(uniqueKeysWithValues: bridged.observations().channel.map { ($0.key.rawValue, $0.value) })]
        bridged.notifyLifecycle(.paused)
        bridged.notifyEnvironment(locale: "en-US")
        func tell(_ state: LifecycleState, _ scheme: ColorScheme) {
            bridged.notifyLifecycle(state)
            bridged.notifyEnvironment(colorScheme: scheme)
        }
        for name in ["first", "second", "third"] {
            if name == "first" { try await portal.page.next() } else { try await portal.page.leave("location.reload()") }
            if name != "third" { tell(.paused, .dark) }
            // The first document has ended by the second round.
            if name != "first" { runtime(of: bridged).notifyLifecycle(documentGeneration: "1", state: .paused) }
            try await settle()
            let early = try await portal.page.log(0)
            let session = try await portal.page.run("""
                window.notes = [];
                const client = await window.moonpool.connect();
                client.onNotification(({ method, params }) => { window.notes.push([method, params]); });
                return client.initialize();
                """)
            tell(.resumed, .light)
            bridged.notifyEnvironment(locale: "en-GB", colorScheme: .light)
            result[name] = ["early": early, "session": session, "log": try await portal.page.log(4),
                            "notes": try await portal.page.read("window.notes")]
        }
        portal.close()
        return result
    }

    /// IG02, IG14: one runtime ends on its own. Then the engine closes under another Portal while a third one opens.
    func runtimeLoss() async throws -> Section {
        let a = try await connected(appA), b = try await connected(appB)
        let earlier = endings.count
        func told(_ count: Int) async throws {
            _ = try await wait(for: "\(count) endings") { endings.count - earlier == count ? true : nil }
        }
        runtime(of: a.bridged).retire()
        try await told(1)
        var result: Section = ["survivor": try await b.page.run(initialize)]
        do {
            try await portals.open(registration(appA), Self.host) { [engine] loader in
                engine.close()
                return PortalSchemeHandler(loader: loader)
            }.close()
            result["opening"] = "opened"
        } catch {
            result["opening"] = "\(error)"
        }
        try await told(2)
        try await settle()
        for (name, portal) in [("a", a.bridged.portal), ("b", b.bridged.portal)] {
            result[name] = ["active": portal.isActive, "webView": !portal.subviews.isEmpty]
            portal.removeFromSuperview()
        }
        result["endings"] = endings
        result["closedEngine"] = try await refusal("com.example.bridge.refused")
        return result
    }
}
