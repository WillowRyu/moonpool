import Foundation

/// A `RegistrationStore` in one JSON file of the host app's container.
///
/// WebKit does not exclude a store's folder from device backups, so the file is
/// not excluded either: a restored store without its record would be refused. A
/// file that cannot be read or decoded is an error, never an empty list.
@MainActor
public struct FileRegistrationStore: RegistrationStore {
    private let file: URL

    public init(file: URL = .applicationSupportDirectory.appending(path: "Moonpool/portal-registrations.json")) {
        self.file = file
    }

    public func bindings() throws -> [StoredBinding] {
        let data: Data
        do { data = try Data(contentsOf: file) } catch CocoaError.fileReadNoSuchFile { return [] }
        return try JSONDecoder().decode([StoredBinding].self, from: data)
    }

    /// Writes a new file, forces it to storage and only then gives it the old
    /// one's name, so an interruption leaves either the old records or the new.
    public func record(_ binding: StoredBinding) throws {
        let data = try JSONEncoder().encode(bindings() + [binding])
        let folder = file.deletingLastPathComponent()
        let replacement = folder.appending(path: file.lastPathComponent + ".new")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        // Opened now, because after the renaming only an error of the storage itself may still fail this.
        let directory = try opened(folder)
        try data.write(to: replacement)
        try synchronize(opened(replacement))
        guard rename(replacement.path, file.path) == 0 else { throw POSIXError.last }
        try synchronize(directory)
    }

    private func opened(_ url: URL) throws -> FileHandle {
        let descriptor = open(url.path, O_RDONLY | O_CLOEXEC)
        guard descriptor >= 0 else { throw POSIXError.last }
        return FileHandle(fileDescriptor: descriptor, closeOnDealloc: true)
    }

    private func synchronize(_ handle: FileHandle) throws {
        // fsync alone may leave the data in the storage device's own cache.
        guard fcntl(handle.fileDescriptor, F_FULLFSYNC) == 0 || fsync(handle.fileDescriptor) == 0 else {
            throw POSIXError.last
        }
    }
}

private extension POSIXError {
    static var last: POSIXError { POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }
}
