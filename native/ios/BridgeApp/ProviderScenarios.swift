import Foundation
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import os

private let appA = "com.example.provider.a"
private let appB = "com.example.provider.b"

/// One call as its provider got it.
struct ProviderCall: Sendable {
    let method: String
    var miniAppId: String?
    var key: StorageKey?
    var value: String?

    var report: [String] { [method, miniAppId, key?.text, value].compactMap { $0 } }

    /// The same with digests in place of the key and the value, which may be very long.
    var digests: [String] {
        [method, miniAppId, key.map { sha256(units: $0.utf16) }, value.map { sha256(units: Array($0.utf16)) }].compactMap { $0 }
    }
}

/// The sample providers, watched: every call is written down as its provider got it.
/// While the host holds, a call has reached its provider and its work waits.
final class WatchedHost: ProfileProvider, StorageProvider {
    private struct State: Sendable {
        var calls: [ProviderCall] = []
        var queues: Set<String> = []
        var isHolding = false
        var takesTime = false
        var waiting: [AsyncStream<Never>.Continuation] = []
    }

    let memory = MemoryStorage()
    private let profile: SampleProfile
    private let state = OSAllocatedUnfairLock(initialState: State())

    init(_ user: Profile = Profile(displayName: "Mina")) { profile = SampleProfile(user: user) }

    var providers: Providers { Providers(profile: self, storage: self) }
    var calls: [ProviderCall] { state.withLock { $0.calls } }

    /// The label of every queue that a call came on.
    var queues: Set<String> { state.withLock { $0.queues } }

    func get() -> Task<Profile, any Error> {
        watch(ProviderCall(method: "profile.get")) { [profile] in profile.get() }
    }

    func get(_ partition: StoragePartition, key: StorageKey) -> Task<String?, any Error> {
        watch(ProviderCall(method: "storage.get", miniAppId: partition.miniAppId, key: key)) { [memory] in
            memory.get(partition, key: key)
        }
    }

    func set(_ partition: StoragePartition, key: StorageKey, value: String) -> Task<Void, any Error> {
        watch(ProviderCall(method: "storage.set", miniAppId: partition.miniAppId, key: key, value: value)) { [memory] in
            memory.set(partition, key: key, value: value)
        }
    }

    func delete(_ partition: StoragePartition, key: StorageKey) -> Task<Void, any Error> {
        watch(ProviderCall(method: "storage.delete", miniAppId: partition.miniAppId, key: key)) { [memory] in
            memory.delete(partition, key: key)
        }
    }

    func eraseApp(_ miniAppId: String) async { await memory.eraseApp(miniAppId) }

    func eraseAccount(_ account: String) async { await memory.eraseAccount(account) }

    private func watch<Value>(
        _ call: ProviderCall, _ work: @escaping @Sendable () -> Task<Value, any Error>
    ) -> Task<Value, any Error> {
        let queue = String(cString: __dispatch_queue_get_label(nil))
        if state.withLock({ $0.takesTime }) { Thread.sleep(forTimeInterval: 0.005) }
        let gate = state.withLock { state -> AsyncStream<Never>? in
            state.calls.append(call)
            state.queues.insert(queue)
            guard state.isHolding else { return nil }
            let (gate, opener) = AsyncStream.makeStream(of: Never.self)
            state.waiting.append(opener)
            return gate
        }
        guard let gate else { return work() }
        return Task {
            for await _ in gate {}
            return try await work().value
        }
    }

    /// Waits until exactly `count` calls have reached their provider.
    @MainActor
    func awaitCalls(_ count: Int) async throws {
        _ = try await wait(for: "\(count) provider calls") { calls.count == count ? true : nil }
    }

    func hold() { state.withLock { $0.isHolding = true } }

    /// From now on every call keeps the runtime's queue for 5 ms, so that later ones have to wait.
    func takeTime() { state.withLock { $0.takesTime = true } }

    /// Lets the last call that waits do its work. False if none waits.
    @discardableResult
    func releaseLast() -> Bool {
        let last = state.withLock { $0.waiting.popLast() }
        last?.finish()
        return last != nil
    }

