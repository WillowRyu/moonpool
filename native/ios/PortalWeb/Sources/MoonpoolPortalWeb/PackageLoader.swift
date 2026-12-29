import Foundation

/// One local answer from `PackageLoader`.
public struct LoaderResponse: Sendable {
    public let status: Int
    public let headers: [String: String]

    /// Reads the very file that was checked, or receives a remote image. The latter fails
    /// with a `RemoteImageFailure`. If the task that reads it is cancelled, it just ends,
    /// as if it were complete. Nil for `HEAD` and for every failure.
    public let body: AsyncThrowingStream<Data, any Error>?

    /// Why a remote image was answered with 502, for the host's own diagnostics.
    public let imageFailure: RemoteImageFailure?
}

/// SPEC §8.3: serves one registered app's package at its exact origin and
/// answers every other request locally with a failure.
///
/// A request only selects a path below the package root. Each path segment is
/// decoded once as strict UTF-8, decoded separators and controls are refused,
/// and dot segments may not climb above the root.
///
/// The exact path of a registered remote image leads to that image instead (SPEC §8.5).
/// Neither takes over what the other does not find.
public final class PackageLoader: Sendable {
    /// SPEC §8.4: the guarantee a store binding records at creation. Every
    /// response of this loader carries `worker-src 'none'`, so a store that only
    /// ever received its documents holds no service worker. Change this name
    /// whenever that guarantee changes.
    public static let storeRule = "worker-src-none/1"

    public let identity: MiniAppIdentity

    /// Where WebKit reports a frame, embedded page or form that `policy` stopped because it
    /// leads out of the app (SPEC §9.2). A Portal ends when a report arrives. A page that
    /// posts here itself only ends its own Portal. A frame with a `srcdoc` document reports
    /// nothing to a relative address.
    let violationURL: String

    /// SPEC §8.4 and §8.6: the two enforcing policies sent with every response. A document
    /// must meet both. The first limits frames, embedded pages and form targets to the
    /// app's exact origin and has breaches reported. The second refuses every worker,
    /// every embedded page and connections to other origins, and reports nothing: none of
    /// these would leave the app.
    public let policy: String

    private let root: PackageRoot
    private let images: RemoteImages

    /// In the encoded form. A page can ask for any address, and every part of one costs time.
    private static let longestPath = 8 * 1024

    /// Refuses a `packageRoot` that is no directory on this device, and `images` that are
    /// malformed or have the path of something in the package. The package must not change
    /// from then on.
    public init(
        identity: MiniAppIdentity, packageRoot: URL, images: RemoteImageRegistration = RemoteImageRegistration()
    ) throws(Refusal) {
        guard let root = PackageRoot(packageRoot) else { throw .invalidPackageRoot }
        self.images = try RemoteImages(images, besides: root)
        self.identity = identity
        self.root = root
        let own = identity.origin
        violationURL = "\(own)/.moonpool/navigation"
        policy = "frame-src \(own); object-src \(own); form-action \(own); report-uri \(violationURL), "
            + "worker-src 'none'; object-src 'none'; connect-src \(own)"
    }

    /// Why a request gets no file.
    private struct Refused: Error {
        let status: Int
        init(_ status: Int) { self.status = status }
    }

    /// `url` is a request URL as `text(of:)` returns it. For a remote image this waits for
    /// the server's response. Cancelling it or releasing the response ends the request.
    @concurrent
    public func respond(method: String, url: String) async -> LoaderResponse {
        do {
            let path = try path(of: url)
            if let image = images.route(at: path) { return try await respond(method, image) }
            let (file, type) = try open(method, path)
            return response(200, type, method == "HEAD" ? nil : AsyncThrowingStream { try await Self.chunk(of: file) })
        } catch {
            return failure(error.status)
        }
    }

    private func respond(_ method: String, _ image: RemoteImages.Route) async throws(Refused) -> LoaderResponse {
        guard method == "GET" else { throw Refused(405) }
        do {
            return response(200, image.type, try await images.load(image))
        } catch {
            return failure(502, error)
        }
    }

    /// Whether `url` is at the app's exact origin (SPEC §9.2). It may still name nothing.
    func serves(_ url: String) -> Bool { (try? path(of: url)) != nil }

    /// Whether `url` is the exact URL of a registered remote image, whatever its query.
    func isRemoteImage(_ url: String) -> Bool {
        (try? path(of: url)).flatMap(images.route) != nil
    }

    private func response(_ status: Int, _ type: String, _ body: AsyncThrowingStream<Data, any Error>?) -> LoaderResponse {
        LoaderResponse(status: status, headers: headers(type), body: body, imageFailure: nil)
    }

    private func failure(_ status: Int, _ failure: RemoteImageFailure? = nil) -> LoaderResponse {
        LoaderResponse(status: status, headers: headers("text/plain; charset=utf-8"), body: nil, imageFailure: failure)
    }

