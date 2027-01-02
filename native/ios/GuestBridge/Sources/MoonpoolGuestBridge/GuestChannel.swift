import Foundation
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import WebKit

/// The host side of one Portal as its `GuestChannel` uses it. No call may block.
@MainActor
public protocol GuestHost: AnyObject {
    /// Ends the current document and admits the next one. Returns its generation,
    /// or nil if this host side has ended.
    func admitDocument() -> String?

    /// Ends the current document without a successor.
    func endDocument()

    /// Takes one text that the document admitted as `documentGeneration` sent. Returns false if it drops the text for
    /// good. Otherwise `taken` runs once, when nothing of the text is left here: the kernel has read it, or its document
    /// has ended.
    func deliver(_ text: NSString, from documentGeneration: String, taken: @escaping @MainActor () -> Void) -> Bool

    /// Tells this document that its Portal is hidden, unless it has heard that last, and then runs `told` once.
    func tellHidden(_ documentGeneration: String, told: @escaping @MainActor () -> Void)

    /// Ends this host side for good.
    func retire()
}

/// What WebKit reports of one message (SPEC §9.1).
public struct GuestMessage {
    public var body: Any
    public var webView: WKWebView?

    /// The origin of the document that is in the sender's frame by now. WebKit in iOS
    /// 26.4 refuses a sender of another origin itself, earlier versions do not (ADR 0044).
    /// A port of 0 is none.
    public var scheme: String
    public var host: String
    public var port: Int
    public var isMainFrame: Bool

    @MainActor
    public init(_ message: WKScriptMessage) {
        let frame = message.frameInfo
        body = message.body
        webView = message.webView
        scheme = frame.securityOrigin.protocol
        host = frame.securityOrigin.host
        port = frame.securityOrigin.port
        isMainFrame = frame.isMainFrame
    }
}

/// One Portal's authenticated channel to its guest documents (SPEC §3.1, §5.2
/// and §9.1). `BridgedPortals` creates it; a test may give it its own `GuestHost`.
///
/// WebKit does not say which document sent a message, and the last texts of a
/// replaced document can arrive after the next one has started, if WebKit gave
/// that one another process. But the answer to a message reaches only the document
/// that sent it. So the answer to a document's start text gives it a key of its
/// own, and every later message has to begin with the key of the document that is
/// admitted. Host text leaves only as the answer to that document's request for
/// it, never as a script.
@MainActor
public final class GuestChannel: NSObject, PortalBridge, WKScriptMessageHandlerWithReply {
    /// Answers one message, at most once: with a value, or with why it is refused.
    public typealias Answer = @MainActor @Sendable (Any?, String?) -> Void

    /// What became of each message. Counted for verification, without its text.
    public enum Outcome: String, Sendable {
        /// A document's start text gave it a generation and a key.
        case admitted = "ADMITTED"
        case delivered = "DELIVERED"

        /// The admitted document asked for the next host texts.
        case asked = "ASKED"

        // SPEC §9.1, in the order they are checked.
        case portalEnded = "PORTAL_ENDED"
        case otherWebView = "OTHER_WEB_VIEW"
        case otherOrigin = "OTHER_ORIGIN"
        case subframe = "SUBFRAME"
        case notPlainText = "NOT_PLAIN_TEXT"

        /// Longer than any text may be (SPEC §4.8.1).
        case tooLong = "TOO_LONG"

        /// Not from the admitted document.
        case unknownSender = "UNKNOWN_SENDER"

        /// A start text without a new package document that WebKit has reported.
        case unexpectedStart = "UNEXPECTED_START"
        case hostEnded = "HOST_ENDED"

        /// Host text for the admitted document, and host text whose document had ended.
        case sent = "SENT"
        case stale = "STALE"
    }

    private struct Document {
        let generation: String

        /// Nobody but this document has been told. It opens nothing except this
        /// channel, and only as long as the document is the admitted one.
        let key = UUID().uuidString

        /// Host texts that the document has not asked for yet, and what to run once it has them.
        var waiting: [(text: String, gone: @Sendable () -> Void)] = []

