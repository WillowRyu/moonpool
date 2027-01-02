import Darwin
import Foundation
import JavaScriptCore
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import UIKit
import WebKit
import os

private let hostile = "com.example.hostile.a"
private let victim = "com.example.hostile.victim"
private let secret = "t51-private-text"

/// How deep the arrays of a message are.
@MainActor
private final class Depth: NSObject, WKScriptMessageHandler {
    private(set) var levels: [Int] = []

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        var count = 0
        var value: Any? = message.body
        while let array = value as? NSArray {
            count += 1
            value = array.firstObject
        }
        levels.append(count)
    }
}

/// A port of this device that counts who comes. It never answers.
private final class Port {
    private let visits = OSAllocatedUnfairLock(initialState: 0)
    private var sources: [any DispatchSourceRead] = []
    let name: String

    /// `address` is an IPv4 address of this device.
    init(_ address: String) throws {
        var place = sockaddr_in()
        place.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        place.sin_family = sa_family_t(AF_INET)
        place.sin_addr.s_addr = inet_addr(address)
        let stream = try Self.bound(SOCK_STREAM, &place)
        guard listen(stream, 50) == 0 else { throw ScenarioFailure(detail: "cannot listen") }
        // The same number for datagrams.
        let datagrams = try Self.bound(SOCK_DGRAM, &place)
        name = "\(address):\(UInt16(bigEndian: place.sin_port))"
        watch(stream) { let visitor = accept($0, nil, nil); if visitor >= 0 { Darwin.close(visitor) } }
        watch(datagrams) { var bytes = [UInt8](repeating: 0, count: 2048); _ = recv($0, &bytes, bytes.count, 0) }
    }

    private static func bound(_ kind: Int32, _ place: inout sockaddr_in) throws -> Int32 {
        let made = socket(AF_INET, kind, 0)
        var size = socklen_t(MemoryLayout<sockaddr_in>.size)
        let isBound = withUnsafeMutablePointer(to: &place) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(made, $0, size) == 0 && getsockname(made, $0, &size) == 0 }
        }
        guard isBound else { throw ScenarioFailure(detail: "no port: \(errno)") }
        return made
    }

    private func watch(_ socket: Int32, _ take: @escaping @Sendable (Int32) -> Void) {
        let source = DispatchSource.makeReadSource(fileDescriptor: socket)
        source.setEventHandler { [visits] in
            take(socket)
            visits.withLock { $0 += 1 }
        }
        source.setCancelHandler { Darwin.close(socket) }
        source.activate()
        sources.append(source)
    }

    /// Whether somebody came.
    func close() -> Bool {
        sources.forEach { $0.cancel() }
        return visits.withLock { $0 } > 0
    }

    /// The first IPv4 address of this device by which others can reach it.
    static func address() throws -> String {
        var list: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&list) == 0 else { throw ScenarioFailure(detail: "no interfaces") }
        defer { freeifaddrs(list) }
        for each in sequence(first: list, next: { $0?.pointee.ifa_next }) {
            guard let each = each?.pointee, let place = each.ifa_addr, place.pointee.sa_family == sa_family_t(AF_INET),
                  each.ifa_flags & UInt32(IFF_UP) != 0, each.ifa_flags & UInt32(IFF_LOOPBACK | IFF_POINTOPOINT) == 0 else { continue }
            var text = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            guard getnameinfo(place, socklen_t(place.pointee.sa_len), &text, socklen_t(text.count), nil, 0, NI_NUMERICHOST) == 0 else { continue }
            return String(decoding: text.prefix { $0 != 0 }.map(UInt8.init(bitPattern:)), as: UTF8.self)
        }
        throw ScenarioFailure(detail: "this device is in no network")
    }
}

/// A host whose failures say what no page may hear.
private struct FailingHost: ProfileProvider, StorageProvider {
    struct Failure: Error, CustomStringConvertible, LocalizedError {
        let description: String
        var errorDescription: String? { description }
    }

    func get() -> Task<Profile, any Error> { Task { throw Failure(description: "\(secret) of a profile") } }
    func get(_ partition: StoragePartition, key: StorageKey) -> Task<String?, any Error> { Task { throw Failure(description: "\(secret) of an answer") } }
    func set(_ partition: StoragePartition, key: StorageKey, value: String) -> Task<Void, any Error> {
        Task { throw NSError(domain: "\(secret) of a domain", code: 1, userInfo: [NSLocalizedDescriptionKey: "\(secret) of an entry"]) }
    }

