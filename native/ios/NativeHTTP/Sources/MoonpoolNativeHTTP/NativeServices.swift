import Foundation

/// The methods `http.*` and `cookies.*` of one Portal (SPEC section 6.5). The shared kernel has
/// checked the grant and the parameters before a call gets here, and it checks each outcome on
/// the way back.
public struct NativeServices: Sendable {
    /// The parameters of all methods, as the kernel prepares them.
    private struct Parameters: Decodable {
        let url: String?
        let method: String?
        let headers: [String: String]?
        let credentials: String?
        let name: String?
        let value: String?
        let maxAge: Int?
        let domain: String?
        let path: String?
        let hostOnly: Bool?
    }

    private struct ReadableCookie: Encodable {
        let name: String
        let value: String
        let domain: String
        let path: String
        let hostOnly: Bool
    }

    private let session: NativeSession
    private let origins: ServiceOrigins

    public init(session: NativeSession, origins: ServiceOrigins) {
        self.session = session
        self.origins = origins
    }

    /// Starts one call and never waits, except for the short work of another call on the same cookies. The session has to be
    /// loaded before (`NativeSession.load`).
    ///
    /// - Parameters:
    ///   - body: the body of a request, which the kernel keeps out of the parameters.
    ///   - isCurrent: says on any thread whether the document that made the call is still there.
    ///   - answer: gets the outcome's text once and on any thread, as `createNativeProviders` of
    ///     the shared bundle reads it, or nil if the call failed. It must not wait.
    public func start(
        _ method: String, _ parameters: String, body: String?,
        isCurrent: @escaping @Sendable () -> Bool, answer: @escaping @Sendable (String?) -> Void
    ) {
        guard let call = try? JSONDecoder().decode(Parameters.self, from: Data(parameters.utf8)) else { return answer(nil) }
        if method == "http.resetSession" { return session.reset(answer: answer) }
        // One parser reads the URL for the approval, the request and the cookies.
        guard let url = ServiceURL(call.url ?? "") else { return answer(Outcome.invalidParams) }
        guard origins.contains(url) else { return answer(Outcome.denied) }
        switch method {
        case "http.request":
            let request = ServiceRequest(
                url: url, method: call.method ?? "GET", headers: call.headers ?? [:], body: body,
                usesCookies: call.credentials == "include"
            )
            session.start(request, isCurrent: isCurrent, answer: answer)
        case "cookies.get":
            session.onCookies(answer: answer) { jar, now in Self.readable(jar.readable(for: url, now: now)) }
        case "cookies.set":
            guard let name = call.name, let value = call.value, let path = call.path else { return answer(nil) }
            session.onCookies(answer: answer) { jar, now in
                switch jar.set(name, to: value, path: path, maxAge: call.maxAge, for: url, now: now) {
                case .done: Outcome.done
                case .protected: Outcome.denied
                case .full: Outcome.storageFull
                }
            }
        case "cookies.delete":
            guard let name = call.name, let domain = call.domain, let path = call.path, let hostOnly = call.hostOnly else { return answer(nil) }
            let identity = CookieIdentity(name: name, domain: domain, path: path, hostOnly: hostOnly)
            // SPEC section 6.5: the URL's scope bounds what may be named.
            guard url.matches(identity) else { return answer(Outcome.invalidParams) }
            session.onCookies(answer: answer) { jar, now in jar.delete(identity, now: now) ? Outcome.done : Outcome.denied }
        default:
            answer(nil)
        }
    }

    private static func readable(_ cookies: [Cookie]) -> String {
        Outcome.result(["cookies": cookies.map { cookie in
            let identity = cookie.identity
            return ReadableCookie(
                name: identity.name, value: cookie.value, domain: identity.domain, path: identity.path, hostOnly: identity.hostOnly
            )
        }])
    }
}
