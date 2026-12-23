import Foundation

/// One remote image that a mini app may load (SPEC §8.5).
public struct RemoteImage: Sendable {
    /// The fixed path on the app's origin, without a leading slash. Only unreserved
    /// ASCII characters, so it has exactly one spelling.
    public let path: String

    /// The canonical `https` URL that the host fetches, without user info or a
    /// fragment. The mini app never learns it.
    public let target: String

    /// The media type the image is delivered as, one of `RemoteImageRegistration.types`.
    /// The server must name the same one.
    public let type: String

    public init(path: String, target: String, type: String) {
        self.path = path
        self.target = target
        self.type = type
    }
}

/// Trusted registration of one app's remote images. The mini app can read their
/// bytes, so register only images that it may see. A hostile server can use up the
/// memory and the time of the host app, so register only servers that you trust.
public struct RemoteImageRegistration: Sendable {
    /// Raster types only: an SVG document at the app's origin could run script.
    public static let types: Set<String> = ["image/png", "image/jpeg", "image/gif", "image/webp", "image/avif"]

    public let images: [RemoteImage]

    /// Further `https` URLs that an image request may be redirected to. They have no
    /// query, because the query of a redirect is not checked.
    public let redirectTargets: [String]

    public init(images: [RemoteImage] = [], redirectTargets: [String] = []) {
        self.images = images
        self.redirectTargets = redirectTargets
    }
}

/// Why a remote image failed. The mini app sees only a 502 or a body that breaks off.
public enum RemoteImageFailure: Error {
    /// A redirect without a usable target, or to one that this app has not registered.
    case targetRefused
    case tooManyRedirects

    /// Neither 200 nor a redirect that is followed.
    case status
    case mediaType
    case tooLarge

    /// No complete response: proxy, connection, TLS, a time limit, a body cut short, or a request that was cancelled.
    case network
}

/// SPEC §8.5: the image routes of one app's loader. Every request, the first and each
/// redirected one, goes to a URL that `approved` has written.
struct RemoteImages: Sendable {
    struct Route: Sendable {
        let type: String
        fileprivate let target: URL
    }

    private static let maxRequests = 5
    private static let maxLocation = 8 << 10
    private static let limit = Duration.seconds(30)

    /// By the bytes of the path, because Swift's comparison also takes other characters for equal.
    private let routes: [[UInt8]: Route]
    private let targets: Set<Target>

    /// Refuses a malformed entry and a repeated path, then a path that the package has something at.
    init(_ registration: RemoteImageRegistration, besides package: PackageRoot) throws(Refusal) {
        var routes: [[UInt8]: Route] = [:]
        var targets: Set<Target> = []
        for image in registration.images {
            guard Self.isValid(path: image.path), RemoteImageRegistration.types.contains(image.type),
                  let (target, url) = Target.registered(image.target),
                  routes.updateValue(Route(type: image.type, target: url), forKey: Array(image.path.utf8)) == nil else {
                throw .invalidImageRegistration
            }
            targets.insert(target)
        }
        for text in registration.redirectTargets {
            guard let (target, url) = Target.registered(text), url.query() == nil else { throw .invalidImageRegistration }
            targets.insert(target)
        }
        guard registration.images.allSatisfy({ package.hasNothing(at: $0.path) }) else { throw .imageRouteConflict }
        self.routes = routes
        self.targets = targets
    }

    private static func isValid(path: String) -> Bool {
        let segments = /[A-Za-z0-9._~-]+(\/[A-Za-z0-9._~-]+)*/.matchingSemantics(.unicodeScalar)
        return path.wholeMatch(of: segments) != nil && !path.split(separator: "/").contains { $0 == "." || $0 == ".." }
    }

    /// The route whose registered path is exactly `path`, which is undecoded and starts with a slash.
    func route(at path: Substring.UTF8View) -> Route? {
        routes[Array(path.dropFirst())]
    }

    /// Follows registered redirects to the image, checks its response and returns its
    /// unread body, which fails with a `RemoteImageFailure` too.
    func load(_ route: Route) async throws(RemoteImageFailure) -> AsyncThrowingStream<Data, any Error> {
        let deadline = ContinuousClock.now + Self.limit
        var next: URL? = route.target
        for _ in 0..<Self.maxRequests {
            guard let url = next.flatMap(approved) else { throw .targetRefused }
            let (response, body) = try await ImageRequest.send(url, accept: route.type, before: deadline)
            guard [301, 302, 303, 307, 308].contains(response.statusCode) else {
                guard response.statusCode == 200 else { throw .status }
                guard Self.mediaType(of: response) == route.type else { throw .mediaType }
                return body
            }
            next = Self.redirectTarget(of: response, from: url)
        }
        throw .tooManyRedirects
    }

    /// The URL to request instead of `url`, if its scheme, host, port and encoded path are
    /// registered. It is written anew from what was compared, so another reading of `url`
    /// further down cannot matter. Only the query, which nothing checks, is taken over.
    private func approved(_ url: URL) -> URL? {
        guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: true),
              let target = Target(parts), targets.contains(target) else { return nil }
        return URL(string: target.text + Target.query(parts))
    }

    private static func redirectTarget(of response: HTTPURLResponse, from url: URL) -> URL? {
        // Each received byte is one UTF-16 unit here.
        guard let location = response.value(forHTTPHeaderField: "Location"), location.utf16.count <= maxLocation else { return nil }
        return URL(string: location, relativeTo: url)?.absoluteURL.standardized
    }

    /// As received: `mimeType` would be a guess if the server names no type. Several fields
    /// arrive as one with commas, and give none.
    private static func mediaType(of response: HTTPURLResponse) -> String? {
        guard let field = response.value(forHTTPHeaderField: "Content-Type"), !field.contains(",") else { return nil }
        return field.prefix { $0 != ";" }.trimmingCharacters(in: [" ", "\t"]).lowercased()
    }
}

/// What SPEC §8.5 compares before each request: an `https` URL without its query.
private struct Target: Hashable {
    private let host: String
    private let port: Int
    private let path: String

    /// Nil for another scheme, for user information, and for a dot segment in any spelling.
    init?(_ parts: URLComponents) {
        guard parts.scheme?.lowercased() == "https", parts.user == nil, parts.password == nil,
              let host = parts.encodedHost?.lowercased(), !host.isEmpty else { return nil }
        self.host = host
        port = parts.port ?? 443
        path = parts.percentEncodedPath.isEmpty ? "/" : parts.percentEncodedPath
        let segments = path.lowercased().replacing("%2e", with: ".").split(separator: "/")
        guard (1...65535).contains(port), !segments.contains("."), !segments.contains("..") else { return nil }
    }

    /// The one spelling in which a target is registered and requested.
    var text: String { "https://\(host)\(port == 443 ? "" : ":\(port)")\(path)" }

    static func query(_ parts: URLComponents) -> String {
        parts.percentEncodedQuery.map { "?" + $0 } ?? ""
    }

    /// Accepts only that spelling, so what is registered is what is compared and sent.
    static func registered(_ text: String) -> (Target, URL)? {
        guard let parts = URLComponents(string: text), let target = Target(parts),
              (target.text + query(parts)).utf8.elementsEqual(text.utf8), let url = URL(string: text) else { return nil }
        return (target, url)
    }
}
