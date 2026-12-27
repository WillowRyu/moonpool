import Foundation
import MoonpoolNativeHTTP

/// A `RegistrationStore` in one JSON file of the host app's container.
///
/// WebKit does not exclude a store's folder from device backups, so the file is
/// not excluded either: a restored store without its record would be refused. A
/// file that cannot be read or decoded is an error, never an empty list.
@MainActor
public struct FileRegistrationStore: RegistrationStore {
    private struct Records: Codable {
        var bindings: [StoredBinding] = []
        var erasings: Set<Erasing> = []
    }

    private let file: URL

    public init(file: URL = .applicationSupportDirectory.appending(path: "Moonpool/portal-registrations.json")) {
        self.file = file
    }

    public func bindings() throws -> [StoredBinding] { try read().bindings }

    public func record(_ binding: StoredBinding) throws {
        try change { records in
            records.bindings.removeAll { $0.id == binding.id || $0.origin == binding.origin || $0.store == binding.store }
            records.bindings.append(binding)
        }
    }

    public func erasings() throws -> Set<Erasing> { try read().erasings }

    public func begin(_ erasing: Erasing) throws { try change { $0.erasings.insert(erasing) } }

    public func end(_ erasing: Erasing) throws { try change { $0.erasings.remove(erasing) } }

    private func read() throws -> Records {
        let data: Data
        do { data = try Data(contentsOf: file) } catch CocoaError.fileReadNoSuchFile { return Records() }
        return try JSONDecoder().decode(Records.self, from: data)
    }

    private func change<Ignored>(_ change: (inout Records) -> Ignored) throws {
        var records = try read()
        _ = change(&records)
        try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try DurableFile.replace(file, with: JSONEncoder().encode(records))
    }
}
