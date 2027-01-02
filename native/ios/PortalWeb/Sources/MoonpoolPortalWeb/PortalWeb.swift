import Foundation
import MoonpoolNativeHTTP
import WebKit

/// Trusted host registration: an exact app id, the directory holding its package, its remote images and its services.
public struct MiniAppRegistration: Sendable {
    public let id: String
    public let packageRoot: URL
    public let images: RemoteImageRegistration

    /// The HTTPS origins the app may reach with `http.request` (SPEC §8.6 and §8.7), such as
    /// `https://api.example.com`: lowercase, without a path and without the default port.
    public let services: [String]

    public init(
        id: String, packageRoot: URL, images: RemoteImageRegistration = RemoteImageRegistration(), services: [String] = []
    ) {
        self.id = id
        self.packageRoot = packageRoot
        self.images = images
        self.services = services
    }
}

/// A registered package that has passed `PortalWeb.inspect`. It holds no state of any
/// Portal, so several may open it.
public struct InspectedPackage: Sendable {
    public let identity: MiniAppIdentity

    /// The exact text of the package's `moonpool.json`.
    public let manifest: String

    /// The services of the registration.
    public let services: ServiceOrigins
    let entryURL: URL
    let loader: PackageLoader
}

/// Opens registered mini apps: checks the package, binds the app to its store,
/// passes the store gate and loads the entry in a new WebView (SPEC §8.2–§8.4).
///
/// The library writes no cookies. Host code must not reach an app's store itself,
/// or the gate can no longer account for every writer.
@MainActor
public final class PortalWeb {
    private let registry: PortalRegistry
    private let cookies: (any StoreCookies) -> any StoreCookies
    private let links: ExternalLinks?
    private let onRetire: (Portal, Refusal) -> Void

    /// - Parameters:
    ///   - cookies: may wrap the gate's operations on a store, for tests.
    ///   - links: opens the links that the user taps and that lead out of a mini app.
    ///     Without it they end the Portal.
    ///   - onRetire: hears of each Portal opened here that ended because its mini app
    ///     tried to leave its package, because its page's process ended, because an opening
    ///     of the same app, here or elsewhere, found its store unsafe, or because its own
    ///     host side failed. It may begin to open the app again right there. A mini app can end its
    ///     Portal whenever it likes, so limit how often. It also hears of `dataErased`, and of `evicted`:
    ///     opening that one right there would end the next hidden one.
    ///
    /// Each Portal keeps `links` and `onRetire`, so they must not hold a Portal or what
    /// owns one: a Portal that the host lets go of would live on.
    public init(
        registry: PortalRegistry = PortalRegistry(),
        cookies: @escaping (any StoreCookies) -> any StoreCookies = { $0 },
        links: ExternalLinks? = nil,
        onRetire: @escaping (Portal, Refusal) -> Void = { _, _ in }
    ) {
        self.registry = registry
        self.cookies = cookies
        self.links = links
        self.onRetire = onRetire
    }

    private static var isWarm = false

    /// Starts WebKit's processes, so that the first Portal opens a little sooner (ADR 0060). An empty view does that: it has no store
    /// of a mini app and no bridge, and it goes once it has loaded. Nothing needs this. Only the first call
    /// of a process does anything.
    public static func warmUp() {
        guard !isWarm else { return }
        isWarm = true
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        let empty = WKWebView(frame: .zero, configuration: configuration)
        empty.loadHTMLString("", baseURL: nil)
        Task {
            for _ in 0..<100 where empty.isLoading { try? await Task.sleep(for: .milliseconds(50)) }
        }
    }

    /// The native sessions of the mini apps that are opened here.
    public var sessions: NativeSessions { registry.sessions }

    /// `reserve`, `inspect` and then `open` without a bridge.
    public func open(
        _ registration: MiniAppRegistration, for account: HostAccount,
        handler: (PackageLoader) -> PortalSchemeHandler = { PortalSchemeHandler(loader: $0) }
    ) async throws(Refusal) -> Portal {
        let reservation = try reserve(registration, for: account)
        defer { reservation.close() }
        return try await open(inspect(registration), with: reservation, handler: handler)
    }