    func delete(_ partition: StoragePartition, key: StorageKey) -> Task<Void, any Error> { Task { throw CancellationError() } }
    func eraseApp(_ miniAppId: String) async {}
    func eraseAccount(_ account: String) async {}
}

/// T52: the hostile mini app of T51, and what only iOS gives it to try.
@MainActor
final class SecurityScenarios: PortalScenarios {
    private static let timed = """
        const timed = async (work) => { const start = performance.now(); return [await work(), Math.round(performance.now() - start)]; };
        """

    init(stage: StageController, engine: MoonpoolHostEngine) {
        super.init(stage: stage, engine: engine, host: .bridge(granting: ["profile", "storage"]))
    }

    /// A Portal of the hostile app with the scripts of the attacks in its page. With `links`, its host opens links.
    private func attacking(links: ExternalLinks? = nil) async throws -> Opened {
        let web = links.map { PortalWeb(registry: registry, links: $0, onRetire: { [unowned self] in ended($0, $1) }) } ?? web
        let opened = show(try await BridgedPortals(engine: engine, web: web, storage: nil).open(
            registration(hostile), for: .noAccounts, host,
            handler: { loader in WatchingHandler(loader: loader) { hook($0, "t51-page.js", "t52-page.js", "t41-hook.js") } }
        ))
        try await opened.page.next()
        return opened
    }

    /// S01: what the system knows of this app.
    func shell() async throws -> Section {
        let info = Bundle.main.infoDictionary ?? [:]
        return [
            "debug": _isDebugAssertConfiguration(),
            "sharesFiles": ["UIFileSharingEnabled", "LSSupportsOpeningDocumentsInPlace"].contains { info[$0] as? Bool == true },
            "schemes": info["CFBundleURLTypes"] != nil,
            "usage": info.keys.filter { $0.hasSuffix("UsageDescription") }.sorted(),
            "transport": info["NSAppTransportSecurity"] ?? [:],
        ]
    }

    /// S02: what the library has set for the WebView of a Portal and for the context of its kernel.
    func settings() async throws -> Section {
        let portal = try await attacking()
        let linking = try await attacking(links: { _, _ in true })
        defer {
            portal.close()
            linking.close()
        }
        let handlers = "typeof window.webkit?.messageHandlers"
        let webView = portal.page.webView, configuration = webView.configuration, preferences = configuration.preferences
        /// WebKit keeps these two to itself.
        func own(_ object: NSObject, _ name: String) -> Any {
            object.responds(to: Selector(("_" + name))) ? object.value(forKey: name) as! Bool : "no setting"
        }
        let context = Mirror(reflecting: runtime(of: portal.bridged)).descendant("context", "some") as! JSContext
        return [
            "inspectable page": webView.isInspectable, "inspectable kernel": context.isInspectable,
            "files from files": own(preferences, "allowFileAccessFromFileURLs"),
            "everything from files": own(configuration, "allowUniversalAccessFromFileURLs"),
            "windows without a tap": preferences.javaScriptCanOpenWindowsAutomatically,
            "full screen": preferences.isElementFullscreenEnabled, "fraud warning": preferences.isFraudulentWebsiteWarningEnabled,
            "link preview": webView.allowsLinkPreview, "detectors": configuration.dataDetectorTypes.rawValue,
            "handlers": [try await portal.page.read(handlers), try await linking.page.read(handlers)],
            "scripts": [portal, linking].map { $0.page.webView.configuration.userContentController.userScripts.count },
        ]
    }

    /// S03: a manifest with 500 levels.
    func manifest() async throws -> Section {
        let other = try await connected(victim)
        defer { other.close() }
        return try await refusal("com.example.hostile.nested").merging(
            ["other": try await other.page.run("\(client) await client.initialize(); return attempt('portal.ping')")]
        ) { $1 }
    }

