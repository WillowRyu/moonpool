import UIKit
import WebKit

/// The channel between one Portal's guest and its host (SPEC §3.1 and §9.1).
@MainActor
public protocol PortalBridge: AnyObject, Sendable {
    /// Prepares the Portal's WebView, which has its store and has loaded nothing.
    /// The bridge must keep neither of the two alive.
    func install(_ portal: Portal, in webView: WKWebView)

    /// The main document is another one now, and `url` is its URL: a new one, or one
    /// that the page cache gave back. A document that starts in the same process is
    /// heard only after this.
    func documentDidCommit(_ url: URL?)

    /// Ends the bridge for good. The Portal is already inactive and still has its WebView.
    func retire()
}

/// Tells the bridge of each new main document. WebKit reports one before it
/// passes on anything that the document sends from the same process.
@MainActor
private final class DocumentWatch: NSObject, WKNavigationDelegate {
    private let bridge: any PortalBridge

    init(_ bridge: any PortalBridge) { self.bridge = bridge }

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) { bridge.documentDidCommit(webView.url) }
}

/// One opened mini app, shown like any other view.
///
/// WebKit has no public call that ends a page. The Portal therefore keeps the
/// WebView to itself: once it lets go, the page is off the screen and cannot reach
/// the host app any more, and WebKit ends it. A page whose script does not return
/// can go on for another second, and on some versions of iOS until the host app
/// ends (docs/ios-ended-page-verification.md).
/// The Portal lets go with `close()`, when an opening of the same app finds the app's
/// store unsafe, when the Portal's host side fails, or when the host releases the
/// Portal. An ended Portal is empty.
/// Nothing else may keep the WebView, or the page may be able to live on.
///
/// `Sendable` is explicit because other modules do not see the implied conformance.
@MainActor
public final class Portal: UIView, Sendable {
    public let identity: MiniAppIdentity
    public let entryURL: URL

    /// Whether this opening made the app's binding and store.
    public let created: Bool

    /// An ended Portal never becomes active again.
    public private(set) var isActive = true

    /// What the `PortalWeb` that opened this Portal was given.
    let onRetire: (Portal, Refusal) -> Void

    private struct Page {
        let webView: WKWebView
        let handler: PortalSchemeHandler
        let bridge: (any PortalBridge)?

        /// WebKit does not keep its delegate.
        let watch: DocumentWatch?

        /// Fails the page's unfinished requests and refuses later ones. In case
        /// something else still holds the WebView, a blank document replaces the
        /// page. A page that calls `window.stop()` all the time can prevent that,
        /// but not its release.
        @MainActor
        func cleanUp() {
            handler.end()
            webView.loadHTMLString("", baseURL: nil)
            webView.removeFromSuperview()
        }
    }

    /// Nil once the Portal has ended.
    private var page: Page?

    /// Shows the entry in `webView`, whose store has passed the gate.
    init(
        _ app: InspectedPackage, created: Bool, webView: WKWebView, handler: PortalSchemeHandler,
        bridge: (any PortalBridge)?, onRetire: @escaping (Portal, Refusal) -> Void
    ) {
        identity = app.identity
        entryURL = app.entryURL
        self.created = created
        let watch = bridge.map(DocumentWatch.init)
        page = Page(webView: webView, handler: handler, bridge: bridge, watch: watch)
        self.onRetire = onRetire
        super.init(frame: .zero)
        webView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        addSubview(webView)
        bridge?.install(self, in: webView)
        webView.navigationDelegate = watch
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

    /// Ends the page and keeps the app's store. Does nothing to an ended Portal.
    public func close() { Self.end([self]) }

    /// Ends this Portal alone, because something that only it depends on has
    /// failed, and tells its host. Does nothing to an ended Portal.
    public func fail(_ refusal: Refusal) { Self.end([self], refusal) }

    /// Ends those Portals that have not ended yet. SPEC §8.2.2 and §4.9: every one is
    /// inactive before the first bridge ends, and every bridge has ended before the
    /// first page is cleaned up. An ended Portal keeps no part of its page, not even
    /// the package's directory. The hosts hear of a refusal last, so that nothing they
    /// do can keep a page running.
    static func end(_ portals: [Portal], _ refusal: Refusal? = nil) {
        let ending = portals.filter(\.isActive)
        for portal in ending { portal.isActive = false }
        for portal in ending { portal.page?.bridge?.retire() }
        for portal in ending {
            portal.page?.cleanUp()
            portal.page = nil
        }
        guard let refusal else { return }
        for portal in ending { portal.onRetire(portal, refusal) }
    }
}
