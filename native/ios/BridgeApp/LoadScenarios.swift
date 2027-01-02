import Foundation
import JavaScriptCore
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import os

private let hostileApps = ["com.example.kept.a", "com.example.kept.b", "com.example.kept.c"]
private let ordinaryApp = "com.example.limits"
private let seconds = 3

/// T55: what mini apps can take from their host app, and for how long (IE10 to IE14). The pages go around the client of the
/// library, which keeps to the limits of SPEC §4.8.1 by itself. No page gets around the library's script behind it.
///
/// Sizes are in megabytes and times in milliseconds.
@MainActor
final class LoadScenarios: PortalScenarios {
    /// The service of the run script.
    private let service: String

    init(stage: StageController, engine: MoonpoolHostEngine, service: String) {
        self.service = service
        super.init(stage: stage, engine: engine, host: .bridge(granting: ["storage", "http", "cookies"]))
    }

    /// An app whose page has initialized.
    private func opened(
        _ app: String, _ storage: any StorageProvider = MemoryStorage(), images: [RemoteImage] = [], services: [String] = []
    ) async throws -> Opened {
        let portals = BridgedPortals(engine: engine, web: web, storage: storage)
        let registered = registration(app, images: RemoteImageRegistration(images: images), services: services)
        let portal = show(try await portals.open(registered, for: .noAccounts, host) { loader in
            WatchingHandler(loader: loader) { hook($0, "t41-hook.js", "t54-page.js") }
        })
        try await portal.page.next()
        // The page script of T54 reads the texts of its host from the hook of T40.
        _ = try await value(of: portal, """
            \(client)
            window.__t40 = { get log() { return __t41.sessions.at(-1).log; } };
            await client.initialize();
            """)
        return portal
    }

    private func hostile(_ app: String, _ storage: any StorageProvider = MemoryStorage(), services: [String] = []) async throws -> Opened {
        let portal = try await opened(app, storage, services: services)
        _ = try await value(of: portal, "\(client) return __t54.takeApart(client);")
        return portal
    }

    /// What `code` returns. An error of the page is one of the scenario too.
    private func value(of portal: Opened, _ code: String) async throws -> Any {
        let outcome = try await portal.page.run(code)
        guard outcome["error"] == nil else { throw ScenarioFailure(detail: "\(outcome)") }
        return outcome["value"] ?? NSNull()
    }

    /// What the page's own code named `name` has returned in the end.
    private func end(of portal: Opened, _ name: String) async throws -> Any {
        let outcome = try await wait(for: "the end", seconds: 30) {
            guard portal.bridged.portal.isActive else { throw ScenarioFailure(detail: "the Portal has ended: \(endings)") }
            return try await portal.page.outcome(name)
        }
        guard outcome["error"] == nil else { throw ScenarioFailure(detail: "\(outcome)") }
        return outcome["value"] ?? NSNull()
    }

    private func delivered(_ portal: Opened) -> Int { portal.bridged.observations().channel[.delivered] ?? 0 }

    private func watched(_ work: () async throws -> Any) async throws -> Section {
        try await settle()
        let watch = Watch()
        let outcome: Result<Any, any Error>
        do { outcome = .success(try await work()) } catch { outcome = .failure(error) }
        let seen = await watch.stop()
        return seen.merging(["value": try outcome.get()]) { $1 }
    }

    /// What the host app still has once nothing of it is needed. A kernel reads its text to the end before it goes, and
    /// the system counts some memory for a moment longer. So this waits until not much more is there than `before`, but
    /// for five seconds at most.
    private func left(_ before: Double) async throws -> Double {
        for _ in 0..<50 where footprint() > before + 5 { try await Task.sleep(for: .milliseconds(100)) }
        return footprint()
    }

