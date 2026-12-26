"""Plants each defect into a copy of the Swift cookie code and runs check_t43_cookies.py's cases on it.
Usage: cookie_defects.py [numbers…]"""
import concurrent.futures as cf, contextlib, io, pickle, shutil, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_t43_cookies as T
android = T.android
HERE = Path(__file__).resolve().parent
W = HERE / 'build/cookie-defects'
J, D, P, U = 'CookieJar.swift', 'CookieDate.swift', 'PublicSuffixList.swift', 'ServiceURL.swift'
M = [
 (J, 'longestSeconds = 400 * 24', 'longestSeconds = 401 * 24'),
 (J, 'maxOctets = 4096', 'maxOctets = 4097'), (J, 'maxOctets = 4096', 'maxOctets = 4095'),
 (J, 'maxAttributeOctets = 1024', 'maxAttributeOctets = 1025'), (J, 'maxAttributeOctets = 1024', 'maxAttributeOctets = 1023'),
 (J, 'Set(" \\t\\n\\u{B}\\u{C}\\r".unicodeScalars)', 'Set(" \\t".unicodeScalars)'),
 (J, 'Set(" \\t\\n\\u{B}\\u{C}\\r".unicodeScalars)', 'Set(" \\t\\n\\u{B}\\u{C}\\r\\u{A0}\\u{85}".unicodeScalars)'),
 (J, '"lax": .lax, "none": .none', '"lax": .lax'),
 (J, '"strict": .strict, "lax": .lax', '"strict": .lax, "lax": .strict'),
 (J, '$0 <= now } ?? false }', '$0 < now } ?? false }'),
 (J, 'cookies.values.sorted { $0.number < $1.number }.map(\\.cookie) }', 'cookies.values.sorted { $0.number > $1.number }.map(\\.cookie) }'),
 (J, 'joined(separator: "; ")', 'joined(separator: ";")'),
 (J, 'matching(url, now).filter { !$0.isHTTPOnly }', 'matching(url, now)'),
 (J, 'path: path, hostOnly: true)', 'path: path, hostOnly: false)'),
 (J, 'let identity = CookieIdentity(name: name, domain: url.host, path: path, hostOnly: true)\n        guard cookies[identity]?.cookie.isHTTPOnly != true else { return false }', 'let identity = CookieIdentity(name: name, domain: url.host, path: path, hostOnly: true)'),
 (J, 'now + min(max($0, 0), Self.longestSeconds)', 'now + $0'),
 (J, 'now + min(max($0, 0), Self.longestSeconds)', 'now + max($0, 0)'),
 (J, '        removeExpired(now)\n        guard cookies[identity]?.cookie.isHTTPOnly != true else { return false }\n        cookies[identity] = nil', '        removeExpired(now)\n        cookies[identity] = nil'),
 (J, '        removeExpired(now)\n        guard cookies[identity]?.cookie.isHTTPOnly != true else { return false }\n        cookies[identity] = nil', '        guard cookies[identity]?.cookie.isHTTPOnly != true else { return false }\n        cookies[identity] = nil'),
 (J, '        removeExpired(now)\n        let identity', '        let identity'),
 (J, '        removeExpired(now)\n        for line', '        for line'),
 (J, '        removeExpired(now)\n        return cookies.values', '        return cookies.values'),
 (J, '(-$0.cookie.identity.path.utf8.count, $0.number) < (-$1.cookie.identity.path.utf8.count, $1.number)', '$0.number < $1.number'),
 (J, '(-$0.cookie.identity.path.utf8.count, $0.number) < (-$1.cookie.identity.path.utf8.count, $1.number)', '($0.cookie.identity.path.utf8.count, $0.number) < ($1.cookie.identity.path.utf8.count, $1.number)'),
 (J, '(-$0.cookie.identity.path.utf8.count, $0.number) < (-$1.cookie.identity.path.utf8.count, $1.number)', '(-$0.cookie.identity.path.utf8.count, -$0.number) < (-$1.cookie.identity.path.utf8.count, -$1.number)'),
 (J, 'guard !cookie.isExpired(now) else { return cookies[cookie.identity] = nil }', 'guard !cookie.isExpired(now) else { return }'),
 (J, 'cookies[cookie.identity]?.number ?? created', 'created'),
 (J, '.dropFirst().drop(while: whiteSpace.contains)', '.dropFirst().drop(while: { $0 == " " })'),
 (J, '!whiteSpace.contains($0) && !";,="', '!";,="'),
 (J, '!";,=".unicodeScalars', '!";=".unicodeScalars'),
 (J, '!";,=".unicodeScalars', '!",=".unicodeScalars'),
 (J, 'if !name.isEmpty, scalars', 'if scalars'),
 (J, 'searched = name.endIndex', 'searched = scalars.index(after: comma)'),
 (J, '(0x20...0x7E).contains($0) || $0 == 0x09', '(0x20...0x7E).contains($0)'),
 (J, '(0x20...0x7E).contains($0) || $0 == 0x09', '(0x20...0x7F).contains($0) || $0 == 0x09'),
 (J, '(0x20...0x7E).contains($0) || $0 == 0x09', '(0x09...0x7E).contains($0)'),
 (J, '(0x20...0x7E).contains($0) || $0 == 0x09', '$0 < 0xFF'),
 (J, 'guard let value = parts[0].value, !name.isEmpty, ', 'guard let value = parts[0].value, '),
 (J, 'name.count + value.count <= maxOctets', 'value.count <= maxOctets'),
 (J, 'if key == "domain" { namesDomain = true }\n', ''),
 (J, 'guard content.count <= maxAttributeOctets else { continue }\n', ''),
 (J, 'if !content.isEmpty { domain = content }', 'domain = content'),
 (J, 'path = content.hasPrefix("/") ? content : nil', 'if content.hasPrefix("/") { path = content }'),
 (J, 'path = content.hasPrefix("/") ? content : nil', 'path = content'),
 (J, 'parseCookieDate(content) ?? expires', 'parseCookieDate(content)'),
 (J, 'parseSeconds(content) ?? maxAge', 'parseSeconds(content)'),
 (J, 'sameSites[content.lowercased()] ?? .byDefault', 'sameSites[content.lowercased()] ?? sameSite'),
 (J, 'sameSites[content.lowercased()]', 'sameSites[content]'),
 (J, 'attribute.name.lowercased()', 'attribute.name'),
 (J, 'name.lowercased().hasPrefix("__host-")', 'name.hasPrefix("__Host-")'),
 (J, 'name.lowercased().hasPrefix("__secure-")', 'name.hasPrefix("__Secure-")'),
 (J, 'if !isSecure, sameSite == .none || isHostCookie ||', 'if !isSecure, isHostCookie ||'),
 (J, 'if !isSecure, sameSite == .none || isHostCookie ||', 'if !isSecure, sameSite == .none ||'),
 (J, 'if isHostCookie, namesDomain || path != "/" { return nil }', 'if isHostCookie, path != "/" { return nil }'),
 (J, 'if isHostCookie, namesDomain || path != "/" { return nil }', 'if isHostCookie, namesDomain { return nil }'),
 (J, 'domain.hasPrefix(".") ? domain.dropFirst() : domain[...]', 'domain[...]'),
 (J, '(domain.hasPrefix(".") ? domain.dropFirst() : domain[...]).lowercased()', 'String(domain.hasPrefix(".") ? domain.dropFirst() : domain[...])'),
 (J, 'shared.isEmpty || url.isAddress ||', 'shared.isEmpty ||'),
 (J, 'shared.count <= publicSuffixes.suffix(of: url.host).count', 'shared.count <= publicSuffixes.suffix(of: shared).count'),
 (J, 'shared.count <= publicSuffixes.suffix(of: url.host).count', 'shared.count < publicSuffixes.suffix(of: url.host).count'),
 (J, 'shared.count <= publicSuffixes.suffix(of: url.host).count', '!shared.contains(".")'),
 (J, 'hostOnly || !url.isBelow(shared) { return nil }', '!url.isBelow(shared) { return nil }'),
 (J, 'hostOnly || !url.isBelow(shared) { return nil }', 'hostOnly { return nil }'),
 (J, 'path: path ?? url.defaultPath', 'path: path ?? "/"'),
 (J, 'maxAge.map { now + $0 } ?? expires.map { min($0, now + longestSeconds) }', 'expires.map { min($0, now + longestSeconds) } ?? maxAge.map { now + $0 }'),
 (J, 'expires.map { min($0, now + longestSeconds) }', 'expires'),
 (J, '.trimmingCharacters(in: .whitespaces)', '.trimmingCharacters(in: .whitespacesAndNewlines)'),
 (J, 'separator: "=", maxSplits: 1, omittingEmptySubsequences: false)', 'separator: "=", omittingEmptySubsequences: false)'),
 (J, 'text.hasPrefix("-") ? text.dropFirst()', 'text.hasPrefix("-") || text.hasPrefix("+") ? text.dropFirst()'),
 (J, 'if digits.count < text.count { return 0 }\n', ''),
 (J, 'min(Int(digits) ?? longestSeconds, longestSeconds)', 'Int(digits).map { min($0, longestSeconds) }'),
 (J, 'host.hasPrefix("[") || host.allSatisfy', 'host.allSatisfy'),
 (J, 'host.hasPrefix("[") || host.allSatisfy { $0.isNumber || $0 == "." }', 'host.hasPrefix("[")'),
 (J, '$0 > path.startIndex ? String(path[..<$0]) : nil', 'String(path[..<$0])'),
 (J, '!isAddress && host.hasSuffix(".\\(domain)")', 'host.hasSuffix(".\\(domain)")'),
 (J, 'host.hasSuffix(".\\(domain)")', 'host.hasSuffix(domain)'),
 (J, 'host == cookie.domain || !cookie.hostOnly && isBelow', 'host == cookie.domain || isBelow'),
 (J, '&& path.hasPrefix(cookie.path)\n', ''),
 (J, '(cookie.path.hasSuffix("/") || path.count', '(path.count'),
 (J, '|| path.dropFirst(cookie.path.count).hasPrefix("/"))', '|| true)'),
 (J, '|| path.count == cookie.path.count', ''),
 (D, '!$0.isNumber && !$0.isLetter && $0 != ":"', '!$0.isNumber && !$0.isLetter && $0 != ":" && $0 != "-"'),
 (D, 'if time == nil, let', 'if let'), (D, 'if day == nil, let', 'if let'), (D, 'if month == nil, let', 'if let'), (D, 'if year == nil, let', 'if let'),
 (D, 'token, digits: 1...2) {', 'token, digits: 1...4) {'), (D, 'token, digits: 2...4) {', 'token, digits: 2...5) {'), (D, 'token, digits: 2...4) {', 'token, digits: 3...4) {'),
 (D, 'String(token.prefix(3))', 'String(token)'),
 (D, 'year < 70 ? year + 2000', 'year < 69 ? year + 2000'), (D, 'year < 100 ? year + 1900', 'year < 99 ? year + 1900'),
 (D, 'fullYear >= 1601, ', ''), (D, 'fullYear >= 1601', 'fullYear > 1601'), (D, 'time[0] < 24', 'time[0] <= 24'), (D, 'time[1] < 60', 'time[1] <= 60'), (D, 'time[2] < 60', 'time[2] <= 60'),
 (D, 'return date.tm_mday == Int32(day) ? seconds : nil', 'return seconds'),
 (D, 'maxSplits: 2, omitting', 'omitting'),
 (D, '(parts[0] + parts[1]).allSatisfy(\\.isNumber)', 'true'),
 (D, 'parseNumber($0, digits: 1...2)', 'parseNumber($0, digits: 1...9)'),
 (P, '!line.starts(with: "//".utf8)', '!line.starts(with: "/// ".utf8)'),
 (P, 'if rule.hasPrefix("!") {', 'if false {'),
 (P, 'rules.contains("*" + name[dot...])', 'false'),
 (P, '!rules.contains(String(name)), ', ''),
 (P, 'if exceptions.contains(String(name)), let dot', 'if let dot = Optional(name.startIndex), false, let _ = Optional(dot), let dot'),
 (P, 'let end = host.hasSuffix(".") ? "." : ""', 'let end = ""'),
 (P, 'return name + end', 'return String(name)'),
 (P, '(isFirst ? 700 : 2)', '(isFirst ? 700 : 3)'), (P, 'return "xn--" + output', 'return String(output)'), (P, 'if basic > 0 { output.append("-") }', 'output.append("-")'),
 (P, 'if point < n { delta += 1 }', 'if point <= n { delta += 1 }'), (P, 'delta > 455', 'delta > 456'), (P, 'min(max(k - bias, 1), 26)', 'min(max(k - bias, 0), 26)'),
]
def program(folder, change=None):
    sources = folder / 'sources'; sources.mkdir(parents=True)
    for file in T.LIBRARY.glob('*.swift'):
        text = file.read_text()
        if change and file.name == change[0]:
            assert text.count(change[1]) == 1, (text.count(change[1]), change[1])
            text = text.replace(change[1], change[2])
        (sources / file.name).write_text(text)
    swiftc = ['nice', '-n', '15', 'swiftc', '-swift-version', '6', '-O', '-parse-as-library', '-target', 'arm64-apple-macos15.4']
    name = 'MoonpoolNativeHTTP'
    for command in ([*swiftc, '-module-name', name, '-emit-library', '-static', '-emit-module', '-emit-module-path', f'{folder}/{name}.swiftmodule', '-o', f'{folder}/lib{name}.a', *map(str, sorted(sources.glob('*.swift')))],
                    [*swiftc, '-I', str(folder), '-L', str(folder), f'-l{name}', '-o', f'{folder}/program', *map(str, T.PROGRAM)]):
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode: raise SystemExit(result.stderr)
    return [f'{folder}/program', str(android.LIST)]
