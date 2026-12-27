import WebKit

/// The platform `StoreDirectory`: WebKit's identified website data stores.
@MainActor
public struct WebKitStores: StoreDirectory {
    private static var isStarted = false

    public init() {}

    /// SPEC §8.2.1: listing the stores as a process's first WebKit operation
    /// crashes on the measured iOS 26.4.1. The verified order creates a WebView
    /// first, which keeps nothing and never loads anything.
    public func identifiers() async -> Set<UUID> {
        var starter: WKWebView?
        if !Self.isStarted {
            Self.isStarted = true
            let configuration = WKWebViewConfiguration()
            configuration.websiteDataStore = .nonPersistent()
            starter = WKWebView(frame: .zero, configuration: configuration)
        }
        let identifiers = await WKWebsiteDataStore.allDataStoreIdentifiers
        withExtendedLifetime(starter) {}
        return Set(identifiers)
    }

    /// WebKit creates the store in its own time: it was listed within 80 ms in
    /// every measured trial. A store that does not appear in two seconds is not used.
    public func create(_ id: UUID) async -> Bool {
        _ = WKWebsiteDataStore(forIdentifier: id)
        for _ in 0..<100 {
            if await identifiers().contains(id) { return true }
            try? await Task.sleep(for: .milliseconds(20))
        }
        return false
    }

    /// WebKit refuses while anybody uses the store, which a page that hangs can do for long. Then it deletes the files while it
    /// can still be busy with the last page, whose work brings some back. So the store counts as gone only if
    /// half a second later it is not listed again (ADR 0056). This goes on until then, because nobody else would.
    public func remove(_ id: UUID) async {
        guard await identifiers().contains(id) else { return }
        var pause = Duration.milliseconds(20)
        repeat {
            while (try? await WKWebsiteDataStore.remove(forIdentifier: id)) == nil, await identifiers().contains(id) {
                try? await Task.sleep(for: pause)
                pause = min(pause * 2, .seconds(1))
            }
            try? await Task.sleep(for: .milliseconds(500))
        } while await identifiers().contains(id)
    }
}
