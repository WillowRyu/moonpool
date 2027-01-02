import Foundation
import os

/// An HTTP request of a mini app (SPEC section 6.5). The shared kernel has checked it.
struct ServiceRequest: Sendable {
    let url: ServiceURL
    let method: String

    /// Those of the mini app, with lowercase names.
    let headers: [String: String]
    let body: String?

    /// Whether the session's cookies are sent and the response's are kept.
    let usesCookies: Bool
}

/// What the mini app gets to see of a response. The body goes beside the JSON text of the others.
struct ServiceResponse: Encodable, Sendable {
    let status: Int
    let headers: [String: String]
    let bodyText: String

    private enum CodingKeys: CodingKey { case status, headers }
}

/// Sends one request in a `URLSession` of its own, as the loader does for an image (ADR 0042).
final class ServiceExchange: NSObject, URLSessionDataDelegate {
    /// The numbers of the Android client. This is most of what the body of a response may have. Letters that JSON writes
    /// with more units can make it less.
    private static let maxBodyBytes = 2 << 20

    /// Of all fields together. `URLSession` has no limit, and a mini app's cookies are read from them.
    private static let maxHeaderBytes = 256 << 10
    private static let secondsWithoutProgress = 40.0
    private static let secondsInAll = 120.0

    /// The other fields that a mini app gets to see. Each may be repeated (SPEC section 6.5).
    private static let lists = ["cache-control", "www-authenticate"]

    /// The fields that make sense only once. `URLSession` joins repeated ones with commas, so a
    /// comma anywhere but in its pattern shows that a field was there twice.
    private static let singles = [
        "content-type": #""[^"]*""#, "date": "^[A-Za-z]+,", "retry-after": "^[A-Za-z]+,", "server": #"\([^()]*\)"#,
    ]

    private struct State {
        var end: CheckedContinuation<ServiceResponse?, Never>?

        /// `URLSession` repeats some requests by itself, and nearly always on another connection.
        var mayConnect = true
        var hasHeader = false
        var response: HTTPURLResponse?
        var body = Data()
    }

    private let request: ServiceRequest
    private let receiveCookies: @Sendable (String) -> Bool
    private let state = OSAllocatedUnfairLock(initialState: State())

    private init(_ request: ServiceRequest, _ receiveCookies: @escaping @Sendable (String) -> Bool) {
        self.request = request
        self.receiveCookies = receiveCookies
    }

    /// Returns the response, or nil if there is none that a mini app may see.
    ///
    /// - Parameters:
    ///   - cookies: the `Cookie` field.
    ///   - receiveCookies: gets the `Set-Cookie` fields as soon as the first header is there,
    ///     and says whether anybody still waits for the rest.
    static func send(
        _ request: ServiceRequest, cookies: String, receiveCookies: @escaping @Sendable (String) -> Bool
    ) async -> ServiceResponse? {
        let exchange = ServiceExchange(request, receiveCookies)
        let session = URLSession(
            configuration: .credentialFree(secondsWithoutProgress: secondsWithoutProgress), delegate: exchange, delegateQueue: nil
        )
        let task = session.dataTask(with: exchange.urlRequest(cookies))
        // The session's own limit waits until it has read what came, which many small chunks can delay for minutes.
        let limit = Task {
            try await Task.sleep(for: .seconds(secondsInAll))
            // `URLSession` may have held back a header, whose cookies count. It reports it now, and then the end.
            task.cancel()
            try await Task.sleep(for: .seconds(1))
            exchange.end(nil)
        }
        defer { limit.cancel() }
        return await withCheckedContinuation { continuation in
            exchange.state.withLock { $0.end = continuation }
            task.resume()
            session.finishTasksAndInvalidate()
        }
    }

    private func urlRequest(_ cookies: String) -> URLRequest {
        var result = URLRequest(url: request.url.url)
        result.httpMethod = request.method
        result.httpBody = request.body.map { Data($0.utf8) }
        // Without a type, `URLSession` would say that this is a form.
        if request.method == "POST", request.body?.isEmpty == false { result.setValue("", forHTTPHeaderField: "Content-Type") }
        for (name, value) in request.headers { result.setValue(value, forHTTPHeaderField: name) }
        // Also instead of what the mini app asks for, see `HTTPURLResponse.isCountable`.
        result.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
        if !cookies.isEmpty { result.setValue(cookies, forHTTPHeaderField: "Cookie") }
        return result
    }

    private func end(_ response: ServiceResponse?) {
        let continuation = state.withLock { state in
            defer { state.end = nil }
            return state.end
        }
        continuation?.resume(returning: response)
    }