    /// Later calls no longer wait, and those that do work now.
    func release() {
        state.withLock { $0.isHolding = false }
        while releaseLast() {}
    }

    func forgetCalls() { state.withLock { $0.calls = [] } }
}

/// IP06: each method fails in its own way, or answers what no mini app can have stored.
private struct FailingHost: ProfileProvider, StorageProvider {
    /// Must not reach the page, in no part.
    private struct Failure: LocalizedError {
        var errorDescription: String? { "private" }
    }

    func get() -> Task<Profile, any Error> { Task { throw Failure() } }

    func get(_ partition: StoragePartition, key: StorageKey) -> Task<String?, any Error> {
        switch key.text {
        case "throws": return Task { throw Failure() }
        case "throws later": return Task {
            try await Task.sleep(for: .milliseconds(50))
            throw Failure()
        }
        case "is cancelled":
            let work = Task<String?, any Error> {
                try await Task.sleep(for: .seconds(60))
                return "1"
            }
            work.cancel()
            return work
        case "is not JSON": return Task { "{private" }
        case "names a member twice": return Task { #"{"private":1,"private":2}"# }
        case "is not finite": return Task { "1e400" }
        default: return Task { "\"\(key.text)\"" }
        }
    }

    func set(_ partition: StoragePartition, key: StorageKey, value: String) -> Task<Void, any Error> { Task { throw Failure() } }

    func delete(_ partition: StoragePartition, key: StorageKey) -> Task<Void, any Error> { Task { throw Failure() } }

    func eraseApp(_ miniAppId: String) async throws { throw Failure() }

    func eraseAccount(_ account: String) async throws { throw Failure() }
}

/// IP07: a Portal runtime without a page, and a storage whose first call waits while
/// the document that made it is replaced. No real provider may wait.
private final class ReplacingHost: PortalHostListener, StorageProvider {
    struct State: Sendable {
        var runtime: PortalHostRuntime?
        var asked: [String] = []
        var texts: [String] = []

        /// The generation that another thread admitted, and whether it had to wait for the provider.
        var other: String?
        var otherWaited: Bool?
    }

    private let config: String
    private let state = OSAllocatedUnfairLock(initialState: State())

    init(config: String) { self.config = config }

    var seen: State { state.withLock { $0 } }

    func portalHostRuntime(_ runtime: PortalHostRuntime, didLoad loadCheck: String) {
        try? runtime.configure(config: config, partition: StoragePartition(miniAppId: appA, account: HostAccount.noAccounts.key), providers: HostProviders(storage: self))
    }

    func portalHostRuntimeDidConfigure(_ runtime: PortalHostRuntime) { state.withLock { $0.runtime = runtime } }

    func portalHostRuntime(_ runtime: PortalHostRuntime, didEmit text: String, to documentGeneration: String) {
        state.withLock { $0.texts.append(text) }
    }

    func portalHostRuntime(_ runtime: PortalHostRuntime, didRetire cause: PortalHostRuntime.RetireCause) {
        state.withLock { $0.runtime = nil }
    }

    /// The one call that must get here.
    func get(_ partition: StoragePartition, key: StorageKey) -> Task<String?, any Error> {
        let runtime = state.withLock { state in
            state.asked.append(key.text)
            return state.runtime!
        }
        Thread.detachNewThread { [state] in
            let generation = runtime.admitDocument()
            state.withLock { $0.other = generation }
        }
        // Long enough for the other thread, if it did not have to wait.
        Thread.sleep(forTimeInterval: 0.3)
        state.withLock { $0.otherWaited = $0.other == nil }
        _ = runtime.admitDocument()
        return Task { "\"\(key.text)\"" }
    }

    func set(_ partition: StoragePartition, key: StorageKey, value: String) -> Task<Void, any Error> {
        state.withLock { $0.asked.append(key.text) }
        return Task {}
    }

    func delete(_ partition: StoragePartition, key: StorageKey) -> Task<Void, any Error> { Task {} }

    func eraseApp(_ miniAppId: String) async {}

