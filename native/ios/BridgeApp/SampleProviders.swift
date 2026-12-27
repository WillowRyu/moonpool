import Foundation
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import os

/// The sample host always has the same user.
struct SampleProfile: ProfileProvider {
    let user: Profile

    func get() -> Task<Profile, any Error> { Task { user } }
}

/// The library's rules without a disk: each entry belongs to a partition and a key (SPEC §6.3), and all end with the
/// process. One instance serves every Portal, each on a queue of its own.
///
/// Each call does its work before it returns, so no read overtakes the write before it.
final class MemoryStorage: StorageProvider {
    private struct Entry: Hashable {
        let partition: StoragePartition
        let key: StorageKey
    }

    private let entries = OSAllocatedUnfairLock<[Entry: String]>(initialState: [:])

    /// What `app` has stored in a host without accounts.
    subscript(app: String, key: String) -> String? {
        get { entries.withLock { $0[Self.entry(app, key)] } }
        set { entries.withLock { $0[Self.entry(app, key)] = newValue } }
    }

    private static func entry(_ app: String, _ key: String) -> Entry {
        Entry(partition: StoragePartition(miniAppId: app, account: HostAccount.noAccounts.key), key: StorageKey(key))
    }

    func get(_ partition: StoragePartition, key: StorageKey) -> Task<String?, any Error> {
        let value = entries.withLock { $0[Entry(partition: partition, key: key)] }
        return Task { value }
    }

    func set(_ partition: StoragePartition, key: StorageKey, value: String) -> Task<Void, any Error> {
        entries.withLock { $0[Entry(partition: partition, key: key)] = value }
        return Task {}
    }

    func delete(_ partition: StoragePartition, key: StorageKey) -> Task<Void, any Error> {
        entries.withLock { $0[Entry(partition: partition, key: key)] = nil }
        return Task {}
    }

    func eraseApp(_ miniAppId: String) async { erase { $0.miniAppId == miniAppId } }

    func eraseAccount(_ account: String) async { erase { $0.account == account } }

    private func erase(_ concerns: @Sendable (StoragePartition) -> Bool) {
        entries.withLock { entries in entries = entries.filter { !concerns($0.key.partition) } }
    }
}
