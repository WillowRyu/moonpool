import Foundation

/// SPEC §8.3: one registered package directory, opened once.
///
/// The kernel opens each file relative to that directory and refuses a path
/// with a symbolic link below it, all in one call. The opened file is therefore
/// inside the package, whatever changes meanwhile, and that same file is read.
///
/// A link that stays inside is refused too, because it can lead out through one
/// directory and back in. Whether that works would tell the package if the
/// directory outside exists.
final class PackageRoot: Sendable {
    enum Failure: Error {
        /// The path names no readable regular file. A link gets this answer wherever it leads.
        case notAFile

        /// The process has no free file descriptor, which says nothing about the file.
        case noDescriptorLeft
    }

    private let directory: Int32

    /// Nil unless `url` is a directory on this device that can be opened.
    init?(_ url: URL) {
        guard url.isFileURL else { return nil }
        let directory = url.withUnsafeFileSystemRepresentation { path in
            path.map { open($0, O_RDONLY | O_DIRECTORY | O_CLOEXEC) } ?? -1
        }
        guard directory >= 0 else { return nil }
        self.directory = directory
    }

    deinit {
        close(directory)
    }

    /// Whether the package has neither a file nor a directory nor a link at `path`, nor a link above it.
    func hasNothing(at path: String) -> Bool {
        var status = stat()
        return fstatat(directory, path, &status, AT_SYMLINK_NOFOLLOW_ANY) != 0 && [ENOENT, ENOTDIR].contains(errno)
    }

    /// Opens a regular file of the package. No segment is empty or a dot segment, or holds a slash or NUL.
    func file(_ segments: [String]) throws(Failure) -> FileHandle {
        // O_NONBLOCK, because opening a FIFO would otherwise wait for a writer.
        let flags = O_RDONLY | O_NOFOLLOW_ANY | O_NONBLOCK | O_CLOEXEC
        let descriptor = openat(directory, segments.joined(separator: "/"), flags)
        guard descriptor >= 0 else { throw errno == EMFILE || errno == ENFILE ? .noDescriptorLeft : .notAFile }
        let file = FileHandle(fileDescriptor: descriptor, closeOnDealloc: true)
        var status = stat()
        guard fstat(descriptor, &status) == 0, status.st_mode & S_IFMT == S_IFREG else { throw .notAFile }
        return file
    }
}
