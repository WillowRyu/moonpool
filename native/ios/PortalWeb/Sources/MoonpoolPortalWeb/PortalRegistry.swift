import Foundation
import MoonpoolNativeHTTP

/// Why a Portal was not opened, or why it ended. No refusal deletes anything. But an opening for another account deletes
/// what the last one has left, as an erasing does, and it can still be refused after that. A refusal
/// that is about the app's store has also retired the app's live Portals.
public enum Refusal: Error {
    case invalidID
    case invalidPackageRoot

    /// A malformed entry or a repeated path among the app's remote images.
    case invalidImageRegistration

    /// SPEC §8.6: a service is not an HTTPS origin in its canonical spelling.
    case invalidServiceRegistration

    /// The package itself has something at the path of a remote image, or should have its entry there.
    case imageRouteConflict

    /// `moonpool.json` is no regular file of the package or is not UTF-8.
    case manifestUnreadable
    case manifestInvalid
    case manifestMismatch
    case entryUnrepresentable

    /// SPEC §5.2: the app does not target the native protocol profile.
    case protocolUnsupported

    /// The packaged script of the guest bridge is not the one that was built.
    case bridgeUnsupported

    /// The Portal's private host runtime did not start, or it ended while the Portal was live.
    case hostRuntimeFailed

    /// SPEC §9.2: the mini app tried to open a document outside its package.
    case navigationForbidden

    /// The process that ran the Portal's page has ended, and the page is gone with everything it
    /// had not stored. The app can be opened again at once, and can do this whenever it likes.
    case rendererGone

    /// Nobody saw this Portal, and it has ended to make room: more than `OpenPortals.limit` were open, or the system was
    /// short of memory. Open the app again when the user goes back to it.
    case evicted

    /// SPEC §8.2: a Portal of the app is open or being opened for another account. It goes on. Close it first:
    /// opening the app for the next account deletes what its pages have stored for this one.
    case otherAccountOpen

    /// The host app has erased the data of this mini app or account.
    case dataErased

    /// An erasing that concerns this app or account has not ended. Nothing opens before it has. It goes on, or is tried
    /// again with the next opening and in the next process.
    case erasingUnfinished

    /// The app's store exists, but no record says how it came to be.
    case unverifiedStore

    /// The record names a store that no longer exists.
    case storeMissing
    case bindingConflict
    case recordsUnreadable

    /// The record of the store, or that of an erasing that was to begin, cannot be written. The erasing has not begun then.
    case notRecorded

    /// The new store could not be made, or the old one could not be emptied, or not in time. A later opening may succeed.
    case storeUnavailable

    /// SPEC §8.4: the record does not show that the store only ever ran under the loader's policy.
    case storeIneligible
    case storeNotApplied

    /// The store no longer denied cookies although a Portal of the app was live.
    /// Here and in the next case, WebKit also answers so if its network process dies
    /// during the question.
    case policyLost

    /// The store does not deny cookies, or did not until the end of the check.
    case policyUnverified
    case cookiesPresent

    /// WebKit's network process changed during the check, or it did not answer in time.
    case cookieCheckFailed

    /// The task that opened the app was cancelled before the page was loaded.
    case cancelled
}

/// How far the registration of a store has come (SPEC §8.2).
public enum StoreStage: String, Codable, Sendable {
    /// No guest may use the store before everything of an earlier one is gone and it has been made anew.
    case new

    /// WebKit has listed the store after it was made, and it keeps it from then on.
    case ready
}

/// The persisted assignment of one exact app id to its origin and store.
/// `rule` names the loader rule the store was created under (`PackageLoader.storeRule`).
/// `account` is the `HostAccount.key` of the one whose data the store and the app's native session may hold, or `nobody`.
public struct StoredBinding: Codable, Hashable, Sendable {
    public static let nobody = ""

    public let id: String
    public let origin: String
    public let store: UUID
    public let rule: String
    public let stage: StoreStage
    public let account: String

    public init(id: String, origin: String, store: UUID, rule: String, stage: StoreStage, account: String) {
        self.id = id
        self.origin = origin
        self.store = store
        self.rule = rule
        self.stage = stage
        self.account = account
    }
}

/// Data that the host app wants to have erased (SPEC §8.2).
public enum Erasing: Codable, Hashable, Sendable {
    /// Everything that one mini app has stored, for all accounts.
    case app(MiniAppIdentity)

    /// Everything that all mini apps have stored for one account.
    case account(HostAccount)

    /// Whether the app must not be opened for `account` before this has ended.
    fileprivate func concerns(_ identity: MiniAppIdentity, _ account: HostAccount, _ stored: [StoredBinding]) -> Bool {
        switch self {
        case .app(let app): app == identity
        case .account(let erased): account == erased || stored.contains { $0.account == erased.key }
        }
    }
}

