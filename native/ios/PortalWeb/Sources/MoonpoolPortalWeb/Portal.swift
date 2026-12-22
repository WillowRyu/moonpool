import UIKit
import WebKit

/// One opened mini app, shown like any other view.
///
/// WebKit has no public call that ends a page. The Portal therefore keeps the
/// WebView to itself: once it lets go, the page is gone, whatever its scripts do.
/// That happens with `close()`, when an opening of the same app finds the app's
/// store unsafe, or when the host releases the Portal. An ended Portal is empty.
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

    /// Nil once the Portal has ended.
    private var page: (webView: WKWebView, handler: PortalSchemeHandler)?

    init(
        identity: MiniAppIdentity, entryURL: URL, created: Bool, webView: WKWebView, handler: PortalSchemeHandler,
        onRetire: @escaping (Portal, Refusal) -> Void
    ) {
        self.identity = identity
        self.entryURL = entryURL
        self.created = created
        self.page = (webView, handler)
        self.onRetire = onRetire
        super.init(frame: .zero)
        webView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        addSubview(webView)
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError("PortalWeb opens Portals") }

    /// The host may release a Portal without closing it.
    deinit {
        guard let page else { return }
        Task { @MainActor in Self.end(page) }
    }

    /// Ends the page and keeps the app's store. Does nothing to an ended Portal.
    public func close() {
        guard isActive else { return }
        invalidate()
        cleanUp()
    }

    func invalidate() { isActive = false }

    /// Lets go of the page. An ended Portal keeps no part of it, not even the package's directory.
    func cleanUp() {
        page.map(Self.end)
        page = nil
    }

    /// Fails the page's unfinished requests and refuses later ones. In case something
    /// else still holds the WebView, a blank document replaces the page. A page that
    /// calls `window.stop()` all the time can prevent that, but not its release.
    private static func end(_ page: (webView: WKWebView, handler: PortalSchemeHandler)) {
        page.handler.end()
        page.webView.loadHTMLString("", baseURL: nil)
        page.webView.removeFromSuperview()
    }
}
