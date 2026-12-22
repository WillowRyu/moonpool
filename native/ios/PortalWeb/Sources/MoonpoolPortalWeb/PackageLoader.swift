import Foundation

/// One local answer from `PackageLoader`. `body` reads the very file that was
/// checked; it is nil for `HEAD` and for every failure.
public struct LoaderResponse: Sendable {
    public let status: Int
    public let headers: [String: String]
    public let body: FileHandle?
}

/// SPEC §8.3: serves one registered app's package at its exact origin and
/// answers every other request locally with a failure.
///
/// A request only selects a path below the package root. Each path segment is
/// decoded once as strict UTF-8, decoded separators and controls are refused,
/// and dot segments may not climb above the root.
public final class PackageLoader: Sendable {
    /// SPEC §8.4: the guarantee a store binding records at creation. Every
    /// response of this loader carries `worker-src 'none'`, so a store that only
    /// ever received its documents holds no service worker. Change this name
    /// whenever that guarantee changes.
    public static let storeRule = "worker-src-none/1"

    public let identity: MiniAppIdentity

    /// SPEC §8.4 and §8.6: the enforcing policy sent with every response. Frames,
    /// connections and form targets are limited to the app's exact origin, and no
    /// worker may start.
    public let policy: String

    private let root: PackageRoot

    /// Nil unless `packageRoot` is a directory on this device.
    public init?(identity: MiniAppIdentity, packageRoot: URL) {
        guard let root = PackageRoot(packageRoot) else { return nil }
        self.identity = identity
        self.root = root
        let own = identity.origin
        policy = "frame-src \(own); worker-src 'none'; object-src 'none'; connect-src \(own); form-action \(own)"
    }

    /// Why a request gets no file.
    private struct Refused: Error {
        let status: Int
        init(_ status: Int) { self.status = status }
    }

    /// `url` is a request URL as `text(of:)` returns it. Reads the file system,
    /// so do not call it on the main thread.
    public func respond(method: String, url: String) -> LoaderResponse {
        do {
            let (file, type) = try open(method, url)
            return LoaderResponse(status: 200, headers: headers(type), body: method == "HEAD" ? nil : file)
        } catch {
            return LoaderResponse(status: error.status, headers: headers("text/plain; charset=utf-8"), body: nil)
        }
    }

    private func open(_ method: String, _ url: String) throws(Refused) -> (FileHandle, type: String) {
        // WebKit also sends this handler URLs with a port, user information or
        // another host. Only the exact origin's own text may pass.
        let origin = Array(identity.origin.utf8)
        guard url.utf8.starts(with: origin) else { throw Refused(403) }
        let path = url.utf8.dropFirst(origin.count).prefix { $0 != UInt8(ascii: "?") && $0 != UInt8(ascii: "#") }
        guard path.isEmpty || path.first == UInt8(ascii: "/") else { throw Refused(403) }
        guard method == "GET" || method == "HEAD" else { throw Refused(405) }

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