    @concurrent
    private static func chunk(of file: FileHandle) async throws -> Data? {
        let data = try file.read(upToCount: 256 << 10)
        return data?.isEmpty == false ? data : nil
    }

    /// The undecoded path of a URL at the exact origin.
    private func path(of url: String) throws(Refused) -> Substring.UTF8View {
        // WebKit also sends this handler URLs with a port, user information or
        // another host. Only the exact origin's own text may pass.
        let origin = Array(identity.origin.utf8)
        guard url.utf8.starts(with: origin) else { throw Refused(403) }
        let path = url.utf8.dropFirst(origin.count).prefix { $0 != UInt8(ascii: "?") && $0 != UInt8(ascii: "#") }
        guard path.isEmpty || path.first == UInt8(ascii: "/") else { throw Refused(403) }
        return path
    }

    private func open(_ method: String, _ path: Substring.UTF8View) throws(Refused) -> (FileHandle, type: String) {
        guard method == "GET" || method == "HEAD" else { throw Refused(405) }
        guard path.count <= Self.longestPath else { throw Refused(414) }

        var segments: [String] = []
        for encoded in path.dropFirst().split(separator: UInt8(ascii: "/"), omittingEmptySubsequences: false) {
            guard let segment = Self.decode(encoded) else { throw Refused(400) }
            segments.append(segment)
        }
        guard let resolved = PackagePath.resolve(segments) else { throw Refused(403) }
        // A directory is never served: no listing and no index substitution.
        guard PackagePath.namesFile(segments), let name = resolved.last else { throw Refused(404) }
        let file: FileHandle
        do { file = try root.file(resolved) } catch { throw Refused(error == .notAFile ? 404 : 503) }
        let suffix = name.unicodeScalars.split(separator: ".", omittingEmptySubsequences: false).dropFirst().last
        guard let type = suffix.flatMap({ Self.mediaTypes[String($0).lowercased()] }) else { throw Refused(415) }
        return (file, type)
    }

    /// Reads a file of the package that the library itself needs.
    func contents(of name: String) -> Data? {
        guard let file = try? root.file([name]) else { return nil }
        return try? file.readToEnd() ?? Data()
    }

    /// Decodes one path segment exactly once. Nil for a malformed escape, bytes
    /// that are not strict UTF-8, a decoded separator or a control character. A
    /// `%` produced by decoding is literal.
    private static func decode(_ segment: Substring.UTF8View) -> String? {
        var bytes: [UInt8] = []
        var rest = segment
        while let byte = rest.popFirst() {
            guard byte == UInt8(ascii: "%") else {
                bytes.append(byte)
                continue
            }
            guard let high = rest.popFirst().flatMap(hexValue),
                  let low = rest.popFirst().flatMap(hexValue) else { return nil }
            bytes.append(UInt8(high << 4 | low))
        }
        guard let text = String(strictUTF8: bytes),
              !text.unicodeScalars.contains(where: { $0 == "/" || $0 == "\\" || $0.isControl }) else { return nil }
        return text
    }

    private static func hexValue(_ byte: UInt8) -> Int? {
        Character(Unicode.Scalar(byte)).hexDigitValue
    }

    private func headers(_ type: String) -> [String: String] {
        ["Content-Type": type, "Content-Security-Policy": policy, "X-Content-Type-Options": "nosniff"]
    }

    /// The exact text of a request URL. Foundation's own accessors repair a
    /// malformed escape, for example `%zz` to `%25zz`, and would so hide what
    /// SPEC §8.3 refuses. Nil for a URL that is not absolute or not UTF-8.
    public static func text(of url: URL) -> String? {
        guard url.baseURL == nil else { return nil }
        let url = url as CFURL
        let count = CFURLGetBytes(url, nil, 0)
        guard count > 0 else { return nil }
        var bytes = [UInt8](repeating: 0, count: count)
        guard CFURLGetBytes(url, &bytes, count) == count else { return nil }
        return String(strictUTF8: bytes)
    }

    /// A fixed table, so a file's media type does not depend on the device.
    private static let mediaTypes = [
        "html": "text/html; charset=utf-8",
        "htm": "text/html; charset=utf-8",
        "css": "text/css; charset=utf-8",
        "js": "text/javascript; charset=utf-8",
        "mjs": "text/javascript; charset=utf-8",
        "json": "application/json; charset=utf-8",
        "txt": "text/plain; charset=utf-8",
        "svg": "image/svg+xml; charset=utf-8",
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "gif": "image/gif",
        "webp": "image/webp",
        "ico": "image/x-icon",
        "wasm": "application/wasm",
        "woff": "font/woff",
        "woff2": "font/woff2",
    ]
}