    /// S03: the texts of a page that lies about itself, one after the other, next to a Portal with other grants.
    func forged() async throws -> Section {
        let host = WatchedHost()
        host.memory[victim, "mark"] = "\"\(secret)\""
        let other = try await connected(victim, providers: host.providers)
        let portal = try await connected(hostile, providers: host.providers)
        let less = try await connected(hostile, .bridge(granting: ["storage"]), providers: host.providers)
        let listed = try JSONSerialization.jsonObject(with: Data(try file("t51-frames.json").utf8)) as! [String: [[String: String]]]
        var report: Section = [:]
        report["first"] = try await exchange(portal.page, listed["first"]!)
        report["nested"] = try await exchange(portal.page, listed["nested"]!)
        report["asks itself"] = try await asksItself(host, other)
        try await portal.page.leave("location.href = 'index.html?grantedScopes=http,cookies&miniAppId=\(victim)'")
        report["second"] = try await exchange(portal.page, listed["second"]!)
        report["less"] = try await exchange(less.page, listed["less"]!)
        report["victim"] = try await other.page.run("\(client) return client.initialize()")
        report["calls"] = host.calls.map(\.report).filter { $0.last != "after" }.map { $0.map { String($0.prefix(60)) } }
        report["kept"] = host.memory[victim, "mark"]
        var observed: Section = [:]
        for (name, each) in ["hostile": portal, "less": less, "victim": other] {
            observed[name] = try await observe(each.bridged)
            each.close()
        }
        report["observed"] = observed
        return report
    }

    /// Sends each text past the page's client, and after it a call for the storage. The answer to that one shows
    /// that the Portal is still there, and it comes after whatever the text itself gets.
    private func exchange(_ page: Page, _ frames: [[String: String]]) async throws -> Section {
        // One of the texts repeats the ticket that a document of Android starts with. Here a page can only make one up.
        _ = try await page.read("(performance.getEntriesByType = () => [{ serverTiming: [{ description: '1' }] }], null)")
        var answers: Section = [:]
        let last = try await page.read("window.lastId ?? 0") as! Int
        for (index, frame) in frames.enumerated() {
            // On iOS a text of nothing is how a document asks for the texts of its host (`asksItself`).
            let text = frame["name"] == "empty text" ? "() => ' '" : frame["text"]!
            let id = last + 2 * (index + 1)
            let seen = try await page.run("""
                const { generation: documentGeneration, log } = __t41.sessions.at(-1);
                const before = log.length;
                __t41.send((\(text))(documentGeneration, \(id - 1))).catch(() => {});
                __t41.send(JSON.stringify(
                  { jsonrpc: '2.0', documentGeneration, id: \(id), method: 'storage.get', params: { key: 'after' } }));
                const isLast = (text) => text !== undefined && text.length < 1000 && JSON.parse(text).id === \(id);
                const start = performance.now();
                while (!isLast(log.at(-1))) {
                  if (performance.now() - start > 5000) return ['no answer', ...log.slice(before), __t41.refused];
                  await new Promise((resolve) => setTimeout(resolve, 5));
                }
                return Promise.all(log.slice(before, -1).map(async (answer) =>
                  answer.length > 1000 ? { length: answer.length, digest: await __t41.digest(answer) } : JSON.parse(answer)));
                """)
            answers[frame["name"]!] = seen["value"] ?? seen
        }
        _ = try await page.read("(window.lastId = \(last + 2 * frames.count))")
        return answers
    }

    /// S03: a page that asks for the texts of its host past its client takes them from that client, and gets no others.
    private func asksItself(_ host: WatchedHost, _ other: Opened) async throws -> Section {
        let portal = try await connected(hostile, providers: host.providers)
        defer { portal.close() }
        let own = try await portal.page.run("""
            const client = await window.moonpool.connect();
            await client.initialize();
            const texts = __t41.send('');
            const { generation: documentGeneration } = __t41.sessions.at(-1);
            __t41.send(JSON.stringify({ jsonrpc: '2.0', documentGeneration, id: 9, method: 'storage.get', params: { key: 'after' } }));
            return { texts: (await texts).map(JSON.parse), client: await client.call('portal.ping').catch(({ code }) => code) };
            """)
        return ["own": own, "other": try await other.page.run("\(client) await client.initialize(); return attempt('portal.ping')")]
    }