    /// Every header comes by here. The first one brings the cookies, also if its body fails
    /// afterwards (SPEC section 6.5). Returns whether the request goes on.
    private func admit(_ response: URLResponse?) -> Bool {
        guard let response = response as? HTTPURLResponse else { return false }
        // Without a valid status line, `URLSession` takes the whole answer, also a `Set-Cookie`, for the
        // body of a 200, whose only fields are these two of its own.
        let fields = response.allHeaderFields
        if Set(fields.keys) == ["Date", "Max-Age"] { return false }
        // `URLSession` makes a character of each byte.
        let length = fields.reduce(0) { $0 + "\($1.key): \($1.value)\r\n".utf16.count }
        guard length <= Self.maxHeaderBytes else { return false }
        let isFirst = state.withLock { state in
            defer { state.hasHeader = true }
            return !state.hasHeader
        }
        if isFirst, !receiveCookies(response.value(forHTTPHeaderField: "Set-Cookie") ?? "") { return false }
        // Such a response has no body, whatever its fields say.
        if request.method == "HEAD" || [204, 304].contains(response.statusCode) { return true }
        // `URLSession` would hand over the parts of such a body as several responses.
        let type = response.value(forHTTPHeaderField: "Content-Type") ?? ""
        return !type.lowercased().contains("multipart/x-mixed-replace") && response.isCountable(upTo: Self.maxBodyBytes)
    }

    /// Nil if the response breaks a rule.
    private static func shown(_ response: HTTPURLResponse, _ body: Data) -> ServiceResponse? {
        let text = String(decoding: body, as: UTF8.self)
        // Decoding repairs malformed bytes, and the text then has others.
        guard 200...599 ~= response.statusCode, body.count <= maxBodyBytes, text.utf8.elementsEqual(body),
              let headers = projectedHeaders(response) else { return nil }
        return ServiceResponse(status: response.statusCode, headers: headers, bodyText: text)
    }

    private static func projectedHeaders(_ response: HTTPURLResponse) -> [String: String]? {
        var projected: [String: String] = [:]
        for name in lists + ["location"] + singles.keys {
            guard let value = response.value(forHTTPHeaderField: name) else { continue }
            if name == "location", isRepeated(value) { return nil }
            if let pattern = singles[name],
               value.replacingOccurrences(of: pattern, with: "", options: .regularExpression).contains(",") { continue }
            if value.unicodeScalars.contains(where: ["\r", "\n", "\0"].contains) { return nil }
            // `URLSession` makes a character of each byte. OkHttp reads UTF-8.
            projected[name] = String(decoding: value.unicodeScalars.map { UInt8(truncatingIfNeeded: $0.value) }, as: UTF8.self)
        }
        return projected
    }

    /// Whether `value` is one text several times. With two different locations, `URLSession` fails by itself.
    private static func isRepeated(_ value: String) -> Bool {
        let parts = value.components(separatedBy: ", ")
        return (1..<parts.count).contains { parts.count.isMultiple(of: $0) && parts.dropFirst($0) == parts.dropLast($0) }
    }

    // MARK: URLSession's questions and reports

    func urlSession(
        _ session: URLSession, task: URLSessionTask, didReceive challenge: URLAuthenticationChallenge
    ) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        let space = challenge.protectionSpace
        switch space.authenticationMethod {
        case NSURLAuthenticationMethodServerTrust:
            let mayConnect = state.withLock { state in
                defer { state.mayConnect = false }
                return state.mayConnect
            }
            return mayConnect ? space.platformCheck : (.cancelAuthenticationChallenge, nil)
        case NSURLAuthenticationMethodClientCertificate:
            return (.rejectProtectionSpace, nil)
        default:
            // A 401, or a proxy's 407. There is no password, and after a 401 `URLSession` then sends
            // the request once more. Only the answer to that one is delivered (ADR 0027).
            guard !space.isProxy(), admit(challenge.failureResponse) else { return (.cancelAuthenticationChallenge, nil) }
            state.withLock { $0.mayConnect = true }
            return (.rejectProtectionSpace, nil)
        }
    }

    func urlSession(
        _ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest
    ) async -> URLRequest? {
        if !admit(response) { task.cancel() }
        return nil
    }

    func urlSession(
        _ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse
    ) async -> URLSession.ResponseDisposition {
        guard admit(response), let response = response as? HTTPURLResponse else { return .cancel }
        state.withLock { $0.response = response }
        return .allow
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        let count = state.withLock { state in
            state.body.append(data)
            return state.body.count
        }
        if count > Self.maxBodyBytes { dataTask.cancel() }
    }

    /// If a body breaks off early, `URLSession` shows its header only here.
    func urlSession(_ session: URLSession, task: URLSessionTask, didFinishCollecting metrics: URLSessionTaskMetrics) {
        _ = admit(metrics.transactionMetrics.lazy.compactMap(\.response).first)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: (any Error)?) {
        let (response, body) = state.withLock { ($0.response, $0.body) }
        end(error == nil ? response.flatMap { Self.shown($0, body) } : nil)
    }
}
