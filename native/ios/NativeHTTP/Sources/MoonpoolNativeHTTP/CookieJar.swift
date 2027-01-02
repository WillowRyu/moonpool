import Foundation

public enum SameSite: String, Codable, Sendable { case byDefault, strict, lax, none }

/// Rule D3: two cookies are the same one if these four agree.
public struct CookieIdentity: Hashable, Codable, Sendable {
    public let name: String
    public let domain: String
    public let path: String
    public let hostOnly: Bool

    public init(name: String, domain: String, path: String, hostOnly: Bool) {
        self.name = name
        self.domain = domain
        self.path = path
        self.hostOnly = hostOnly
    }
}

public struct Cookie: Equatable, Codable, Sendable {
    public let identity: CookieIdentity
    public let value: String
    public internal(set) var isHTTPOnly = false
    public internal(set) var isSecure = false
    public internal(set) var sameSite = SameSite.byDefault

    /// In seconds since 1970, or nil for a cookie that lasts as long as the session.
    public internal(set) var expiry: Int?

    func isExpired(_ now: Int) -> Bool { expiry.map { $0 <= now } ?? false }
}

/// How `CookieJar.set` ends: the cookie would replace a protected one, or only protected ones could make room for it.
public enum CookieChange: Sendable { case done, protected, full }

/// Some cookies of a jar in the order of their last use (rule D10). Finding, adding and removing one takes no longer
/// if there are many, because one response can bring 50,000.
private struct UseOrder {
    private var places: [CookieIdentity: Int] = [:]

    /// With a gap where one was used again or removed.
    private var identities: [CookieIdentity?] = []

    var count: Int { places.count }

    func first(where isWanted: (CookieIdentity) -> Bool) -> CookieIdentity? {
        identities.lazy.compactMap(\.self).first(where: isWanted)
    }

    /// Puts it at the end.
    mutating func use(_ identity: CookieIdentity) {
        remove(identity)
        places[identity] = identities.count
        identities.append(identity)
    }

    mutating func remove(_ identity: CookieIdentity) {
        guard let place = places.removeValue(forKey: identity) else { return }
        identities[place] = nil
        // There are never more gaps than cookies, however often they are used.
        guard identities.count > 2 * places.count else { return }
        identities.removeAll { $0 == nil }
        for (place, identity) in identities.enumerated() { places[identity!] = place }
    }
}

/// The cookies of one mini app under the profile c04-3 (docs/native-cookie-c04-profile.md,
/// whose rule names appear below). It decides which service gets a session cookie and what a
/// mini app can read or plant (SPEC section 9.4). It has no clock and does no I/O.
public struct CookieJar: Sendable {
    /// Rule D5: no cookie outlives 400 days.
    private static let longestSeconds = 400 * 24 * 60 * 60

    /// Rule D1: for the name and the value together, and for the value of one attribute.
    private static let maxOctets = 4096
    private static let maxAttributeOctets = 1024

    private static let sameSites: [String: SameSite] = ["strict": .strict, "lax": .lax, "none": .none]

    /// With the number of its creation. A cookie that replaces another one takes over its number (rule D8).
    private var cookies: [CookieIdentity: (cookie: Cookie, number: Int)] = [:]
    private var created = 0

    private let mostForDomain: Int
    private let mostInAll: Int
    private var domains: [String: UseOrder] = [:]
    private var all = UseOrder()

    /// With the limits of rule D10. Only tests pass others.
    public init(mostForDomain: Int = 180, mostInAll: Int = 1000) {
        self.mostForDomain = mostForDomain
        self.mostInAll = mostInAll
    }

    /// The jar with the cookies of an earlier process, in order of their creation. Every cookie to come is used later
    /// than these.
    init(_ earlier: [Cookie]) {
        self.init()
        for cookie in earlier { _ = put(cookie) }
    }

    /// All of them as they were created, also those that have expired and that no call has removed yet.
    public var entries: [Cookie] { cookies.values.sorted { $0.number < $1.number }.map(\.cookie) }

    /// The cookies in the `Set-Cookie` fields of one response, as `URLSession` has joined them, in their order, each time
    /// those of up to a thousand lines. A line that breaks a rule is left out. This looks at no jar, so the calls
    /// on one can go on meanwhile.
    public static func read(
        _ fields: String, from url: ServiceURL, _ publicSuffixes: PublicSuffixList, now: Int
    ) -> some Sequence<[Cookie]> {
        // It can be long, so all cookies of a response share this one text.
        let defaultPath = url.defaultPath
        return sequence(state: CookieLines(fields)) { lines in
            var cookies: [Cookie] = []
            var count = 0
            while count < 1_000, let line = lines.next() {
                count += 1
                if let cookie = parse(line, from: url, defaultPath, publicSuffixes, now) { cookies.append(cookie) }
            }
            return count > 0 ? cookies : nil
        }
    }

    /// Takes the cookies that `read` has found.
    public mutating func receive(_ cookies: [Cookie], now: Int) {
        removeExpired(now)
        for cookie in cookies { _ = store(cookie, now) }
    }

