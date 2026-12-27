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

/// Lets its callers run one after the other.
@MainActor
final class Turns {
    private var isBusy = false
    private var waiting: [CheckedContinuation<Void, Never>] = []

    func take<Result>(_ work: () async throws(Refusal) -> Result) async throws(Refusal) -> Result {
        if isBusy { await withCheckedContinuation { waiting.append($0) } }
        isBusy = true
        defer {
            if waiting.isEmpty { isBusy = false } else { waiting.removeFirst().resume() }
        }
        return try await work()
    }
}

/// The openings and the live Portals of one store, through every `PortalWeb` of this process, and what is done to it.
@MainActor
final class StoreGate {
    private struct Member { weak var portal: Portal? }
    private struct Holder { weak var reservation: PortalReservation? }

    private static var gates: [UUID: StoreGate] = [:]

    private var members: [Member] = []
    private var holders: [Holder] = []

    /// What empties the store now. Until its end nobody opens the app.
    private(set) var work: Task<Bool, Never>?

    /// Ends once WebKit has done what the pages that have ended had asked it for.
    private var ends: Task<Void, Never>?
    private let openings = Turns()
    let preparations = Turns()

    private var live: [Portal] { members.compactMap(\.portal).filter(\.isActive) }
    private var reservations: [PortalReservation] { holders.compactMap(\.reservation).filter { $0.refusal == nil } }

    static func of(_ store: UUID) -> StoreGate {
        if let gate = gates[store] { return gate }
        let gate = StoreGate()
        gates[store] = gate
        return gate
    }

    /// SPEC §8.2: one account at a time.
    func reserve(_ identity: MiniAppIdentity, for account: HostAccount) throws(Refusal) -> PortalReservation {
        guard live.allSatisfy({ $0.account == account }), reservations.allSatisfy({ $0.account == account }) else {
            throw .otherAccountOpen
        }
        let reservation = PortalReservation(identity, for: account, gate: self)
        holders = (reservations + [reservation]).map(Holder.init)
        return reservation
    }

    /// Ends every Portal of the app and every opening.
    func end(_ refusal: Refusal) {
        for reservation in reservations { reservation.end(refusal) }
        Portal.end(live, refusal)
    }

    /// Ends every Portal for `account` and every opening, whatever the app.
    static func end(_ account: HostAccount, _ refusal: Refusal) {
        for reservation in gates.values.flatMap(\.reservations) where reservation.account == account { reservation.end(refusal) }
        Portal.end(gates.values.flatMap(\.live).filter { $0.account == account }, refusal)
    }

    /// Starts what empties the store. Nothing else does at this time.
    func begin(_ emptying: @escaping @MainActor () async -> Bool) -> Task<Bool, Never> {
        let begun = Task {
            let isEmpty = await emptying()
            work = nil
            return isEmpty
        }
        work = begun
        return begun
    }

    /// The page that used `store` has been let go of. What it had asked WebKit to write can still be on its way. WebKit
    /// answers a question about the store after that, but only if somebody has kept the store since (ADR 0056).
    func pageEnds(_ store: WKWebsiteDataStore) {
        ends = Task { [ends] in
            _ = await store.dataRecords(ofTypes: [WKWebsiteDataTypeLocalStorage])
            await ends?.value
        }
    }

    func pagesAreGone() async { await ends?.value }

    /// Runs the store's openings one after the other, each up to its load:
    /// otherwise a Portal could open on answers older than the refusal that
    /// retired the others. Whatever `open` refuses, except a cancelled opening,
    /// is about the store and also retires its live Portals.
    func admit(_ open: () async throws(Refusal) -> Portal) async throws(Refusal) -> Portal {
        try await openings.take { () async throws(Refusal) in
            do throws(Refusal) {
                let portal = try await open()
                members = (live + [portal]).map(Member.init)
                return portal
            } catch {
                if error != .cancelled { Portal.end(live, error) }
                throw error
            }
        }
    }

    /// SPEC §8.2.2: installs the policy, reads it back and asks both of WebKit's
    /// sources for cookies. Every opening does all of it; no earlier result counts.
    /// Returns why the store may not be used, or nil. An answer that rules the store
    /// out ends the check, because no Portal may run on it any longer.
    func refusal(_ cookies: any StoreCookies) async -> Refusal? {
        // WebKit does not answer while its network process hangs.
        await inTime(.seconds(10)) { [self] () -> Refusal? in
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
        } ?? .cookieCheckFailed
    }
}
