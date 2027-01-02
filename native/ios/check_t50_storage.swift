import Foundation
import os

// For check_t50_storage.py, which compiles this together with the storage of the library: stored values on the real files
// of this computer. Every case has a directory of its own, and a new `DeviceStorage` stands for a new process.

private let anna = StoragePartition(miniAppId: "com.example.a", account: "anna")
private let ben = StoragePartition(miniAppId: "com.example.a", account: "ben")
private let other = StoragePartition(miniAppId: "com.example.b", account: "anna")

@MainActor private var failures: [String] = []
@MainActor private var checks = 0

@MainActor
private func expect<Value: Equatable>(_ expected: Value, _ actual: Value, _ what: String) {
    checks += 1
    if expected != actual { failures.append("\(what): expected \(expected), got \(actual)") }
}

private final class Host: Sendable {
    let directory: URL
    let storage: DeviceStorage

    /// What the host app has heard of failures.
    let told = OSAllocatedUnfairLock<[String]>(initialState: [])

    init(_ directory: URL) {
        self.directory = directory
        storage = DeviceStorage(directory: directory) { [told] partition, error in
            let kind = (error as? DatabaseError).map { "SQLite \($0.code)" } ?? "\(type(of: error))"
            told.withLock { $0.append("\(partition.miniAppId) \(partition.account) \(kind)") }
        }
    }

    func set(_ key: String, _ value: String, _ partition: StoragePartition = anna) async -> String {
        await outcome(storage.set(partition, key: StorageKey(key), value: value))
    }

    func delete(_ key: String, _ partition: StoragePartition = anna) async -> String {
        await outcome(storage.delete(partition, key: StorageKey(key)))
    }

    func get(_ key: String, _ partition: StoragePartition = anna) async -> String {
        do { return try await storage.get(partition, key: StorageKey(key)).value ?? "nothing" } catch { return Self.name(error) }
    }

    private func outcome(_ change: Task<Void, any Error>) async -> String {
        do {
            try await change.value
            return "done"
        } catch {
            return Self.name(error)
        }
    }

    private static func name(_ error: any Error) -> String { "\(type(of: error))" }

    var files: [String] { ((try? FileManager.default.contentsOfDirectory(atPath: directory.path)) ?? []).sorted() }

    /// Whether this process has a file of this directory open.
    var isOpen: Bool {
        // The system names the real place of a file.
        guard let place = realpath(directory.path, nil) else { return false }
        defer { free(place) }
        let own = String(cString: place) + "/"
        return (0..<getdtablesize()).contains { descriptor in
            var path = [UInt8](repeating: 0, count: Int(MAXPATHLEN))
            return fcntl(descriptor, F_GETPATH, &path) == 0 && String(decoding: path.prefix { $0 != 0 }, as: UTF8.self).hasPrefix(own)
        }
    }

    /// The one database of this directory.
    var database: URL { directory.appending(path: files.first { $0.hasSuffix(".db") }!) }
}

/// Keys that a careless store takes for the same one.
private let keys = [
    StorageKey(""), StorageKey("a"), StorageKey("A"), StorageKey("a "), StorageKey("a\0"), StorageKey("a\0b"),
    StorageKey("\u{E9}"), StorageKey("e\u{301}"), StorageKey("\u{FFFD}"), StorageKey("\u{FFFE}"), StorageKey("\u{FFFF}"),
    StorageKey(NSString(characters: [0xD800], length: 1)), StorageKey(NSString(characters: [0xDC00], length: 1)),
]

private let everyScalar = String(String.UnicodeScalarView((0...0xFFFF).compactMap(Unicode.Scalar.init)))
private let mebibyte = String(repeating: "x", count: 1 << 20)

