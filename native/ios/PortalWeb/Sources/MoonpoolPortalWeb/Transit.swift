import WebKit

/// ADR 0062: how much of its files and images is on the way to the page of one Portal.
///
/// WebKit takes whatever it is given at once. It keeps that in the memory of the host app until the process of the page
/// gets to it, and does not say when that is. So at most `limit` bytes are on their way, and the next ones wait.
///
/// That process gets everything in order. In each main document a script of the library has a question open. The answer
/// says how much was passed on before it, and the next question brings that number back: so much has arrived. Running
/// a script from here would show the same, but WebKit takes that for a tap of the user, and a page could open a link with it.
@MainActor
final class Transit: NSObject, WKScriptMessageHandlerWithReply {
    private static let limit = 32 << 20
    private static let name = "arrived"

    /// `document.open` keeps the window, and WebKit then runs this again. A document in the page cache gets its answer
    /// when it comes back. Like every script of this world, this must be strict and must not leave a promise that can be
    /// rejected.
    private static let script = """
        (async () => {
          'use strict';
          const isAsking = Symbol.for('moonpool.isAsking');
          if (window[isAsking]) return;
          Object.defineProperty(window, isAsking, { value: true });
          let arrived = 0;
          try {
            while (true) arrived = await webkit.messageHandlers.\(name).postMessage(arrived);
          } catch {}
        })();
        """

    /// In bytes, since the Portal was opened.
    private var passed = 0
    private var arrived = 0

    /// What the last answer said.
    private var answered = 0

    /// Those of the document that is there and of some that were there before, which nobody answers in vain.
    private var questions: [@MainActor @Sendable (Any?, String?) -> Void] = []
    private var waiting: [CheckedContinuation<Void, Never>] = []

    func install(in webView: WKWebView) {
        let controller = webView.configuration.userContentController
        controller.addScriptMessageHandler(self, contentWorld: .portal, name: Self.name)
        controller.addUserScript(
            WKUserScript(source: Self.script, injectionTime: .atDocumentStart, forMainFrameOnly: true, in: .portal)
        )
    }

    /// Passes `chunk` on once there is room for it, or `atOnce` to a page that has stopped for it. Returns false if the
    /// task that waits for room was cancelled.
    func pass(_ chunk: Data, to task: any WKURLSchemeTask, atOnce: Bool) async -> Bool {
        // WebKit takes whole memory pages for all but the smallest ones.
        let size = (chunk.count + 16_383) & ~16_383
        while !atOnce, !Task.isCancelled, passed > arrived, passed + size - arrived > Self.limit {
            await withCheckedContinuation { continuation in
                waiting.append(continuation)
                answer()
            }
        }
        guard !Task.isCancelled else { return false }
        task.didReceive(chunk)
        passed += size
        // Early enough that a page which reads never has to wait.
        if passed - answered >= Self.limit / 4 { answer() }
        return true
    }

    func userContentController(
        _ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
        replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void
    ) {
        questions.append(replyHandler)
        arrived = max(arrived, message.body as? Int ?? 0)
        goOn()
        // A page can replace its document without an end, and every one leaves its question behind.
        if questions.count > 4 { answer() }
    }

    private func answer() {
        guard !questions.isEmpty else { return }
        let open = questions
        questions = []
        answered = passed
        for question in open { question(passed, nil) }
    }

    /// Those for which there is still no room wait again, unless their task was cancelled.
    func goOn() {
        let ready = waiting
        waiting = []
        for continuation in ready { continuation.resume() }
    }

    /// After the tasks that wait here have been cancelled.
    func end(in webView: WKWebView) {
        goOn()
        // WebKit can keep its message handlers for longer than the WebView.
        webView.configuration.userContentController.removeScriptMessageHandler(forName: Self.name, contentWorld: .portal)
    }
}