def prepared():
    cache = HERE / 'build/cookie-inputs.pickle'
    if cache.exists(): return pickle.loads(cache.read_bytes())
    profile, cases = android.corpus()
    generated = android.check.generated_cases(20000, 42)
    for case in generated: case['steps'] = [step for step in case['steps'] if android.reaches_jar(step)]
    generated += [*android.odd_cases(10000, 42), *android.suffix_cases()]
    compared = android.inputs(profile, generated)
    reference, _ = android.check.run_reference(compared, android.LIST, profile['psl']['sha256'])
    value = (profile, cases, android.inputs(profile, cases), compared, reference)
    cache.write_bytes(pickle.dumps(value)); return value
def judge(command, given):
    profile, cases, corpus, compared, reference = given
    results = android.check.adapter(command, [*corpus, *compared])
    failed = differing = 0
    for case, result in zip(cases, results):
        with contextlib.redirect_stdout(io.StringIO()):
            failed += bool(android.check.verify([case], [result]))
    return failed, sum(a != b for a, b in zip(reference, results[len(cases):]))
def one(n):
    folder = W / f'm{n:03d}'
    try: return n, judge(program(folder, M[n]), GIVEN)
    except SystemExit as error: return n, 'does not compile: ' + str(error)[:250]
    except Exception as error: return n, f'stopped: {type(error).__name__} {str(error)[:120]}'
    finally: shutil.rmtree(folder, ignore_errors=True)
if __name__ == '__main__':
    numbers = [int(a) for a in sys.argv[1:]] or list(range(len(M)))
    started = time.time(); shutil.rmtree(W, ignore_errors=True); W.mkdir(parents=True)
    GIVEN = prepared(); print(f'prepared after {time.time() - started:.0f} s; without a defect:', judge(program(W / 'none'), GIVEN), flush=True)
    missed, desktop = [], []
    with cf.ThreadPoolExecutor(8) as pool:
        for n, verdict in pool.map(one, numbers):
            if verdict == (0, 0): missed.append(n)
            elif isinstance(verdict, tuple) and verdict[0] == 0: desktop.append(n)
            print(n, M[n][0], repr(M[n][1][:70]), '->', repr(M[n][2][:70]), ':', 'MISSED' if verdict == (0, 0) else verdict, flush=True)
    print(f'{len(numbers)} defects, missed {missed}, only on the desktop {desktop}, {time.time() - started:.0f} s')
