import WebKit

/// The platform `StoreDirectory`: WebKit's identified website data stores.
@MainActor
public struct WebKitStores: StoreDirectory {
    private static var isStarted = false

    public init() {}

    /// SPEC §8.2.1: listing the stores as a process's first WebKit operation
    /// crashes on the measured iOS 26.4.1. The verified order creates a WebView
    /// first, which keeps nothing and never loads anything.
    public func identifiers() async throws -> Set<UUID> {
        var starter: WKWebView?
        if !Self.isStarted {
            Self.isStarted = true
            let configuration = WKWebViewConfiguration()
            configuration.websiteDataStore = .nonPersistent()
            starter = WKWebView(frame: .zero, configuration: configuration)
        }
        var identifiers = await WKWebsiteDataStore.allDataStoreIdentifiers
        withExtendedLifetime(starter) {}
        if identifiers.isEmpty {
            // WebKit also answers so if it cannot read its directory, for example because the process has too many files open.
            // Then it cannot remove a store either, not even one that never was.
            try await WKWebsiteDataStore.remove(forIdentifier: UUID())
            identifiers = await WKWebsiteDataStore.allDataStoreIdentifiers
        }
        return Set(identifiers)
    }

    /// WebKit creates the store in its own time: it was listed within 80 ms in
    /// every measured trial. A store that does not appear in two seconds is not used.
    public func create(_ id: UUID) async -> Bool {
        _ = WKWebsiteDataStore(forIdentifier: id)
        for _ in 0..<100 {
            if (try? await identifiers())?.contains(id) == true { return true }
            try? await Task.sleep(for: .milliseconds(20))
        }
        return false
    }

    /// WebKit refuses while anybody uses the store, which a page that hangs can do for long. Then it deletes the files while it
    /// can still be busy with the last page, whose work brings some back. So the store counts as gone only if
    /// half a second later it is not listed again (ADR 0056). This goes on until then, because nobody else would.
    public func remove(_ id: UUID) async {
        while await mayExist(id) {
            var pause = Duration.milliseconds(20)
            // This also succeeds if nothing is there.
            while (try? await WKWebsiteDataStore.remove(forIdentifier: id)) == nil {
                try? await Task.sleep(for: pause)
                pause = min(pause * 2, .seconds(1))
            }
            // In short steps, because time that a suspended app spends must not count.
            for _ in 0..<10 { try? await Task.sleep(for: .milliseconds(50)) }
        }
    }

    private func mayExist(_ id: UUID) async -> Bool { (try? await identifiers())?.contains(id) != false }
}
