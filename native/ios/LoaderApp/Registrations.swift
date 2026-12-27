import Foundation
import MoonpoolPortalWeb

/// In-memory registration data and stores for the binding order of IL04. Both
/// write to one list of events, so their order can be checked.
@MainActor
final class RegistryModel {
    private(set) var events: [String] = []
    private var bindings: [StoredBinding] = []
    private var stores: Set<UUID> = []
    private let writeFails: Bool
    private let storeAppears: Bool

    init(writeFails: Bool = false, storeAppears: Bool = true) {
        self.writeFails = writeFails
        self.storeAppears = storeAppears
    }

    struct WriteFailure: Error {}

    struct Records: RegistrationStore {
        let model: RegistryModel

        func bindings() throws -> [StoredBinding] { model.bindings }

        func record(_ binding: StoredBinding) throws {
            if model.writeFails { throw WriteFailure() }
            model.events.append("record \(binding.store.uuidString)")
            model.bindings.removeAll { $0.id == binding.id }
            model.bindings.append(binding)
        }

        func erasings() throws -> Set<Erasing> { [] }
        func begin(_ erasing: Erasing) throws { throw WriteFailure() }
        func end(_ erasing: Erasing) throws { throw WriteFailure() }
    }

    struct Stores: StoreDirectory {
        let model: RegistryModel

        func identifiers() async -> Set<UUID> {
            let listed = model.stores
            // The platform answers later too, so another opening can run in between.
            for _ in 0..<5 { await Task.yield() }
            return listed
        }

        func create(_ id: UUID) async -> Bool {
            model.events.append("create \(id.uuidString)")
            for _ in 0..<5 { await Task.yield() }
            if model.storeAppears { model.stores.insert(id) }
            return model.storeAppears
        }

        func remove(_ id: UUID) async { model.stores.remove(id) }
    }

    var registry: PortalRegistry { PortalRegistry(records: Records(model: self), stores: Stores(model: self)) }

    func report(_ outcomes: [String]) -> [String: Any] {
        ["outcomes": outcomes, "events": events, "records": bindings.count]
    }
}

func json(_ binding: StoredBinding) -> [String: Any] {
    ["id": binding.id, "origin": binding.origin, "store": binding.store.uuidString, "rule": binding.rule,
     "stage": binding.stage.rawValue, "account": binding.account]
}