    func eraseAccount(_ account: String) async {}
}

/// The vectors that both platforms share.
private struct SharedVectors: Decodable {
    struct User: Decodable { let displayName: String, avatarUrl: String }
    struct Exchange: Decodable { let input: String, output: String? }
    struct DescribedPortal: Decodable {
        let app: String
        let grantedScopes: [String]
        let providers: [String]
        let exchanges: [Exchange]
    }

    let host: DescribedHost
    let profile: User
    let portals: [DescribedPortal]
    let values: [String]

    static func read() throws -> SharedVectors {
        try JSONDecoder().decode(SharedVectors.self, from: Data(try file("t42-vectors.json").utf8))
    }
}

/// T43: mini apps in real pages use the providers of their host, each through the
/// kernel in its own private runtime.
@MainActor
final class ProviderScenarios: PortalScenarios {
    init(stage: StageController, engine: MoonpoolHostEngine) {
        super.init(stage: stage, engine: engine, host: .bridge(granting: ["profile", "storage"]))
    }

    /// What the host saw of a Portal's calls, and what the library counted. Closes the Portal.
    private func report(_ portal: Opened, _ host: WatchedHost) async throws -> Section {
        let own = runtime(of: portal.bridged).queueLabel
        let result: Section = [
            "calls": host.calls.map(\.report), "onRuntimeQueue": host.queues.isSubset(of: [own]),
            "observed": try await observe(portal.bridged),
        ]
        portal.close()
        return result
    }

    /// IP02: each of these manifests breaks one rule that only the shared kernel checks.
    func manifests() async throws -> Section {
        var result: Section = [:]
        for field in ["name", "version", "scope"] { result[field] = try await refusal("com.example.refused.\(field)") }
        return result
    }

    /// IP03: the script of an ordinary mini app. This user has no picture.
    func page() async throws -> Section {
        let host = WatchedHost(Profile(displayName: "Mina 🌙 민아"))
        let portal = try await open("com.example.provider.notes", providers: host.providers) { PortalSchemeHandler(loader: $0) }
        let page = try await wait(for: "the page's result") {
            try? await portal.page.read("window.t42page ?? null") as? Section
        }
        return try await report(portal, host).merging(["page": page]) { $1 }
    }

    /// IP04, IP05: the shared vectors, one request after the other.
    func vectors() async throws -> Section {
        let shared = try SharedVectors.read()
        var reports: [Section] = []
        for described in shared.portals {
            let host = WatchedHost(Profile(displayName: shared.profile.displayName, avatarUrl: shared.profile.avatarUrl))
            let portal = try await connected(described.app, shared.host.granting(described.grantedScopes), providers: Providers(
                profile: described.providers.contains("profile") ? host : nil,
                storage: described.providers.contains("storage") ? host : nil
            ))
            _ = try await portal.page.run("""
                const { log } = __t41.sessions[0];
                let texts = 0;
                for (const [input, answered] of requests) {
                  __t41.send(input);
                  texts += answered ? 1 : 0;
                  while (log.length < texts) await new Promise((resolve) => setTimeout(resolve, 5));
                }
                """, ["requests": described.exchanges.map { [$0.input, $0.output != nil] as [Any] }])
            try await settle()
            let log = try await portal.page.log(0)
            reports.append(try await report(portal, host).merging(["log": log]) { $1 })
        }
        return ["portals": reports]
    }

    /// IP06: providers that fail at once or later, and answers that no mini app can have stored.
    func failures() async throws -> Section {
        let host = FailingHost()
        let portal = try await connected(appA, providers: Providers(profile: host, storage: host))
        let outcomes = try await portal.page.run("""
            \(client)
            await client.initialize();
            const outcomes = {};
            for (const key of ['throws', 'throws later', 'is cancelled', 'is not JSON', 'names a member twice', 'is not finite']) {
              outcomes[key] = await attempt('storage.get', { key });
            }
            outcomes.set = await attempt('storage.set', { key: 'k', value: 1 });
            outcomes.delete = await attempt('storage.delete', { key: 'k' });
            outcomes.profile = await attempt('profile.get');
            outcomes.works = await attempt('storage.get', { key: 'works' });
            return outcomes;
            """)
        let result: Section = [
            "outcomes": outcomes, "log": try await portal.page.log(0), "observed": try await observe(portal.bridged),
        ]
        portal.close()
        return result
    }