/// Trusted registration data. What changes it returns only after that was written durably, and what can fail
/// must fail before the change shows.
@MainActor
public protocol RegistrationStore {
    /// The latest one of each app. Throws if that cannot be told.
    func bindings() throws -> [StoredBinding]

    /// Replaces whatever was recorded for the same app, origin or store.
    func record(_ binding: StoredBinding) throws

    /// Those that have begun and not ended, also in an earlier process. Throws if that cannot be told.
    func erasings() throws -> Set<Erasing>
    func begin(_ erasing: Erasing) throws
    func end(_ erasing: Erasing) throws
}

/// The identified persistent website data stores of this app.
@MainActor
public protocol StoreDirectory {
    /// Throws if that cannot be told.
    func identifiers() async throws -> Set<UUID>

    /// False if the new store did not appear among `identifiers()`.
    func create(_ id: UUID) async -> Bool

    /// Returns once the store is gone with everything in it, and nothing of its last page can bring it back.
    func remove(_ id: UUID) async
}

/// SPEC §8.2: binds each exact app id to one persistent identified store, and that to one account of the host app at
/// a time.
///
/// A first registration may create the binding only when no record names the
/// app, its origin or its store, and the store does not exist. The record is
/// written before the store is created, and says so afterwards. From then on the record and the store must
/// both be there and agree, and the record must carry the current loader rule
/// (SPEC §8.4).
///
/// `prepare` for another account than the recorded one deletes what the pages and the native session of the app have
/// stored, and `erase` deletes what the host app names (ADR 0054). Nothing else is ever replaced, repaired or
/// deleted here.
@MainActor
public final class PortalRegistry {
    private let records: any RegistrationStore
    private let stores: any StoreDirectory
    let sessions: NativeSessions
    private let limit: Duration

    /// The erasings under way in this process, over any registry.
    private static var underWay: [Erasing: Task<Bool, Never>] = [:]

    /// - Parameters:
    ///   - sessions: those of the native services of this host app.
    ///   - limit: how long an opening waits for a store to be emptied, and `erase` for its end.
    public init(
        records: any RegistrationStore = FileRegistrationStore(), stores: any StoreDirectory = WebKitStores(),
        sessions: NativeSessions = .shared, limit: Duration = .seconds(10)
    ) {
        self.records = records
        self.stores = stores
        self.sessions = sessions
        self.limit = limit
    }

    /// SPEC §8.2: holds the app for `account` until the opening has ended.
    public func reserve(_ identity: MiniAppIdentity, for account: HostAccount) throws(Refusal) -> PortalReservation {
        try StoreGate.of(identity.storeID).reserve(identity, for: account)
    }

    /// Gets the app's store ready for a guest, and its native session. A store of another account is emptied first.
    /// Returns whether this has made the store.
    public func prepare(_ opening: PortalReservation) async throws(Refusal) -> Bool {
        // Between the record and its store, a second opening of the same app would find a store missing.
        try await opening.gate.preparations.take { () async throws(Refusal) in try await prepareInTurn(opening) }
    }

    private func prepareInTurn(_ opening: PortalReservation) async throws(Refusal) -> Bool {
        let identity = opening.identity
        while let (work, late) = try workBefore(opening) {
            guard await opening.wait(for: work, limit) != nil else { throw opening.refusal ?? late }
        }
        let existing = try? await stores.identifiers()
        try opening.check()
        guard let exists = existing?.contains(identity.storeID) else { throw .storeUnavailable }

        let related = try related(to: identity)
        if let stored = related.first {
            guard related.count == 1, stored.id == identity.id, stored.origin == identity.origin,
                  stored.store == identity.storeID else { throw .bindingConflict }
            if stored.stage == .ready {
                // Never recreate a store that an existing binding has lost.
                guard exists else { throw .storeMissing }
                guard stored.rule == PackageLoader.storeRule else { throw .storeIneligible }
                if stored.account == opening.account.key {
                    await sessions.of(identity.id).load()
                    try opening.check()
                    return false
                }
            }
        } else if exists {
            // A first registration needs a verifiably unassigned store.
            throw .unverifiedStore
        }

        // The record comes first, so that no store exists that nothing accounts for. Until the end it names
        // whose data is still there.
        try record(identity, .new, related.first?.account ?? StoredBinding.nobody)
        let emptying = opening.gate.begin { [self] in await empty(identity) }
        guard await opening.wait(for: emptying, limit) == true, await stores.create(identity.storeID) else {
            throw opening.refusal ?? .storeUnavailable
        }
        try opening.check()
        try record(identity, .ready, opening.account.key)
        await sessions.of(identity.id).load()
        try opening.check()
        return true
    }