    /// Holds the app for `account`, so that neither another account nor an erasing can come between the first check of
    /// an opening and its page. Refused while a Portal of the app is open or being opened for another account.
    public func reserve(_ registration: MiniAppRegistration, for account: HostAccount) throws(Refusal) -> PortalReservation {
        guard let identity = MiniAppIdentity(registration.id) else { throw .invalidID }
        return try registry.reserve(identity, for: account)
    }

    /// Erases what the host app names, as `PortalRegistry.erase` does. Every Portal concerned ends at once.
    public func erase(_ erasing: Erasing, values: @escaping () async throws -> Void) async throws(Refusal) {
        try await registry.erase(erasing, values: values)
    }

    /// Goes on with what an earlier process should have erased and has not, or what has failed since.
    public func resumeErasings(values: @escaping (Erasing) async throws -> Void) { registry.resume(values: values) }

    /// Makes the checks of the package that `PortalWeb` itself makes. They need no store,
    /// so nothing is bound yet.
    public func inspect(_ registration: MiniAppRegistration) async throws(Refusal) -> InspectedPackage {
        guard let identity = MiniAppIdentity(registration.id) else { throw .invalidID }
        let loader = try PackageLoader(identity: identity, packageRoot: registration.packageRoot, images: registration.images)
        guard let services = ServiceOrigins(registration.services) else { throw .invalidServiceRegistration }
        let manifest = try await Self.manifest(of: loader)
        guard manifest.id == identity.id else { throw .manifestMismatch }
        guard manifest.targetsNativeProfile else { throw .protocolUnsupported }
        guard let entryURL = entryURL(identity, manifest.entrySegments) else { throw .entryUnrepresentable }
        // The package lacks its entry, or this route would already have been refused.
        guard !loader.isRemoteImage(entryURL.absoluteString) else { throw .imageRouteConflict }
        return InspectedPackage(
            identity: identity, manifest: manifest.text, services: services, entryURL: entryURL, loader: loader
        )
    }

    /// Each step must succeed before the next starts, and only the last loads
    /// guest content. A refusal therefore gives the host no Portal at all, and the
    /// bridge then never hears of one.
    ///
    /// An opening whose task is cancelled loads nothing. For a caller outside the main
    /// actor, the Portal can already have ended when this returns.
    ///
    /// - Parameters:
    ///   - reservation: for the same app. If its store holds data of another account, that is deleted first.
    ///   - bridge: connects the guest with its host. It serves this Portal only.
    ///   - handler: may make a subclass, to observe requests. It serves this Portal only,
    ///     and must neither keep the WebView that it is given nor use it to reach the
    ///     app's store.
    public func open(
        _ app: InspectedPackage,
        with reservation: PortalReservation,
        bridge: (any PortalBridge)? = nil,
        handler: (PackageLoader) -> PortalSchemeHandler = { PortalSchemeHandler(loader: $0) }
    ) async throws(Refusal) -> Portal {
        let identity = app.identity
        precondition(reservation.identity == identity, "a reservation of another app")
        let gate = reservation.gate
        return try await gate.admit { () async throws(Refusal) -> Portal in
            // While it waited for its turn.
            guard !Task.isCancelled else { throw .cancelled }
            let created = try await registry.prepare(reservation)

            // SPEC §8.2: the store is part of the configuration the view is created with.
            let configuration = WKWebViewConfiguration()
            configuration.websiteDataStore = WKWebsiteDataStore(forIdentifier: identity.storeID)
            let handler = handler(app.loader)
            configuration.setURLSchemeHandler(handler, forURLScheme: "moonpool")
            let webView = WKWebView(frame: .zero, configuration: configuration)
            let store = webView.configuration.websiteDataStore
            guard store.isPersistent, store.identifier == identity.storeID else { throw .storeNotApplied }

            if let refusal = await gate.refusal(cookies(WebKitCookies(store: store))) { throw refusal }
            guard !Task.isCancelled else { throw .cancelled }
            try reservation.check()
            let portal = Portal(
                app, account: reservation.account, created: created, webView: webView, handler: handler, bridge: bridge, links: links, onRetire: onRetire
            )
            OpenPortals.opened(portal)
            return portal
        }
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
