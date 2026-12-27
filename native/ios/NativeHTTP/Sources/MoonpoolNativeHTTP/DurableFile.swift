import Foundation

/// Changes of files that are on the device once a method returns, so that not even a loss of power takes them back.
public enum DurableFile {
    /// Gives `file` this content at once. Whatever stops that, either the old content is there or the new one.
    public static func replace(_ file: URL, with content: Data) throws {
        // Opened now, because after the renaming only an error of the device itself may still fail this.
        let directory = try opened(file.deletingLastPathComponent())
        let next = unfinished(file)
        try content.write(to: next)
        try flush(next)
        guard rename(next.path, file.path) == 0 else { throw POSIXError.last }
        try flush(directory)
    }

    /// Where `replace` writes the new content first. A process can end before it is in place.
    static func unfinished(_ file: URL) -> URL { file.appendingPathExtension("next") }

    /// Deletes a file and no directory. False if there is none. The caller flushes the directory.
    static func delete(_ file: URL) throws -> Bool {
        if unlink(file.path) == 0 { return true }
        guard errno == ENOENT else { throw POSIXError.last }
        return false
    }

    static func exists(_ url: URL) throws -> Bool {
        var status = stat()
        if lstat(url.path, &status) == 0 { return true }
        guard errno == ENOENT else { throw POSIXError.last }
        return false
    }

    /// Makes `directory` with those above it that are missing. No backup contains what is in it (ADR 0054).
    static func makePrivate(_ directory: URL) throws {
        // A new directory is an entry of the one above it. An app may not open those above its own container.
        var changed = [directory]
        while try !exists(changed.last!) { changed.append(changed.last!.deletingLastPathComponent()) }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        var excluded = directory
        try excluded.setResourceValues(values)
        for place in changed { try flush(place) }
    }

    static func flush(_ url: URL) throws { try flush(opened(url)) }

    private static func opened(_ url: URL) throws -> FileHandle {
        let descriptor = open(url.path, O_RDONLY | O_CLOEXEC)
        guard descriptor >= 0 else { throw POSIXError.last }
        return FileHandle(fileDescriptor: descriptor, closeOnDealloc: true)
    }

    private static func flush(_ handle: FileHandle) throws {
        // fsync alone may leave the data in the storage device's own cache. Some file systems know nothing else.
        guard fcntl(handle.fileDescriptor, F_FULLFSYNC) == 0
            || [ENOTSUP, EINVAL, ENOTTY].contains(errno) && fsync(handle.fileDescriptor) == 0 else { throw POSIXError.last }
    }
}

private extension POSIXError {
    static var last: POSIXError { POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }
}
