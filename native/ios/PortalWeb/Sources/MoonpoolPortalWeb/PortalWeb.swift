import Foundation
import WebKit

/// Trusted host registration: an exact app id and the directory holding its package.
public struct MiniAppRegistration: Sendable {
    public let id: String
    public let packageRoot: URL

    public init(id: String, packageRoot: URL) {
        self.id = id
        self.packageRoot = packageRoot
    }
}

/// One opened mini app. The host shows `webView` and closes the Portal when it is done.
@MainActor
public final class Portal {
    public let identity: MiniAppIdentity
    public let webView: WKWebView
    public let entryURL: URL

    /// Whether this opening made the app's binding and store.
    public let created: Bool

    private let handler: PortalSchemeHandler

    init(identity: MiniAppIdentity, webView: WKWebView, entryURL: URL, created: Bool, handler: PortalSchemeHandler) {
        self.identity = identity
        self.webView = webView
        self.entryURL = entryURL
        self.created = created
        self.handler = handler
    }

    /// Fails the page's unfinished requests and refuses later ones. The page itself
    /// ends when the host also releases the WebView. The app's store stays.
    public func close() {
        handler.end()
        webView.stopLoading()
    }
}

/// Opens registered mini apps: checks the package, binds the app to its store
/// and loads the entry in a new WebView (SPEC §8.2–§8.4).
@MainActor
public final class PortalWeb {
    private let registry: PortalRegistry

    public init(registry: PortalRegistry = PortalRegistry()) {
        self.registry = registry
    }

    /// Each step must succeed before the next starts, and only the last loads
    /// guest content. A refusal therefore gives the host no WebView at all.
    ///
    /// - Parameter handler: may make a subclass, to observe requests.
    public func open(
        _ registration: MiniAppRegistration,
        handler: (PackageLoader) -> PortalSchemeHandler = { PortalSchemeHandler(loader: $0) }
    ) async throws(Refusal) -> Portal {
        guard let identity = MiniAppIdentity(registration.id) else { throw .invalidID }
        guard let loader = PackageLoader(identity: identity, packageRoot: registration.packageRoot) else {
            throw .invalidPackageRoot
        }
        let manifest = try await Self.manifest(of: loader)
        guard manifest.id == identity.id else { throw .manifestMismatch }
        guard let entryURL = entryURL(identity, manifest.entrySegments) else { throw .entryUnrepresentable }

        let created = try await registry.bind(identity)

        // SPEC §8.2: the store is part of the configuration the view is created with.
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = WKWebsiteDataStore(forIdentifier: identity.storeID)
        let handler = handler(loader)
        configuration.setURLSchemeHandler(handler, forURLScheme: "moonpool")
        let webView = WKWebView(frame: .zero, configuration: configuration)
        let store = webView.configuration.websiteDataStore
        guard store.isPersistent, store.identifier == identity.storeID else { throw .storeNotApplied }

        webView.load(URLRequest(url: entryURL))
        return Portal(identity: identity, webView: webView, entryURL: entryURL, created: created, handler: handler)
    }

    /// Off the main actor, because the package decides how long this takes.
    @concurrent
    private static func manifest(of loader: PackageLoader) async throws(Refusal) -> PackageManifest {
        guard let data = loader.contents(of: "moonpool.json") else { throw .manifestUnreadable }
        do {
            return try PackageManifest(data)
        } catch {
            switch error {
            case .notUTF8: throw .manifestUnreadable
            case .invalid: throw .manifestInvalid
            case .unrepresentableEntry: throw .entryUnrepresentable
            }
        }
    }

    /// Escapes every byte outside RFC 3986's unreserved set, so no name can add a
    /// separator, a query or an escape. Nil if Foundation would change the text.
    private func entryURL(_ identity: MiniAppIdentity, _ segments: [String]) -> URL? {
        let unreserved = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~".utf8
        let path = segments.map { segment in
            segment.utf8.map { byte in
                unreserved.contains(byte) ? String(Unicode.Scalar(byte)) : String(format: "%%%02X", byte)
            }.joined()
        }
        let text = identity.origin + "/" + path.joined(separator: "/")
        guard let url = URL(string: text), PackageLoader.text(of: url) == text else { return nil }
        return url
    }
}
