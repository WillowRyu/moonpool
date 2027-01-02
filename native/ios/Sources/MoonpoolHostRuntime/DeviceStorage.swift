import CryptoKit
import Foundation
import os

/// The library's own `StorageProvider`. What a mini app was told is stored stays on this device until the mini app
/// replaces or deletes it, or the host app erases it (SPEC §6.3, ADR 0053). A process has one instance.
///
/// Keys and values are octets there, because SQLite changes some characters of a text when it reads it.
/// Each `StoragePartition` has a file and a queue of its own, so an app that writes without pause, or whose
/// file is damaged, does not hold up another one. A file has room for 10 MiB. No backup contains it.
public final class DeviceStorage: StorageProvider {
    /// Nobody waits any more for what a mini app had asked for when its values were erased.
    struct Erased: Error {}

    private let directory: URL
    private let onFailure: @Sendable (StoragePartition, any Error) -> Void

    /// Those that this process has used, by the names of their files.
    private let files = OSAllocatedUnfairLock<[String: ValueFile]>(initialState: [:])

    /// - Parameter onFailure: hears of each call that failed for another reason than a lack of room, on the queue of
    ///   its file. The mini app learns only that the call failed. A damaged file is neither deleted nor
    ///   replaced: all further calls fail until the host app erases the data.
    public convenience init(onFailure: @escaping @Sendable (StoragePartition, any Error) -> Void) {
        self.init(directory: .applicationSupportDirectory.appending(path: "Moonpool/values"), onFailure: onFailure)
    }

    init(directory: URL, onFailure: @escaping @Sendable (StoragePartition, any Error) -> Void) {
        self.directory = directory
        self.onFailure = onFailure
    }

    public func get(_ partition: StoragePartition, key: StorageKey) -> Task<String?, any Error> {
        call(partition) { try $0.value(of: key.octets).map { String(decoding: $0, as: UTF8.self) } }
    }

    public func set(_ partition: StoragePartition, key: StorageKey, value: String) -> Task<Void, any Error> {
        call(partition) { try $0.set(key.octets, to: Data(value.utf8)) }
    }

    public func delete(_ partition: StoragePartition, key: StorageKey) -> Task<Void, any Error> {
        call(partition) { try $0.delete(key.octets) }
    }

    public func release(_ partition: StoragePartition) {
        files.withLock { $0[Self.name(of: partition)] }?.release()
    }

    public func eraseApp(_ miniAppId: String) async throws {
        let app = Self.digest(miniAppId) + "-"
        try await erase { $0.hasPrefix(app) }
    }

    public func eraseAccount(_ account: String) async throws {
        let own = "-" + Self.digest(account)
        try await erase { $0.hasSuffix(own) }
    }

    /// What a mini app has asked for and still waits is not carried out any more.
    private func erase(_ concerns: (String) -> Bool) async throws {
        // SQLite has more than one file for each database, and an interrupted erasing can have left any of them.
        let stored = try ValueFile.names(in: directory).map { $0.prefix { $0 != "." } }.map(String.init)
        let names = files.withLock { Set($0.keys) }.union(stored).filter(concerns)
        guard !names.isEmpty else { return }
        // All of them begin before one of them can fail.
        for erasing in names.map({ file($0).erase() }) { try await erasing.value }
        // A mini app may have asked for something before there was room for the directory.
        if FileManager.default.fileExists(atPath: directory.path) { try ValueFile.flush(directory) }
    }

    private func call<Answer: Sendable>(
        _ partition: StoragePartition, _ work: @escaping @Sendable (ValueDatabase) throws -> Answer
    ) -> Task<Answer, any Error> {
        let file = file(Self.name(of: partition))
        return file.whenItsTurnComes { [onFailure] in
            do {
                return try work(file.database())
            } catch {
                if file.hasNoRoom(for: error) { throw StorageFull() }
                onFailure(partition, error)
                throw error
            }
        }
    }

    private func file(_ name: String) -> ValueFile {
        files.withLock { files in
            if let file = files[name] { return file }
            let file = ValueFile(directory: directory, name: name + ".db")
            files[name] = file
            return file
        }
    }

    private static func name(of partition: StoragePartition) -> String {
        "\(digest(partition.miniAppId))-\(digest(partition.account))"
    }

    private static func digest(_ text: String) -> String {
        SHA256.hash(data: Data(text.utf8)).map { String(format: "%02x", $0) }.joined()
    }
}

private extension StorageKey {
    /// The UTF-16 units. As text, SQLite could take two keys for the same one.
    var octets: Data { Data(utf16.flatMap { [UInt8($0 >> 8), UInt8(truncatingIfNeeded: $0)] }) }
}

/// The values of one partition.
///
/// It has no lock. Everything but the methods that return a task belongs to its queue.
private final class ValueFile: @unchecked Sendable {
    /// Enough for the largest change with everything that SQLite needs beside it.
    private static let roomOctets: off_t = 4 << 20

