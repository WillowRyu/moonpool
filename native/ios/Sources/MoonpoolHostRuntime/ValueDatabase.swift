import Foundation
import SQLite3

/// What SQLite says about a failure.
struct DatabaseError: Error {
    let code: Int32
    let extendedCode: Int32
    let message: String

    /// The limit of the file, or no room on the device.
    var isFull: Bool { code == SQLITE_FULL }
    var isDamage: Bool { code == SQLITE_CORRUPT || code == SQLITE_NOTADB }
}

/// The change was made, but a loss of power may undo it.
struct NotFlushed: Error {
    let cause: any Error
}

/// One open database of keys and values. One thread at a time uses it.
final class ValueDatabase {
    /// ADR 0053: provisional, until T53 sets the limits.
    private static let maxOctets = 10 << 20

    private let connection: OpaquePointer

    /// The log, which gets each change first. SQLite has no lock on this file that closing a descriptor could end.
    private var log: Int32 = -1

    init(_ file: URL) throws {
        var connection: OpaquePointer?
        // One queue uses it, so SQLite needs no mutex.
        let result = sqlite3_open_v2(file.path, &connection, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_NOMUTEX, nil)
        guard let connection else { throw DatabaseError(code: result, extendedCode: result, message: "no memory") }
        self.connection = connection
        guard result == SQLITE_OK else { throw failure }
        // With these two each change is in order on the device, but only `flush` makes sure that it stays there.
        for setting in ["journal_mode = WAL", "synchronous = FULL", "fullfsync = 1"] { _ = try run("PRAGMA \(setting)") }
        let pageOctets = try run("PRAGMA page_size").flatMap { Int(String(decoding: $0, as: UTF8.self)) } ?? 4096
        // SQLite keeps this limit for this connection only.
        _ = try run("PRAGMA max_page_count = \(Self.maxOctets / pageOctets)")
        _ = try run("CREATE TABLE IF NOT EXISTS entries (key BLOB PRIMARY KEY NOT NULL, value BLOB NOT NULL) WITHOUT ROWID")
        log = open(file.path + "-wal", O_RDONLY | O_CLOEXEC)
        guard log >= 0 else { throw POSIXError.last }
    }

    deinit {
        if log >= 0 { close(log) }
        sqlite3_close_v2(connection)
    }

    func value(of key: Data) throws -> Data? { try run("SELECT value FROM entries WHERE key = ?1", key) }

    func set(_ key: Data, to value: Data) throws {
        _ = try run("INSERT INTO entries VALUES (?1, ?2) ON CONFLICT (key) DO UPDATE SET value = excluded.value", key, value)
        try flushLog()
    }

    func delete(_ key: Data) throws {
        _ = try run("DELETE FROM entries WHERE key = ?1", key)
        try flushLog()
    }

    private func flushLog() throws {
        do { try Self.flush(log) } catch { throw NotFlushed(cause: error) }
    }

    /// Runs one statement to its end, and returns the first column of its first row.
    private func run(_ text: String, _ parameters: Data...) throws -> Data? {
        var prepared: OpaquePointer?
        guard sqlite3_prepare_v2(connection, text, -1, &prepared, nil) == SQLITE_OK, let statement = prepared else { throw failure }
        defer { sqlite3_finalize(statement) }
        for (index, parameter) in parameters.enumerated() {
            let result = parameter.withUnsafeBytes { octets in
                // Without an address SQLite would bind null instead of no octets.
                octets.isEmpty ? sqlite3_bind_zeroblob(statement, Int32(index + 1), 0)
                    : sqlite3_bind_blob(statement, Int32(index + 1), octets.baseAddress, Int32(octets.count), Self.copies)
            }
            guard result == SQLITE_OK else { throw failure }
        }
        var first: Data?
        while true {
            switch sqlite3_step(statement) {
            case SQLITE_ROW:
                guard first == nil else { continue }
                let octets = sqlite3_column_blob(statement, 0)
                first = octets.map { Data(bytes: $0, count: Int(sqlite3_column_bytes(statement, 0))) } ?? Data()
            case SQLITE_DONE: return first
            default: throw failure
            }
        }
    }

    private static let copies = unsafeBitCast(-1, to: sqlite3_destructor_type.self)

    private var failure: DatabaseError {
        DatabaseError(
            code: sqlite3_errcode(connection), extendedCode: sqlite3_extended_errcode(connection), message: String(cString: sqlite3_errmsg(connection))
        )
    }

    /// Returns once everything written until now is on the medium. The SQLite of the system never asks for
    /// that: also with `fullfsync` it only sees to the order (measured, ADR 0056).
    static func flush(_ descriptor: Int32) throws {
        // Some file systems do not know it.
        guard fcntl(descriptor, F_FULLFSYNC) == 0 || [ENOTSUP, EINVAL, ENOTTY].contains(errno) && fsync(descriptor) == 0 else {
            throw POSIXError.last
        }
    }
}

extension POSIXError {
    static var last: POSIXError { POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }
}