    /// IP07: the document that asked is gone when its provider does the work.
    func documents() async throws -> Section {
        let host = WatchedHost()
        let portal = try await connected(appA, providers: host.providers)
        host.hold()
        _ = try await portal.page.run("""
            \(client)
            await client.initialize();
            attempt('storage.get', { key: 'left' });
            attempt('storage.set', { key: 'left', value: 'by the first document' });
            """)
        try await host.awaitCalls(2)
        try await portal.page.leave("location.reload()")
        host.release()
        try await settle()
        let early = try await portal.page.log(0)
        let session = try await portal.page.run("\(client) await client.initialize(); return attempt('storage.get', { key: 'left' })")
        let log = try await portal.page.log(2)
        return try await report(portal, host).merging(["early": early, "session": session, "log": log]) { $1 }
    }

    /// IP07: a document is replaced while its provider starts, here and by another thread.
    /// The next one is replaced while the kernel still reads its request.
    func replaced() async throws -> Section {
        let manifest = try JSONSerialization.jsonObject(with: Data(try file("Packages/\(appA)/moonpool.json").utf8))
        let vectors = try JSONSerialization.jsonObject(with: Data(try file("t42-vectors.json").utf8)) as! Section
        let config = (vectors["host"] as! Section).merging(["manifest": manifest, "grantedScopes": ["storage"]]) { $1 }
        let host = ReplacingHost(config: try text(of: config))
        _ = try engine.createPortalRuntime(listener: host)
        let runtime = try await wait(for: "the configured runtime") { host.seen.runtime }

        func send(_ generation: String?, _ id: Int, _ method: String, _ params: Section) throws {
            guard let generation else { throw ScenarioFailure(detail: "no document was admitted") }
            let request: Section = ["jsonrpc": "2.0", "id": id, "method": method, "params": params, "documentGeneration": generation]
            _ = runtime.deliverVerifiedGuestText(documentGeneration: generation, text: try text(of: request) as NSString)
        }
        let handshake: Section = ["protocolVersion": "0.2"]
        let first = runtime.admitDocument()
        try send(first, 1, "portal.initialize", handshake)
        try send(first, 2, "storage.get", ["key": "first"])
        let next = try await wait(for: "the other replacement") { host.seen.other }
        try send(next, 1, "portal.initialize", handshake)
        // Reading these takes the kernel much longer than this thread needs to see that it has begun. They still fit in one entry.
        let long = Array(repeating: [Int](), count: 300_000)
        try send(next, 2, "storage.set", ["key": "second", "value": long])
        _ = try await wait(for: "the long request", every: .microseconds(200)) { runtime.counters.receiveEvaluations == 4 ? true : nil }
        let last = runtime.admitDocument()
        _ = try await wait(for: "its call") { runtime.counters.staleProviderCalls > 0 ? true : nil }
        try send(last, 1, "portal.initialize", handshake)
        _ = try await wait(for: "the last session") { host.seen.texts.count == 3 ? true : nil }
        let counters = runtime.counters
        runtime.retire()
        return [
            "asked": host.seen.asked, "texts": host.seen.texts, "otherWaited": host.seen.otherWaited ?? NSNull(),
            "receiveEvaluations": counters.receiveEvaluations, "providerCalls": counters.providerCalls,
            "staleProviderCalls": counters.staleProviderCalls, "staleProviderAnswers": counters.staleProviderAnswers,
        ]
    }

