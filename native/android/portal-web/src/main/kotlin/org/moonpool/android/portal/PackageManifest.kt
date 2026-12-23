package org.moonpool.android.portal

/**
 * The fields of a package's `moonpool.json` that select native authority:
 * SPEC §7's `manifestVersion`, `id`, `entry` and `protocolVersion`.
 *
 * The text is parsed as strict JSON with the same results as `JSON.parse`,
 * including last-wins duplicate names, so this reading agrees with the shared
 * `parseManifest` on these fields. The kernel still validates the whole
 * manifest before it serves the app (T42).
 */
class PackageManifest private constructor(
    val id: String,
    val entry: String,
    /** The protocol the app targets; null if the manifest does not name one. */
    val protocolVersion: String?,
) {
    /** The entry as package-relative segments after SPEC §7 dot-segment processing. */
    val entrySegments: List<String> = normalize(entry)

    /** [field] names the refusing rule as the shared parser's `ManifestError.field` does. */
    class InvalidManifestException(val field: String, message: String) : Exception(message)

    companion object {
        /** @throws InvalidManifestException naming the first failed rule, never the text. */
        fun parse(text: String): PackageManifest {
            val root = try {
                StrictJson.parse(text)
            } catch (error: StrictJson.SyntaxException) {
                throw InvalidManifestException("json", "manifest must contain valid JSON")
            }
            if (root !is Map<*, *>) throw InvalidManifestException("manifest", "manifest must be a JSON object")
            if (!root.containsKey("manifestVersion") || root["manifestVersion"] != 1.0) {
                throw InvalidManifestException("manifestVersion", "manifest.manifestVersion must be 1")
            }
            val id = root["id"]
            if (id !is String || !MiniAppIdentity.isValidId(id)) {
                throw InvalidManifestException("id", "manifest.id must be a SPEC §7 id")
            }
            val entry = root["entry"]
            if (entry !is String || !isValidEntry(entry)) {
                throw InvalidManifestException("entry", "manifest.entry must be a relative path inside the package")
            }
            return PackageManifest(id, entry, root["protocolVersion"] as? String)
        }

        /** SPEC §7 entry syntax, matching the shared parser's lexical check. */
        fun isValidEntry(entry: String): Boolean {
            if (entry.isEmpty() || isEcmaWhitespace(entry.first()) || isEcmaWhitespace(entry.last())) return false
            if (entry.startsWith("/")) return false
            if (entry.any { it in "\\%:?#" || isControl(it) }) return false
            val segments = entry.split('/')
            if (segments.last().let { it.isEmpty() || it == "." || it == ".." }) return false
            var depth = 0
            for (segment in segments) {
                when (segment) {
                    "", "." -> continue
                    ".." -> if (depth == 0) return false else depth -= 1
                    else -> depth += 1
                }
            }
            return true
        }

        private fun normalize(entry: String): List<String> {
            val segments = ArrayList<String>()
            for (segment in entry.split('/')) {
                when (segment) {
                    "", "." -> continue
                    ".." -> segments.removeAt(segments.lastIndex)
                    else -> segments.add(segment)
                }
            }
            return segments
        }

        /** Unicode Cc: U+0000–U+001F and U+007F–U+009F. */
        internal fun isControl(unit: Char) = unit.code <= 0x1f || unit.code in 0x7f..0x9f

        /** ECMAScript WhiteSpace and LineTerminator, which `String.prototype.trim` removes. */
        private fun isEcmaWhitespace(unit: Char) = when (unit.code) {
            0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x20, 0xa0, 0x1680, 0x2028, 0x2029, 0x202f, 0x205f, 0x3000,
            0xfeff -> true
            in 0x2000..0x200a -> true
            else -> false
        }
    }
}

/**
 * A strict RFC 8259 parser with `JSON.parse` results: objects keep the last
 * value of a duplicate name, numbers are doubles, and any other text,
 * including a byte order mark or trailing data, is a syntax error.
 */
internal class StrictJson private constructor(private val text: String) {
    class SyntaxException : Exception("invalid JSON")

    private var index = 0

    private fun document(): Any? {
        skipWhitespace()
        val value = value(0)
        skipWhitespace()
        if (index != text.length) fail()
        return value
    }

