import Foundation
import os

/// One request of the remote image client, in a `URLSession` of its own (ADR 0042).
///
/// No cookie, connection or advice of an earlier answer reaches it. `URLSession` also
/// repeats some requests by itself. Most repeats open another connection and ask again
/// whether to trust the server, so only the first question gets the platform's check.
final class ImageRequest: NSObject, URLSessionDataDelegate {
    private static let maxBytes = 10 << 20
    private static let secondsWithoutProgress = 10.0

    private let head: AsyncThrowingStream<HTTPURLResponse, any Error>.Continuation
    private let body: AsyncThrowingStream<Data, any Error>.Continuation
    private let state = OSAllocatedUnfairLock(initialState: (hasConnected: false, received: 0))

    private init(
        _ head: AsyncThrowingStream<HTTPURLResponse, any Error>.Continuation,
        _ body: AsyncThrowingStream<Data, any Error>.Continuation
    ) {
        self.head = head
        self.body = body
    }

    /// Sends one `GET` and returns the response, whatever its status, with its unread body.
    ///
    /// The request ends when the caller is cancelled and when the body is released or
    /// cancelled. The body fails with a `RemoteImageFailure` too: past the size limit
    /// and if it is cut short.
    static func send(
        _ url: URL, accept type: String, before deadline: ContinuousClock.Instant
    ) async throws(RemoteImageFailure) -> (HTTPURLResponse, AsyncThrowingStream<Data, any Error>) {
        guard .now < deadline, !Task.isCancelled else { throw .network }
        var request = URLRequest(url: url)
        request.setValue(type, forHTTPHeaderField: "Accept")
        request.setValue("identity", forHTTPHeaderField: "Accept-Encoding")

        let (heads, head) = AsyncThrowingStream.makeStream(of: HTTPURLResponse.self)
        let (chunks, body) = AsyncThrowingStream.makeStream(of: Data.self)
        let delegate = ImageRequest(head, body)
        let session = URLSession(configuration: configuration, delegate: delegate, delegateQueue: nil)
        let task = session.dataTask(with: request)
        // The session's own limit waits until it has read what came, which many small chunks can delay for minutes.
        let limit = Task {
            try await Task.sleep(until: deadline)
            delegate.end(.network)
        }
        body.onTermination = { _ in
            limit.cancel()
            task.cancel()
        }
        task.resume()
        session.finishTasksAndInvalidate()
        do {
            var responses = heads.makeAsyncIterator()
            guard let response = try await responses.next() else { throw RemoteImageFailure.network }
            guard response.expectedContentLength <= maxBytes else { throw RemoteImageFailure.tooLarge }
            return (response, chunks)
        } catch {
            throw error as? RemoteImageFailure ?? .network
        }
    }

    private func end(_ failure: RemoteImageFailure?) {
        head.finish(throwing: failure)
        body.finish(throwing: failure)
    }

    private static var configuration: URLSessionConfiguration {
        let configuration = URLSessionConfiguration.ephemeral
        // Monitoring libraries in the host app add a protocol to every new configuration, and it could send the request.
        configuration.protocolClasses = []
        configuration.httpCookieStorage = nil
        configuration.httpShouldSetCookies = false
        configuration.httpCookieAcceptPolicy = .never
        configuration.urlCredentialStorage = nil
        configuration.urlCache = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.tlsMinimumSupportedProtocolVersion = .TLSv12
        configuration.timeoutIntervalForRequest = secondsWithoutProgress
        // A server can crash the app through the other loader, with 65,536 header fields.
        if #available(iOS 18.4, *) { configuration.usesClassicLoadingMode = true }
        return configuration
    }

    // MARK: URLSession's questions and answers

    func urlSession(
        _ session: URLSession, task: URLSessionTask, didReceive challenge: URLAuthenticationChallenge
    ) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        let space = challenge.protectionSpace
        switch space.authenticationMethod {
        case NSURLAuthenticationMethodServerTrust:
            let isRepeat = state.withLock { state in
                defer { state.hasConnected = true }
                return state.hasConnected
            }
            // A certificate can name a URL for its missing issuer, and the system would request it.
            guard !isRepeat, let trust = space.serverTrust, SecTrustSetNetworkFetchAllowed(trust, false) == errSecSuccess else {
                return (.cancelAuthenticationChallenge, nil)
            }
            return (.performDefaultHandling, nil)
        case NSURLAuthenticationMethodClientCertificate:
            return (.rejectProtectionSpace, nil)
        default:
            // A 401 or a proxy's 407. Without an answer to it, the response is not delivered.
            if !space.isProxy() { head.finish(throwing: RemoteImageFailure.status) }
            return (.cancelAuthenticationChallenge, nil)
        }
    }

    func urlSession(
        _ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest
    ) async -> URLRequest? {
        nil
    }

    func urlSession(
        _ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse
    ) async -> URLSession.ResponseDisposition {
        guard let response = response as? HTTPURLResponse else { return .cancel }
        head.yield(response)
        return .allow
    }

    /// Counts decoded bytes, because `URLSession` also unpacks what nobody asked to be packed.
    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        let received = state.withLock { state in
            state.received += data.count
            return state.received
        }
        if received > Self.maxBytes { body.finish(throwing: RemoteImageFailure.tooLarge) } else { body.yield(data) }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: (any Error)?) {
        end(error.map { _ in .network })
    }
}
