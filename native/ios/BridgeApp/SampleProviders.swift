import Foundation
import MoonpoolHostRuntime
import os

/// The sample host always has the same user.
struct SampleProfile: ProfileProvider {
    let user: Profile

    func get() -> Task<Profile, any Error> { Task { user } }
}

/// The sample host's storage. An entry belongs to a mini app and a key, so no app can
/// reach another's (SPEC §6.3). One instance serves every Portal, each on a queue of
/// its own. The entries outlive the Portals and end with the process.
///
/// Each call does its work before it returns, so no read overtakes the write before it.
final class MemoryStorage: StorageProvider {
    private struct Entry: Hashable {
        let miniAppId: String
        let key: StorageKey
    }

    private let entries = OSAllocatedUnfairLock<[Entry: String]>(initialState: [:])

    func get(miniAppId: String, key: StorageKey) -> Task<String?, any Error> {
        let value = entries.withLock { $0[Entry(miniAppId: miniAppId, key: key)] }
        return Task { value }
    }

    func set(miniAppId: String, key: StorageKey, value: String) -> Task<Void, any Error> {
        entries.withLock { $0[Entry(miniAppId: miniAppId, key: key)] = value }
        return Task {}
    }

    func delete(miniAppId: String, key: StorageKey) -> Task<Void, any Error> {
        entries.withLock { $0[Entry(miniAppId: miniAppId, key: key)] = nil }
        return Task {}
    }
}
