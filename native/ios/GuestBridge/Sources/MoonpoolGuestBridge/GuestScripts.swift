import MoonpoolHostRuntime

/// IG01: what WebKit runs at the start of every main document. All parts are this
/// library's own resources and must match the digests compiled into it.
public struct GuestScripts: Sendable {
    /// Runs in the page itself: the shared client and what connects it to `relay`.
    let page: String

    /// Runs in the library's own script world, where the message handler is.
    let relay: String

    /// SwiftPM names a target's resource bundle `<package>_<target>.bundle`.
    private static let resourceBundle = "MoonpoolGuestBridge_MoonpoolGuestBridge.bundle"

    /// Returns nil when a part is missing or differs from its build.
    public static func load() -> GuestScripts? {
        guard
            let client = readPackagedScript("client.js", in: resourceBundle, sha256: ScriptDigests.clientBundle),
            let adapter = readPackagedScript("guest-adapter.js", in: resourceBundle, sha256: ScriptDigests.guestAdapter),
            let relay = readPackagedScript("guest-relay.js", in: resourceBundle, sha256: ScriptDigests.guestRelay)
        else {
            return nil
        }
        // One function around both keeps the bundle's variable off the page's window. It is strict, because
        // otherwise a function of the page could see through its `caller` what those in here hold.
        return GuestScripts(page: "(() => {\n'use strict';\n\(client)\n\(adapter)\n})();", relay: relay)
    }
}