        /// The document's open request for host texts.
        var request: Answer?

        /// What the host does once the document has taken all of `waiting`, or once it has ended.
        var afterwards: [Action] = []
    }

    /// Runs once: when it is told to, or on its own after a second.
    @MainActor
    private final class Action {
        /// A page that is too busy to take its texts does not keep its host waiting for longer.
        private static let patience = Duration.seconds(1)
        private var body: ((_ isCurrent: Bool) -> Void)?

        init(_ body: @escaping (_ isCurrent: Bool) -> Void) {
            self.body = body
            Task { [weak self] in
                try? await Task.sleep(for: Self.patience)
                self?.run(isCurrent: true)
            }
        }

        func run(isCurrent: Bool) {
            let body = body
            self.body = nil
            body?(isCurrent)
        }
    }

    // Agreed with guest-relay.js and guest-adapter.js.
    private static let name = "moonpool"
    private static let started = "moonpool:document-started"

    /// The longest text behind its key, a UUID.
    private static let longestBody = PortalHostRuntime.longestGuestText + 36

    /// SPEC §4.8.1: guest-relay.js has only some texts on their way at a time, and sends the next ones once earlier ones
    /// have their answer. So a text that found no room is answered this much later, or a page could fill the queue of the
    /// main thread.
    private static let delayForDropped = DispatchTimeInterval.seconds(1)

    /// Tells a page nothing about why.
    private static let refusal = "closed"

    private let host: any GuestHost
    private let scripts: GuestScripts
    private weak var portal: Portal?
    private weak var webView: WKWebView?
    private var document: Document?

    /// Whether the main document may still say that it started.
    private var isExpectingDocument = false

    public private(set) var counts: [Outcome: Int] = [:]

    public init(host: any GuestHost, scripts: GuestScripts) {
        self.host = host
        self.scripts = scripts
    }

    /// The admitted document's generation, or nil.
    public var generation: String? { document?.generation }

    public func install(_ portal: Portal, in webView: WKWebView) {
        precondition(self.portal == nil, "a channel serves one Portal")
        self.portal = portal
        self.webView = webView
        let controller = webView.configuration.userContentController
        // Not in the world of the page: WebKit makes objects of whatever a script gives to a handler, in
        // this process and before it asks, and only a script of this library gives it nothing but text.
        controller.addScriptMessageHandler(self, contentWorld: .portal, name: Self.name)
        for (source, world) in [(scripts.relay, WKContentWorld.portal), (scripts.page, .page)] {
            controller.addUserScript(
                WKUserScript(source: source, injectionTime: .atDocumentStart, forMainFrameOnly: true, in: world)
            )
        }
    }

    /// SPEC §5.2: whatever the new document is, the previous one has been replaced and ends.
    public func documentDidCommit(_ document: MainDocument) {
        endDocument()
        isExpectingDocument = document == .served || document == .restored
    }

    private func endDocument() {
        guard let ending = document else { return }
        document = nil
        host.endDocument()
        close(ending)
    }

    public func userContentController(
        _ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
        replyHandler: @escaping Answer
    ) {
        receive(GuestMessage(message), replyHandler)
    }

    /// Takes one message as WebKit reported it.
    public func receive(_ message: GuestMessage, _ answer: @escaping Answer) {
        let outcome = route(message, answer)
        count(outcome)
        switch outcome {
        case .admitted, .asked, .delivered: break
        default: answer(nil, Self.refusal)
        }
    }

    /// SPEC §9.1: every check uses what WebKit reports, before the text is looked at. Who sent
    /// one of the first three outcomes has its answer, now or later.
    private func route(_ message: GuestMessage, _ answer: @escaping Answer) -> Outcome {
        guard let portal, let webView, portal.isActive else { return .portalEnded }
        guard message.webView === webView else { return .otherWebView }
        guard message.scheme == "moonpool", message.host == portal.identity.id, message.port == 0 else {
            return .otherOrigin
        }
        guard message.isMainFrame else { return .subframe }
        guard let body = message.body as? NSString else { return .notPlainText }
        guard body.length <= Self.longestBody else { return .tooLong }
        if body.isEqual(to: Self.started) { return start(answer) }
        guard let document, let text = body.text(after: document.key) else { return .unknownSender }
        guard text.length > 0 else {
            self.document?.request = answer
            sendWaiting()
            return .asked
        }
        let taken: @MainActor () -> Void = { answer(nil, nil) }
        if !host.deliver(text, from: document.generation, taken: taken) {
            DispatchQueue.main.asyncAfter(deadline: .now() + Self.delayForDropped, execute: taken)
        }
        return .delivered
    }

