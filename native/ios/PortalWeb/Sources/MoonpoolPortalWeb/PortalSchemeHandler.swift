import Foundation
import WebKit

/// Answers one Portal's `moonpool` requests from its package (SPEC §8.3).
///
/// WebKit raises an exception for any call to a task it has stopped. Only the
/// file access leaves the main actor here, so the check directly before each
/// call holds for that call. Hosts may subclass this to observe requests; an
/// override must call `super` with the same task for its start and its stop.
@MainActor
open class PortalSchemeHandler: NSObject, WKURLSchemeHandler {
    /// How many requests are answered at once. Each has a file open, and a page
    /// could otherwise use up the file descriptors of the whole process.
    private static let limit = 16

    private struct Request {
        let task: any WKURLSchemeTask
        weak var webView: WKWebView?
        var work: Task<Void, Never>?
    }

    private let loader: PackageLoader
    private var waiting: [Request] = []
    private var running: [ObjectIdentifier: Request] = [:]

    /// Also counts stopped requests until their files are closed.
    private var openFiles = 0
    private var isEnded = false

    public init(loader: PackageLoader) {
        self.loader = loader
        super.init()
    }

    open func webView(_ webView: WKWebView, start urlSchemeTask: any WKURLSchemeTask) {
        guard !isEnded else { return urlSchemeTask.didFailWithError(URLError(.cancelled)) }
        waiting.append(Request(task: urlSchemeTask, webView: webView))
        answerNext()
    }

    /// Answers the requests that have waited longest, as far as the limit allows.
    private func answerNext() {
        while openFiles < Self.limit, !waiting.isEmpty {
            var request = waiting.removeFirst()
            openFiles += 1
            request.work = Task { [request] in
                await answer(request)
                openFiles -= 1
                answerNext()
            }
            running[ObjectIdentifier(request.task)] = request
        }
    }

    private func answer(_ request: Request) async {
        // WebKit does not stop the tasks of a WebView that is released.
        let error = await send(request.task) { !Task.isCancelled && request.webView != nil }
        // A stop and the Portal's end have already removed the request.
        guard !Task.isCancelled else { return }
        running[ObjectIdentifier(request.task)] = nil
        guard request.webView != nil else { return }
        if let error { request.task.didFailWithError(error) } else { request.task.didFinish() }
    }

    /// Sends the package's answer for as long as `isWanted`. Returns the error to end with, if any.
    private func send(_ task: any WKURLSchemeTask, while isWanted: () -> Bool) async -> URLError? {
        guard isWanted() else { return nil }
        let response = await Self.response(to: task.request, from: loader)
        guard let url = task.request.url, let head = HTTPURLResponse(
            url: url, statusCode: response.status, httpVersion: "HTTP/1.1", headerFields: response.headers
        ) else { return URLError(.badURL) }
        guard isWanted() else { return nil }
        task.didReceive(head)
        do {
            while isWanted(), let body = response.body, let chunk = try await Self.chunk(of: body) {
                guard isWanted() else { return nil }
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

    /// Fails each unfinished request once and every later one at its start.
    func end() {
        isEnded = true
        let requests = running.values + waiting
        running = [:]
        waiting = []
        for request in requests { request.work?.cancel() }
        for request in requests { request.task.didFailWithError(URLError(.cancelled)) }
    }

    @concurrent
    private static func response(to request: URLRequest, from loader: PackageLoader) async -> LoaderResponse {
        // Text that cannot be read is no registered origin, so the loader refuses it.
        let url = request.url.flatMap(PackageLoader.text(of:)) ?? ""
        return loader.respond(method: request.httpMethod ?? "GET", url: url)
    }

    @concurrent
    private static func chunk(of body: FileHandle) async throws -> Data? {
        let data = try body.read(upToCount: 256 << 10)
        return data?.isEmpty == false ? data : nil
    }
}