    /// IE10: the longest texts, requests and answers, with letters that take different ways through the host.
    func longest() async throws -> Section {
        let portal = try await hostile(hostileApps[0], services: [service])
        var report: Section = [:]
        // No client of the library would send these.
        for (name, letter) in [("controls", "\\u0001"), ("halves", "\\ud800")] {
            // The kernel says of each that it is no JSON. The ping makes sure that it has read this one.
            report["text of \(name)"] = try await watched {
                try await value(of: portal, """
                    \(client)
                    __t54.send(client, '\(letter)'.repeat(4_194_304));
                    await client.call('portal.ping');
                    return __t40.log.filter((text) => text.includes('-32700')).length;
                    """)
            }
        }
        for (name, letter, count) in [
            ("plain", "a", 4_194_000), ("korean", "가", 4_194_000), ("pairs", "😀", 2_097_000), ("quotes", "\"", 2_097_000),
            ("controls", "\\u0001", 699_000),
        ] {
            let request = "{ url: '\(service)/?case=load&step=request-\(name)', method: 'POST', body: '\(letter)'.repeat(\(count)) }"
            report["request of \(name)"] = try await watched {
                try await value(of: portal, "\(client) return (await client.call('http.request', \(request))).status;")
            }
        }
        for name in ["plain", "korean", "pairs", "quotes", "controls"] {
            let request = "{ url: '\(service)/?case=load&step=\(name)' }"
            report["answer of \(name)"] = try await watched {
                try await value(of: portal, "\(client) return __t41.digest((await client.call('http.request', \(request))).bodyText);")
            }
        }
        portal.close()
        return report
    }

    /// IE11, IE14: what `count` hostile mini apps make the host hold, each of them all that it can, beside an ordinary one.
    /// The calls that wait are a few long ones, many that are just too short to be long ones, or many of which a program
    /// could make much more. Others read their cookies, which are as long as they can be, and get tens of thousands of new
    /// ones with each response. The last kind sends texts of which its kernel makes much more.
    ///
    /// It happens twice. What the system keeps of the first time, such as room for connections, serves the second one.
    private func everything(_ count: Int, _ load: String) async throws -> Section {
        var report = try await once(count, load)
        report["left again"] = try await once(count, load)["left"]
        return report
    }

    private func once(_ count: Int, _ load: String) async throws -> Section {
        let silent = SilentService()
        let origin = "https://127.0.0.1:\(try await silent.start())"
        // The same service for an app, but not for its cookies.
        let other = service.replacingOccurrences(of: "localhost", with: "127.0.0.1")
        let ordinary = try await opened(ordinaryApp)
        var portals: [Opened] = []
        for app in hostileApps.prefix(count) { portals.append(try await hostile(app, LargeValues(), services: [origin, service, other])) }
        let places = "{ silent: '\(origin)/', loud: '\(service)/?case=load&step=mixed', service: '\(service)', other: '\(other)' }"
        var report = try await watched {
            var running: [String] = [], seen: [Any] = []
            for portal in portals {
                running.append(try await portal.page.start("""
                    \(client)
                    const places = \(places), refused = {};
                    const asking = { ...client, call: (method, params) => client.call(method, params).catch((error) => {
                      const name = `${method} ${/step=(.*)/.exec(params?.url)?.[1] ?? ''} ${error.data?.reason ?? error.message}`;
                      refused[name] = (refused[name] ?? 0) + 1;
                      throw error;
                    }) };
                    return { ...await __t54.\(load), refused };
                    """))
            }
            let pings = try await value(of: ordinary, "\(client) return __t54.ping(client, \(seconds));")
            for (portal, name) in zip(portals, running) { seen.append(try await end(of: portal, name)) }
            return ["ordinary": pings, "hostile": seen, "connections": silent.connections.count] as Section
        }
        for portal in portals + [ordinary] { portal.close() }
        silent.close()
        report["left"] = try await left(report["before"] as! Double)
        return report
    }

