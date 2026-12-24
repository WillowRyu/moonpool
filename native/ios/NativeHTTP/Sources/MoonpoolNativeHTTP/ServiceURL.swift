import Foundation

/// An HTTPS URL, read once for the approval, the request and the cookies (SPEC sections 8.6 and 8.7).
///
/// `URL` keeps `..` in a path and changes some characters. So the text is taken apart here,
/// and the `URL` is made of the parts. What a host may look like is as in the shared kernel,
/// which never sees the origins that a host app registers.
public struct ServiceURL: Sendable {
    /// Scheme, host and port in their one spelling, for example `https://api.example.com`.
    let origin: String

    /// In lowercase. An IPv6 address has its brackets.
    let host: String

    /// As it is sent: never empty, without dot segments, and escaped.
    let path: String

    let url: URL

    public init?(_ text: String) {
        // Not over `Character`s: one of them can be a slash with an accent.
        let scalars = text.unicodeScalars
        let authority = scalars.dropFirst(8).prefix { $0 != "/" && $0 != "?" }
        guard String(scalars.prefix(8)).lowercased() == "https://", authority.allSatisfy(\.isASCII) else { return nil }
        let place = Substring(authority)
        let hostEnd = place.lastIndex(of: "]").map(place.index(after:)) ?? place.firstIndex(of: ":") ?? place.endIndex
        guard let host = Self.canonicalHost(place[..<hostEnd]), let port = Self.canonicalPort(place[hostEnd...]) else { return nil }

        let target = scalars[authority.endIndex...].split(separator: "?", maxSplits: 1, omittingEmptySubsequences: false)
        self.host = host
        origin = "https://\(host)\(port)"
        path = Self.escaped(Self.resolved(target[0]), keeping: Self.pathCharacters)
        let query = target.count > 1 ? "?" + Self.escaped(String(target[1]), keeping: Self.queryCharacters) : ""
        guard let url = URL(string: origin + path + query), url.absoluteString == origin + path + query else { return nil }
        self.url = url
    }

    private static func canonicalHost(_ host: Substring) -> String? {
        if host.hasPrefix("[") { return canonicalAddress(host.dropFirst().dropLast()).map { "[\($0)]" } }
        var labels = host.split(separator: ".", omittingEmptySubsequences: false)
        let endsWithDot = labels.count > 1 && labels.last == ""
        if endsWithDot { labels.removeLast() }
        guard host.count <= 253, labels.allSatisfy(isLabel) else { return nil }
        // Clients read a name that ends in a number as an IPv4 address, and `1.2.3` or `0x7f.1` in more than one way.
        guard isNumber(labels.last!) else { return String(host) }
        let isAddress = !endsWithDot && labels.count == 4 && labels.allSatisfy { UInt8($0).map(String.init) == String($0) }
        return isAddress ? String(host) : nil
    }

    private static func isLabel(_ label: Substring) -> Bool {
        (1...63).contains(label.count) && !label.hasPrefix("-") && !label.hasSuffix("-")
            && label.allSatisfy { $0.isNumber || $0.isLetter && $0.isLowercase || $0 == "-" }
    }

    private static func isNumber(_ label: Substring) -> Bool {
        label.allSatisfy(\.isNumber) || label.hasPrefix("0x") && label.count > 2 && label.dropFirst(2).allSatisfy(\.isHexDigit)
    }

    /// An IPv6 address in the form of RFC 5952, which `inet_ntop` does not give to all of them.
    private static func canonicalAddress(_ text: Substring) -> String? {
        var address = in6_addr()
        guard text.allSatisfy({ $0.isHexDigit || $0 == ":" }), inet_pton(AF_INET6, String(text), &address) == 1 else { return nil }
        let bytes = withUnsafeBytes(of: address, Array.init)
        let groups = stride(from: 0, to: bytes.count, by: 2).map { Int(bytes[$0]) << 8 | Int(bytes[$0 + 1]) }
        // An IPv4 address in disguise.
        if groups.starts(with: [0, 0, 0, 0, 0, 0xFFFF]) { return nil }

        // The longest run of zeros is left out, and of equal ones the first. A single zero is not.
        var gap = 0..<1
        var start = 0
        for end in 0...groups.count where end == groups.count || groups[end] != 0 {
            if end - start > gap.count { gap = start..<end }
            start = end + 1
        }
        func joined(_ part: ArraySlice<Int>) -> String { part.map { String($0, radix: 16) }.joined(separator: ":") }
        return gap.count == 1 ? joined(groups[...]) : "\(joined(groups[..<gap.lowerBound]))::\(joined(groups[gap.upperBound...]))"
    }

    /// `:` and the number, or nothing for the usual port. Nil if there is something else.
    private static func canonicalPort(_ text: Substring) -> String? {
        if text.isEmpty { return "" }
        let digits = text.dropFirst()
        guard text.hasPrefix(":"), digits.allSatisfy(\.isNumber), let port = Int(digits), (1...65535).contains(port) else { return nil }
        return port == 443 ? "" : ":\(port)"
    }

    /// Without dot segments, as browsers and OkHttp send it. Escaped dots count too.
    private static func resolved(_ path: Substring.UnicodeScalarView) -> String {
        var segments: [String] = []
        let given = path.split(separator: "/", omittingEmptySubsequences: false).dropFirst()
        for (number, segment) in given.enumerated() {
            let dots = String(segment).lowercased().replacing("%2e", with: ".")
            if dots == ".." { _ = segments.popLast() }
            if dots != "..", dots != "." {
                segments.append(String(segment))
            } else if number == given.count - 1 {
                segments.append("")
            }
        }
        return "/" + segments.joined(separator: "/")
    }

    /// Where RFC 3986 does not allow a character, `URL` would escape it by itself or read the text in another way.
    private static func escaped(_ text: String, keeping characters: CharacterSet) -> String {
        // Nil only for half a surrogate pair, which a `String` cannot have.
        text.addingPercentEncoding(withAllowedCharacters: characters)!
    }

    /// With `%`, because the kernel lets only whole escapes through.
    private static let pathCharacters = CharacterSet(
        charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~!$&'()*+,;=:@/%")

    /// Browsers and OkHttp escape a `'` here.
    private static let queryCharacters = pathCharacters.subtracting(["'"]).union(["?"])
}

/// The HTTPS origins that the trusted registration approves for one mini app (SPEC sections 8.6 and 8.7).
public struct ServiceOrigins: Sendable {
    private let approved: Set<String>

    /// Takes origins such as `https://api.example.com`, and only in their canonical spelling,
    /// so that what is registered is what is compared. Nil if one of them is anything else.
    public init?(_ registered: [String]) {
        guard registered.allSatisfy({ ServiceURL($0)?.origin == $0 }) else { return nil }
        approved = Set(registered)
    }

    func contains(_ url: ServiceURL) -> Bool { approved.contains(url.origin) }
}
