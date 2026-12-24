import CryptoKit
import Foundation

/// The Public Suffix List of the cookie profile c04-2 (rule D2): the domains under which
/// strangers register names. A cookie for one of them would reach the services of others,
/// so this data is a part of SPEC section 9.4.
public struct PublicSuffixList: Sendable {
    /// docs/native-cookie-c04-profile.md names the revision. A new one needs a new profile version.
    private static let sha256 = "22dd3a3a2bca93a9542e65998b301c751339af72681d5f47378eb355face16bc"

    private var rules: Set<String> = []
    private var exceptions: Set<String> = []

    /// The list in the app's own signed bundle, read once. Nil if it is missing or not the pinned one.
    static let packaged: PublicSuffixList? = {
        let file = "MoonpoolNativeHTTP_MoonpoolNativeHTTP.bundle/moonpool/public_suffix_list.dat"
        return (try? Data(contentsOf: Bundle.main.bundleURL.appending(path: file))).flatMap(PublicSuffixList.init)
    }()

    /// Reads the pinned file, its ICANN and its PRIVATE rules, and no other one.
    public init?(_ file: Data) {
        guard SHA256.hash(data: file).map({ String(format: "%02x", $0) }).joined() == Self.sha256 else { return nil }
        // This file has one rule in a line, without spaces or capital letters.
        for line in file.split(separator: UInt8(ascii: "\n")) where !line.starts(with: "//".utf8) {
            let rule = String(decoding: line, as: UTF8.self)
            if rule.hasPrefix("!") { exceptions.insert(asciiName(rule.dropFirst())) } else { rules.insert(asciiName(rule[...])) }
        }
    }

    /// The part of `host` that nobody owns alone, such as `co.uk` of `shop.co.uk`. The host is in canonical form.
    func suffix(of host: String) -> String {
        // The rules have no dot at the end.
        let end = host.hasSuffix(".") ? "." : ""
        var name = host.dropLast(end.count)
        // The longest rule counts, and without any the last label.
        while let dot = name.firstIndex(of: "."), !rules.contains(String(name)), !rules.contains("*" + name[dot...]) {
            name = name[name.index(after: dot)...]
        }
        // An exception takes one name out of a rule with `*`.
        if exceptions.contains(String(name)), let dot = name.firstIndex(of: ".") { name = name[name.index(after: dot)...] }
        return name + end
    }
}

private func asciiName(_ name: Substring) -> String {
    name.split(separator: ".").map(asciiLabel).joined(separator: ".")
}

/// `label` in the ASCII form that hosts have. Foundation has no function for it, and Android
/// has to read the same rules from the same list. The list's labels are already normalized.
private func asciiLabel(_ label: Substring) -> String {
    let input = label.unicodeScalars.map { Int($0.value) }
    var output = label.unicodeScalars.filter(\.isASCII).map(Character.init)
    let basic = output.count
    if basic == input.count { return String(label) }
    // RFC 3492 section 6.3. The names are those of the RFC.
    if basic > 0 { output.append("-") }
    var n = 0x80
    var delta = 0
    var bias = 72
    var handled = basic
    while handled < input.count {
        let next = input.filter { $0 >= n }.min()!
        delta += (next - n) * (handled + 1)
        n = next
        for point in input {
            if point < n { delta += 1 }
            guard point == n else { continue }
            var q = delta
            var k = 36
            while true {
                let t = min(max(k - bias, 1), 26)
                if q < t { break }
                output.append(digit(t + (q - t) % (36 - t)))
                q = (q - t) / (36 - t)
                k += 36
            }
            output.append(digit(q))
            bias = adapt(delta, points: handled + 1, isFirst: handled == basic)
            delta = 0
            handled += 1
        }
        delta += 1
        n += 1
    }
    return "xn--" + output
}

private func adapt(_ previous: Int, points: Int, isFirst: Bool) -> Int {
    var delta = previous / (isFirst ? 700 : 2)
    delta += delta / points
    var k = 0
    while delta > 455 {
        delta /= 35
        k += 36
    }
    return k + 36 * delta / (delta + 38)
}

private func digit(_ value: Int) -> Character {
    Character(UnicodeScalar(value < 26 ? UInt8(ascii: "a") + UInt8(value) : UInt8(ascii: "0") + UInt8(value - 26)))
}
