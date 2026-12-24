import Foundation

/// What the clients for mini apps have in common (SPEC sections 8.5 and 8.7). A client takes
/// nothing from the host app: no cookie, password, client certificate or cached answer. Each
/// of its requests has a `URLSession` of its own and follows no redirect (ADR 0042).
extension URLSessionConfiguration {
    public static func credentialFree(secondsWithoutProgress: Double) -> URLSessionConfiguration {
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
        if #available(iOS 18.4, macOS 15.4, *) { configuration.usesClassicLoadingMode = true }
        return configuration
    }
}

extension URLProtectionSpace {
    /// The platform's check of the server. A certificate can name a URL for its missing
    /// issuer, and the system would request it.
    public var platformCheck: (URLSession.AuthChallengeDisposition, URLCredential?) {
        guard let trust = serverTrust, SecTrustSetNetworkFetchAllowed(trust, false) == errSecSuccess else {
            return (.cancelAuthenticationChallenge, nil)
        }
        return (.performDefaultHandling, nil)
    }
}

extension HTTPURLResponse {
    /// Whether counting the bytes of the body is enough to stop at `limit`.
    ///
    /// `URLSession` unpacks what nobody asked to be packed. 400 bytes of Brotli become a
    /// gigabyte before anybody can count, and `gzip` can begin with a name that never ends.
    /// So only `gzip` is taken, and only if the header says how short it is.
    public func isCountable(upTo limit: Int) -> Bool {
        let coding = (value(forHTTPHeaderField: "Content-Encoding") ?? "").trimmingCharacters(in: .whitespaces).lowercased()
        if ["", "identity"].contains(coding) { return true }
        guard coding == "gzip", value(forHTTPHeaderField: "Transfer-Encoding") == nil,
              let length = Int(value(forHTTPHeaderField: "Content-Length") ?? "") else { return false }
        return 0...limit ~= length
    }
}
