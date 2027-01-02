import Foundation
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import Network

private let app = "com.example.limits"
private let longest = PortalHostRuntime.longestGuestText

/// Page code: a request of at least `length` units, past the client. White space around a text belongs to it.
private let raw = """
    const post = (id, method, params, length = 0) =>
      __t41.send(JSON.stringify({ jsonrpc: '2.0', id, method, params, documentGeneration: '1' }).padEnd(length))
        .then(() => 'taken', String);
    """

/// IP12: what a mini app can leave with its host (SPEC §4.8.1). Its page goes around the client, which would refuse most
/// of this before it is sent.
@MainActor
final class LimitScenarios: PortalScenarios {
    init(stage: StageController, engine: MoonpoolHostEngine) {
        super.init(stage: stage, engine: engine, host: .bridge(granting: ["storage", "http"]))
    }

    /// Waits until the host has looked at `count` texts of the page.
    private func awaitDelivered(_ portal: Opened, _ count: Int) async throws {
        _ = try await wait(for: "\(count) texts") { portal.bridged.observations().channel[.delivered] == count ? true : nil }
    }

    private func awaitAnswers(_ portal: Opened, _ count: Int) async throws {
        _ = try await wait(for: "\(count) answers") { try await portal.page.read("__t41.sessions.at(-1).log.length") as? Int == count ? true : nil }
    }

    /// Texts of exactly the longest length and objects with the most members, and a little more of each.
    func lengths() async throws -> Section {
        let host = WatchedHost()
        let around = #"{"jsonrpc":"2.0","id":15,"result":{"value":""},"documentGeneration":"1"}"#.utf16.count
        host.memory[app, "longest"] = "\"\(String(repeating: "x", count: longest - around))\""
        host.memory[app, "longer"] = "\"\(String(repeating: "x", count: longest - around + 1))\""
        let portal = try await connected(app, providers: host.providers)
        let sent = try await portal.page.run("""
            \(client)
            await client.initialize();
            \(raw)
            const members = (count) => Object.fromEntries(Array.from({ length: count }, (_, index) => ['m' + index, index]));
            return Promise.all([
              post(11, 'portal.ping', undefined, \(longest)),
              post(12, 'portal.ping', undefined, \(longest) + 1),
              post(13, 'storage.set', { key: 'members', value: members(4096) }),
              post(14, 'storage.set', { key: 'members', value: members(4097) }),
              post(15, 'storage.get', { key: 'longest' }),
              post(16, 'storage.get', { key: 'longer' }),
              // The kernel answers the first of these itself, and that must not count for the one behind it.
              post(17, 'storage.get', { key: 'k'.repeat(524_288) }),
              post(18, 'storage.get', { key: 'next' }),
            ]);
            """)
        try await awaitAnswers(portal, 7)
        try await settle()
        let answers = try await portal.page.read("""
            Object.fromEntries(__t41.sessions[0].log.slice(1).map((text) => {
              const { id, result, error } = JSON.parse(text);
              return [id, { length: text.length, ...(text.length < 1000 ? { result, error } : {}) }];
            }))
            """)
        let result: Section = [
            "sent": sent, "answers": answers, "heard": host.calls.map { Array($0.report.prefix(3)) },
            "observed": try await observe(portal.bridged),
        ]
        portal.close()
        return result
    }

    /// 1,200 short calls. Those that wait end with their document, and the six that run go on and keep their places.
    func calls() async throws -> Section {
        let host = WatchedHost()
        host.hold()
        let portal = try await connected(app, providers: host.providers)
        let ask = "\(raw) const ask = (first, last) => { for (let n = first; n <= last; n += 1) post(100 + n, 'storage.get', { key: String(n) }); };"
        _ = try await portal.page.run("\(client) await client.initialize(); \(ask) ask(1, 6)")
        try await host.awaitCalls(6)
        _ = try await portal.page.run("\(ask) ask(7, 1200)")
        try await awaitDelivered(portal, 1 + 1200)
        try await settle()
        let full = try await observe(portal.bridged)
        try await portal.page.leave("location.reload()")
        let name = try await portal.page.start("\(client) await client.initialize(); return attempt('storage.get', { key: 'next' })")
        _ = try await portal.page.log(1)
        try await settle()
        let waits: Section = ["outcome": try await portal.page.outcome(name) ?? "pending", "heard": host.calls.count]
        host.release()
        let next = try await wait(for: "the answer") { try await portal.page.outcome(name) }
        try await settle()
        let result: Section = [
            "full": full, "waits": waits, "next": next, "calls": host.calls.map(\.report), "observed": try await observe(portal.bridged),
        ]
        portal.close()
        return result
    }

