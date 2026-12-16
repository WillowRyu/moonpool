import CryptoKit
import Foundation

/// I01: the two scripts a Portal runtime may evaluate. Both come from this
/// library's resource bundle inside the app's own signed bundle and must match
/// the digests compiled into the library.
struct HostScripts: Sendable {
    let adapter: String
    let bundle: String

    /// SwiftPM names a target's resource bundle `<package>_<target>.bundle`.
    private static let resourceBundle = "MoonpoolHostRuntime_MoonpoolHostRuntime.bundle"

    /// Returns nil when either script is missing, is not UTF-8 or differs from
    /// its build. SwiftPM's generated `Bundle.module` is not used: it falls back
    /// to an absolute build-machine path, and only the app bundle is trusted.
    static func load() -> HostScripts? {
        let directory = Bundle.main.bundleURL
            .appendingPathComponent(resourceBundle, isDirectory: true)
            .appendingPathComponent("moonpool", isDirectory: true)
        guard
            let adapter = read(directory.appendingPathComponent("host-adapter.js"), ScriptDigests.hostAdapter),
            let bundle = read(directory.appendingPathComponent("host.js"), ScriptDigests.hostBundle)
        else {
            return nil
        }
        return HostScripts(adapter: adapter, bundle: bundle)
    }

    private static func read(_ url: URL, _ expectedSHA256: String) -> String? {
        guard let data = try? Data(contentsOf: url), sha256Hex(data) == expectedSHA256 else {
            return nil
        }
        return String(data: data, encoding: .utf8)
    }
}

func sha256Hex(_ data: Data) -> String {
    SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}