    /// Each needs a process of its own. JavaScriptCore uses memory again that an earlier kernel has given back, and the
    /// system does not count that a second time.
    var kinds: [(String, @MainActor () async throws -> Section)] {
        func large(_ count: Int) -> (String, @MainActor () async throws -> Section) {
            ("large \(count)", { try await self.everything(count, "everything(asking, places, { first: 4_179_600, waiting: 3, units: 4_179_600 }, \(seconds))") })
        }
        func objects(_ count: Int) -> (String, @MainActor () async throws -> Section) {
            ("objects \(count)", { try await self.everything(count, "objects(client, \(seconds))") })
        }
        return [
            large(1), large(2), large(3),
            ("small 3", { try await self.everything(3, "everything(asking, places, { first: 4_179_600, waiting: 575, units: 15_900 }, \(seconds))") }),
            ("parts 3", { try await self.everything(3, "everything(asking, places, { first: 4_179_600, waiting: 290, units: 5_000, parts: true }, \(seconds))") }),
            ("cookies 3", { try await self.everything(3, "cookies(asking, places, \(seconds))") }),
            objects(1), objects(2), objects(3), ("idle", idle),
        ]
    }



    /// IE14: a kernel that has nothing to do gives back what one text took, while its Portal stays open.
    private func idle() async throws -> Section {
        let portal = try await hostile(hostileApps[0])
        var report = try await watched { try await value(of: portal, "\(client) return __t54.objects(client, 0.1);") }
        report["left"] = try await left(report["before"] as! Double)
        portal.close()
        return report
    }

    /// IE12: a page sends texts without pause and faster than anybody reads, beside an ordinary mini app.
    func flood() async throws -> Section {
        [
            "tiny": try await flood("null", atOnce: 400, most: 50_000),
            "middle": try await flood("'가'.repeat(16_400)", atOnce: 64, most: 20_000),
            "large": try await flood("'가'.repeat(1_048_576)", atOnce: 4, most: 200),
        ]
    }

    private func flood(_ text: String, atOnce: Int, most: Int) async throws -> Section {
        let ordinary = try await opened(ordinaryApp), portal = try await hostile(hostileApps[0])
        let before = delivered(portal)
        let report = try await watched {
            let running = try await portal.page.start("\(client) return __t54.flood(client, \(text), \(atOnce), \(most), \(seconds));")
            let pings = try await value(of: ordinary, "\(client) return __t54.ping(client, \(seconds));")
            let sent = try await end(of: portal, running)
            let dropped = portal.bridged.observations().runtime.guestTextsWithoutRoom
            return ["ordinary": pings, "sent": sent, "delivered": delivered(portal) - before, "dropped": dropped] as Section
        }
        portal.close()
        ordinary.close()
        return report
    }

    /// IE12: what a page sends while the main thread has something else to do: 32 large texts, or 128 smaller ones on each of
    /// 40 elements. For each element the library's relay starts again, in the same window or in a new one.
    func away() async throws -> Section {
        // With the right key, or the host would not hold them. It is `sending` that the next document gets as well.
        let sending = """
            const sending = (key) => {
              const line = document.createElement('i'), text = key + '가'.repeat(16_000);
              dispatchEvent(new MouseEvent('moonpool:line', { relatedTarget: line }));
              return () => {
                for (let n = 0; n < 128; n += 1) line.dispatchEvent(new InputEvent('moonpool:post', { detail: n, data: text }));
              };
            };
            const { key } = __t41.sessions.at(-1);
            """
        return [
            "large": try await away("""
                \(client)
                const text = '가'.repeat(1_048_576);
                setTimeout(() => { for (let n = 0; n < 32; n += 1) __t54.send(client, text); }, 300);
                """) { count, _ in count >= 32 },
            "rewritten": try await away("""
                \(sending)
                const sends = Array.from({ length: 40 }, () => {
                  document.open();
                  document.write('<!doctype html>');
                  document.close();
                  return sending(key);
                });
                setTimeout(() => { for (const send of sends) send(); }, 300);
                """) { count, _ in count >= 40 * 128 },
            // WebKit tells nobody of a document that a script makes.
            "made": try await away("""
                \(sending)
                const visit = (left, key) => {
                  sending(key)();
                  window.name = String(left);
                  if (left === 0) return;
                  const script = `const sending = ${sending}; const visit = ${visit}; visit(${left - 1}, '${key}');`;
                  const page = JSON.stringify('<script>' + script + '</' + 'script>');
                  setTimeout(() => { location.href = 'javascript:' + encodeURIComponent(page); });
                };
                setTimeout(() => visit(40, key), 300);
                """) { _, portal in try await portal.page.read("window.name") as? String == "0" },
        ]
    }