    /// The same by length: one of the longest calls takes all the places, and what waits behind it has exactly the most units.
    func units() async throws -> Section {
        let host = WatchedHost()
        host.hold()
        let portal = try await connected(app, providers: host.providers)
        let ask = "\(raw) const ask = (n, length) => post(100 + n, 'storage.get', { key: String(n) }, length);"
        _ = try await portal.page.run("\(client) await client.initialize(); \(ask) ask(1, \(longest))")
        try await host.awaitCalls(1)
        _ = try await portal.page.run("\(ask) ask(2, \(longest)); ask(3, \(longest)); ask(4, \(9_437_184 - 2 * longest)); ask(5, 0)")
        try await awaitDelivered(portal, 1 + 5)
        try await settle()
        let full = try await observe(portal.bridged), running = host.calls.count
        host.release()
        try await awaitAnswers(portal, 1 + 4)
        try await settle()
        let result: Section = [
            "full": full, "running": running, "calls": host.calls.map(\.report), "observed": try await observe(portal.bridged),
        ]
        portal.close()
        return result
    }

    /// `http.request` has six places of its own, and the app six requests. The service takes each connection and then
    /// keeps silent, so a request ends when this closes its connection.
    func requests() async throws -> Section {
        let service = SilentService()
        let origin = "https://127.0.0.1:\(try await service.start())", host = WatchedHost()
        func opened() async throws -> Opened {
            let portals = BridgedPortals(engine: engine, web: web, storage: host)
            let portal = show(try await portals.open(registration(app, services: [origin]), for: .noAccounts, self.host) { hooked($0) })
            try await portal.page.next()
            return portal
        }
        let request = "attempt('http.request', { url: '\(origin)/' })"
        let ten = "\(client) await client.initialize(); return Promise.all(Array.from({ length: 10 }, () => \(request)))"

        let one = try await opened(), two = try await opened()
        let first = try await one.page.start(ten)
        _ = try await wait(for: "six connections") { service.connections.count == 6 ? true : nil }
        let second = try await two.page.start(ten)
        try await settle()
        var counts = ["running": service.connections.count]
        var report: Section = ["meanwhile": try await one.page.run("\(client) return attempt('storage.get', { key: 'k' })")]
        // Those that run may be what ends the session at the service, so they go on. Nobody gets their place before their end.
        report["reset"] = try await one.page.run("\(client) return attempt('http.resetSession')")
        report["one"] = try await wait(for: "the answers") { try await one.page.outcome(first) }
        report["two"] = try await wait(for: "the answers") { try await two.page.outcome(second) }
        let next = try await one.page.start("\(client) return \(request)")
        try await settle()
        counts["after the reset"] = service.connections.count
        service.close()
        report["next"] = try await wait(for: "the end of the next request") { try await one.page.outcome(next) }
        report["connections"] = counts
        report["observed"] = [try await observe(one.bridged), try await observe(two.bridged)]
        one.close()
        two.close()
        return report
    }
}

/// A server that takes connections and says nothing.
@MainActor
final class SilentService {
    private let listener = try! NWListener(using: .tcp)
    private(set) var connections: [NWConnection] = []
    private var isClosed = false

    /// Returns its port.
    func start() async throws -> UInt16 {
        listener.stateUpdateHandler = { _ in }
        listener.newConnectionHandler = { [weak self] connection in
            MainActor.assumeIsolated {
                guard let self else { return }
                self.connections.append(connection)
                if self.isClosed { connection.forceCancel() } else { connection.start(queue: .main) }
            }
        }
        listener.start(queue: .main)
        return try await wait(for: "the service") { listener.port.flatMap { $0 == 0 ? nil : $0.rawValue } }
    }

    /// Closes every connection, and from now on each new one at once: `URLSession` tries a second time.
    func close() {
        isClosed = true
        for connection in connections { connection.forceCancel() }
    }
}
