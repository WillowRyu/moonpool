import UIKit
import WebKit

/// Where a Portal's new main document comes from. Each has a URL at the app's origin.
public enum MainDocument: Sendable {
    /// The package loader has just served it.
    case served

    /// The page cache gave it back, with its window and its scripts.
    case restored

    /// The loader had nothing to serve.
    case failure

    /// A script made it from a `javascript:` address, or the page cache may have given back
    /// one like that. WebKit does not tell the two kinds of restored documents apart.
    case made
}

extension WKContentWorld {
    /// The script world of the library. A page's own scripts reach neither its variables nor its message
    /// handlers, so every handler of a Portal belongs here or in `taps`. WebKit runs the scripts of one
    /// world in the order in which they were added, but the worlds in any order.
    ///
    /// A script of this world must be strict, and must not leave a promise that can be rejected. Either would
    /// show a page an object of this world, and with it the way in (ADR 0058).
    @MainActor public static let portal = world(name: "moonpool.portal")

    /// What tells of the user's taps stays out of reach even of a page that has found a way into the other world.
    @MainActor static let taps = world(name: "moonpool.taps")
}

/// The channel between one Portal's guest and its host (SPEC §3.1 and §9.1).
@MainActor
public protocol PortalBridge: AnyObject, Sendable {
    /// Prepares the Portal's WebView, which has its store and has loaded nothing.
    /// The bridge must keep neither of the two alive.
    func install(_ portal: Portal, in webView: WKWebView)

    /// The main document is another one now. It is heard only after this. Only one that
    /// the loader served, now or before, may have a bridge (SPEC §9.2).
    func documentDidCommit(_ document: MainDocument)

    /// SPEC §4.9: the Portal, which is hidden, is going to end to make room. Tells its document that it is hidden, unless
    /// that knows or has not initialized, and then calls `told`. The Portal does not wait long for it.
    func tellHidden(_ told: @escaping @MainActor () -> Void)

    /// Ends the bridge for good. The Portal is already inactive and still has its WebView.
    func retire()
}

/// One opened mini app, shown like any other view.
///
/// WebKit has no public call that ends a page. The Portal therefore keeps the
/// WebView to itself: once it lets go, the page is off the screen and cannot reach
/// the host app any more, and WebKit ends it. A page whose script does not return
/// can go on for another second, and on some versions of iOS until the host app
/// ends (docs/ios-ended-page-verification.md).
/// The Portal lets go with `close()`, when its mini app tries to leave its package (SPEC
/// §9.2), when the process of its page ends, when an opening of the same app finds the app's
/// store unsafe, when the Portal's host side fails, when it is hidden and has to make room
/// (`OpenPortals`), or when the host releases the Portal. An ended Portal is empty.
/// Nothing else may keep the WebView, or the page may be able to live on.
///
/// `Sendable` is explicit because other modules do not see the implied conformance.
@MainActor
public final class Portal: UIView, Sendable {
    public let identity: MiniAppIdentity
    public let account: HostAccount
    public let entryURL: URL

    /// Whether this opening made the app's store.
    public let created: Bool

    /// An ended Portal never becomes active again.
    public private(set) var isActive = true

    /// What the `PortalWeb` that opened this Portal was given.
    let onRetire: (Portal, Refusal) -> Void

    private struct Page {
        let webView: WKWebView
        let handler: PortalSchemeHandler
        let bridge: (any PortalBridge)?
        let navigationGuard: NavigationGuard

        /// Fails the page's unfinished requests and refuses later ones. In case
        /// something else still holds the WebView, a blank document replaces the
        /// page. A page that calls `window.stop()` all the time can prevent that,
        /// but not its release. Until then its guard stays. A lost page needs none of
        /// that, and the blank document would start another process.
        @MainActor
        func cleanUp() {
            handler.end(in: webView)
            navigationGuard.end(in: webView)
            if !navigationGuard.hasLostPage { webView.loadHTMLString("", baseURL: nil) }
            webView.removeFromSuperview()
            let store = webView.configuration.websiteDataStore
            if let id = store.identifier { StoreGate.of(id).pageEnds(store) }
        }
    }

    /// Nil once the Portal has ended.
    private var page: Page?

    /// Shows the entry in `webView`, whose store has passed the gate.
    init(
        _ app: InspectedPackage, account: HostAccount, created: Bool, webView: WKWebView, handler: PortalSchemeHandler,
        bridge: (any PortalBridge)?, links: ExternalLinks?, onRetire: @escaping (Portal, Refusal) -> Void
    ) {
        identity = app.identity
        self.account = account
        entryURL = app.entryURL
        self.created = created
        self.onRetire = onRetire
        super.init(frame: .zero)
        let navigationGuard = NavigationGuard(self, loader: app.loader, handler: handler, bridge: bridge, links: links)
        page = Page(webView: webView, handler: handler, bridge: bridge, navigationGuard: navigationGuard)
        webView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        addSubview(webView)
        handler.serve(webView) { [weak self] in self?.fail(.navigationForbidden) }
        // Its script runs before the bridge's.
        navigationGuard.install(in: webView)
        bridge?.install(self, in: webView)
        webView.load(URLRequest(url: entryURL))
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("PortalWeb opens Portals") }

    /// The host may release a Portal without closing it.
    deinit {
        guard let page else { return }
        Task { @MainActor in
            page.bridge?.retire()
            page.cleanUp()
        }
    }

    /// Whether anybody can see this Portal. It counts as shown until the host says otherwise. A hidden page goes on and keeps its
    /// calls, and WebKit slows it down once its view is off the screen. A hidden Portal can end to make room
    /// (`OpenPortals`), and that not before this call has returned. Does nothing to an ended Portal.
    public func setShown(_ shown: Bool) {
        if isActive { OpenPortals.shown(self, shown) }
    }

    /// Calls `told`, but perhaps never.
    func tellHidden(_ told: @escaping @MainActor () -> Void) {
        if let bridge = page?.bridge { bridge.tellHidden(told) } else { told() }
    }

    /// Ends the page and keeps the app's store. Does nothing to an ended Portal.
    public func close() { Self.end([self]) }

    /// Ends this Portal alone, because its guest tried to leave, its page is lost or something
    /// that only it depends on has failed, and tells its host. Does nothing to an ended Portal.
    public func fail(_ refusal: Refusal) { Self.end([self], refusal) }

    /// Ends those Portals that have not ended yet. SPEC §8.2.2 and §4.9: every one is
    /// inactive before the first bridge ends, and every bridge has ended before the
    /// first page is cleaned up. An ended Portal keeps no part of its page, not even
    /// the package's directory. The hosts hear of a refusal last, so that nothing they
    /// do can keep a page running.
    static func end(_ portals: [Portal], _ refusal: Refusal? = nil) {
        let ending = portals.filter(\.isActive)
        for portal in ending {
            portal.isActive = false
            OpenPortals.ended(portal)
        }
        for portal in ending { portal.page?.bridge?.retire() }
        for portal in ending {
            portal.page?.cleanUp()
            portal.page = nil
        }
        guard let refusal else { return }
        for portal in ending { portal.onRetire(portal, refusal) }
    }
}
