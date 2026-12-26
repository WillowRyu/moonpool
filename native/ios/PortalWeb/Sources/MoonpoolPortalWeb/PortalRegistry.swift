import Foundation

/// Why a Portal was not opened, or why it ended. Every refusal leaves existing
/// data in place. One that is about the app's store has also retired the app's
/// live Portals.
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

    /// The app's store exists, but no record says how it came to be.
    case unverifiedStore

    /// The record names a store that no longer exists.
    case storeMissing
    case bindingConflict
    case recordsUnreadable
    case notRecorded

    /// WebKit did not list the new store in time.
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

/// The persisted assignment of one exact app id to its origin and store.
/// `rule` names the loader rule the store was created under (`PackageLoader.storeRule`).
public struct StoredBinding: Codable, Hashable, Sendable {
    public let id: String
    public let origin: String
    public let store: UUID
    public let rule: String

    public init(id: String, origin: String, store: UUID, rule: String) {
        self.id = id
        self.origin = origin
        self.store = store
        self.rule = rule
    }
}

/// Trusted registration data.
@MainActor
public protocol RegistrationStore {
    /// Every binding ever recorded. Throws if that cannot be told.
    func bindings() throws -> [StoredBinding]

    /// Returns only after `binding` was written durably. What can fail must fail
    /// before `bindings()` shows it: a binding whose store was never made is
    /// refused from then on.
    func record(_ binding: StoredBinding) throws
}

/// The identified persistent website data stores of this app.
@MainActor
public protocol StoreDirectory {
    func identifiers() async -> Set<UUID>

    /// False if the new store did not appear among `identifiers()`.
    func create(_ id: UUID) async -> Bool
}

/// SPEC §8.2: binds each exact app id to one persistent identified store.
///
/// A first registration may create the binding only when no record names the
/// app, its origin or its store, and the store does not exist. The record is
/// written before the store is created. Afterwards the record and the store must
/// both be there and agree, and the record must carry the current loader rule
/// (SPEC §8.4). Nothing is replaced, repaired or deleted here.
@MainActor
public final class PortalRegistry {
    private let records: any RegistrationStore
    private let stores: any StoreDirectory

    /// The latest binding in this process, over any registry.
    private static var latest: Task<Result<Bool, Refusal>, Never>?

    public init(records: any RegistrationStore = FileRegistrationStore(), stores: any StoreDirectory = WebKitStores()) {
        self.records = records
        self.stores = stores
    }

    /// Returns whether this was the app's first registration. Bindings run one at
    /// a time: between the record and its store, a second opening of the same app
    /// would find a store missing.
    public func bind(_ identity: MiniAppIdentity) async throws(Refusal) -> Bool {
        let earlier = Self.latest
        let turn = Task { () async -> Result<Bool, Refusal> in
            _ = await earlier?.value
            do throws(Refusal) {
                return .success(try await self.bindInTurn(identity))
            } catch {
                return .failure(error)
            }
        }
        Self.latest = turn
        return try await turn.value.get()
    }

    private func bindInTurn(_ identity: MiniAppIdentity) async throws(Refusal) -> Bool {
        let exists = await stores.identifiers().contains(identity.storeID)
        let bindings: [StoredBinding]
        do { bindings = try records.bindings() } catch { throw .recordsUnreadable }
        let related = bindings.filter {
            $0.id == identity.id || $0.origin == identity.origin || $0.store == identity.storeID
        }

        guard let stored = related.first else {
            // A first registration needs a verifiably unassigned store.
            if exists { throw .unverifiedStore }
            do {
                try records.record(StoredBinding(
                    id: identity.id, origin: identity.origin, store: identity.storeID, rule: PackageLoader.storeRule
                ))
            } catch { throw .notRecorded }
            guard await stores.create(identity.storeID) else { throw .storeUnavailable }
            return true
        }
        guard related.count == 1, stored.id == identity.id, stored.origin == identity.origin,
              stored.store == identity.storeID else { throw .bindingConflict }
        // Never recreate a store that an existing binding has lost.
        guard exists else { throw .storeMissing }
        guard stored.rule == PackageLoader.storeRule else { throw .storeIneligible }
        return false
    }
}
