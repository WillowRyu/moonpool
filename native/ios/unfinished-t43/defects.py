"""Plants each defect into its own copy of the iOS service library and runs the service cases on each.
Usage: defects.py [numbers…]"""
import concurrent.futures as cf, json, shutil, sys, threading, time
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verify_t43_services as V  # first: the iOS scripts have to win over those of the same name on Android
import desk, t43_services
A = V.android
X, S, N, C, U = 'ServiceExchange.swift', 'NativeSession.swift', 'NativeServices.swift', 'CredentialFreeClient.swift', 'ServiceURL.swift'
M = [
 (X, 'maxBodyBytes = 2 << 20', 'maxBodyBytes = 1 << 20'),
 (X, 'maxBodyBytes = 2 << 20', 'maxBodyBytes = (2 << 20) - 1'),
 (X, 'maxBodyBytes = 2 << 20', 'maxBodyBytes = (2 << 20) + 1'),
 (X, '["cache-control", "www-authenticate"]', '["cache-control"]'),
 (X, '["cache-control", "www-authenticate"]', '["www-authenticate"]'),
 (X, '"content-type": #""[^"]*""#, ', ''),
 (X, '"date": "^[A-Za-z]+,", ', ''),
 (X, '"retry-after": "^[A-Za-z]+,", ', ''),
 (X, '"server": #"\\([^()]*\\)"#', '"server": #"$^"#'),
 (X, '"content-type": #""[^"]*""#', '"content-type": #"$^"#'),
 (X, '"date": "^[A-Za-z]+,"', '"date": "$^"'),
 (X, '"retry-after": "^[A-Za-z]+,"', '"retry-after": "$^"'),
 (X, 'defer { state.hasHeader = true }\n', ''),
 (X, 'if request.method == "POST", request.body?.isEmpty == false { result.setValue("", forHTTPHeaderField: "Content-Type") }\n', ''),
 (X, 'if request.method == "POST", request.body?.isEmpty == false {', 'if request.method != "GET" {'),
 (X, 'for (name, value) in request.headers { result.setValue(value, forHTTPHeaderField: name) }\n', ''),
 (X, 'result.setValue("identity", forHTTPHeaderField: "Accept-Encoding")\n', ''),
 (X, 'result.setValue("identity", forHTTPHeaderField: "Accept-Encoding")\n', 'if request.headers["accept-encoding"] == nil { result.setValue("identity", forHTTPHeaderField: "Accept-Encoding") }\n'),
 (X, 'if !cookies.isEmpty { result', 'do { result'),
 (X, 'if isFirst, !receiveCookies(', '_ = isFirst; if !receiveCookies('),
 (X, 'if isFirst, !receiveCookies(response.value(forHTTPHeaderField: "Set-Cookie") ?? "") { return false }', 'if isFirst { _ = receiveCookies(response.value(forHTTPHeaderField: "Set-Cookie") ?? "") }'),
 (X, 'request.method == "HEAD" || ', ''),
 (X, '[204, 304].contains', '[304].contains'),
 (X, '[204, 304].contains', '[204].contains'),
 (X, 'return !type.lowercased().contains("multipart/x-mixed-replace") && response', '_ = type; return response'),
 (X, 'type.lowercased().contains', 'type.contains'),
 (X, ' && response.isCountable(upTo: Self.maxBodyBytes)', ''),
 (X, 'guard 200...599 ~=', 'guard 100...599 ~='),
 (X, 'guard 200...599 ~=', 'guard 200...999 ~='),
 (X, 'guard 200...599 ~=', 'guard 200...499 ~='),
 (X, 'body.count <= maxBodyBytes, ', ''),
 (X, 'text.utf8.elementsEqual(body),', 'true,'),
 (X, 'if name == "location", isRepeated(value) { return nil }\n', ''),
 (X, 'parts.count.isMultiple(of: $0) && ', ''),
 (X, 'let parts = value.components(separatedBy: ", ")', 'let parts = value.components(separatedBy: ",")'),
 (X, '.contains(",") { continue }', '.contains(",") { }'),
 (X, 'if value.unicodeScalars.contains(where: ["\\r", "\\n", "\\0"].contains) { return nil }\n', ''),
 (X, '["\\r", "\\n", "\\0"]', '["\\r", "\\n"]'),
 (X, 'projected[name] = String(decoding: value.unicodeScalars.map { UInt8(truncatingIfNeeded: $0.value) }, as: UTF8.self)', 'projected[name] = value'),
 (X, 'guard !space.isProxy(), admit(challenge.failureResponse) else', 'guard admit(challenge.failureResponse) else'),
 (X, 'guard !space.isProxy(), admit(challenge.failureResponse) else', 'guard !space.isProxy() else'),
 (X, 'state.withLock { $0.mayConnect = true }\n            return (.rejectProtectionSpace, nil)', 'state.withLock { $0.mayConnect = true }\n            return (.performDefaultHandling, nil)'),
 (X, 'state.withLock { $0.mayConnect = true }\n            return (.rejectProtectionSpace, nil)', 'state.withLock { $0.mayConnect = true }\n            return (.cancelAuthenticationChallenge, nil)'),
 (X, 'state.withLock { $0.mayConnect = true }\n', ''),
 (X, 'return mayConnect ? space.platformCheck : (.cancelAuthenticationChallenge, nil)', '_ = mayConnect; return space.platformCheck'),
 (X, '        if !admit(response) { task.cancel() }\n        return nil', '        if !admit(response) { task.cancel() }\n        return request'),
 (X, '        if !admit(response) { task.cancel() }\n        return nil', '        _ = admit(response)\n        return nil'),
 (X, '        if !admit(response) { task.cancel() }\n        return nil', '        return nil'),
 (X, 'let response = response as? HTTPURLResponse else { return .cancel }\n        state', 'let response = response as? HTTPURLResponse else { return .allow }\n        state'),
 (X, 'guard admit(response), let response = response as? HTTPURLResponse else', 'guard let response = response as? HTTPURLResponse else'),
 (X, 'if count > Self.maxBodyBytes { dataTask.cancel() }', '_ = count'),
 (X, '_ = admit(metrics.transactionMetrics.lazy.compactMap(\\.response).first)', '_ = metrics'),
 (X, 'lazy.compactMap(\\.response).first', 'compactMap(\\.response).last'),
 (X, 'end(error == nil ? response.flatMap { Self.shown($0, body) } : nil)', 'end(response.flatMap { Self.shown($0, body) })'),
 (X, 'session.finishTasksAndInvalidate()\n', ''),
 (C, 'configuration.protocolClasses = []\n', ''),
 (C, 'configuration.httpCookieStorage = nil\n        configuration.httpShouldSetCookies = false\n        configuration.httpCookieAcceptPolicy = .never\n', ''),
 (C, 'configuration.httpCookieStorage = nil\n        configuration.httpShouldSetCookies = false\n        configuration.httpCookieAcceptPolicy = .never\n', 'configuration.httpCookieStorage = .shared\n'),
 (C, 'configuration.urlCredentialStorage = nil', 'configuration.urlCredentialStorage = .shared'),
 (C, 'configuration.urlCache = nil\n        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData', 'configuration.urlCache = .shared; configuration.requestCachePolicy = .returnCacheDataElseLoad'),
 (C, 'configuration.usesClassicLoadingMode = true', 'configuration.usesClassicLoadingMode = false'),
 (C, '["", "identity"].contains(coding)', '[""].contains(coding)'),
 (C, '["", "identity"].contains(coding)', '["", "identity", "br"].contains(coding)'),
 (C, 'guard coding == "gzip", ', 'guard ["gzip", "x-gzip", "deflate"].contains(coding), '),
 (C, 'guard coding == "gzip", ', 'guard '),
 (C, 'value(forHTTPHeaderField: "Transfer-Encoding") == nil,\n', '\n'),
 (C, 'return 0...limit ~= length', 'return 0..<limit ~= length'),
 (C, 'return 0...limit ~= length', 'return 0...(limit * 2) ~= length'),
 (C, 'return 0...limit ~= length', 'return length >= 0'),
 (C, ' ?? "").lowercased()', ' ?? "")'),
 (C, ' ?? "").lowercased()', ' ?? "").uppercased()'),
 (S, 'if let session = sessions[miniAppId] { return session }\n', ''),
 (S, 'sessions[miniAppId] = session\n', ''),
 (S, 'public func of(_ miniAppId: String) -> NativeSession {\n        sessions.withLock', 'public func of(_ name: String) -> NativeSession {\n        let miniAppId = name.isEmpty ? name : ""\n        return sessions.withLock'),
 (S, 'maxRunning = 6', 'maxRunning = 7'),
 (S, 'maxRunning = 6', 'maxRunning = 5'),
 (S, 'state.withLock { $0.generation == nil ? Outcome.sessionReset : step(&$0.jar, clock()) }', 'state.withLock { step(&$0.jar, clock()) }'),
 (S, 'guard let ended = state.generation else { return Outcome.sessionReset }', 'let ended = state.generation ?? 0'),
 (S, 'state.generation = nil\n            state.waiting', 'state.waiting'),
 (S, 'state.waiting = []\n', ''),
 (S, 'for answer in state.unanswered.values { answer(Outcome.sessionReset) }\n', ''),
 (S, 'for answer in state.unanswered.values { answer(Outcome.sessionReset) }', 'for answer in state.unanswered.values { answer(Outcome.network) }'),
 (S, 'do { try clear(&state.jar) } catch { return Outcome.sessionReset }', 'do { try clear(&state.jar) } catch { }'),
 (S, 'do { try clear(&state.jar) } catch { return Outcome.sessionReset }', 'do { try clear(&state.jar) } catch { return Outcome.done }'),
 (S, 'do { try clear(&state.jar) } catch { return Outcome.sessionReset }\n', ''),
 (S, 'state.generation = ended + 1', 'state.generation = ended'),
 (S, 'guard let generation = state.generation else {\n                answer(Outcome.sessionReset)\n                return nil\n            }', 'let generation = state.generation ?? 0'),
 (S, 'state.running += 1\n', ''),
 (S, 'state.waiting.append(call)', 'state.waiting.insert(call, at: state.waiting.startIndex)'),
 (S, 'if next == nil { state.running -= 1 }\n', ''),
 (S, 'if next == nil { state.running -= 1 }', 'state.running -= 1'),
 (S, 'guard call.isCurrent() else { return Outcome.network }\n', ''),
 (S, 'request.usesCookies ? jar.header(for: request.url, now: now) : ""', 'jar.header(for: request.url, now: now)'),
 (S, 'if request.usesCookies { jar.receive(', 'do { jar.receive('),
 (S, 'if request.usesCookies { jar.receive(fields, from: request.url, publicSuffixes, now: now) }\n            } != nil', 'if request.usesCookies { jar.receive(fields, from: request.url, publicSuffixes, now: now) }\n            } != nil || true'),
 (S, '$0.generation == call.generation ?', '$0.generation != nil ?'),
 (S, '{ $0.generation == call.generation ? step(&$0.jar, clock()) : nil }', '{ step(&$0.jar, clock()) }'),
 (S, 'return response.map(Outcome.result) ?? Outcome.network', 'return response.map(Outcome.result) ?? Outcome.sessionReset'),
 (N, 'if method == "http.resetSession" { return answer(session.reset()) }', 'if method == "http.resetSession" { return answer(Outcome.done) }'),
 (N, 'return answer(Outcome.invalidParams) }\n        guard origins', 'return answer(Outcome.denied) }\n        guard origins'),
 (N, 'guard origins.contains(url) else { return answer(Outcome.denied) }\n', ''),
 (N, 'guard origins.contains(url) else { return answer(Outcome.denied) }', 'guard origins.contains(url) else { return answer(Outcome.invalidParams) }'),
 (N, 'method: call.method ?? "GET"', 'method: "GET"'),
 (N, 'headers: call.headers ?? [:]', 'headers: [:]'),
 (N, 'body: call.body,', 'body: nil,'),
 (N, 'body: call.body,', 'body: call.body ?? "",'),
 (N, 'call.credentials == "include"', 'true'),
 (N, 'call.credentials == "include"', 'false'),
 (N, 'Self.readable(jar.readable(for: url, now: now))', 'Self.readable(jar.entries)'),
 (N, 'maxAge: call.maxAge, for', 'maxAge: nil, for'),
 (N, 'for: url, now: now) ? Outcome.done : Outcome.denied', 'for: url, now: now) ? Outcome.done : Outcome.done'),
 (N, 'guard url.matches(identity) else { return answer(Outcome.invalidParams) }\n', ''),
 (N, 'guard url.matches(identity) else { return answer(Outcome.invalidParams) }', 'guard url.matches(identity) else { return answer(Outcome.done) }'),
 (N, 'jar.delete(identity, now: now) ? Outcome.done : Outcome.denied', 'jar.delete(identity, now: now) ? Outcome.done : Outcome.done'),
 (N, 'path: identity.path, hostOnly: identity.hostOnly', 'path: identity.path, hostOnly: true'),
 (N, 'domain: identity.domain, path: identity.path', 'domain: identity.domain, path: "/"'),
 (U, 'func contains(_ url: ServiceURL) -> Bool { approved.contains(url.origin) }', 'func contains(_ url: ServiceURL) -> Bool { approved.contains { ServiceURL($0)!.host == url.host } }'),
 (U, 'func contains(_ url: ServiceURL) -> Bool { approved.contains(url.origin) }', 'func contains(_ url: ServiceURL) -> Bool { approved.contains { url.origin.hasPrefix($0) } }'),
 (U, 'registered.allSatisfy({ ServiceURL($0)?.origin == $0 })', 'registered.allSatisfy({ ServiceURL($0) != nil })'),
 (U, 'if dots == ".." { _ = segments.popLast() }', 'if dots == ".." { }'),
 (U, '.replacing("%2e", with: ".")', ''),
 (U, 'segments.append("")\n', '_ = segments\n'),
 (U, 'pathCharacters.subtracting(["\'"]).union(["?"])', 'pathCharacters.union(["?"])'),
 (U, 'return port == 443 ? "" : ":\\(port)"', 'return ":\\(port)"'),
 (U, 'path = Self.escaped(Self.resolved(target[0]), keeping: Self.pathCharacters)', 'path = Self.escaped(String(target[0]), keeping: Self.pathCharacters)'),
 (U, 'let query = target.count > 1 ? "?" +', 'let query = target.count > 1 && !target[1].isEmpty ? "?" +'),
 (X, 'if Set(response.allHeaderFields.keys) == ["Date", "Max-Age"] { return false }\n', ''),
]
W = desk.WORK / 'defects'
FILE = desk.selected(t43_services.service_cases(), [])
LOCK = threading.Lock()
def own_fields(receipts):
    seen = Counter()
    for event in receipts:
        if 'method' in event and event['step'] not in ('fields',):
            low = {name.lower(): value.strip() for name, value in event['headers']}
            seen[json.dumps({name: low.get(name) for name in ('accept', 'accept-language', 'user-agent')})] += 1
    return json.loads(seen.most_common(1)[0][0])
