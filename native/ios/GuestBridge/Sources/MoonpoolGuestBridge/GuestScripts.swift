import MoonpoolHostRuntime

/// IG01: the script that WebKit runs at the start of every main document. Both
/// parts are this library's own resources and must match the digests compiled
/// into it.
public enum GuestScripts {
    /// SwiftPM names a target's resource bundle `<package>_<target>.bundle`.
    private static let resourceBundle = "MoonpoolGuestBridge_MoonpoolGuestBridge.bundle"

    /// Returns nil when either part is missing or differs from its build.
    public static func load() -> String? {
        guard
            let client = readPackagedScript("client.js", in: resourceBundle, sha256: ScriptDigests.clientBundle),
            let adapter = readPackagedScript("guest-adapter.js", in: resourceBundle, sha256: ScriptDigests.guestAdapter)
        else {
            return nil
        }
        // One function around both keeps the bundle's variable off the page's window.
        return "(() => {\n\(client)\n\(adapter)\n})();"
    }
}
