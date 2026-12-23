import CryptoKit
import Foundation

/// I01: the two scripts a Portal runtime may evaluate. Both must match the
/// digests compiled into the library.
struct HostScripts: Sendable {
    let adapter: String
    let bundle: String

    /// SwiftPM names a target's resource bundle `<package>_<target>.bundle`.
    private static let resourceBundle = "MoonpoolHostRuntime_MoonpoolHostRuntime.bundle"

    /// Returns nil when either script is missing or differs from its build.
    static func load() -> HostScripts? {
        guard
            let adapter = readPackagedScript("host-adapter.js", in: resourceBundle, sha256: ScriptDigests.hostAdapter),
            let bundle = readPackagedScript("host.js", in: resourceBundle, sha256: ScriptDigests.hostBundle)
        else {
            return nil
        }
        return HostScripts(adapter: adapter, bundle: bundle)
    }
}

/// One script of a Moonpool library's resource bundle inside the app's own signed
/// bundle. Returns nil when it is missing, is not UTF-8 or differs from its build.
/// SwiftPM's generated `Bundle.module` is not used: it falls back to an absolute
/// build-machine path, and only the app bundle is trusted.
public func readPackagedScript(_ name: String, in resourceBundle: String, sha256: String) -> String? {
    let url = Bundle.main.bundleURL
        .appendingPathComponent(resourceBundle, isDirectory: true)
        .appendingPathComponent("moonpool", isDirectory: true)
        .appendingPathComponent(name)
    guard let data = try? Data(contentsOf: url), sha256Hex(data) == sha256 else { return nil }
    return String(data: data, encoding: .utf8)
}

func sha256Hex(_ data: Data) -> String {
    SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}