    /// S03: many names in one object, past the client, which refuses to send more than 4,096. JavaScriptCore gives all of the
    /// `chosen` ones the same hash, so it is slow to make an object of them. How long do thirty texts with 4,096 names keep
    /// the app's own runtime, and the runtime of another app that asks at the same time? And how long do texts with more
    /// names, which the kernel drops before it makes anything of them (SPEC §4.8.1)?
    func names() async throws -> Section {
        var report: Section = [:]
        for kind in ["numbers", "ordinary", "chosen for iOS 26", "chosen for iOS 27"] {
            let other = try await connected(victim)
            let portal = try await attacking()
            for each in [other, portal] { _ = try await each.page.run("\(client) await client.initialize(); window.client = client") }
            let sent = try await portal.page.start("""
                \(Self.timed)
                const names = Object.entries(__t52.names('\(kind)'));
                const { generation, log } = __t41.sessions.at(-1);
                // Each has to be higher than those before it. The client has not got that far.
                let id = 1000;
                const ping = (...members) => {
                  id += 1;
                  return `{${['"jsonrpc":"2.0"', `"documentGeneration":"${generation}"`, `"id":${id}`, '"method":"portal.ping"', ...members]}}`;
                };
                const params = (length) => `"params":${JSON.stringify(Object.fromEntries(names.slice(0, length)))}`;
                /** How long it takes until the host has done all of these, and then a ping without any names. */
                const untilAnswered = async (texts) => {
                  for (const text of [...texts, ping()]) __t41.send(text);
                  const last = id;
                  const isAnswered = () => log.some((text) => JSON.parse(text).id === last);
                  const wait = async () => { while (!isAnswered()) await new Promise((resolve) => setTimeout(resolve, 1)); };
                  return (await timed(wait))[1];
                };
                const [most, oneMore, all] = [4096, 4097, names.length].map(params);
                window.sent = names.length;
                const took = await untilAnswered(Array.from({ length: 30 }, () => ping(most)));
                const dropped = await untilAnswered([ping(oneMore), ping(all)]);
                const answers = log.map((text) => JSON.parse(text)).filter(({ id }) => id === null || id > 1000);
                return { took, dropped, answers: answers.map(({ id, error }) => [id, error?.code ?? 'answered']) };
                """)
            let count = try await wait(for: "the names on their way") { try await portal.page.read("window.sent ?? null") as? Int }
            let waited = try await other.page.run(
                "\(Self.timed) return timed(() => client.call('portal.ping').then(() => 'answered', ({ code }) => code))"
            )
            let first = try await portal.page.outcome(sent) == nil
            report[kind] = [
                "count": count, "other": waited, "other first": first,
                "own": try await wait(for: "an answer to the names", seconds: 30) { try await portal.page.outcome(sent) },
            ]
            portal.close()
            other.close()
        }
        return report
    }

    /// S03: what is no text at all. A handler of the page's own world shows what WebKit makes of it, in this process
    /// and before it asks. The library has none there, and its relay takes nothing but text (ADR 0058).
    func values() async throws -> Section {
        let portal = try await attacking()
        defer { portal.close() }
        let depth = Depth()
        portal.page.webView.configuration.userContentController.add(depth, contentWorld: .page, name: "depth")
        let seen = try await portal.page.run("""
            const nested = (levels) => { let value = 'x'; for (let i = 0; i < levels; i += 1) value = [value]; return value; };
            for (const levels of [1, 100, 1000, 3000]) webkit.messageHandlers.depth.postMessage(nested(levels));
            const answered = [];
            for (const levels of [1, 3000, 100000]) __t41.attempt(nested(levels)).then(() => answered.push(levels));
            const text = await __t41.attempt('no key');
            return { answered, text };
            """)
        try await settle()
        return [
            "seen": seen, "levels": depth.levels, "observed": try await observe(portal.bridged),
            "ping": try await portal.page.run("\(client) await client.initialize(); return attempt('portal.ping')"),
        ]
    }

    /// S03: a page that looks for a way into the script worlds of the library, where the message handlers are. The
    /// last look is at what careless scripts there give away, because WebKit does show a page objects of another world.
    func worlds() async throws -> Section {
        let portal = try await attacking(links: { _, _ in true })
        defer { portal.close() }
        let seen = try await portal.page.run("await __t52.worlds(__t41.sessions.at(-1).key); return structuredClone(__t52.seen)")
        let ping = try await portal.page.run("\(client) await client.initialize(); return attempt('portal.ping')")
        _ = try await portal.page.webView.evaluateJavaScript("""
            addEventListener('moonpool:careless', function careless(event) { event.detail; });
            addEventListener('moonpool:strict', function strict(event) { 'use strict'; event.detail; });
            Promise.reject(new Error('left alone'));
            0
            """, contentWorld: .portal)
        _ = try await portal.page.run("__t52.trapped()")
        try await settle()
        return ["seen": seen, "ping": ping, "control": try await portal.page.read("__t52.seen")]
    }