    /// SPEC §9.2: admits one document for each that the loader has served. After any other start
    /// text the admitted document may be gone, and it ends as well.
    private func start(_ answer: Answer) -> Outcome {
        guard isExpectingDocument else {
            endDocument()
            return .unexpectedStart
        }
        isExpectingDocument = false
        guard let generation = host.admitDocument() else { return .hostEnded }
        let admitted = Document(generation: generation)
        document = admitted
        answer([generation, admitted.key], nil)
        return .admitted
    }

    /// Sends host text to the document admitted as `documentGeneration`, unless it has ended. `gone` runs once WebKit has
    /// the text, and never if the document ends first.
    public func send(_ text: String, to documentGeneration: String, gone: @escaping @Sendable () -> Void = {}) {
        guard document?.generation == documentGeneration else { return count(.stale) }
        document?.waiting.append((text, gone))
        sendWaiting()
    }

    private func sendWaiting() {
        guard let waiting = document?.waiting, !waiting.isEmpty, let request = document?.request else { return }
        document?.waiting = []
        document?.request = nil
        count(.sent, waiting.count)
        request(waiting.map(\.text), nil)
        for (_, gone) in waiting { gone() }
        goOn()
    }

    public func tellHidden(_ told: @escaping @MainActor () -> Void) {
        guard let generation else { return told() }
        host.tellHidden(generation) { [weak self] in
            if let self { afterTexts(for: generation) { _ in told() } } else { told() }
        }
    }

    /// SPEC §4.9: calls `action` once, when the document admitted as `documentGeneration` has
    /// taken every host text so far, because the end of the Portal would drop such a text. A
    /// page can be too busy to ask for it, so this waits a second at the most. If the
    /// document ends first, or has ended already, `action` hears of that instead.
    func afterTexts(for documentGeneration: String, _ action: @escaping @MainActor (_ isCurrent: Bool) -> Void) {
        guard document?.generation == documentGeneration else { return action(false) }
        document?.afterwards.append(Action(action))
        if document?.waiting.isEmpty == true { goOn() }
    }

    /// An action can end the document, and then the others hear of that.
    private func goOn() {
        while let action = document?.afterwards.first {
            document?.afterwards.removeFirst()
            action.run(isCurrent: true)
        }
    }

    public func retire() {
        let ending = document
        document = nil
        host.retire()
        ending.map(close)
        guard let controller = webView?.configuration.userContentController else { return }
        controller.removeAllUserScripts()
        controller.removeScriptMessageHandler(forName: Self.name, contentWorld: .portal)
    }

    /// SPEC §4.9: refusing its request is the local control that ends the client of
    /// this document and of no other. If none is open, the next one is refused.
    private func close(_ ending: Document) {
        count(.stale, ending.waiting.count)
        ending.request?(nil, Self.refusal)
        for action in ending.afterwards { action.run(isCurrent: false) }
    }

    private func count(_ outcome: Outcome, _ number: Int = 1) {
        if number > 0 { counts[outcome, default: 0] += number }
    }
}

private extension NSString {
    /// What follows `prefix`, or nil if this text does not begin with it. A Swift
    /// string would compare characters and replace an unpaired surrogate.
    func text(after prefix: String) -> NSString? {
        let count = prefix.utf16.count
        guard length >= count, compare(prefix, options: .literal, range: NSRange(location: 0, length: count)) == .orderedSame
        else { return nil }
        return CFStringCreateWithSubstring(nil, self, CFRange(location: count, length: length - count))
    }
}
