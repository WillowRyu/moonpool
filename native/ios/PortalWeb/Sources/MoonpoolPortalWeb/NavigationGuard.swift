import Foundation
import WebKit

/// SPEC §9.2: the host's policy for links that lead out of a mini app. Without one, such a
/// link ends the Portal like every other way out.
///
/// The user tapped something in the Portal that leads to the URL, an `http` or `https`
/// address that a mini app chose. WebKit has already cancelled the navigation, and the Portal
/// still shows its document. Returns true once the address has been handed to the system
/// browser; false ends the Portal.
///
/// Hand it to a browser and to nothing else. `UIApplication.open` alone can open any app that
/// has claimed the address, and the mini app chooses what such a link says. Never load the URL
/// in a web view of the host, and never add anything private to it.
public typealias ExternalLinks = @MainActor (Portal, URL) async -> Bool

/// SPEC §9.2: keeps one Portal's WebView on documents of its own package, and ends the
/// Portal when its guest tries to leave. Tells the Portal's bridge of each new document.
///
/// WebKit asks this delegate before every navigation of the main frame that a page or the
/// host starts, whatever the scheme and the method, and before every new window. The
/// package's policy stops frames, embedded pages and forms that lead out of the app, and the
/// scheme handler hears of it (`PackageLoader.violationURL`). WebKit runs a `javascript:`
/// address without asking: `PortalBridge` has to know a document that no commit announced.
@MainActor
final class NavigationGuard: NSObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    /// Page code can neither reach this world nor take its listeners away.
    private static let world = WKContentWorld.world(name: "moonpool.guard")
    private static let tapped = "tapped"

    /// Tells of whatever lets a page open something: a finger or a button that was lifted, and a
    /// click without either, as from a keyboard or VoiceOver. A page cannot make up a trusted event.
    private static let watchTaps = """
        for (const name of ['pointerup', 'click']) {
          addEventListener(name, (event) => {
            if (event.isTrusted && (name === 'pointerup' || event.detail === 0)) {
              webkit.messageHandlers.\(tapped).postMessage(null);
            }
          }, true);
        }
        """

    /// How long a tap is good for, as in WebKit itself.
    private static let tapLasts = Duration.seconds(5)

    private weak var portal: Portal?
    private let loader: PackageLoader
    private let handler: PortalSchemeHandler
    private let bridge: (any PortalBridge)?
    private let links: ExternalLinks?

    /// The user's last tap in the document that is there, unless it has been used.
    private var tap: ContinuousClock.Instant?

    /// What the loader answered for the main document that WebKit is loading. Nil if it was not asked.
    private var answer: MainDocument?

    init(
        _ portal: Portal, loader: PackageLoader, handler: PortalSchemeHandler, bridge: (any PortalBridge)?,
        links: ExternalLinks?
    ) {
        self.portal = portal
        self.loader = loader
        self.handler = handler
        self.bridge = bridge
        self.links = links
    }

    /// Before `webView` loads anything. It keeps neither of its delegates.
    func install(in webView: WKWebView) {
        webView.navigationDelegate = self
        webView.uiDelegate = self
        // A long press on a link would show its page in a Safari view of the host app, and offer
        // to open it or to copy and share its address.
        webView.allowsLinkPreview = false
        guard links != nil else { return }
        let controller = webView.configuration.userContentController
        controller.add(self, contentWorld: Self.world, name: Self.tapped)
        controller.addUserScript(
            WKUserScript(source: Self.watchTaps, injectionTime: .atDocumentStart, forMainFrameOnly: false, in: Self.world)
        )
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        tap = .now
    }

    private func serves(_ url: URL?) -> Bool { url.flatMap(PackageLoader.text(of:)).map(loader.serves) ?? false }

    func webView(
        _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
        decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void
    ) {
        let isInFrame = action.targetFrame.map { !$0.isMainFrame } ?? false
        if serves(action.request.url) || isInFrame && isInherited(action.request.url) {
            if !isInFrame { answer = nil }
            return decisionHandler(.allow)
        }
        // WebKit has its answer before the Portal lets go of the WebView.
        decisionHandler(.cancel)
        leaves(by: action)
    }

    /// SPEC §8.4: a frame may hold an empty document or one from `srcdoc`. Both keep the app's policy.
    private func isInherited(_ url: URL?) -> Bool {
        let address = url?.absoluteString.prefix { $0 != "?" && $0 != "#" }
        return address == "about:blank" || address == "about:srcdoc"
    }

    /// A new window would be a navigation of this one, as on Android.
    func webView(
        _ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for action: WKNavigationAction,
        windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
        if serves(action.request.url) { webView.load(action.request) } else { leaves(by: action) }
        return nil
    }

    /// WebKit loads nothing for `action`.
    private func leaves(by action: WKNavigationAction) {
        guard let portal, portal.isActive else { return }
        guard let links, let url = externalLink(action), takeTap() else { return portal.fail(.navigationForbidden) }
        Task {
            guard portal.isActive else { return }
            if await !links(portal, url) { portal.fail(.navigationForbidden) }
        }
    }

    /// The address if `action` is a link of the main frame that a browser can open.
    private func externalLink(_ action: WKNavigationAction) -> URL? {
        guard let url = action.request.url, ["http", "https"].contains(url.scheme?.lowercased()),
              url.host()?.isEmpty == false,
              // `https://bank.example@other.example/` would look like another address than it is.
              url.user() == nil, url.password() == nil,
              action.targetFrame?.isMainFrame ?? true,
              [.linkActivated, .other].contains(action.navigationType) else { return nil }
        return url
    }

    private func takeTap() -> Bool {
        defer { tap = nil }
        return tap.map { $0.duration(to: .now) < Self.tapLasts } ?? false
    }

    func webView(
        _ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
        decisionHandler: @escaping @MainActor (WKNavigationResponsePolicy) -> Void
    ) {
        if response.isForMainFrame { answer = handler.hasServed(response.response) ? .served : .failure }
        decisionHandler(.allow)
    }

    /// WebKit reports a new main document before it passes on anything that the document
    /// sends from the same process.
    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        // It cannot be another one, and if it is, nothing may rely on this guard.
        guard serves(webView.url) else {
            portal?.fail(.navigationForbidden)
            return
        }
        tap = nil
        // The page cache gives a document back without a question to the loader.
        bridge?.documentDidCommit(answer ?? .restored)
        answer = nil
    }
}