    /// The `Cookie` field of a request to `url`, or an empty text without one.
    public mutating func header(for url: ServiceURL, now: Int) -> String {
        var field = ""
        for cookie in select(for: url, now, where: { _ in true }) {
            if !field.isEmpty { field += "; " }
            field += cookie.identity.name
            field += "="
            field += cookie.value
        }
        return field
    }

    /// What the mini app may read.
    public mutating func readable(for url: ServiceURL, now: Int) -> [Cookie] {
        select(for: url, now) { !$0.isHTTPOnly }
    }

    /// Stores a cookie of the mini app, whose fields the kernel has checked (SPEC section 6.5), if no protected one is
    /// in its way.
    public mutating func set(
        _ name: String, to value: String, path: String, maxAge: Int?, for url: ServiceURL, now: Int
    ) -> CookieChange {
        removeExpired(now)
        let identity = CookieIdentity(name: name, domain: url.host, path: path, hostOnly: true)
        guard cookies[identity]?.cookie.isHTTPOnly != true else { return .protected }
        let expiry = maxAge.map { now + min(max($0, 0), Self.longestSeconds) }
        return store(Cookie(identity: identity, value: value, expiry: expiry), now, byScript: true) ? .done : .full
    }

    /// Deletes a cookie for the mini app. False if it is protected, and true if there is none.
    public mutating func delete(_ identity: CookieIdentity, now: Int) -> Bool {
        removeExpired(now)
        guard cookies[identity]?.cookie.isHTTPOnly != true else { return false }
        remove(identity)
        return true
    }

    /// Rule D8: the longer path first, then the older cookie.
    private mutating func select(for url: ServiceURL, _ now: Int, where isWanted: (Cookie) -> Bool) -> [Cookie] {
        removeExpired(now)
        let selected = cookies.values.filter { url.matches($0.cookie.identity) && isWanted($0.cookie) }
        // They are used at the same moment, so the older cookie goes first (rule D10).
        for (cookie, _) in selected.sorted(by: { $0.number < $1.number }) { use(cookie.identity) }
        return selected
            .sorted { (-$0.cookie.identity.path.utf8.count, $0.number) < (-$1.cookie.identity.path.utf8.count, $1.number) }
            .map(\.cookie)
    }

    /// Rule D5: an expiry that is not in the future deletes.
    private mutating func store(_ cookie: Cookie, _ now: Int, byScript: Bool = false) -> Bool {
        guard cookie.isExpired(now) else { return put(cookie, byScript: byScript) }
        remove(cookie.identity)
        return true
    }

    /// For a new cookie another one may have to go (rule D10). A script must not remove a protected one (SPEC section
    /// 9.4): if there is no other, the result is false and nothing has changed.
    private mutating func put(_ cookie: Cookie, byScript: Bool = false) -> Bool {
        let identity = cookie.identity
        let domainIsFull = (domains[identity.domain]?.count ?? 0) >= mostForDomain
        // Once a full domain has made room, there is room in the jar too.
        if cookies[identity] == nil, domainIsFull || all.count >= mostInAll {
            guard let first = first(of: domainIsFull ? domains[identity.domain]! : all, byScript: byScript) else { return false }
            remove(first)
        }
        created += 1
        cookies[identity] = (cookie, cookies[identity]?.number ?? created)
        use(identity)
        return true
    }

    private func first(of order: UseOrder, byScript: Bool) -> CookieIdentity? {
        order.first { !byScript || !cookies[$0]!.cookie.isHTTPOnly }
    }

    private mutating func use(_ identity: CookieIdentity) {
        domains[identity.domain, default: UseOrder()].use(identity)
        all.use(identity)
    }

    private mutating func remove(_ identity: CookieIdentity) {
        guard cookies.removeValue(forKey: identity) != nil else { return }
        domains[identity.domain]?.remove(identity)
        all.remove(identity)
    }

    private mutating func removeExpired(_ now: Int) {
        for (identity, stored) in cookies where stored.cookie.isExpired(now) { remove(identity) }
    }

