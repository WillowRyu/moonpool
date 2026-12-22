import CryptoKit
import Foundation

/// SPEC §8: the iOS origin and guest store of one exact manifest id.
///
/// The store UUID comes from the id instead of being drawn at random. If the
/// record of an existing store is ever lost, the store is still recognized as
/// this app's, so opening the app is refused instead of starting a second one.
public struct MiniAppIdentity: Sendable, Equatable {
    public let id: String

    /// The serialized origin, `moonpool://<id>`.
    public let origin: String

    /// SPEC §8.2: names the persistent website data store with this app's guest data.
    public let storeID: UUID

    /// Nil unless `id` is a SPEC §7 mini app id.
    public init?(_ id: String) {
        // SPEC §7's exact expression over code points: by default Swift would
        // match whole grapheme clusters.
        let valid = /[a-z0-9]+(\.[a-z0-9-]+)+/.matchingSemantics(.unicodeScalar)
        guard id.wholeMatch(of: valid) != nil else { return nil }
        self.id = id
        origin = "moonpool://\(id)"
        var bytes = Array(SHA256.hash(data: Data("moonpool-v1-\(id)".utf8)).prefix(16))
        bytes[6] = bytes[6] & 0x0f | 0x80 // RFC 9562 version 8, a UUID of the application's own making
        bytes[8] = bytes[8] & 0x3f | 0x80 // RFC 9562 variant; never the zero UUID
        storeID = bytes.withUnsafeBytes { UUID(uuid: $0.loadUnaligned(as: uuid_t.self)) }
    }
}