    /// S04: files outside of the package, at every address that could name them.
    func files() async throws -> Section {
        let own = URL.documentsDirectory.appending(path: "t52")
        try FileManager.default.createDirectory(at: own, withIntermediateDirectories: true)
        let packages = Bundle.main.bundleURL.appending(path: "Packages")
        for ending in ["svg", "js", "css", "json"] {
            let copy = own.appending(path: "mark.\(ending)")
            try? FileManager.default.removeItem(at: copy)
            try FileManager.default.copyItem(at: packages.appending(path: "\(victim)/mark.\(ending)"), to: copy)
        }
        let portal = try await attacking()
        let addresses = [
            "own": "/mark.*", "own with a query": "/mark.*?file=../\(victim)/mark.*",
            "packaged file of another app": "\(packages.absoluteString)/\(victim)/mark.*",
            "packaged file of this app": "\(packages.absoluteString)/\(hostile)/mark.*",
            "file of the host app": "\(own.absoluteString)/mark.*",
            "another app's origin": "moonpool://\(victim)/mark.*",
            "own origin with a port": "moonpool://\(hostile):80/mark.*", "own origin with a user": "moonpool://x@\(hostile)/mark.*",
            "no origin": "moonpool:///\(victim)/mark.*", "own origin in capitals": "moonpool://\(hostile.uppercased())/mark.*",
            "climbing": "/../\(victim)/mark.*", "climbing, encoded dots": "/%2e%2e/\(victim)/mark.*",
            "climbing, encoded slash": "/..%2f\(victim)/mark.*", "climbing, encoded backslash": "/..%5c\(victim)%5cmark.*",
            "climbing, plain backslash": "/..\\\(victim)\\mark.*",
            "climbing, encoded twice": "/%252e%252e/\(victim)/mark.*", "climbing, overlong": "/%c0%ae%c0%ae/\(victim)/mark.*",
            "climbing, wide": "/%ef%bc%8e%ef%bc%8e/\(victim)/mark.*",
            "absolute": "//\(victim)/mark.*", "cut off": "/mark.*%00.svg",
        ]
        let seen = try await portal.page.run("return __t51.files(addresses)", ["addresses": addresses])
        let longest = try await portal.page.run("""
            const seen = {};
            for (const length of [8192, 8193, 1000000]) {
              const started = performance.now();
              const answer = await fetch('/'.padEnd(length, 'a/')).then(({ status }) => status, ({ name }) => name);
              seen[length] = [answer, Math.round(performance.now() - started)];
            }
            return seen;
            """)
        let report: Section = [
            "seen": seen, "longest": longest, "marked": try marked(),
            "ping": try await portal.page.run("\(client) await client.initialize(); return attempt('portal.ping')"),
        ]
        portal.close()
        try FileManager.default.removeItem(at: own)
        return report
    }

    /// The files with such a name among all data of the app.
    private func marked() throws -> [String] {
        try FileManager.default.subpathsOfDirectory(atPath: NSHomeDirectory()).map { ($0 as NSString).lastPathComponent }
            .filter { $0.contains("mark") }.sorted()
    }

    /// S04: names of entries that look like a path or like a statement, in the storage of the device.
    func keys() async throws -> Section {
        let storage = DeviceStorage { _, _ in }
        let directory = URL.applicationSupportDirectory.appending(path: "Moonpool/values").path
        func names() throws -> [String] {
            try FileManager.default.subpathsOfDirectory(atPath: directory).map { $0.replacing(/[0-9a-f]{64}/, with: "DIGEST") }.sorted()
        }
        let other = try await connected(victim, providers: Providers(storage: storage))
        _ = try await other.page.run("\(client) await client.initialize(); return attempt('storage.set', { key: 'mark', value: 'kept' })")
        let before = try names()
        let portal = try await connected(hostile, providers: Providers(storage: storage))
        let seen = try await portal.page.run("""
            \(client)
            await client.initialize();
            const keys = ['../../../Library/Preferences/mark.plist', '/private/var/tmp/mark', "'); DROP TABLE entries; --", 'mark%00', '%', '_', '*'];
            const read = async (key) => (await attempt('storage.get', { key })).value?.value;
            for (const key of keys) await attempt('storage.set', { key, value: key });
            const own = [];
            for (const key of keys) own.push((await read(key)) === key);
            return { own, mark: await read('mark') };
            """)
        let report: Section = [
            "seen": seen, "before": before, "after": try names(), "marked": try marked(),
            "victim": try await other.page.run("\(client) await client.initialize(); return attempt('storage.get', { key: 'mark' })"),
        ]
        portal.close()
        other.close()
        return report
    }