    /// The page is ready when the main thread goes away. The value is how many texts the host has taken once `isDone` says so,
    /// or after ten seconds.
    private func away(_ code: String, isDone: (Int, Opened) async throws -> Bool) async throws -> Section {
        let portal = try await hostile(hostileApps[0])
        let before = delivered(portal)
        let report = try await watched {
            try await portal.page.begin("(async () => { \(code) })();")
            try await Task.sleep(for: .milliseconds(250))
            usleep(1_500_000)
            for _ in 0..<100 where try await !isDone(delivered(portal) - before, portal) { try await Task.sleep(for: .milliseconds(100)) }
            return delivered(portal) - before
        }
        portal.close()
        return report
    }

    /// IE12: a page asks for twelve of the longest answers, and then it is too busy to take them.
    func answers() async throws -> Section {
        let portal = try await opened(hostileApps[0], LargeValues(), services: [service])
        let report = try await watched {
            try await value(of: portal, """
                \(client)
                const calls = Array.from({ length: 12 }, (_, n) => n % 2 === 0 ? client.call('storage.get', { key: 'large' })
                  : client.call('http.request', { url: '\(service)/?case=load&step=quotes' }));
                await new Promise((resolve) => { setTimeout(resolve); });
                const end = performance.now() + 2_000;
                while (performance.now() < end) {}
                return (await Promise.all(calls)).length;
                """)
        }
        portal.close()
        return report
    }

    /// IE13: a page asks for 100 files of 4 MiB from its package, for 16 images of 10 MiB, and for 8,192 files of 4 KiB.
    /// Then it is busy, and reads none of them for a while.
    func unread() async throws -> Section {
        let images = (0..<16).map { RemoteImage(path: "image\($0).png", target: "\(service)/?case=load&step=image&number=\($0)", type: "image/png") }
        let portal = try await opened(hostileApps[0], images: images)
        var report: Section = [:]
        for (name, count, path) in [("files", 100, "'large.json?' + n"), ("images", 16, "'image' + n + '.png'"), ("small", 8_192, "'small.json?' + n")] {
            report[name] = try await watched {
                try await value(of: portal, """
                    const kept = ((window.kept ??= {}).\(name) = []), start = performance.now();
                    let asked = 0;
                    for (let time = 0; time < 2_000; time = performance.now() - start) {
                      // Not faster than the host app can answer.
                      for (; asked < Math.min(time * 8, \(count)); asked += 1) {
                        const n = asked;
                        fetch(\(path)).then((response) => kept.push(response), () => {});
                      }
                    }
                    await new Promise((resolve) => { setTimeout(resolve, 2_000); });
                    return kept.filter(({ ok }) => ok).length;
                    """)
            }
        }
        // Then it reads all of them. How many have which length and sum tells whether they are whole.
        report["read"] = try await value(of: portal, """
            const read = {};
            for (const [name, responses] of Object.entries(window.kept)) {
              read[name] = {};
              for (const response of responses) {
                const body = await response.arrayBuffer();
                const sum = new Uint32Array(body, 0, body.byteLength >> 2).reduce((sum, word) => (sum * 31 + word) % 4_294_967_296, 0);
                const seen = `${body.byteLength} ${sum}`;
                read[name][seen] = (read[name][seen] ?? 0) + 1;
              }
            }
            return read;
            """)
        portal.close()
        report["left"] = try await left((report["files"] as! Section)["before"] as! Double)
        return report
    }

