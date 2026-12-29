"""Plants defects in the iOS library one group at a time, runs the check that should notice and says what noticed them.

Every file gets its old text back, also after a failure. Kinds: storage and sessions run on the Mac, model runs the two
model stages of the loader app, app runs all of T50. The owned simulator has to be booted for the last two."""
import importlib, json, os, pathlib, re, signal, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[3]
A = ROOT / 'native/ios'
sys.path.insert(0, str(A))
D = 'Sources/MoonpoolHostRuntime/DeviceStorage.swift'
V = 'Sources/MoonpoolHostRuntime/ValueDatabase.swift'
H = 'NativeHTTP/Sources/MoonpoolNativeHTTP/'
P = 'PortalWeb/Sources/MoonpoolPortalWeb/'
R = P + 'PortalRegistry.swift'
G = P + 'StoreGate.swift'
B = 'GuestBridge/Sources/MoonpoolGuestBridge/BridgedPortals.swift'
NEW = '        try record(identity, .new, related.first?.account ?? StoredBinding.nobody)\n'
STAGES = ('LoaderApp/LoaderScenario.swift', 'for (name, body) in stages {', 'for (name, body) in stages where name.hasSuffix("Model") {')
DEFECTS = {
 'storage': [
  ('a stored value is not flushed', [(V, 'value = excluded.value", key, value)\n        try flushLog()\n', 'value = excluded.value", key, value)\n')]),
  ('a deletion is not flushed', [(V, 'WHERE key = ?1", key)\n        try flushLog()\n', 'WHERE key = ?1", key)\n')]),
  ('keys as text', [(D, 'Data(utf16.flatMap { [UInt8($0 >> 8), UInt8(truncatingIfNeeded: $0)] })', 'Data(String(decoding: utf16, as: UTF16.self).utf8)')]),
  ('an erasing waits for the changes before it', [(D, 'guard erasings.withLock({ $0 }) == before else', 'guard erasings.withLock({ $0 }) >= min(before, 0) else')]),
  ('an erasing leaves the log', [(D, 'where own.hasPrefix(name)', 'where own == name')]),
  ('no limit for a file', [(V, '        _ = try run("PRAGMA max_page_count = \\(Self.maxOctets / pageOctets)")\n', '        _ = pageOctets\n')]),
  ('a full device is only what SQLite calls full', [(D, 'return !hasRoom()', 'return false')]),
  ('a failed flush can count as no room', [(D, '        if error is NotFlushed { return false }\n', '')]),
  ('a failed flush is not told', [(V, 'catch { throw NotFlushed(cause: error) }', 'catch { }')]),
  ('another flush does after any error', [(V, '|| [ENOTSUP, EINVAL, ENOTTY].contains(errno) && fsync', '|| fsync')]),
  ('the new files are not flushed as entries', [(D, '        try Self.flush(directory)\n        opened', '        opened')]),
  ('the new directory is not flushed as an entry', [(D, '        for place in changed.dropFirst() { try flush(place) }\n', '')]),
  ('an erasing is not flushed', [(D, 'if FileManager.default.fileExists(atPath: directory.path) { try ValueFile.flush(directory) }', '')]),
  ('values are in backups', [(D, 'values.isExcludedFromBackup = true', 'values.isExcludedFromBackup = false')]),
 ],
 'sessions': [
  ('an old file stays when a write fails', [(H + 'NativeSession.swift', '            _ = discard()\n        }\n        file.change', '        }\n        file.change')]),
  ('the mark of an ended session is not read', [(H + 'SessionFile.swift', '        if try DurableFile.exists(ended) { try delete() }\n', '')]),
  ('a file that cannot be read counts as empty', [(H + 'NativeSession.swift', 'let left = try? file.read()', 'let left: [Cookie]? = (try? file.read()) ?? []')]),
  ('cookies without an expiry are written', [(H + 'NativeSession.swift', 'state.jar.entries.filter { $0.expiry != nil }', 'state.jar.entries')]),
  ('answered before the write', [(H + 'NativeSession.swift', 'guard state.unfinished > 0 else { return answer(outcome) }', 'guard state.unfinished < 0 else { return answer(outcome) }')]),
  ('a call does not wait for a write that it can see', [(H + 'NativeSession.swift', 'guard state.unfinished > 0 else { return answer(outcome) }', 'guard state.changes != before else { return answer(outcome) }'), (H + 'NativeSession.swift', '            let outcome = step(&state.jar, clock())\n', '            let before = state.changes\n            let outcome = step(&state.jar, clock())\n')]),
  ('a late reading brings the old session back', [(H + 'NativeSession.swift', '            guard state.generations == 0 else { return }\n', '')]),
  ('a file is read once only', [(H + 'NativeSession.swift', 'return state.isLoaded = false', 'return')]),
  ('a new file is not flushed', [(H + 'DurableFile.swift', '        try flush(next)\n', '')]),
  ('a file that took its place is not flushed', [(H + 'DurableFile.swift', 'throw POSIXError.last }\n        try flush(directory)\n', 'throw POSIXError.last }\n        _ = directory\n')]),
  ('a deletion is not flushed', [(H + 'SessionFile.swift', '        _ = try DurableFile.delete(file)\n        try DurableFile.flush(directory)\n', '        _ = try DurableFile.delete(file)\n')]),
  ('another flush does after any error', [(H + 'DurableFile.swift', '|| [ENOTSUP, EINVAL, ENOTTY].contains(errno) && fsync', '|| fsync')]),
  ('cookies are in backups', [(H + 'DurableFile.swift', 'values.isExcludedFromBackup = true', 'values.isExcludedFromBackup = false')]),
 ],
 'model': [
  ('the record names the next account before the last one is gone', [(R, NEW, NEW.replace('related.first?.account ?? StoredBinding.nobody', 'opening.account.key'))]),
  ('nothing is noted before the store is removed', [(R, NEW, '')]),
  ('the native session stays', [(R, 'do { try await sessions.of(identity.id).erase() } catch { return false }', '_ = sessions')]),
  ('an erased app keeps its record', [(R, '(try? record(identity, .new, StoredBinding.nobody)) != nil', 'true')]),
  ('an erasing is not noted', [(R, 'do { try records.begin(erasing) } catch { throw .notRecorded }', '_ = records')]),
  ('an app is done before the values are gone', [(R, 'guard await empty(identity), await valuesAreGone.value else', 'guard await empty(identity) else')]),
  ('every app waits for the whole erasing', [(R, 'if let work = opening.gate.work { return (work, concerned == nil ? .storeUnavailable : .erasingUnfinished) }', '')]),
  ("an account's erasing is only about the account", [(R, 'account == erased || stored.contains { $0.account == erased.key }', 'account == erased')]),
  ('two accounts at once', [(G, 'guard live.allSatisfy({ $0.account == account }), reservations.allSatisfy({ $0.account == account }) else', 'guard live.isEmpty || true else')]),
  ('records that cannot be read name nobody', [(R, 'try records.bindings().filter { $0.account == account.key }', '((try? records.bindings()) ?? []).filter { $0.account == account.key }')]),
  ('stores that cannot be told are none', [(R, 'guard let exists = existing?.contains(identity.storeID) else { throw .storeUnavailable }', 'let exists = existing?.contains(identity.storeID) ?? false')]),
 ],
 'app': [
  ('two accounts at once', [(G, 'guard live.allSatisfy({ $0.account == account }), reservations.allSatisfy({ $0.account == account }) else', 'guard live.isEmpty || true else')]),
  ('an erasing does not end what is being opened for the account', [(R, '        if case .account(let account) = erasing { StoreGate.end(account, .dataErased) }\n', '')]),
  ('an unfinished erasing waits to be asked', [(B, '        self.service = service\n        web.resumeErasings(values: eraseValues)\n', '        self.service = service\n')]),
  ('no account is the account none', [(P + 'MiniAppIdentity.swift', 'static let noAccounts = HostAccount(key: "none")', 'static let noAccounts = HostAccount("none")!')]),
  ('a store that comes back stays', [(P + 'WebKitStores.swift', 'while await mayExist(id) {', 'if await mayExist(id) {')]),
  ('an empty list is believed', [(P + 'WebKitStores.swift', 'if identifiers.isEmpty {', 'if false {')]),
  ('nobody waits for what the last page has asked for', [(R, '        await StoreGate.of(identity.storeID).pagesAreGone()\n', '')]),
 ],
}

