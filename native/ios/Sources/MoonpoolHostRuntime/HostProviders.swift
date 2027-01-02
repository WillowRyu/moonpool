import Foundation

/// SPEC §6.3: the public profile of whoever uses the host app. The mini app reads
/// all of it, so it never holds a credential (§9.4).
public struct Profile: Encodable, Sendable {
    public let displayName: String
    public let avatarUrl: String?

    public init(displayName: String, avatarUrl: String? = nil) {
        self.displayName = displayName
        self.avatarUrl = avatarUrl
    }
}

/// SPEC §6.3 `profile.*`, implemented by the host app.
///
/// This holds for every provider. The shared kernel has checked the grant and the
/// parameters before a call gets here (§9.3, §9.6). Calls come one after the other, on
/// the Portal runtime's own queue, and the document that asked cannot be replaced or
/// closed until a call returns. So it starts its work, returns the task at once and
/// never waits for another thread. The library never cancels the task. Whatever it
/// throws, the mini app learns only that the call failed.
///
/// Six calls of a Portal run at a time, and the others wait (SPEC §4.8.1). A task that never ends takes up one of
/// these places until the Portal ends. So a provider that asks the user something needs an end of its own.
///
/// Answer for the account that the Portal was opened for, also if the host app has another one meanwhile.
public protocol ProfileProvider: Sendable {
    func get() -> Task<Profile, any Error>
}

/// The key of a stored value, exactly as the mini app wrote it. Two keys are equal only
/// if all their code units are. For Swift's `String` "é" may equal "é", and half of a
/// surrogate pair does not exist.
public struct StorageKey: Hashable, Sendable {
    public let utf16: [UInt16]

    public init(_ text: String) { utf16 = Array(text.utf16) }

    init(_ text: NSString) {
        var units = [UInt16](repeating: 0, count: text.length)
        text.getCharacters(&units, range: NSRange(location: 0, length: text.length))
        utf16 = units
    }

    /// The key as text, for showing it. Half of a surrogate pair is replaced by U+FFFD.
    public var text: String { String(decoding: utf16, as: UTF16.self) }
}

/// Whose stored values they are (SPEC §6.3): one mini app's, for one account of the host app. Both come from the
/// trusted host and never from the mini app. `account` is the key of the account, not its name.
public struct StoragePartition: Hashable, Sendable {
    public let miniAppId: String
    public let account: String

    public init(miniAppId: String, account: String) {
        self.miniAppId = miniAppId
        self.account = account
    }
}

/// SPEC §6.3 `storage.*`. `DeviceStorage` of this library implements it, and a host app may do it itself under the
/// same rules (ADR 0053).
///
/// Portals of one app that are open for one account share their data, and nobody else gets it. A value is the JSON
/// text of what the mini app stored: keep it unchanged and answer the same text. Carry out the calls for one
/// partition in the order in which they come, also those whose document has ended.
///
/// Swift does not start two tasks in the order in which they were made. So `Task { await store.write(…) }`
/// alone can let a read overtake the write before it. Take the turn, for example in a
/// queue, before the method returns.
public protocol StorageProvider: Sendable {
    /// The value of `key`, or nil only if there is none.
    func get(_ partition: StoragePartition, key: StorageKey) -> Task<String?, any Error>

    /// Ends once the change has been flushed to the device, so that it outlives this process. It happens as a
    /// whole or not at all. If there is no room for it, the task throws `StorageFull` and the old value stays.
    func set(_ partition: StoragePartition, key: StorageKey, value: String) -> Task<Void, any Error>

    /// Ends once it has been flushed that `key` is gone, also if it was never there. Fails like `set`.
    func delete(_ partition: StoragePartition, key: StorageKey) -> Task<Void, any Error>

    /// Returns once everything that the mini app has stored is gone, for every account, and that has been flushed.
    /// It must be possible to repeat it, because a process can end in the middle.
    func eraseApp(_ miniAppId: String) async throws

    /// The same for everything that any mini app has stored for `account`, which is a `StoragePartition.account`.
    func eraseAccount(_ account: String) async throws

    /// No Portal of the app is there for this account any more. So whatever is open for the partition, such as a file, can be
    /// closed after the calls that have come before. Others can come later, and then this comes again.
    func release(_ partition: StoragePartition)
}

extension StorageProvider {
    public func release(_ partition: StoragePartition) {}
}

/// SPEC §6.3: no room for a change, in the limit of the app or on the device. The mini app hears of it.
public struct StorageFull: Error {
    public init() {}
}

/// The capabilities this host has. The kernel answers `-32001` for the others
/// (SPEC §4.4). Having one here grants nothing: only the granted scopes do (§9.7).
public struct HostProviders: Sendable {
    private let profile: (any ProfileProvider)?
    let storage: (any StorageProvider)?

    public init(profile: (any ProfileProvider)? = nil, storage: (any StorageProvider)? = nil) {
        self.profile = profile
        self.storage = storage
    }

    /// As `createNativeProviders` of the shared bundle knows them.
    var names: [String] { (profile == nil ? [] : ["profile"]) + (storage == nil ? [] : ["storage"]) }

    /// Takes one call of the kernel, which has decided everything else. The provider's method starts when the call begins, and
    /// `answer` gets the answer's text, or nil if it failed. Returns nil if there is no such method.
    func take(
        _ partition: StoragePartition, method: String, arguments: [NSString], answer: @escaping @Sendable ([String]?) -> Void
    ) -> HostCall? {
        switch (method, profile, storage) {
        case let ("profile.get", profile?, _):
            return Self.call(answer) {
                let answer = profile.get()
                return { String(decoding: try JSONEncoder().encode(await answer.value), as: UTF8.self) }
            }
        case let ("storage.get", _, storage?):
            let key = StorageKey(arguments[0])
            return Self.call(answer) {
                let answer = storage.get(partition, key: key)
                // A key without a value answers null, which no mini app can store (§6.3).
                return { try await answer.value ?? "null" }
            }
        case let ("storage.set", _, storage?):
            let key = StorageKey(arguments[0]), value = arguments[1] as String
            return Self.call(answer) {
                let answer = storage.set(partition, key: key, value: value)
                return { try await Self.outcome(of: answer) }
            }
        case let ("storage.delete", _, storage?):
            let key = StorageKey(arguments[0])
            return Self.call(answer) {
                let answer = storage.delete(partition, key: key)
                return { try await Self.outcome(of: answer) }
            }
        default:
            answer(nil)
            return nil
        }
    }

    /// `start` starts the provider's method, and returns what waits for the answer's text.
    private static func call(
        _ answer: @escaping @Sendable ([String]?) -> Void, _ start: @escaping @Sendable () -> @Sendable () async throws -> String
    ) -> HostCall {
        HostCall { ended in
            let work = start()
            Task.detached {
                answer((try? await work()).map { [$0] })
                ended()
            }
        }
    }

    /// The kernel hears nothing of a change that is stored, and that there was no room for one that is not.
    private static func outcome(of change: Task<Void, any Error>) async throws -> String {
        do {
            try await change.value
            return ""
        } catch is StorageFull {
            return "storageFull"
        }
    }
}