    /// IE13: what a page asks for while it is busy. WebKit keeps each request in the host app until it has ended, with the
    /// address, the header fields and the body that the page has chosen.
    func requests() async throws -> Section {
        let portal = try await opened(hostileApps[0])
        var report: Section = [:]
        for (name, count, options) in [
            ("address", 100, "['index.html?' + n + long]"), ("header", 100, "['index.html?' + n, { headers: { long } }]"),
            ("body", 100, "['index.html?' + n, { method: 'POST', body: long }]"),
            ("given up", 20_000, "['index.html?' + n, { signal: given.signal }]"), ("short", 20_000, "['index.html?' + n]"),
        ] {
            let before = footprint(), watch = Watch()
            let run = try await portal.page.start("""
                const long = 'a'.repeat(1 << 20), given = new AbortController(), asked = [];
                const ask = (address, options) => {
                  asked.push(fetch(address, options).then(({ status }) => status, ({ name }) => name));
                };
                await new Promise((resolve) => { setTimeout(resolve); });
                // These take up all places, so the others wait.
                for (let n = 0; n < 16; n += 1) ask('large.json?' + n);
                for (let n = 0; n < \(count); n += 1) ask(...\(options));
                const end = performance.now() + 2_000;
                while (performance.now() < end) {}
                given.abort();
                const answers = {};
                for (const answer of await Promise.all(asked)) answers[answer] = (answers[answer] ?? 0) + 1;
                return answers;
                """)
            try await Task.sleep(for: .milliseconds(1_600))
            let held = footprint() - before
            let answers = try await wait(for: "the answers", seconds: 20) { try await portal.page.outcome(run) }
            report[name] = await watch.stop().merging(["held": held, "answers": answers["value"] ?? answers]) { $1 }
        }
        portal.close()
        return report
    }

    /// IE13: a page that stops until it has a file takes nothing else meanwhile, whatever is on its way or waits. So these files
    /// must not wait for the others.
    func stopping() async throws -> Section {
        let portal = try await opened(hostileApps[0])
        let report = try await watched {
            try await value(of: portal, """
                const length = async (address) => (await (await fetch(address)).arrayBuffer()).byteLength;
                const asked = Array.from({ length: 24 }, (_, n) => length('large.json?' + n));
                const read = Array.from({ length: 12 }, (_, n) => {
                  const request = new XMLHttpRequest();
                  request.open('GET', 'large.json?stop' + n, false);
                  request.send();
                  return request.responseText.length;
                });
                return { read, asked: await Promise.all(asked) };
                """)
        }
        portal.close()
        return report
    }

    /// IE13: 48 MiB of files reach each document whole, whatever was still on its way to the one before.
    func documents() async throws -> Section {
        let read = """
            const bodies = await Promise.all(
              Array.from({ length: 12 }, async (_, n) => (await fetch('large.json?' + n)).arrayBuffer()));
            return bodies.map(({ byteLength }) => byteLength);
            """
        func afterUnreadFiles(_ code: String) -> String {
            "for (let n = 0; n < 100; n += 1) fetch('large.json?unread' + n); setTimeout(() => { \(code) }, 200);"
        }
        let written = try await opened(hostileApps[0]), portal = try await opened(hostileApps[0])
        // This keeps the window, and the scripts of the library run in it once more.
        _ = try await value(of: written, "document.open(); document.write('<!doctype html>'); document.close(); return null;")
        var report: Section = ["written": try await value(of: written, read)]
        written.close()
        for (name, code) in [
            ("reloaded", afterUnreadFiles("location.reload()")), ("next", "location.href = 'index.html?next'"),
            ("given back", afterUnreadFiles("history.back()")),
        ] {
            try await portal.page.leave(code)
            report[name] = try await value(of: portal, read)
        }
        report["persisted"] = (try await portal.page.describe())["persisted"]
        portal.close()
        return report
    }
}

/// IE15: the first mini app of a process, from the wish of the user to the first answer of the host that its page has.
@MainActor
final class StartScenario: PortalScenarios {
    init(stage: StageController, engine: MoonpoolHostEngine) {
        super.init(stage: stage, engine: engine, host: .bridge(granting: []))
    }

    func cold() async throws -> Section { try await start() }