@MainActor
private let cases: KeyValuePairs<String, @MainActor (URL) async throws -> Void> = [
    "every key has its own value, also in the next process": { directory in
        let first = Host(directory)
        for (index, key) in keys.enumerated() { try await first.storage.set(anna, key: key, value: "\(index)").value }
        expect("done", await first.set("all", everyScalar), "every character")
        expect("done", await first.set("empty", ""), "no character")
        for host in [first, Host(directory)] {
            for (index, key) in keys.enumerated() { expect("\(index)", try await host.storage.get(anna, key: key).value, "key \(index)") }
            expect(true, await host.get("all") == everyScalar, "every character comes back")
            expect("", await host.get("empty"), "and none")
            expect("nothing", await host.get("a", ben), "for another account")
            expect("nothing", await host.get("a", other), "in another app")
        }
        expect([], first.told.withLock { $0 }, "failures")
        expect(true, try directory.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup, "out of backups")
    },
    "calls keep their order": { directory in
        let host = Host(directory)
        let work = (0..<300).map { number in
            (host.storage.set(anna, key: StorageKey("n"), value: "\(number)"), host.storage.get(anna, key: StorageKey("n")))
        }
        for (number, (change, reading)) in work.enumerated() {
            try await change.value
            expect("\(number)", try await reading.value, "reading \(number)")
        }
        expect("done", await host.delete("n"), "the deletion")
        expect("done", await host.delete("n"), "another one")
        expect("nothing", await Host(directory).get("n"), "the next process")
    },
    "a file that is let go of closes after what was asked for, and the next call opens it again": { directory in
        let host = Host(directory)
        expect(false, host.isOpen, "nothing is open at first")
        expect("done", await host.set("n", "first"), "the first change")
        expect(true, host.isOpen, "open once it is used")
        let changes = (0..<200).map { host.storage.set(anna, key: StorageKey("n"), value: "\($0)") }
        host.storage.release(anna)
        let late = host.storage.get(anna, key: StorageKey("n"))
        for change in changes { try await change.value }
        expect("199", try await late.value, "a call that comes right after it")
        host.storage.release(ben)
        host.storage.release(other)
        try await Task.sleep(for: .milliseconds(100))
        expect(true, host.isOpen, "another account or app closes nothing")
        host.storage.release(anna)
        host.storage.release(anna)
        try await Task.sleep(for: .milliseconds(100))
        expect(false, host.isOpen, "closed, also if asked twice")
        expect("199", await host.get("n"), "the value is there")
        expect(true, host.isOpen, "and its file open")
        expect([], host.told.withLock { $0 }, "failures")
    },
    "each change is flushed before its answer": { directory in
        try FileManager.default.createDirectory(at: directory.deletingLastPathComponent(), withIntermediateDirectories: true)
        let host = Host(directory)
        let directories = System.flushes(of: .directory)
        expect("done", await host.set("a", "0"), "the first change")
        // The one above the new directory, and that once it has its files.
        expect(2, System.flushes(of: .directory) - directories, "directories for the first change")
        for number in 1...20 {
            let before = System.flushes(of: .log)
            expect("done", await (number.isMultiple(of: 5) ? host.delete("a") : host.set("a", "\(number)")), "change \(number)")
            expect(1, System.flushes(of: .log) - before, "flushes of the log for change \(number)")
        }
        let before = (System.flushes(of: .log), System.flushes(of: .directory))
        _ = await host.get("a")
        expect(0, System.flushes(of: .log) - before.0, "flushes for a reading")
        try await host.storage.eraseApp(anna.miniAppId)
        expect(1, System.flushes(of: .directory) - before.1, "an erasing")
    },
    "a change that is not flushed is no change without room": { directory in
        // This directory is on a small disk of its own, where only a small change has room at first.
        let disk = URL(filePath: CommandLine.arguments[2])
        let host = Host(disk.appending(path: "flushes"))
        expect("done", await host.set("a", "1"), "before")
        try await fill(disk, but: 2 << 20)
        defer { try? FileManager.default.removeItem(at: disk.appending(path: "fill")) }
        System.failFlushes(with: EIO)
        expect("NotFlushed", await host.set("a", "2"), "a change that the device does not write")
        expect("NotFlushed", await host.delete("b"), "a deletion")
        expect("2", await host.get("a"), "it may have taken effect")
        expect(Array(repeating: "com.example.a anna NotFlushed", count: 2), host.told.withLock { $0 }, "the host hears of it")
        System.failFlushes(with: ENOTSUP)
        expect("done", await host.set("a", "3"), "where the file system does not know that flush, another one has to do")
        System.failFlushes(with: nil)
        expect("done", await host.set("a", "4"), "afterwards")
    },
    "a file has room for ten mebibytes": { directory in
        let host = Host(directory)
        var count = 0
        // Without the limit this would otherwise go on until the disk of this computer is full.
        while count < 20, await host.set("\(count)", mebibyte) == "done" { count += 1 }
        expect(9, count, "large values")
        expect("StorageFull", await host.set("0", mebibyte + mebibyte), "a larger value in the place of another")
        expect(true, await host.get("0") == mebibyte, "the old value stays")
        expect("nothing", await host.get("\(count)"), "the one without room")
        expect("done", await host.set("small", "1"), "a small one")
        expect("done", await host.delete("3"), "a deletion")
        expect("done", await host.set("again", mebibyte), "makes room")
        expect("done", await host.set("0", mebibyte, ben), "another account has its own")
        expect([], host.told.withLock { $0 }, "a lack of room is no failure")
        expect(true, await Host(directory).get("1") == mebibyte, "the next process")
    },
    "on a full device a change finds no room": { directory in
        // This directory is on a small disk of its own.
        let disk = URL(filePath: CommandLine.arguments[2])
        let used = Host(disk.appending(path: "used"))
        expect("done", await used.set("a", "1"), "before")
        let closed = Host(disk.appending(path: "closed"))
        expect("done", await closed.set("a", "1"), "before, in another process")
        let reopened = Host(disk.appending(path: "closed"))
        let fresh = Host(disk.appending(path: "fresh"))
        try await fill(disk)
        for (name, host) in ["used": used, "closed": reopened, "fresh": fresh] {
            expect("StorageFull", await host.set("a", String(repeating: "2", count: 200_000)), "\(name): a change")
            expect("StorageFull", await host.delete("a"), "\(name): a deletion")
            expect([], host.told.withLock { $0 }, "\(name): a lack of room is no failure")
        }
        try FileManager.default.removeItem(at: disk.appending(path: "fill"))
        for (name, host) in ["used": used, "closed": reopened, "fresh": fresh] {
            expect(name == "fresh" ? "nothing" : "1", await host.get("a"), "\(name): the old value")
            expect("done", await host.set("a", "3"), "\(name): once there is room")
        }
        expect([], try FileManager.default.contentsOfDirectory(atPath: disk.path).filter { $0 == "room" }, "nothing is left of the trials")
    },
    "a damaged file is not replaced": { directory in
        let writer = Host(directory)
        for number in 0..<50 { _ = await writer.set("\(number)", String(repeating: "3", count: 5000)) }
        try await writer.storage.eraseApp("com.example.nothing")
        let file = writer.database
        let copy = Host(directory.appending(path: "copy"))
        try FileManager.default.createDirectory(at: copy.directory, withIntermediateDirectories: true)
        // As a process leaves them that ends. The log is empty after a checkpoint, so SQLite has to read the file.
        try FileManager.default.copyItem(at: file, to: copy.directory.appending(path: file.lastPathComponent))
        let damaged = copy.database
        let handle = try FileHandle(forUpdating: damaged)
        try handle.write(contentsOf: Data(repeating: 0x5A, count: 4096))
        try handle.close()
        let octets = try Data(contentsOf: damaged)
        expect("DatabaseError", await copy.get("1"), "a reading")
        expect("DatabaseError", await copy.set("1", "2"), "a change")
        expect("DatabaseError", await copy.delete("1"), "a deletion")
        expect(Array(repeating: "com.example.a anna SQLite 26", count: 3), copy.told.withLock { $0 }, "the host hears of each")
        expect(true, try Data(contentsOf: damaged) == octets, "the file")
        expect("done", await copy.set("1", "2", ben), "another account goes on")
        try await copy.storage.eraseAccount("anna")
        expect("nothing", await copy.get("1"), "after an erasing")
        expect("done", await copy.set("1", "2"), "a change after it")
        expect("2", await copy.get("1", ben), "the other account has kept its value")
    },
    "an erasing takes what it names": { directory in
        for number in 0..<2 {
            let host = Host(directory)
            for partition in [anna, ben, other] { expect("done", await host.set("a", partition.account, partition), "a value") }
            // Once with the files open, and once by another process.
            let eraser = number == 0 ? host : Host(directory)
            try await eraser.storage.eraseAccount("anna")
            expect("nothing ben nothing", await "\(eraser.get("a")) \(eraser.get("a", ben)) \(eraser.get("a", other))", "an account")
            for partition in [anna, other] { _ = await eraser.set("a", "again", partition) }
            try await eraser.storage.eraseApp("com.example.a")
            expect("nothing nothing again", await "\(eraser.get("a")) \(eraser.get("a", ben)) \(eraser.get("a", other))", "an app")
            for account in ["anna", "ben"] { try await eraser.storage.eraseAccount(account) }
            expect([], eraser.files, "files")
        }
    },
    "an erasing finishes what another one has left": { directory in
        let host = Host(directory)
        _ = await host.set("a", "1")
        let name = host.database.lastPathComponent
        let next = Host(directory.appending(path: "next"))
        try FileManager.default.createDirectory(at: next.directory, withIntermediateDirectories: true)
        for ending in ["-wal", "-shm"] { try Data("left".utf8).write(to: next.directory.appending(path: name + ending)) }
        try await next.storage.eraseApp(anna.miniAppId)
        expect([], next.files, "files")
        let missing = Host(directory.appending(path: "missing"))
        try await missing.storage.eraseApp(anna.miniAppId)
        expect([], missing.files, "without a directory there is nothing to erase")
    },
    "an erasing succeeds where no file could be made": { directory in
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let host = Host(directory.appending(path: "values"))
        chmod(directory.path, 0o500)
        expect("NSError", await host.set("a", "1"), "a change without a place for it")
        chmod(directory.path, 0o700)
        try await host.storage.eraseApp(anna.miniAppId)
        try await host.storage.eraseAccount(anna.account)
        expect("done", await host.set("a", "2"), "a change afterwards")
    },
    "an erasing does not wait for what is piled up": { directory in
        let host = Host(directory)
        let changes = (0..<5000).map { host.storage.set(anna, key: StorageKey("\($0)"), value: "1") }
        try await host.storage.eraseApp(anna.miniAppId)
        expect([], host.files, "files")
        var refused = 0
        for change in changes { do { try await change.value } catch is DeviceStorage.Erased { refused += 1 } }
        expect(true, refused > 0, "some were not carried out")
        expect("nothing", await host.get("0"), "none is left")
        expect("done", await host.set("next", "2"), "the next change")
        expect([], host.told.withLock { $0 }, "that is no failure")
    },
    "a new directory needs only the one above it": { directory in
        // On a device nobody may read what is above the container of an app.
        let base = directory.appending(path: "above/base")
        try FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        chmod(directory.appending(path: "above").path, 0o100)
        defer { chmod(directory.appending(path: "above").path, 0o700) }
        expect("done", await Host(base.appending(path: "values")).set("a", "1"), "a change")
        expect("1", await Host(base.appending(path: "values")).get("a"), "the next process")
    },
    "a directory that cannot be read is not an empty one": { directory in
        let host = Host(directory)
        _ = await host.set("a", "1")
        chmod(directory.path, 0)
        defer { chmod(directory.path, 0o700) }
        var failed = false
        do { try await Host(directory).storage.eraseApp(anna.miniAppId) } catch { failed = true }
        expect(true, failed, "an erasing fails")
    },
]