def plant(changes):
    old = {}
    for file, before, after in changes:
        path = A / file
        old.setdefault(path, path.read_text())
        text = path.read_text()
        if text.count(before) != 1: raise SystemExit(f'{file}: {text.count(before)} places for {before[:60]}')
        path.write_text(text.replace(before, after))
    return old

def run(*command):
    # A defect can make a check wait for ever. Its own programs end with it.
    done = subprocess.Popen([sys.executable, '-B', *command], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            start_new_session=True)
    try: text, code = done.communicate(timeout=600)[0], done.returncode
    except subprocess.TimeoutExpired:
        os.killpg(done.pid, signal.SIGKILL)
        text, code = done.communicate()[0] + '\nerror: HUNG', 1
    return code, re.sub(r'\x1b\[[0-9;]*m', '', text)

def failures(kind):
    """What the verifier finds, all of it."""
    found = []
    def note(passed, what):
        if not passed: found.append(what)
    if kind == 'model':
        import verify_t39 as v
        v.require = note
        report = json.loads((A / 'results/loader-first.json').read_text())
        if 'error' in report: found.append(str(report['error'])[:200])
        checks = [lambda: v.account_model(report, '')] if 'accountModel' in report else []
    else:
        import verify_t50 as v
        v.require = note; v.bridge.build = lambda *a: None
        report = json.loads((A / 'results/durability-first.json').read_text())
        checks = [lambda: v.verify(report, '')]
    for check in checks:
        try: check()
        except Exception as error: found.append(f'{type(error).__name__} {error}')
    return found

def main():
    for kind in sys.argv[1:]:
        kind, _, only = kind.partition(':')
        for number, (name, changes) in enumerate(DEFECTS[kind]):
            if only and str(number) != only: continue
            old = {}
            try:
                old = plant([*changes, *([STAGES] if kind == 'model' else [])])
                if kind in ('storage', 'sessions'):
                    code, text = run(str(A / f'check_t50_{kind}.py'))
                    lines = [line for line in text.splitlines() if 'FAILED' in line or 'failed' in line or 'error' in line]
                    result = lines[:4] or (['STOPPED ' + text.strip()[-300:]] if code else ['NOT NOTICED'])
                else:
                    script = {'model': ('build_t39.py', 'run_t39.py'), 'app': ('build_t41.py', 'run_t50.py')}[kind]
                    code, text = run(str(A / script[0]))
                    if not code: code, text = run(str(A / script[1]), '--run', 'first')
                    result = ['STOPPED ' + text.strip().splitlines()[-1][:300]] if code else failures(kind)[:4] or ['NOT NOTICED']
            finally:
                for path, text in old.items(): path.write_text(text)
            print(f'{kind}:{number} {name}:', *[' - ' + one[:230] for one in result], sep='\n', flush=True)

main()
