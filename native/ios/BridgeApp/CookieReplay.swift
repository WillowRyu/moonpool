import Foundation
import MoonpoolNativeHTTP

/// C04: replays cases of the cookie profile on the library's jar with their own clock.
/// The app runs it on iOS, and check_t43_cookies.py on the development machine. Neither
/// knows the expected results.
enum CookieReplay {
    static func run(_ cases: [[String: Any]], _ publicSuffixes: PublicSuffixList) -> [[String: Any]] {
        cases.map { replayed in
            // Only generated cases have limits of their own, which are small, so that they reach them often.
            let limits = replayed["limits"] as? [Int]
            var jar = limits.map { CookieJar(mostForDomain: $0[0], mostInAll: $0[1]) } ?? CookieJar()
            let steps = replayed["steps"] as! [[String: Any]]
            return ["id": replayed["id"]!, "observations": steps.map { observe(&jar, $0, publicSuffixes) }]
        }
    }

    private static func observe(_ jar: inout CookieJar, _ step: [String: Any], _ publicSuffixes: PublicSuffixList) -> Any {
        let url = ServiceURL(step["url"] as! String)!
        let now = seconds(step["now"] as! String)
        if let received = step["fields"] as? [String] {
            // `URLSession` gives the fields of one response in one text.
            for cookies in CookieJar.read(received.joined(separator: ", "), from: url, publicSuffixes, now: now) {
                jar.receive(cookies, now: now)
            }
            return NSNull()
        }
        let fields = step["fields"] as? [String: Any] ?? [:]
        func text(_ name: String) -> String { fields[name] as! String }
        switch step["op"] as! String {
        case "header":
            return jar.header(for: url, now: now)
        case "read":
            return jar.readable(for: url, now: now).map { cookie in
                ["name": cookie.identity.name, "value": cookie.value, "path": cookie.identity.path]
            }
        case "set":
            return jar.set(
                text("name"), to: text("value"), path: fields["path"] as? String ?? "/",
                maxAge: fields["maxAge"] as? Int, for: url, now: now
            ) == .done
        case "delete":
            let identity = CookieIdentity(
                name: text("name"), domain: text("domain"), path: text("path"), hostOnly: fields["hostOnly"] as! Bool
            )
            return jar.delete(identity, now: now)
        case "jar":
            return jar.entries.map(describe)
        case "count":
            return jar.entries.count
        case let other:
            preconditionFailure("unknown step \(other)")
        }
    }

    private static func describe(_ cookie: Cookie) -> [String: Any] {
        let sameSite = switch cookie.sameSite {
        case .byDefault: "default"
        case .strict: "Strict"
        case .lax: "Lax"
        case .none: "None"
        }
        return [
            "name": cookie.identity.name, "value": cookie.value, "domain": cookie.identity.domain,
            "path": cookie.identity.path, "hostOnly": cookie.identity.hostOnly, "httpOnly": cookie.isHTTPOnly,
            "secure": cookie.isSecure, "sameSite": sameSite,
            "expiresAt": cookie.expiry.map { Date(timeIntervalSince1970: Double($0)).formatted(.iso8601) } ?? NSNull(),
        ]
    }

    private static func seconds(_ time: String) -> Int {
        Int(try! Date(time, strategy: .iso8601).timeIntervalSince1970)
    }
}
