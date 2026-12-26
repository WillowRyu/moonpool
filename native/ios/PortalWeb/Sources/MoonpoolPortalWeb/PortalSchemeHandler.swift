import Foundation
import WebKit

/// Answers one Portal's `moonpool` requests from its package (SPEC §8.3) and with
/// its registered remote images (SPEC §8.5).
///
/// WebKit raises an exception for any call to a task it has stopped. Only the
/// loader's work leaves the main actor here, so the check directly before each
/// call holds for that call. Hosts may subclass this to observe requests; an
/// override must call `super` with the same task for its start and its stop.
@MainActor
open class PortalSchemeHandler: NSObject, WKURLSchemeHandler {
    /// How many requests of each kind are answered at once. Each has a file or a
    /// connection open, and a page could otherwise use up the file descriptors of
    /// the whole process.
    private static let limit = 16

    /// How many images may wait for that. Their servers decide how long, and a page that
    /// asked for tens of thousands stopped the main thread for seconds.
    private static let waitingImages = 1000

    /// Images have places of their own, so a slow server does not hold up the package.
    private enum Kind {
        case file, image
    }

    private struct Request {
        let task: any WKURLSchemeTask
        let url: String
        let kind: Kind
        var work: Task<Void, Never>?
    }

    private let loader: PackageLoader
    private var onViolation: (() -> Void)?
    private var waiting: [Request] = []
    private var running: [ObjectIdentifier: Request] = [:]

    /// Also counts stopped requests until their work has ended.
    private var busy: [Kind: Int] = [:]
    private var isEnded = false

    /// The last main document that the loader had no file for. A frame or a request with the
    /// main document's own URL counts as well, so a page can mislead this about its next
    /// document. It gains nothing: a document without a file holds no code.
    private var failure: URL?

    public init(loader: PackageLoader) {
        self.loader = loader
        super.init()
    }

    /// SPEC §9.2: `onViolation` ends the Portal that this handler serves from now on.
    func serve(onViolation: @escaping () -> Void) {
        precondition(self.onViolation == nil, "a handler serves one Portal")
        self.onViolation = onViolation
    }

    /// Whether the loader had a file for the main document that WebKit asks about. WebKit
    /// itself keeps the status of an answer only for HTTP.
    func hasServed(_ response: URLResponse) -> Bool { response.url != failure }

    open func webView(_ webView: WKWebView, start urlSchemeTask: any WKURLSchemeTask) {
        // Text that cannot be read is no registered origin, so the loader refuses it.
        let url = urlSchemeTask.request.url.flatMap(PackageLoader.text(of:)) ?? ""
        if url == loader.violationURL, urlSchemeTask.request.httpMethod == "POST" { onViolation?() }
        guard !isEnded else { return urlSchemeTask.didFailWithError(URLError(.cancelled)) }
        let kind = loader.isRemoteImage(url) ? Kind.image : .file
        guard kind == .file || waiting.count(where: { $0.kind == .image }) < Self.waitingImages else {
            return urlSchemeTask.didFailWithError(URLError(.resourceUnavailable))
        }
        waiting.append(Request(task: urlSchemeTask, url: url, kind: kind))
        answerNext(kind)
    }

    /// Answers the requests of one kind that have waited longest, as far as the limit allows.
    private func answerNext(_ kind: Kind) {
        while busy[kind, default: 0] < Self.limit, let next = waiting.firstIndex(where: { $0.kind == kind }) {
            var request = waiting.remove(at: next)
            busy[kind, default: 0] += 1
            request.work = Task { [request] in
                await answer(request)
                busy[kind, default: 0] -= 1
                answerNext(kind)
            }
            running[ObjectIdentifier(request.task)] = request
        }
    }

    private func answer(_ request: Request) async {
        let error = await send(request)
        // A stop and the Portal's end have already removed the request.
        guard !Task.isCancelled else { return }
        running[ObjectIdentifier(request.task)] = nil
        if let error { request.task.didFailWithError(error) } else { request.task.didFinish() }
    }

    /// Sends the loader's answer until the request is cancelled. Returns the error to end with, if any.
    private func send(_ request: Request) async -> URLError? {
        guard !Task.isCancelled else { return nil }
        let task = request.task
        let response = await loader.respond(method: task.request.httpMethod ?? "GET", url: request.url)
        guard let url = task.request.url, let head = HTTPURLResponse(
            url: url, statusCode: response.status, httpVersion: "HTTP/1.1", headerFields: response.headers
        ) else { return URLError(.badURL) }
        guard !Task.isCancelled else { return nil }
        if url == task.request.mainDocumentURL { failure = response.status == 200 ? nil : url }
        task.didReceive(head)
        guard let body = response.body else { return nil }
        do {
            for try await chunk in body {
                guard !Task.isCancelled else { return nil }
                task.didReceive(chunk)
            }
        } catch {
            // Not the error itself: it can name a path of the host app.
            return URLError(.resourceUnavailable)
        }
        return nil
    }

    open func webView(_ webView: WKWebView, stop urlSchemeTask: any WKURLSchemeTask) {
        waiting.removeAll { $0.task === urlSchemeTask }
        running.removeValue(forKey: ObjectIdentifier(urlSchemeTask))?.work?.cancel()
    }

    /// Fails each unfinished request once and every later one at its start. The Portal
    /// calls this before it lets go of the WebView, because WebKit does not stop the
    /// tasks of a WebView that is released.
    func end() {
        isEnded = true
        let requests = running.values + waiting
        running = [:]
        waiting = []
        for request in requests { request.work?.cancel() }
        for request in requests { request.task.didFailWithError(URLError(.cancelled)) }
    }
}