    private let directory: URL
    private let name: String
    private let queue = DispatchQueue(label: "org.moonpool.storage")
    private var opened: ValueDatabase?

    /// Set once SQLite has found the file damaged.
    private var damage: DatabaseError?

    /// How often the file was to be erased. A mini app that asks without pause must not hold that up.
    private let erasings = OSAllocatedUnfairLock(initialState: 0)

    init(directory: URL, name: String) {
        self.directory = directory
        self.name = name
    }

    /// Whatever gets here is carried out, also if its document has ended (SPEC §5.2), but not after an `erase`.
    func whenItsTurnComes<Answer: Sendable>(_ work: @escaping @Sendable () throws -> Answer) -> Task<Answer, any Error> {
        let before = erasings.withLock { $0 }
        return enqueue { [erasings] in
            guard erasings.withLock({ $0 }) == before else { throw DeviceStorage.Erased() }
            return try work()
        }
    }

    /// Takes the turn now. Tasks alone would not keep the order of the calls.
    private func enqueue<Answer: Sendable>(_ work: @escaping @Sendable () throws -> Answer) -> Task<Answer, any Error> {
        let (answers, end) = AsyncStream.makeStream(of: Result<Answer, any Error>.self)
        queue.async {
            // Foundation's objects must not wait for the end of the thread.
            end.yield(autoreleasepool { Result { try work() } })
            end.finish()
        }
        // It ends without an answer only if somebody cancels the task.
        return Task { try await answers.first { _ in true }?.get() ?? { throw CancellationError() }() }
    }

    func database() throws -> ValueDatabase {
        if let damage { throw damage }
        if let opened { return opened }
        try Self.makePrivate(directory)
        let database = try ValueDatabase(directory.appending(path: name))
        // The names of its new files too.
        try Self.flush(directory)
        opened = database
        return database
    }

    /// Whether a call failed for a lack of room. SQLite does not always say so on a full device: that depends on which
    /// of its files it cannot enlarge. Remembers a damage.
    func hasNoRoom(for error: any Error) -> Bool {
        // The change shows, so nobody may hear that the old value has stayed.
        if error is NotFlushed { return false }
        if let error = error as? DatabaseError {
            if error.isFull { return true }
            if error.isDamage {
                damage = error
                return false
            }
        }
        return !hasRoom()
    }

    private func hasRoom() -> Bool {
        // On a full device the directory itself may be missing.
        var place = directory
        while !FileManager.default.fileExists(atPath: place.path), place.path != "/" { place.deleteLastPathComponent() }
        let trial = place.appending(path: "room").path
        let descriptor = open(trial, O_CREAT | O_RDWR | O_CLOEXEC, 0o600)
        // The second is the limit of the device for one app.
        guard descriptor >= 0 else { return ![ENOSPC, EDQUOT].contains(errno) }
        defer {
            close(descriptor)
            unlink(trial)
        }
        var room = fstore_t(
            fst_flags: UInt32(F_ALLOCATEALL), fst_posmode: F_PEOFPOSMODE, fst_offset: 0, fst_length: Self.roomOctets, fst_bytesalloc: 0
        )
        return fcntl(descriptor, F_PREALLOCATE, &room) != -1 || ![ENOSPC, EDQUOT].contains(errno)
    }

    /// The next call opens the file again.
    func release() {
        queue.async { [self] in opened = nil }
    }

    func erase() -> Task<Void, any Error> {
        erasings.withLock { $0 += 1 }
        return enqueue { [self] in
            opened = nil
            damage = nil
            for own in try Self.names(in: directory) where own.hasPrefix(name) {
                guard unlink(directory.appending(path: own).path) == 0 || errno == ENOENT else { throw POSIXError.last }
            }
        }
    }

    /// All files. That the directory cannot be read does not mean that there are none.
    static func names(in directory: URL) throws -> [String] {
        do {
            return try FileManager.default.contentsOfDirectory(atPath: directory.path)
        } catch CocoaError.fileReadNoSuchFile {
            return []
        }
    }

    /// Makes `directory` with those above it that are missing. No backup contains what is in it (ADR 0054).
    private static func makePrivate(_ directory: URL) throws {
        // A new directory is an entry of the one above it. An app may not open those above its own container.
        var changed = [directory]
        while !FileManager.default.fileExists(atPath: changed.last!.path) { changed.append(changed.last!.deletingLastPathComponent()) }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        var excluded = directory
        try excluded.setResourceValues(values)
        // The caller flushes `directory` once its files are there.
        for place in changed.dropFirst() { try flush(place) }
    }

    /// Without this a loss of power could undo that a file or directory was made or deleted in `directory`.
    static func flush(_ directory: URL) throws {
        let descriptor = open(directory.path, O_RDONLY | O_CLOEXEC)
        guard descriptor >= 0 else { throw POSIXError.last }
        defer { close(descriptor) }
        try ValueDatabase.flush(descriptor)
    }
}