def failures(places, outcomes, receipts, own):
    failed = []
    with LOCK:
        kept = V.require, A.require, V.OTHERS
        collect = lambda ok, text: ok or failed.append(text)
        V.require = A.require = collect; V.OTHERS = FILE['cases']
        try:
            expected = V.Expected(places, own)
            compared = {k: [A.error(o['kind'], 'http.request') if o and o.get('kind', 'failed') != 'failed' else o for o in v] for k, v in outcomes.items()}
            A.outcomes(FILE['cases'], expected, compared, 'd')
            V.receipts(expected, receipts, 'd')
            collect(receipts.left == [['C06-statuses', 's101']], f'left {len(receipts.left)} {receipts.left[:3]}')
            collect(receipts.asked == [['service.proxy.invalid:443', None]], f'asked {receipts.asked}')
            collect(receipts.registrations == [tried['valid'] for tried in FILE['registrations']], 'registrations')
        except Exception as error: failed.append(repr(error))
        finally: V.require, A.require, V.OTHERS = kept
    return failed
def one(n):
    folder = W / ('none' if n is None else f'm{n:03d}')
    try: program = desk.build(folder, [] if n is None else [M[n]])
    except SystemExit as error: return n, 'does not compile: ' + str(error)[:300], None, None, None
    except AssertionError as error: return n, f'not found: {error}', None, None, None
    try: result, places, outcomes, receipts = desk.run(program, FILE, t43_services.Fixture, timeout=100)
    except Exception as error: return n, f'no end: {type(error).__name__}', None, None, None
    if outcomes is None: return n, 'stopped: ' + (result.stderr.strip().splitlines() or ['?'])[-1][:200], None, None, None
    return n, None, places, outcomes, receipts
if __name__ == '__main__':
    numbers = [int(a) for a in sys.argv[1:]] or list(range(len(M)))
    started = time.time(); shutil.rmtree(W, ignore_errors=True); W.mkdir(parents=True)
    n, verdict, places, outcomes, receipts = one(None)
    assert verdict is None, verdict
    OWN = own_fields(receipts)
    print('without a defect:', failures(places, outcomes, receipts, OWN), OWN, f'{time.time() - started:.0f} s', flush=True)
    missed = []
    with cf.ThreadPoolExecutor(6) as pool:
        for n, verdict, places, outcomes, receipts in pool.map(one, numbers):
            failed = [] if verdict else failures(places, outcomes, receipts, OWN)
            if not verdict and not failed: missed.append(n)
            print(n, M[n][0], repr(M[n][1][:80]), '->', repr(M[n][2][:80]), ':', verdict or (f'{len(failed)} checks: {failed[0][:140]}' if failed else 'MISSED'), flush=True)
            shutil.rmtree(W / f'm{n:03d}', ignore_errors=True)
    print(f'{len(numbers)} defects, missed {missed}, {time.time() - started:.0f} s')
