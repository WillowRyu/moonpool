import Foundation
import WebKit

/// SPEC §9.2: the host's policy for links that lead out of a mini app. Without one, such a
/// link ends the Portal like every other way out.
///
/// The user tapped something in the Portal that leads to the URL, an `http` or `https`
/// address that a mini app chose. WebKit has already cancelled the navigation, and the Portal
/// still shows its document. Returns true once the address has been handed to the system
/// browser; false ends the Portal. The page can wait up to five seconds after the tap, so
/// look whether the Portal is still on screen. Letting go of the Portal does not end it before
/// this returns, so call `close()`.
///
/// Hand it to a browser and to nothing else. `UIApplication.open` alone can open any app that
/// has claimed the address, and the mini app chooses what such a link says. Never load the URL
/// in a web view of the host, and never add anything private to it.
public typealias ExternalLinks = @MainActor (Portal, URL) async -> Bool

/// SPEC §9.2: keeps one Portal's WebView on documents of its own package, and ends the
/// Portal when its guest tries to leave or its page is lost. Tells the Portal's bridge of each
/// new document.
///
/// WebKit asks this delegate before every navigation of the main frame that a page or the
/// host starts, whatever the scheme and the method, and before every new window. The
/// package's policy stops frames, embedded pages and forms that lead out of the app, and the
/// scheme handler hears of it (`PackageLoader.violationURL`). WebKit runs a `javascript:`
/// address without asking and without a word of the document that it makes. So each document
/// announces itself, before any page code runs in it.
///
/// WebKit also asks this delegate before a page gets the camera, the microphone or the motion
/// sensors. The answer is always no.
@MainActor
final class NavigationGuard: NSObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    private struct Message {
        let name: String
        let world: WKContentWorld
    }

    private static let shown = Message(name: "shown", world: .portal)
    private static let tapped = Message(name: "tapped", world: .taps)

    /// Runs first in every main document, because the bridge adds its script to the same world later.
    /// `document.open` keeps the window, and WebKit then runs its scripts again. An element's `id`
    /// can look like a property of the window, but never like a symbol.
    private static let announce = """
        (() => {
          'use strict';
          const isAnnounced = Symbol.for('moonpool.isAnnounced');
          if (window[isAnnounced]) return;
          Object.defineProperty(window, isAnnounced, { value: true });
          webkit.messageHandlers.\(shown.name).postMessage(null);
        })();
        """

    /// Tells of whatever lets a page open something: a finger or a button that was lifted, and a
    /// click, which also a keyboard or VoiceOver can cause. A page can make up a trusted click before
    /// iOS 26.5, because a label passes on the click of a script, but not that the user is active.
    private static let watchTaps = """
        (() => {
          'use strict';
          const tell = ({ isTrusted, type }) => {
            if (isTrusted && navigator.userActivation.isActive) webkit.messageHandlers.\(tapped.name).postMessage(type);
          };
          addEventListener('pointerup', tell, true);
          addEventListener('click', tell, true);
        })();
        """

    /// How long a tap is good for, and how long WebKit takes the user to be active after one.
    private static let tapLasts = Duration.seconds(5)

    private static var key = 0

    private weak var portal: Portal?
    private let loader: PackageLoader
    private let handler: PortalSchemeHandler
    private let bridge: (any PortalBridge)?
    private let links: ExternalLinks?

    /// The user's last tap in the document that is there, unless it has been used.
    private var tap: ContinuousClock.Instant?

    /// The last event in this document that told of one.
    private var lastEvent: ContinuousClock.Instant?

    /// What the loader answered for the main document that WebKit is loading. Nil if it was not asked.
    private var answer: MainDocument?

    /// The document that WebKit has loaded last has not announced itself yet.
    private var awaitsDocument = false

    /// The page cache may hold a document that a script made.
    private var hasMadeDocument = false

    /// The WebView has lost its page and the process that ran it.
    private(set) var hasLostPage = false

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

    /// Before `webView` loads anything. It does not keep its delegates by itself, and this one has
    /// to stay for as long as there is a page.
    func install(in webView: WKWebView) {
        objc_setAssociatedObject(webView, &Self.key, self, .OBJC_ASSOCIATION_RETAIN)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        // A long press on a link would show its page in a Safari view of the host app, and offer
        // to open it or to copy and share its address.
        webView.allowsLinkPreview = false
        let controller = webView.configuration.userContentController
        func run(_ script: String, _ message: Message, mainFrameOnly: Bool) {
            controller.add(self, contentWorld: message.world, name: message.name)
            controller.addUserScript(WKUserScript(
                source: script, injectionTime: .atDocumentStart, forMainFrameOnly: mainFrameOnly, in: message.world
            ))
        }
        run(Self.announce, Self.shown, mainFrameOnly: true)
        if links != nil { run(Self.watchTaps, Self.tapped, mainFrameOnly: false) }
    }

    /// WebKit can keep its message handlers for longer than the WebView.
    func end(in webView: WKWebView) {
        for message in [Self.shown, Self.tapped] {
            webView.configuration.userContentController.removeScriptMessageHandler(forName: message.name, contentWorld: message.world)
        }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        if message.name == Self.tapped.name {
            userDid(message.body as? String)
        } else if !message.frameInfo.isMainFrame {
            // Frames have the handler too, and none of them is a main document.
        } else if awaitsDocument {
            awaitsDocument = false
        } else {
            hasMadeDocument = true
            show(.made)
        }
    }

    /// The click after a finger was lifted is no second tap. Nor is one that a page made up
    /// while the user was still active because of a tap. Twice the time covers late messages.
    private func userDid(_ event: String?) {
        let isNew = lastEvent.map { $0.duration(to: .now) > Self.tapLasts * 2 } ?? true
        lastEvent = .now
        if event == "pointerup" || isNew { tap = .now }
    }

    private func show(_ document: MainDocument) {
        tap = nil
        lastEvent = nil
        bridge?.documentDidCommit(document)
    }

    private func serves(_ url: URL?) -> Bool { url.flatMap(PackageLoader.text(of:)).map(loader.serves) ?? false }

    func webView(
        _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
        decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void
    ) {
        let isInFrame = action.targetFrame.map { !$0.isMainFrame } ?? false
        // An ended Portal replaces its page with an empty document.
        let mayBeEmpty = isInFrame || portal?.isActive != true
        if serves(action.request.url) || mayBeEmpty && isInherited(action.request.url) { return decisionHandler(.allow) }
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

    /// SPEC has no scope for the camera, the microphone or the motion sensors. Without this method and
    /// the next, WebKit would ask the user in the name of the host app, for a mini app that was granted nothing.
    /// By WebKit's code, iOS asks its own question about the camera and the microphone before, unless it has the user's answer.
    func webView(
        _ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo,
        type: WKMediaCaptureType, decisionHandler: @escaping @MainActor (WKPermissionDecision) -> Void
    ) { decisionHandler(.deny) }

    func webView(
        _ webView: WKWebView, requestDeviceOrientationAndMotionPermissionFor origin: WKSecurityOrigin,
        initiatedByFrame frame: WKFrameInfo, decisionHandler: @escaping @MainActor (WKPermissionDecision) -> Void
    ) { decisionHandler(.deny) }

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

    /// From here on the load before this one cannot get an answer any more.
    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        answer = nil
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
        // The page cache gives a document back without a question to the loader, and its scripts
        // do not start again.
        awaitsDocument = answer != nil
        show(answer ?? (hasMadeDocument ? .made : .restored))
        answer = nil
    }

    /// SPEC §4.9 and §9.2: a lost page is not loaded again in the same Portal. Without this method
    /// WebKit would do that by itself, and leave the Portal empty when it happens once more. WebKit
    /// has already failed what the page had under way, and passes on nothing more of it.
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        hasLostPage = true
        portal?.fail(.rendererGone)
    }
}