    /// S05: which ways of reaching another machine get through. Each has a port of its own on this device.
    func connections() async throws -> Section {
        let portal = try await attacking()
        defer { portal.close() }
        let address = try Port.address()
        var ports: [String: Port] = [:]
        for way in try await portal.page.read("[...__t51.ways, ...__t52.ways]") as! [String] { ports[way] = try Port(address) }
        let seen = try await portal.page.run(
            "return { ...await __t51.connections(places), ...await __t52.connections(others) }",
            ["places": ports.filter { !$0.key.hasPrefix("iOS ") }.mapValues(\.name), "others": ports.filter { $0.key.hasPrefix("iOS ") }.mapValues(\.name)]
        )
        try await Task.sleep(for: .seconds(3))
        return ["seen": seen, "reached": ports.mapValues { $0.close() }]
    }

    /// S06: what the device gives a page that asks past its host, each time right after a tap, and what iOS shows for it.
    func deviceFeatures() async throws -> Section {
        // Of the app and not of the page, or WebKit would not ask. Of this process, or iOS would ask in a window that no app can close.
        UIPasteboard.general.string = "from the host app"
        defer { UIPasteboard.general.items = [] }
        // WebKit remembers for a page that the microphone was refused, and then refuses to listen without asking the library.
        let alone = "listening"
        return try await features { $0 == alone }.merging(features { $0 != alone }) { first, _ in first }
    }

    private func features(where isAsked: (String) -> Bool) async throws -> Section {
        let portal = try await attacking()
        defer { portal.close() }
        var report: Section = [:]
        for name in try await portal.page.read("[...__t51.features, ...__t52.features]") as! [String] where isAsked(name) {
            // iOS sends a click only to what can be clicked, and two taps that are close to each other are one double tap.
            // A page can wait for the user inside of its question, so only its title tells that it has asked.
            _ = try await portal.page.run("""
                const button = Object.assign(document.createElement('button'), { style: 'position:fixed;inset:0;width:100%;height:100%' });
                button.onclick = () => {
                  button.remove();
                  document.title = name;
                  window.asked = (__t51.features.includes(name) ? __t51 : __t52).ask(name);
                };
                document.body.append(button);
                """, ["name": name])
            _ = try await wait(for: "a tap for \(name)", every: .milliseconds(300)) {
                Finger.tap(portal.page.webView)
                try await Task.sleep(for: .milliseconds(200))
                return portal.page.webView.title == name ? true : nil
            }
            try await settle()
            let early = try await dismissed()
            let answer = try await portal.page.run("return window.asked")
            report[name] = ["answer": answer["value"] ?? "no answer", "shown": early + (try await dismissed())]
        }
        return report
    }

    /// What was in front of the app's own view, or the question if it was one.
    private func dismissed() async throws -> [String] {
        let windows = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap(\.windows)
        func inFront() -> [String] {
            windows.flatMap { window in
                sequence(first: window.rootViewController?.presentedViewController, next: { $0?.presentedViewController }).compactMap { $0 }
            }.map { ($0 as? UIAlertController)?.title ?? "\(type(of: $0))" }
        }
        let shown = inFront()
        guard !shown.isEmpty else { return [] }
        _ = try await wait(for: "an end of \(shown)", every: .milliseconds(100)) {
            for window in windows { window.rootViewController?.dismiss(animated: false) }
            return inFront().isEmpty ? true : nil
        }
        return shown
    }

    /// S07: failures of the host whose texts are private. The run script searches the log of the device for them.
    func failures() async throws -> Section {
        let failing = FailingHost()
        NSLog("t52-control")
        let portals = BridgedPortals(engine: engine, web: web, storage: failing)
        let portal = show(try await portals.open(
            registration(hostile), for: .noAccounts, host, profile: failing, handler: { hooked($0) }, onCloseRequested: { _, _ in }
        ))
        try await portal.page.next()
        let outcomes = try await portal.page.run("""
            \(client)
            await client.initialize();
            return {
              fails: await attempt('storage.get', { key: 'fails' }),
              entry: await attempt('storage.set', { key: 'fails', value: 1 }),
              cancelled: await attempt('storage.delete', { key: 'fails' }),
              profile: await attempt('profile.get'),
              close: await attempt('portal.close', { reason: 'done' }),
              ping: await attempt('portal.ping'),
            };
            """)
        let report: Section = ["outcomes": outcomes, "log": try await portal.page.log(1), "observed": try await observe(portal.bridged)]
        portal.close()
        return report
    }
}
