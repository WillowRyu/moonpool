import Foundation
import JavaScriptCore

/// The fields of a package's `moonpool.json` that select native authority:
/// SPEC §7's `manifestVersion`, `id`, `entry` and `protocolVersion`.
///
/// JavaScriptCore's `JSON.parse` reads the text. The host runtime parses the
/// manifest with the same function, so both see the same values, including the
/// last of duplicate names. The kernel's manifest parser checks the whole manifest
/// while the host runtime is configured, which is before the guest loads.
public struct PackageManifest: Sendable {
    public let id: String
    public let entry: String

    /// Whether `protocolVersion` names the native profile (SPEC §5.2).
    let targetsNativeProfile: Bool

    /// The text that was parsed.
    let text: String

    /// The entry as package-relative segments after SPEC §7 dot-segment processing.
    let entrySegments: [String]

    public enum Failure: Error {
        case notUTF8

        /// Names the first failed rule as the shared parser's `ManifestError.field` does.
        case invalid(String)

        /// A valid entry with an unpaired surrogate, which no file name or URL can hold.
        case unrepresentableEntry
    }

    public init(_ data: Data) throws(Failure) {
        guard let text = String(strictUTF8: data) else { throw .notUTF8 }
        guard let context = JSContext(),
              let root = context.objectForKeyedSubscript("JSON")?.invokeMethod("parse", withArguments: [text]),
              context.exception == nil else { throw .invalid("json") }
        guard root.isObject, !root.isArray else { throw .invalid("manifest") }
        guard let version = root.forProperty("manifestVersion"), version.isNumber, version.toDouble() == 1 else {
            throw .invalid("manifestVersion")
        }
        guard let units = Self.units(root.forProperty("id")),
              let identity = MiniAppIdentity(String(decoding: units, as: UTF16.self)) else { throw .invalid("id") }
        // No entry rule concerns a surrogate, so the repaired text gives the same answer.
        guard let units = Self.units(root.forProperty("entry")) else { throw .invalid("entry") }
        let entry = String(decoding: units, as: UTF16.self)
        guard let segments = Self.segments(of: entry) else { throw .invalid("entry") }
        guard entry.utf16.elementsEqual(units) else { throw .unrepresentableEntry }
        id = identity.id
        self.entry = entry
        entrySegments = segments
        targetsNativeProfile = Self.units(root.forProperty("protocolVersion")).map { $0 == Array("0.2".utf16) } ?? false
        self.text = text
    }

    /// The UTF-16 code units of a JavaScript string. Bridging it to `String` would repair them.
    private static func units(_ value: JSValue?) -> [UInt16]? {
        guard let value, value.isString, let text = value.toObject() as? NSString else { return nil }
        var units = [UInt16](repeating: 0, count: text.length)
        text.getCharacters(&units, range: NSRange(location: 0, length: text.length))
        return units
    }

    /// SPEC §7 entry syntax. It works on code points: Swift's `Character` joins
    /// a separator with a combining mark after it and would not find it.
    private static func segments(of entry: String) -> [String]? {
        let scalars = entry.unicodeScalars
        guard let first = scalars.first, let last = scalars.last,
              first != "/", !isTrimmed(first), !isTrimmed(last),
              !scalars.contains(where: { "\\%:?#".unicodeScalars.contains($0) || $0.isControl }) else { return nil }
        let segments = scalars.split(separator: "/", omittingEmptySubsequences: false).map { String($0) }
        guard PackagePath.namesFile(segments) else { return nil }
        return PackagePath.resolve(segments)
    }

    /// ECMAScript WhiteSpace and LineTerminator, which `String.prototype.trim` removes.
    private static func isTrimmed(_ scalar: Unicode.Scalar) -> Bool {
        switch scalar {
        case "\t", "\n", "\u{b}", "\u{c}", "\r", "\u{2028}", "\u{2029}", "\u{feff}": true
        default: scalar.properties.generalCategory == .spaceSeparator
        }
    }
}
