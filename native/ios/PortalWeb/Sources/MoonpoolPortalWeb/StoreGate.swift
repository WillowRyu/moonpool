import WebKit

/// What an opening asks about the cookies of its app's store (SPEC §8.2.2).
/// WebKit's network process carries all of it out. There is deliberately no
/// operation that writes a cookie.
@MainActor
public protocol StoreCookies {
    /// Marks the process that answers now.
    func markProcess() async

    /// Stops the store's pages from storing cookies.
    func deny() async
    func isDenied() async -> Bool

    /// Whether WebKit's website data records of the store name cookies.
    func hasRecords() async -> Bool

    /// Whether WebKit's list of the store's cookies has any entry, for any domain.
    func hasCookies() async -> Bool

    /// Whether the marked process still answers, and so gave every answer since.
    func isSameProcess() async -> Bool
}

/// The platform `StoreCookies`.
@MainActor
struct WebKitCookies: StoreCookies {
    let store: WKWebsiteDataStore

    /// Exists only in the memory of the network process, and so does its policy,
    /// which is the mark. If that process dies, WebKit answers the pending question
    /// with a default: no cookies, or a policy that allows them. The first cookie
    /// list of the next process can be empty as well.
    private let witness = WKWebsiteDataStore.nonPersistent()

    func markProcess() async { await witness.httpCookieStore.setCookiePolicy(.disallow) }
    func deny() async { await store.httpCookieStore.setCookiePolicy(.disallow) }

    func isDenied() async -> Bool { await store.httpCookieStore.cookiePolicy == .disallow }
    func hasRecords() async -> Bool { await !store.dataRecords(ofTypes: [WKWebsiteDataTypeCookies]).isEmpty }
    func hasCookies() async -> Bool { await !store.httpCookieStore.allCookies().isEmpty }
    func isSameProcess() async -> Bool { await witness.httpCookieStore.cookiePolicy == .disallow }
}

/// The openings and the live Portals of one store, through every `PortalWeb` of this process.
@MainActor
final class StoreGate {
    private struct Member { weak var portal: Portal? }

    private static var gates: [UUID: StoreGate] = [:]

    private var members: [Member] = []
    private var isBusy = false
    private var waiting: [CheckedContinuation<Void, Never>] = []

    private var live: [Portal] { members.compactMap(\.portal).filter(\.isActive) }

    static func of(_ store: UUID) -> StoreGate {
        if let gate = gates[store] { return gate }
        let gate = StoreGate()
        gates[store] = gate
        return gate
    }

    /// Runs the store's openings one after the other, each up to its load:
    /// otherwise a Portal could open on answers older than the refusal that
    /// retired the others. Whatever `open` refuses, except a cancelled opening,
    /// is about the store and also retires its live Portals.
    func admit(_ open: () async throws(Refusal) -> Portal) async throws(Refusal) -> Portal {
        if isBusy { await withCheckedContinuation { waiting.append($0) } }
        isBusy = true
        defer {
            if waiting.isEmpty { isBusy = false } else { waiting.removeFirst().resume() }
        }
        do throws(Refusal) {
            let portal = try await open()
            members = (live + [portal]).map(Member.init)
            return portal
        } catch {
            if error != .cancelled { retire(error) }
            throw error
        }
    }

    /// SPEC §8.2.2: every Portal is inactive before the first is cleaned up. Their
    /// hosts hear of it last, so that nothing they do can keep a page running.
    private func retire(_ refusal: Refusal) {
        let retiring = live
        for portal in retiring { portal.invalidate() }
        for portal in retiring { portal.cleanUp() }
        for portal in retiring { portal.onRetire(portal, refusal) }
    }

    /// SPEC §8.2.2: installs the policy, reads it back and asks both of WebKit's
    /// sources for cookies. Every opening does all of it; no earlier result counts.
    /// Returns why the store may not be used, or nil. An answer that rules the store
    /// out ends the check, because no Portal may run on it any longer.
    func refusal(_ cookies: any StoreCookies) async -> Refusal? {
        await inTime { [self] in
            // The policy that protects a live Portal must have held until now.
            if !live.isEmpty, await !cookies.isDenied() { return .policyLost }
            await cookies.markProcess()
            await cookies.deny()
            guard await cookies.isDenied() else { return .policyUnverified }
            // Either source can miss a cookie, but neither invents one.
            guard await !cookies.hasRecords(), await !cookies.hasCookies() else { return .cookiesPresent }
            guard await cookies.isDenied() else { return .policyUnverified }
            // Without the marked process, "no cookies" may have been a default.
            return await cookies.isSameProcess() ? nil : .cookieCheckFailed
        }
    }

    /// WebKit does not answer while its network process hangs. An answer that comes
    /// after ten seconds is ignored.
    private func inTime(_ check: @escaping () async -> Refusal?) async -> Refusal? {
        await withCheckedContinuation { continuation in
            var unanswered: CheckedContinuation<Refusal?, Never>? = continuation
            func answer(_ refusal: Refusal?) {
                unanswered?.resume(returning: refusal)
                unanswered = nil
            }
            let limit = Task {
                // In short steps, because time that a suspended app spends must not count.
                for _ in 0..<100 {
                    guard (try? await Task.sleep(for: .milliseconds(100))) != nil else { return }
                }
                answer(.cookieCheckFailed)
            }
            Task {
                answer(await check())
                limit.cancel()
            }
        }
    }
}
