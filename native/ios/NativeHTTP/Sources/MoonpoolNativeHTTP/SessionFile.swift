import CryptoKit
import Foundation

/// The cookies of one mini app that outlive the process: those with an expiry (ADR 0054). Every method returns once
/// the device has flushed what it did.
///
/// It has no lock. Its session uses it on one queue only.
final class SessionFile: @unchecked Sendable {
    private struct Content: Codable {
        let version: Int
        let cookies: [Cookie]
    }

    private static let version = 1

    /// ADR 0054: provisional, until T53 sets the limits.
    private static let maxOctets = 1 << 20

    private let directory: URL
    private let file: URL

    /// Says that the session in `file` has ended, although the file could not be deleted.
    private let ended: URL
    private var isPrepared = false

    /// For its owner: which change of the cookies it was last about. Nil if a later one has to be written in any case.
    var change: Int?

    init(directory: URL, miniAppId: String) {
        self.directory = directory
        file = directory.appending(path: Self.name(miniAppId))
        ended = file.appendingPathExtension("ended")
    }

    /// The SHA-256 digest of the app id.
    static func name(_ miniAppId: String) -> String {
        SHA256.hash(data: Data(miniAppId.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    /// What an earlier process has left, in order of creation. Without a file there are none.
    func read() throws -> [Cookie] {
        if try DurableFile.exists(ended) { try delete() }
        _ = try DurableFile.delete(DurableFile.unfinished(file))
        guard try DurableFile.exists(file) else { return [] }
        let octets = try Data(contentsOf: file)
        guard octets.count <= Self.maxOctets else { throw CocoaError(.fileReadTooLarge) }
        let content = try JSONDecoder().decode(Content.self, from: octets)
        guard content.version == Self.version, content.cookies.allSatisfy({ $0.expiry != nil }) else { throw CocoaError(.fileReadCorruptFile) }
        return content.cookies
    }

    /// Replaces the whole file at once. If that fails, the old one may still be there.
    func write(_ cookies: [Cookie]) throws {
        let octets = try JSONEncoder().encode(Content(version: Self.version, cookies: cookies))
        guard octets.count <= Self.maxOctets else { throw CocoaError(.fileWriteOutOfSpace) }
        if !isPrepared { try DurableFile.makePrivate(directory) }
        isPrepared = true
        try DurableFile.replace(file, with: octets)
    }

    func delete() throws {
        guard try DurableFile.exists(directory) else { return }
        _ = try DurableFile.delete(DurableFile.unfinished(file))
        _ = try DurableFile.delete(file)
        try DurableFile.flush(directory)
        // Until here a later process has to know.
        if try DurableFile.delete(ended) { try DurableFile.flush(directory) }
    }

    /// For the next process, if `delete` has failed.
    func markEnded() throws {
        try Data().write(to: ended)
        try DurableFile.flush(ended)
        try DurableFile.flush(directory)
    }
}
