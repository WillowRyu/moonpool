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

/// SPEC §6.3 `storage.*`, implemented by the host app. Partition the data by
/// `miniAppId`, which comes from the trusted registration and never from the mini
/// app. Portals of one app share their data. A value is the JSON text of what the
/// mini app stored: keep it unchanged and answer the same text.
///
/// Calls start in the order in which the mini app made them, but Swift does not start
/// two tasks in the order in which they were made. So `Task { await store.write(…) }`
/// alone can let a read overtake the write before it. Take the turn, for example in a
/// queue, before the method returns.
public protocol StorageProvider: Sendable {
    /// The value of `key`, or nil only if there is none.
    func get(miniAppId: String, key: StorageKey) -> Task<String?, any Error>

    /// Ends once the write is done.
    func set(miniAppId: String, key: StorageKey, value: String) -> Task<Void, any Error>

    /// Ends once `key` is gone, also if it was never there.
    func delete(miniAppId: String, key: StorageKey) -> Task<Void, any Error>
}

/// The capabilities this host has. The kernel answers `-32001` for the others
/// (SPEC §4.4). Having one here grants nothing: only the granted scopes do (§9.7).
public struct HostProviders: Sendable {
    private let profile: (any ProfileProvider)?
    private let storage: (any StorageProvider)?

    public init(profile: (any ProfileProvider)? = nil, storage: (any StorageProvider)? = nil) {
        self.profile = profile
        self.storage = storage
    }

    /// As `createNativeProviders` of the shared bundle knows them.
    var names: [String] { (profile == nil ? [] : ["profile"]) + (storage == nil ? [] : ["storage"]) }

    /// Starts the provider's method for one call of the kernel, which has decided
    /// everything else, and returns what waits for the answer's text.
    func start(miniAppId: String, method: String, arguments: [NSString]) -> @Sendable () async throws -> String {
        switch (method, profile, storage) {
        case let ("profile.get", profile?, _):
            let answer = profile.get()
            return { String(decoding: try JSONEncoder().encode(await answer.value), as: UTF8.self) }
        case let ("storage.get", _, storage?):
            let answer = storage.get(miniAppId: miniAppId, key: StorageKey(arguments[0]))
            // A key without a value answers null, which no mini app can store (§6.3).
            return { try await answer.value ?? "null" }
        case let ("storage.set", _, storage?):
            let answer = storage.set(miniAppId: miniAppId, key: StorageKey(arguments[0]), value: arguments[1] as String)
            return { try await answer.value; return "" }
        case let ("storage.delete", _, storage?):
            let answer = storage.delete(miniAppId: miniAppId, key: StorageKey(arguments[0]))
            return { try await answer.value; return "" }
        default:
            return { throw CocoaError(.featureUnsupported) }
        }
    }
}
