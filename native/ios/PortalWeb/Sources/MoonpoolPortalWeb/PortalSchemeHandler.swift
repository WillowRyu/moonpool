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

    /// What the requests that have not ended may hold here, in bytes. WebKit keeps the address and the header fields of each in
    /// the host app's process. The page chooses them, and a page that reads nothing holds up all of its requests.
    private static let room = 16 << 20

    /// Images have places of their own, so a slow server does not hold up the package.
    private enum Kind {
        case file, image
    }

    private final class Request {
        let task: any WKURLSchemeTask
        let url: String
        let kind: Kind

        /// About what it holds here: 3 KB for a plain one, and its address four times.
        let size: Int

        /// Whether the page stops until it has the answer, as with an `XMLHttpRequest` that is not asynchronous. WebKit
        /// gives such a request ten seconds and no other one, and says nothing else of it.
        let stopsPage: Bool

        /// What answers it, unless it still waits for its place.
        var work: Task<Void, Never>?

        init(_ task: any WKURLSchemeTask, url: String, kind: Kind) {
            self.task = task
            self.url = url
            self.kind = kind
            let fields = task.request.allHTTPHeaderFields ?? [:]
            size = 4096 + 4 * url.utf8.count + fields.reduce(0) { $0 + $1.key.utf16.count + $1.value.utf16.count }
            stopsPage = task.request.timeoutInterval == 10
        }
    }

    private let loader: PackageLoader
    private let transit = Transit()
    private var onViolation: (() -> Void)?
    private var waiting: [Kind: [Request]] = [.file: [], .image: []]

    /// Those that have not ended, also the waiting ones.
    private var requests: [ObjectIdentifier: Request] = [:]

    /// The size of all of them.
    private var held = 0

    /// Also counts stopped requests until their work has ended.
    private var busy: [Kind: Int] = [:]
    private var isEnded = false

    /// The last main document that the loader had no file for. A frame or a request with the
    /// main document's own URL counts as well, so a page can make this deny it a file that
    /// it has. The other way round it cannot.
    private var failure: URL?

    public init(loader: PackageLoader) {
        self.loader = loader
        super.init()
    }

    /// Before `webView` loads anything. SPEC §9.2: `onViolation` ends the Portal that this handler serves from now on.
    func serve(_ webView: WKWebView, onViolation: @escaping () -> Void) {
        precondition(self.onViolation == nil, "a handler serves one Portal")
        self.onViolation = onViolation
        transit.install(in: webView)
    }

    /// Whether the loader had a file for the main document that WebKit asks about. WebKit
    /// itself keeps the status of an answer only for HTTP.
    func hasServed(_ response: URLResponse) -> Bool { response.url != failure }

    open func webView(_ webView: WKWebView, start urlSchemeTask: any WKURLSchemeTask) {
        // Text that cannot be read is no registered origin, so the loader refuses it.
        let url = urlSchemeTask.request.url.flatMap(PackageLoader.text(of:)) ?? ""
        if url == loader.violationURL, urlSchemeTask.request.httpMethod == "POST" { onViolation?() }
        guard !isEnded else { return urlSchemeTask.didFailWithError(URLError(.cancelled)) }
        let request = Request(urlSchemeTask, url: url, kind: loader.isRemoteImage(url) ? .image : .file)
        guard held + request.size <= Self.room, request.kind == .file || waiting[request.kind]!.count < Self.waitingImages else {
            return urlSchemeTask.didFailWithError(URLError(.resourceUnavailable))
        }
        requests[ObjectIdentifier(urlSchemeTask)] = request
        held += request.size
        // Those that could have a body would keep it here while they wait, and the loader refuses them without a file. And a
        // page that has stopped for one takes nothing of the others, so these would keep their places for ever.
        guard ["GET", "HEAD"].contains(urlSchemeTask.request.httpMethod), !request.stopsPage else {
            request.work = Task { await answer(request) }
            return
        }
        waiting[request.kind]!.append(request)
        answerNext(request.kind)
    }

    /// Answers the requests of one kind that have waited longest, as far as the limit allows.
    private func answerNext(_ kind: Kind) {
        while busy[kind, default: 0] < Self.limit, !waiting[kind]!.isEmpty {
            let request = waiting[kind]!.removeFirst()
            busy[kind, default: 0] += 1
            request.work = Task {
                await answer(request)
                busy[kind, default: 0] -= 1
                answerNext(kind)
            }
        }
    }

    private func answer(_ request: Request) async {
        let error = await send(request)
        // A stop and the Portal's end have already removed the request.
        guard !Task.isCancelled else { return }
        _ = remove(request.task)
        if let error { request.task.didFailWithError(error) } else { request.task.didFinish() }
    }

    /// Returns nil if WebKit has stopped the task or the Portal has ended.
    private func remove(_ task: any WKURLSchemeTask) -> Request? {
        guard let request = requests.removeValue(forKey: ObjectIdentifier(task)) else { return nil }
        held -= request.size
        return request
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
                guard await transit.pass(chunk, to: task, atOnce: request.stopsPage) else { return nil }
            }
        } catch {
            // Not the error itself: it can name a path of the host app.
            return URLError(.resourceUnavailable)
        }
        return nil
    }

    open func webView(_ webView: WKWebView, stop urlSchemeTask: any WKURLSchemeTask) {
        guard let request = remove(urlSchemeTask) else { return }
        guard let work = request.work else { return waiting[request.kind]!.removeAll { $0 === request } }
        work.cancel()
        // It may still wait for room, and would keep its place until then. The page that comes next needs that.
        transit.goOn()
    }

    /// Fails each unfinished request once and every later one at its start. The Portal
    /// calls this before it lets go of the WebView, because WebKit does not stop the
    /// tasks of a WebView that is released.
    func end(in webView: WKWebView) {
        isEnded = true
        let unfinished = requests.values
        requests = [:]
        waiting = [.file: [], .image: []]
        for request in unfinished { request.work?.cancel() }
        for request in unfinished { request.task.didFailWithError(URLError(.cancelled)) }
        transit.end(in: webView)
    }
}