    /// IP07: five documents make fifty calls each as they go.
    func busy() async throws -> Section {
        let host = WatchedHost()
        let portal = try await connected(appA, providers: host.providers)
        let keys = (0..<5).map { visit in (0..<50).map { "\(visit)/\($0)" } }
        for visit in keys {
            _ = try await portal.page.run("""
                const client = await window.moonpool.connect();
                await client.initialize();
                addEventListener('pagehide', () => {
                  for (const key of keys) client.call('storage.set', { key, value: key }).catch(() => {});
                });
                """, ["keys": visit])
            try await portal.page.leave("location.reload()")
        }
        try await settle()
        var stored: [String] = []
        for key in keys.joined() where host.memory[appA, key] != nil { stored.append(key) }
        return try await report(portal, host).merging(["stored": stored]) { $1 }
    }

    /// IP08: what a page stores comes back unchanged, and the host keeps exactly its JSON text.
    func values() async throws -> Section {
        let host = WatchedHost()
        let portal = try await connected(appA, providers: host.providers)
        let result = try await portal.page.run(#"""
            \#(client)
            await client.initialize();
            const set = (key, value) => client.call('storage.set', { key, value });
            const get = async (key) => (await client.call('storage.get', { key })).value;
            const [everyUnit, apart, long] = __t41.samples();
            const digests = {};
            const large = long.slice(0, 1 << 19);
            for (const [key, value] of Object.entries({ everyUnit, apart, large, wide: '\uac00'.repeat(1 << 18) })) {
              await set(key, value);
              digests[key] = await __t41.digest(await get(key));
            }
            // An entry of exactly 1 MiB, and one of an octet more. The key and the two quotation marks take four of the octets.
            const longest = '\u00e9'.repeat((1 << 19) - 2);
            await set('k', longest);
            const refused = await attempt('storage.set', { key: 'k', value: longest + 'x' });
            const isLongest = (await get('k')) === longest;
            // Every unit in one key, and names that Swift's own comparison takes for equal or cannot hold.
            const names = [apart, '\u00e9', 'e\u0301', '\ud800', '\udc00', '\ufffd'];
            for (const [index, name] of names.entries()) await set(name, index);
            const named = [];
            for (const name of names) named.push(await get(name));
            return { digests, isLongest, refused, named };
            """#)
        let heard = host.calls.map(\.digests)
        host.forgetCalls()
        let texts = try await portal.page.log(0).count
        let small = try await portal.page.run("""
            \(client)
            for (const text of texts) {
              await client.call('storage.set', { key: 'small', value: JSON.parse(text) });
              await client.call('storage.get', { key: 'small' });
            }
            """, ["texts": try SharedVectors.read().values])
        let log = try await portal.page.read("__t41.sessions[0].log.slice(\(texts))")
        return try await report(portal, host).merging(["result": result, "heard": heard, "small": small, "log": log]) { $1 }
    }

    /// IP09: two Portals of one app and one of another.
    func partitions() async throws -> Section {
        let host = WatchedHost()
        func opened(_ app: String) async throws -> Opened {
            let portal = try await connected(app, providers: host.providers)
            _ = try await portal.page.run("return (await window.moonpool.connect()).initialize()")
            return portal
        }
        func run(_ portal: Opened, _ method: String, _ value: String? = nil) async throws -> Any {
            let params = value.map { "{ key: 'theme', value: '\($0)' }" } ?? "{ key: 'theme' }"
            return try await portal.page.run("\(client) return attempt('\(method)', \(params))")["value"] ?? NSNull()
        }

        let a1 = try await opened(appA), a2 = try await opened(appA), b = try await opened(appB)
        var steps: Section = ["empty": try await run(a1, "storage.get")]
        _ = try await run(a1, "storage.set", "dark")
        steps["B before"] = try await run(b, "storage.get")
        _ = try await run(b, "storage.set", "light")
        for (name, portal) in [("A1", a1), ("A2", a2), ("B", b)] { steps[name] = try await run(portal, "storage.get") }
        _ = try await run(b, "storage.delete")
        steps["A2 after B deleted"] = try await run(a2, "storage.get")
        steps["B after B deleted"] = try await run(b, "storage.get")

        // A1 is closed while its last write is still under way.
        host.hold()
        let before = host.calls.count
        _ = try await a1.page.start("\(client) return attempt('storage.set', { key: 'theme', value: 'blue' })")
        try await host.awaitCalls(before + 1)
        a1.close()
        host.release()
        try await settle()
        steps["A2 after A1 closed"] = try await run(a2, "storage.get")
        let closed = try await observe(a1.bridged)
        a2.close()
        b.close()
        let again = try await opened(appA)
        steps["A reopened"] = try await run(again, "storage.get")
        again.close()
        return ["steps": steps, "closed": closed, "writes": host.calls.filter { $0.method == "storage.set" }.map(\.report)]
    }

    /// IP10: 500 calls at once. They are answered from the last to the first, and meanwhile others are answered too.
    func order() async throws -> Section {
        let host = WatchedHost()
        for index in 0..<500 { host.memory[appA, "\(index)"] = "\(index)" }
        let slow = try await connected(appA, providers: host.providers)
        let other = try await connected(appB, providers: WatchedHost().providers)
        host.hold()
        let name = try await slow.page.start("""
            \(client)
            await client.initialize();
            const settled = [];
            await Promise.all(Array.from({ length: 500 }, async (_, index) => {
              const { value } = await client.call('storage.get', { key: String(index) });
              settled.push([index, value]);
            }));
            return settled;
            """)
        try await host.awaitCalls(500)
        let meanwhile: Section = [
            "same Portal": try await slow.page.run("\(client) return attempt('portal.ping')"),
            "other Portal": try await other.page.run("\(client) await client.initialize(); return attempt('storage.get', { key: '0' })"),
        ]
        // Two tasks that end one after the other may still be heard the other way round. So each waits for the one before.
        let runtime = runtime(of: slow.bridged)
        var answers = runtime.counters.hostTexts
        while host.releaseLast() {
            answers += 1
            _ = try await wait(for: "answer \(answers)", every: .microseconds(500)) { runtime.counters.hostTexts == answers ? true : nil }
        }
        let settled = try await wait(for: "the answers") { try await slow.page.outcome(name) }
        other.close()
        let heard = host.calls.map { $0.key?.text ?? "" }
        let result: Section = ["heard": heard, "meanwhile": meanwhile, "settled": settled, "observed": try await observe(slow.bridged)]
        slow.close()
        return result
    }

    /// The provider of this Portal's one call keeps silent while the other scenarios run.
    private let silent = WatchedHost()
    private var waiting: (portal: Opened, call: String)?

    func beginTimeout() async throws -> Section {
        let portal = try await connected(appA, providers: silent.providers)
        silent.hold()
        let call = try await portal.page.start("\(client) await client.initialize(); return attempt('storage.get', { key: 'late' })")
        waiting = (portal, call)
        try await silent.awaitCalls(1)
        return ["outcome": try await portal.page.outcome(call) ?? "pending"]
    }

    /// IP11: the client has given up. What the provider answers afterwards changes nothing.
    func timeout() async throws -> Section {
        guard let (portal, call) = waiting else { throw ScenarioFailure(detail: "no call waits") }
        let outcome = try await wait(for: "the timeout", seconds: 35) { try await portal.page.outcome(call) }
        silent.release()
        let log = try await portal.page.log(2)
        let after = try await portal.page.run("\(client) return attempt('storage.get', { key: 'late' })")
        return try await report(portal, silent).merging(["outcome": outcome, "log": log, "after": after]) { $1 }
    }

    /// IP07: the whole engine closes while a provider works.
    func engineClosed() async throws -> Section {
        let host = WatchedHost()
        let portal = try await connected(appA, providers: host.providers)
        host.hold()
        _ = try await portal.page.start("\(client) await client.initialize(); return attempt('storage.set', { key: 'k', value: 1 })")
        try await host.awaitCalls(1)
        engine.close()
        _ = try await wait(for: "the end of the Portal") { endings.isEmpty ? nil : true }
        host.release()
        try await settle()
        let stored = host.memory[appA, "k"]
        return try await report(portal, host).merging(["endings": endings, "stored": stored ?? NSNull()]) { $1 }
    }

    private func text(of value: Section) throws -> String {
        String(decoding: try JSONSerialization.data(withJSONObject: value, options: .sortedKeys), as: UTF8.self)
    }
}