    /// The host app has got ready while the user was still looking at something else.
    func warm() async throws -> Section {
        PortalWeb.warmUp()
        try await Task.sleep(for: .seconds(2))
        return try await start()
    }

    /// In milliseconds.
    private func start() async throws -> Section {
        let began = Date.now.timeIntervalSince1970 * 1_000, start = ContinuousClock.now
        let opened = show(try await portals.open(registration(ordinaryApp), for: .noAccounts, host) { loader in
            WatchingHandler(loader: loader) { hook($0, "t55-start.js") }
        })
        let shown = (ContinuousClock.now - start) / .milliseconds(1)
        let answered = try await wait(for: "the first answer") { try await opened.page.read("window.answered ?? null") as? Double }
        opened.close()
        return ["opened": shown, "answered": answered - began]
    }
}

/// How many milliseconds JavaScriptCore needs for 100 million turns of a loop in this process. With its compiler they are
/// about 40. An app on a device does not get that one, so the run scripts of T55 start this app without it.
@MainActor
func compiler() async throws -> Section {
    let context = JSContext()!, start = ContinuousClock.now
    context.evaluateScript("(() => { let sum = 0; for (let n = 0; n < 1e8; n += 1) { sum = (sum + n) | 0; } return sum; })()")
    return ["milliseconds": (ContinuousClock.now - start) / .milliseconds(1)]
}

/// Has one of the largest values, and a new text of it for every call.
private struct LargeValues: StorageProvider {
    private static let value = Array("\"\(String(repeating: "a", count: 1_048_571))가\"".utf16)

    func get(_ partition: StoragePartition, key: StorageKey) -> Task<String?, any Error> {
        Task { String(decoding: Self.value, as: UTF16.self) }
    }

    func set(_ partition: StoragePartition, key: StorageKey, value: String) -> Task<Void, any Error> { Task {} }

    func delete(_ partition: StoragePartition, key: StorageKey) -> Task<Void, any Error> { Task {} }

    func eraseApp(_ miniAppId: String) async {}

    func eraseAccount(_ account: String) async {}
}

/// What the system counts for the memory limit of this process.
private func footprint() -> Double {
    var info = task_vm_info_data_t()
    var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
    let result = withUnsafeMutablePointer(to: &info) { pointer in
        pointer.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
            task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count)
        }
    }
    precondition(result == KERN_SUCCESS)
    return Double(info.phys_footprint) / 1_048_576
}


/// Looks at the host app all the time, from threads of its own.
private final class Watch: Sendable {
    private struct Seen {
        var isDone = false
        var highest = 0.0
        var delay = 0.0
    }

    private let seen = OSAllocatedUnfairLock(initialState: Seen())
    private let threads = DispatchGroup()
    private let before = footprint()
    private let start = ContinuousClock.now

    init() {
        look { seen in
            let now = footprint()
            seen.withLock { $0.highest = max($0.highest, now) }
        }
        look { seen in
            let asked = ContinuousClock.now
            DispatchQueue.main.sync {}
            let delay = (ContinuousClock.now - asked) / .milliseconds(1)
            seen.withLock { $0.delay = max($0.delay, delay) }
        }
    }

    private func look(_ step: @escaping @Sendable (OSAllocatedUnfairLock<Seen>) -> Void) {
        threads.enter()
        Thread { [seen, threads] in
            while !seen.withLock({ $0.isDone }) {
                step(seen)
                usleep(1_000)
            }
            threads.leave()
        }.start()
    }

    /// The most memory that the app had, and how long a task has waited for the main thread.
    @MainActor
    func stop() async -> Section {
        seen.withLock { $0.isDone = true }
        // The main thread may not wait for a thread that asks for it.
        await withCheckedContinuation { continuation in threads.notify(queue: .main) { continuation.resume() } }
        let seen = seen.withLock { $0 }
        return [
            "milliseconds": (ContinuousClock.now - start) / .milliseconds(1), "before": before, "highest": seen.highest,
            "delay": seen.delay,
        ]
    }
}
