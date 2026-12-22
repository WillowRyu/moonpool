/// Rules that the manifest entry (SPEC §7) and request paths (SPEC §8.3) share.
enum PackagePath {
    /// Applies dot segments from left to right and drops empty ones. Nil if one
    /// climbs above the package root, even if a later segment returns into it.
    static func resolve(_ segments: [String]) -> [String]? {
        var resolved: [String] = []
        for segment in segments {
            switch segment {
            case "", ".": continue
            case "..": if resolved.popLast() == nil { return nil }
            default: resolved.append(segment)
            }
        }
        return resolved
    }

    /// Whether the last segment can name a file. `pages/` and `pages/..` name directories.
    static func namesFile(_ segments: [String]) -> Bool {
        !["", ".", ".."].contains(segments.last ?? "")
    }
}

extension Unicode.Scalar {
    /// Unicode Cc: U+0000–U+001F and U+007F–U+009F.
    var isControl: Bool { properties.generalCategory == .control }
}

extension String {
    /// Nil unless `bytes` are well-formed UTF-8. Decoding repairs malformed
    /// input, so text that came from malformed bytes encodes differently.
    init?(strictUTF8 bytes: some Collection<UInt8>) {
        self.init(decoding: bytes, as: UTF8.self)
        guard utf8.elementsEqual(bytes) else { return nil }
    }
}