    /// What has to end before the app can be opened, and the refusal if that takes too long.
    private func workBefore(_ opening: PortalReservation) throws(Refusal) -> (Task<Bool, Never>, Refusal)? {
        try opening.check()
        let related = try related(to: opening.identity)
        let erasings: Set<Erasing>
        do { erasings = try records.erasings() } catch { throw .recordsUnreadable }
        let concerned = erasings.first { $0.concerns(opening.identity, opening.account, related) }
        // This app can be empty before the whole erasing has ended.
        if let work = opening.gate.work { return (work, concerned == nil ? .storeUnavailable : .erasingUnfinished) }
        guard let concerned else { return nil }
        // One that failed, or that an earlier process has left, is not under way.
        guard let work = Self.underWay[concerned] else { throw .erasingUnfinished }
        return (work, .erasingUnfinished)
    }

    /// Erases what the host app names, also if the app's store is missing, unsuitable or in conflict with its record. What
    /// it concerns ends at once and does not open before all is done, also not in a later process. `values` deletes
    /// the stored values. After `erasingUnfinished` the work goes on or is repeated later. After any other refusal nothing
    /// has begun.
    public func erase(_ erasing: Erasing, values: @escaping () async throws -> Void) async throws(Refusal) {
        // Durable first: whatever happens from here on, a later process knows it.
        if Self.underWay[erasing] == nil {
            do { try records.begin(erasing) } catch { throw .notRecorded }
        }
        let work = Self.underWay[erasing] ?? start(erasing, values)
        // If this cannot be told, the work fails too and is repeated.
        for identity in (try? concerned(by: erasing)) ?? [] { StoreGate.of(identity.storeID).end(.dataErased) }
        // They may be about to get the store of an app that holds nothing of this account yet.
        if case .account(let account) = erasing { StoreGate.end(account, .dataErased) }
        guard await inTime(limit, { await work.value }) == true else { throw .erasingUnfinished }
    }

    /// Goes on with the erasings that have begun and are not under way, because a part failed or a process ended. What
    /// they concern has been closed since they began.
    public func resume(values: @escaping (Erasing) async throws -> Void) {
        // An opening tells the host if the records cannot be read.
        for erasing in (try? records.erasings()) ?? [] where Self.underWay[erasing] == nil {
            _ = start(erasing) { try await values(erasing) }
        }
    }

    private func start(_ erasing: Erasing, _ values: @escaping () async throws -> Void) -> Task<Bool, Never> {
        let work = Task {
            let isDone = await carryOut(erasing, values)
            Self.underWay[erasing] = nil
            return isDone
        }
        Self.underWay[erasing] = work
        return work
    }

    /// Deletes everything. None of it is in use since the erasing began. Each app ends its own part, because a mini app can
    /// make its part last long, and the others then need not wait if they do not belong to the account.
    private func carryOut(_ erasing: Erasing, _ values: @escaping () async throws -> Void) async -> Bool {
        let valuesAreGone = Task { (try? await values()) != nil }
        let parts = try? concerned(by: erasing).map { identity in Task { await erase(identity, erasing, valuesAreGone) } }
        var isDone = await valuesAreGone.value && parts != nil
        for part in parts ?? [] where await !part.value { isDone = false }
        return isDone && (try? records.end(erasing)) != nil
    }

    private func erase(_ identity: MiniAppIdentity, _ erasing: Erasing, _ valuesAreGone: Task<Bool, Never>) async -> Bool {
        let gate = StoreGate.of(identity.storeID)
        while let work = gate.work { _ = await work.value }
        // Another erasing may have done this, and then somebody else can use the app now.
        guard let concerned = try? concerned(by: erasing) else { return false }
        guard concerned.contains(identity) else { return true }
        return await gate.begin { [self] in
            guard await empty(identity), await valuesAreGone.value else { return false }
            // Without a record and a store the app is as one that was never registered.
            guard let related = try? related(to: identity) else { return false }
            return related.isEmpty || (try? record(identity, .new, StoredBinding.nobody)) != nil
        }.value
    }

    private func concerned(by erasing: Erasing) throws -> [MiniAppIdentity] {
        switch erasing {
        case .app(let identity): [identity]
        case .account(let account): try records.bindings().filter { $0.account == account.key }.compactMap { MiniAppIdentity($0.id) }
        }
    }

    /// Deletes everything that the app's pages and its native session have stored. False if a part failed.
    private func empty(_ identity: MiniAppIdentity) async -> Bool {
        do { try await sessions.of(identity.id).erase() } catch { return false }
        await StoreGate.of(identity.storeID).pagesAreGone()
        await stores.remove(identity.storeID)
        return true
    }

    private func related(to identity: MiniAppIdentity) throws(Refusal) -> [StoredBinding] {
        do {
            return try records.bindings().filter {
                $0.id == identity.id || $0.origin == identity.origin || $0.store == identity.storeID
            }
        } catch { throw .recordsUnreadable }
    }

    private func record(_ identity: MiniAppIdentity, _ stage: StoreStage, _ account: String) throws(Refusal) {
        do {
            try records.record(StoredBinding(
                id: identity.id, origin: identity.origin, store: identity.storeID, rule: PackageLoader.storeRule, stage: stage, account: account
            ))
        } catch { throw .notRecorded }
    }
}