/// Until not even one octet has room, or only `rest`.
private func fill(_ disk: URL, but rest: Int = 0) async throws {
    let place = disk.appending(path: "rest")
    if rest > 0 { try Data(repeating: 7, count: rest).write(to: place) }
    let descriptor = open(disk.appending(path: "fill").path, O_CREAT | O_WRONLY, 0o600)
    guard descriptor >= 0 else { throw POSIXError.last }
    defer { close(descriptor) }
    var isFull = false
    while !isFull {
        isFull = true
        var length = 1 << 20
        while length > 0 {
            let written = [UInt8](repeating: 7, count: length).withUnsafeBytes { write(descriptor, $0.baseAddress, $0.count) }
            if written > 0 { isFull = false }
            if written < length { length /= 4 }
        }
        guard fsync(descriptor) == 0 || errno == ENOSPC else { throw POSIXError.last }
        // The file system takes its time to give back what an earlier case has deleted.
        try await Task.sleep(for: .milliseconds(200))
    }
    guard rest > 0 else { return }
    try FileManager.default.removeItem(at: place)
    try await Task.sleep(for: .milliseconds(200))
}

@MainActor
@main
enum CheckStorage {
    static func main() async throws {
        setlinebuf(stdout)
        for (number, (name, run)) in cases.enumerated() {
            let directory = URL(filePath: CommandLine.arguments[1]).appending(path: "\(number)/values")
            let before = failures.count
            do { try await run(directory) } catch { failures.append("stopped: \(error)") }
            print((failures.count == before ? "ok      " : "FAILED  ") + name)
            for failure in failures.dropFirst(before) { print("          \(failure.prefix(400))") }
        }
        print("\(cases.count) cases, \(checks) checks, \(failures.count) failed")
        if !failures.isEmpty { exit(1) }
    }
}