    private fun value(depth: Int): Any? {
        if (depth > MAX_DEPTH || index >= text.length) fail()
        return when (text[index]) {
            '{' -> obj(depth)
            '[' -> array(depth)
            '"' -> string()
            't' -> literal("true", true)
            'f' -> literal("false", false)
            'n' -> literal("null", null)
            else -> number()
        }
    }

    private fun obj(depth: Int): Map<String, Any?> {
        val members = LinkedHashMap<String, Any?>()
        index += 1
        skipWhitespace()
        if (peek() == '}') {
            index += 1
            return members
        }
        while (true) {
            skipWhitespace()
            if (peek() != '"') fail()
            val name = string()
            skipWhitespace()
            expect(':')
            skipWhitespace()
            members.remove(name)
            members[name] = value(depth + 1)
            skipWhitespace()
            when (peek()) {
                ',' -> index += 1
                '}' -> {
                    index += 1
                    return members
                }
                else -> fail()
            }
        }
    }

    private fun array(depth: Int): List<Any?> {
        val items = ArrayList<Any?>()
        index += 1
        skipWhitespace()
        if (peek() == ']') {
            index += 1
            return items
        }
        while (true) {
            skipWhitespace()
            items.add(value(depth + 1))
            skipWhitespace()
            when (peek()) {
                ',' -> index += 1
                ']' -> {
                    index += 1
                    return items
                }
                else -> fail()
            }
        }
    }

    private fun string(): String {
        expect('"')
        val out = StringBuilder()
        while (true) {
            if (index >= text.length) fail()
            val unit = text[index++]
            when {
                unit == '"' -> return out.toString()
                unit == '\\' -> out.append(escape())
                unit.code < 0x20 -> fail()
                else -> out.append(unit)
            }
        }
    }

    private fun escape(): Char {
        if (index >= text.length) fail()
        return when (text[index++]) {
            '"' -> '"'
            '\\' -> '\\'
            '/' -> '/'
            'b' -> '\b'
            'f' -> '\u000c'
            'n' -> '\n'
            'r' -> '\r'
            't' -> '\t'
            'u' -> {
                if (index + 4 > text.length) fail()
                var code = 0
                repeat(4) {
                    val digit = hexValue(text[index++])
                    if (digit < 0) fail()
                    code = code * 16 + digit
                }
                code.toChar()
            }
            else -> fail()
        }
    }

    private fun number(): Double {
        val start = index
        if (peek() == '-') index += 1
        when {
            peek() == '0' -> index += 1
            peek() in '1'..'9' -> while (peek() in '0'..'9') index += 1
            else -> fail()
        }
        if (peek() == '.') {
            index += 1
            if (peek() !in '0'..'9') fail()
            while (peek() in '0'..'9') index += 1
        }
        if (peek() == 'e' || peek() == 'E') {
            index += 1
            if (peek() == '+' || peek() == '-') index += 1
            if (peek() !in '0'..'9') fail()
            while (peek() in '0'..'9') index += 1
        }
        // Java and ECMAScript both round decimal text to the nearest double.
        return text.substring(start, index).toDouble()
    }

    private fun literal(word: String, value: Any?): Any? {
        if (!text.startsWith(word, index)) fail()
        index += word.length
        return value
    }

    private fun skipWhitespace() {
        while (index < text.length && text[index] in " \t\n\r") index += 1
    }

    private fun peek(): Char = if (index < text.length) text[index] else '\u0000'

    private fun expect(unit: Char) {
        if (peek() != unit || index >= text.length) fail()
        index += 1
    }

    private fun fail(): Nothing = throw SyntaxException()

    companion object {
        private const val MAX_DEPTH = 512

        fun parse(text: String): Any? = StrictJson(text).document()
    }
}

/** An ASCII hexadecimal digit's value, or -1. `Character.digit` also accepts non-ASCII digits. */
internal fun hexValue(unit: Char): Int = when (unit) {
    in '0'..'9' -> unit - '0'
    in 'a'..'f' -> unit - 'a' + 10
    in 'A'..'F' -> unit - 'A' + 10
    else -> -1
}
