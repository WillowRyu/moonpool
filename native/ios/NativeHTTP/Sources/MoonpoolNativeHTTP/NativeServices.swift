import Foundation

/// One call of a mini app. Whoever takes it decides when its work begins, because only a few run at a time (SPEC
/// section 4.8.1). Its answer can come before that: a reset ends a request that waits.
public struct ServiceCall: Sendable {
    /// Starts the work, once at most, and does not wait for it. `ended` runs once and on any thread when nothing of it goes
    /// on any more, which can be later than the answer.
    public let begin: @Sendable (_ ended: @escaping @Sendable () -> Void) -> Void

    /// For a document that has ended before the call has begun.
    public let drop: @Sendable () -> Void

    init(begin: @escaping @Sendable (_ ended: @escaping @Sendable () -> Void) -> Void, drop: @escaping @Sendable () -> Void = {}) {
        self.begin = begin
        self.drop = drop
    }
}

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

    private let session: NativeSession
    private let origins: ServiceOrigins

    public init(session: NativeSession, origins: ServiceOrigins) {
        self.session = session
        self.origins = origins
    }

    /// Checks one call. Neither this nor the beginning of its work waits, except for the short work of another call on the
    /// same cookies. The session has to be loaded before (`NativeSession.load`).
    ///
    /// - Parameters:
    ///   - body: the body of a request, which the kernel keeps out of the parameters.
    ///   - isCurrent: says on any thread whether the document that made the call is still there.
    ///   - answer: gets the outcome once and on any thread, as `createNativeProviders` of the shared bundle
    ///     reads it: JSON text, and behind it the body of a response. Nil if the call failed. It must not wait.
    /// - Returns: nil if the call has its answer already.
    public func take(
        _ method: String, _ parameters: String, body: String?,
        isCurrent: @escaping @Sendable () -> Bool, answer: @escaping @Sendable ([String]?) -> Void
    ) -> ServiceCall? {
        if method == "http.resetSession" { return session.reset(answer: answer) }
        func refuse(_ outcome: [String]?) -> ServiceCall? {
            answer(outcome)
            return nil
        }
        guard let call = Self.decode(parameters) else { return refuse(nil) }
        // One parser reads the URL for the approval, the request and the cookies.
        guard let url = ServiceURL(call.url ?? "") else { return refuse(Outcome.invalidParams) }
        guard origins.contains(url) else { return refuse(Outcome.denied) }
        // A thousand calls can wait. So each keeps only its text until it begins: what is made of it is several times as long.
        let read = { @Sendable in
            Self.decode(parameters).flatMap { call in ServiceURL(call.url ?? "").map { (call: call, url: $0) } }
        }
        switch method {
        case "http.request":
            return session.request(isCurrent: isCurrent, answer: answer) {
                read().map { call, url in
                    ServiceRequest(
                        url: url, method: call.method ?? "GET", headers: call.headers ?? [:], body: body,
                        usesCookies: call.credentials == "include"
                    )
                }
            }
        case "cookies.get":
            return session.onCookies(read, answer: answer, outcome: Outcome.cookies) { asked, jar, now in
                jar.readable(for: asked.url, now: now)
            }
        case "cookies.set":
            return session.onCookies(read, answer: answer, outcome: { $0 }) { asked, jar, now in
                let (call, url) = asked
                guard let name = call.name, let value = call.value, let path = call.path else { return nil }
                return switch jar.set(name, to: value, path: path, maxAge: call.maxAge, for: url, now: now) {
                case .done: Outcome.done
                case .protected: Outcome.denied
                case .full: Outcome.storageFull
                }
            }
        case "cookies.delete":
            return session.onCookies(read, answer: answer, outcome: { $0 }) { asked, jar, now in
                let (call, url) = asked
                guard let name = call.name, let domain = call.domain, let path = call.path, let hostOnly = call.hostOnly else { return nil }
                let identity = CookieIdentity(name: name, domain: domain, path: path, hostOnly: hostOnly)
                // SPEC section 6.5: the URL's scope bounds what may be named.
                guard url.matches(identity) else { return Outcome.invalidParams }
                return jar.delete(identity, now: now) ? Outcome.done : Outcome.denied
            }
        default:
            return refuse(nil)
        }
    }

    private static func decode(_ parameters: String) -> Parameters? {
        try? JSONDecoder().decode(Parameters.self, from: Data(parameters.utf8))
    }
}