    /// One line of a response (RFC 6265 section 5.2 under rules D1, D2 and D5 to D7), or nil if it stores nothing.
    private static func parse(
        _ line: String, from url: ServiceURL, _ defaultPath: String, _ publicSuffixes: PublicSuffixList, _ now: Int
    ) -> Cookie? {
        guard line.utf8.allSatisfy({ (0x20...0x7E).contains($0) || $0 == 0x09 }) else { return nil }
        // From here on every `Character` is one octet.
        var parts = CookieParts(line)
        guard let (name, found) = parts.next(), let value = found, !name.isEmpty, name.count + value.count <= maxOctets
        else { return nil }

        var domain = ""
        var namesDomain = false
        var path: String?
        var expires: Int?
        var maxAge: Int?
        var isSecure = false
        var isHTTPOnly = false
        var sameSite = SameSite.byDefault
        // Of several equal attributes the last one counts, and for the expiry the last one that is valid.
        while let (attribute, given) = parts.next() {
            let content = given ?? ""
            let key = attribute.lowercased()
            // Also a domain that is too long to be read counts as one that was named (rule D6).
            if key == "domain" { namesDomain = true }
            guard content.count <= maxAttributeOctets else { continue }
            switch key {
            case "domain": if !content.isEmpty { domain = content }
            case "path": path = content.hasPrefix("/") ? content : nil
            case "expires": expires = parseCookieDate(content) ?? expires
            case "max-age": maxAge = parseSeconds(content) ?? maxAge
            case "secure": isSecure = true
            case "httponly": isHTTPOnly = true
            case "samesite": sameSite = sameSites[content.lowercased()] ?? .byDefault
            default: break
            }
        }

        let isHostCookie = name.lowercased().hasPrefix("__host-")
        if !isSecure, sameSite == .none || isHostCookie || name.lowercased().hasPrefix("__secure-") { return nil }
        if isHostCookie, namesDomain || path != "/" { return nil }

        // Rule D2: a name that is not below the public suffix of the host would reach the services of strangers.
        let shared = (domain.hasPrefix(".") ? domain.dropFirst() : domain[...]).lowercased()
        let hostOnly = shared.isEmpty || url.isAddress || shared.count <= publicSuffixes.suffix(of: url.host).count
        if !shared.isEmpty, shared != url.host, hostOnly || !url.isBelow(shared) { return nil }

        let identity = CookieIdentity(
            name: name, domain: hostOnly ? url.host : shared, path: path ?? defaultPath, hostOnly: hostOnly
        )
        return Cookie(
            identity: identity, value: value, isHTTPOnly: isHTTPOnly, isSecure: isSecure, sameSite: sameSite,
            expiry: maxAge.map { now + $0 } ?? expires.map { min($0, now + longestSeconds) }
        )
    }

    /// Rule D5: ASCII digits with an optional `-`, from 0 to the longest lifetime.
    private static func parseSeconds(_ text: String) -> Int? {
        let digits = text.hasPrefix("-") ? text.dropFirst() : text[...]
        guard !digits.isEmpty, digits.allSatisfy(\.isNumber) else { return nil }
        if digits.count < text.count { return 0 }
        // More digits than an `Int` holds are more than the longest lifetime too.
        return min(Int(digits) ?? longestSeconds, longestSeconds)
    }
}

/// The lines of joined `Set-Cookie` fields, one at a time, because there can be tens of thousands.
///
/// ADR 0027: a comma ends a cookie if `name=` follows, with white space of ASCII before it. Android joins the fields and
/// cuts them in the same way.
private struct CookieLines: IteratorProtocol {
    private static let whiteSpace = Set(" \t\n\u{B}\u{C}\r".unicodeScalars)
    private static let ends = whiteSpace.union(";,=".unicodeScalars)
    private var rest: Substring.UnicodeScalarView?

    init(_ fields: String) { rest = fields.unicodeScalars[...] }

    mutating func next() -> String? {
        guard let scalars = rest else { return nil }
        var searched = scalars.startIndex
        while let comma = scalars[searched...].firstIndex(of: ",") {
            let name = scalars[comma...].dropFirst().drop(while: Self.whiteSpace.contains).prefix { !Self.ends.contains($0) }
            if !name.isEmpty, scalars[name.endIndex...].first == "=" {
                rest = scalars[name.startIndex...]
                return String(scalars[..<comma])
            }
            searched = name.endIndex
        }
        rest = nil
        return String(scalars)
    }
}

/// What is between the semicolons of a line, one at a time, because there can be a hundred thousand: what each has before
/// and after its first `=`, without the spaces and tabs around it. Nil for the second without a `=`.
private struct CookieParts: IteratorProtocol {
    private var rest: Substring?

    init(_ line: String) { rest = line[...] }

    mutating func next() -> (name: String, value: String?)? {
        guard let text = rest else { return nil }
        let end = text.firstIndex(of: ";")
        rest = end.map { text[text.index(after: $0)...] }
        let halves = text[..<(end ?? text.endIndex)].split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false)
            .map { $0.trimmingCharacters(in: .whitespaces) }
        return (halves[0], halves.count > 1 ? halves[1] : nil)
    }
}

/// Where cookies go. Every service URL is HTTPS (SPEC section 6.5).
extension ServiceURL {
    var isAddress: Bool { host.hasPrefix("[") || host.allSatisfy { $0.isNumber || $0 == "." } }

    /// Rule D4: the path up to its last slash.
    var defaultPath: String { path.lastIndex(of: "/").flatMap { $0 > path.startIndex ? String(path[..<$0]) : nil } ?? "/" }

    /// An IP address is below no domain.
    func isBelow(_ domain: String) -> Bool { !isAddress && host.hasSuffix(".\(domain)") }

    /// Whether a request to this URL carries the cookie.
    func matches(_ cookie: CookieIdentity) -> Bool {
        (host == cookie.domain || !cookie.hostOnly && isBelow(cookie.domain))
            && path.hasPrefix(cookie.path)
            && (cookie.path.hasSuffix("/") || path.count == cookie.path.count || path.dropFirst(cookie.path.count).hasPrefix("/"))
    }
}
