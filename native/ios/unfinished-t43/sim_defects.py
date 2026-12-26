"""Plants each defect into a copy of the tree, builds the app and runs its scenarios on the owned simulator. The copy's own verifier judges.
Usage: sim_defects.py [numbers…]     (the simulator has to be booted: use on_simulator.sh)"""
import concurrent.futures as cf, json, os, queue, shutil, subprocess, sys, threading, time
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]
W = Path(__file__).resolve().parent / 'build/trees'
BUILDERS = 3
SKIP = shutil.ignore_patterns('.build', 'build', '.gradle', '*.apk', 'results', 'node_modules', '__pycache__')
def tree(folder):
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(REPO / 'native/ios', folder / 'native/ios', ignore=SKIP)
    (folder / 'native/ios/results').mkdir()
    android = folder / 'native/android'; android.mkdir()
    for script in (REPO / 'native/android').glob('*.py'): shutil.copyfile(script, android / script.name)
    for assets in ['bridge-app', 'reference-app', 'loader-app']:
        source = REPO / 'native/android' / assets / 'src/main/assets'
        if source.exists(): shutil.copytree(source, android / assets / 'src/main/assets')
    for name in ['native/shared', 'native-runtime/dist', 'packages/protocol/test/fixtures', 'experiments/native-cookie-profile']:
        shutil.copytree(REPO / name, folder / name, ignore=SKIP)
    return folder / 'native/ios'
DRIVER = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
import build
def prepare_host_runtime(): build.copy_script(build.TARGET, 'host.js', build.HOST_BUNDLE, {'hostAdapter': 'host-adapter.js', 'hostBundle': 'host.js'})
build.prepare_host_runtime = prepare_host_runtime
import simulator
def export(self, report, prefix):
    report.pop('seconds', {}); (build.ROOT / 'results' / f'{prefix}-{self.run}.json').write_text(json.dumps(report, ensure_ascii=False))
simulator.InstalledApp.export = export
module, arguments = sys.argv[2], sys.argv[3:]
sys.argv = [module, *arguments]
if module.startswith('verify'):
    verifier = __import__(module); prefix, runs = arguments[0], arguments[1:]
    if module == 'verify_t39':
        import inspect
        def verify(report, run):
            for name in ['build', 'identities', 'manifests', 'store_binding', 'loader', 'pages', 'files', 'scheme_tasks', 'shared_resources',
                         'image_registrations', 'image_loading', 'image_requests', 'image_pages', 'image_lifetime', 'store_gate']:
                step = getattr(verifier, name)
                step(report, f'loader/{run}', *[run][:len(inspect.signature(step).parameters) - 2])
        verifier.verify = verify
    for run in runs:
        report = json.loads((build.ROOT / 'results' / f'{prefix}-{run}.json').read_text())
        try: verifier.verify(report, run)
        except AssertionError as error: print('FAILS', error); break
        except Exception as error: print('FAILS', type(error).__name__, error); break
    else: print('PASSES')
else: __import__(module).main()
'''
def drive(ios, module, *arguments, timeout=240):
    return subprocess.run(['nice', '-n', '10', sys.executable, '-B', '-c', DRIVER, str(ios), module, *arguments], capture_output=True, text=True, timeout=timeout)
KINDS = {  # build script, run script, verifier, report
    'providers': ('build_t41', 'run_t43', 'verify_t43', 'providers'),
    'services': ('build_t41', 'run_t43_services', 'verify_t43_services', 'services'),
    'bridge': ('build_t41', 'run_t41', 'verify_t41', 'bridge'),
    'loader': ('build_t39', 'run_t39', 'verify_t39', 'loader'),
    'runtime': ('build', 'run_t37', 'verify_t37', 'ios'),
}
HR, HP, HA = ('Sources/MoonpoolHostRuntime/' + name for name in ['PortalHostRuntime.swift', 'HostProviders.swift', 'Resources/moonpool/host-adapter.js'])
BP, PW = 'GuestBridge/Sources/MoonpoolGuestBridge/BridgedPortals.swift', 'PortalWeb/Sources/MoonpoolPortalWeb/PortalWeb.swift'
CC = 'NativeHTTP/Sources/MoonpoolNativeHTTP/CredentialFreeClient.swift'
NS = 'NativeHTTP/Sources/MoonpoolNativeHTTP/NativeSession.swift'
M = [  # what runs, file, old, new, …
 (['providers'], None),
 (['services'], None),
 (['providers'], HP, '(profile == nil ? [] : ["profile"])', '["profile"]'),
 (['providers'], HP, 'return { try await answer.value ?? "null" }', 'return { try await answer.value ?? "" }'),
 (['providers'], HP, 'key: StorageKey(arguments[0]), value: arguments[1] as String)', 'key: StorageKey(arguments[0] as String), value: arguments[1] as String)'),
 (['providers'], HP, 'let answer = storage.set(miniAppId: miniAppId, key: StorageKey(arguments[0]), value: arguments[1] as String)\n            return { try await answer.value; return "" }', 'let answer = storage.set(miniAppId: miniAppId, key: StorageKey(arguments[0]), value: arguments[1] as String)\n            return { _ = answer; return "" }'),
 (['providers'], HP, 'let answer = storage.delete(miniAppId: miniAppId, key: StorageKey(arguments[0]))\n            return { try await answer.value; return "" }', 'let answer = storage.delete(miniAppId: miniAppId, key: StorageKey(arguments[0]))\n            return { _ = answer; return "" }'),
 (['providers'], HP, 'let answer = storage.delete(miniAppId: miniAppId, key: StorageKey(arguments[0]))\n            return { try await answer.value; return "" }', 'let key = StorageKey(arguments[0])\n            return { try await storage.delete(miniAppId: miniAppId, key: key).value; return "" }'),
 (['providers'], HR, 'Task.detached { answer(try? await work()) }', 'Task.detached { [providers, miniAppId] in answer(try? await providers.start(miniAppId: miniAppId, method: call.method, arguments: call.arguments)()) }; _ = work'),
 (['providers'], HR, 'whileServing(call.documentGeneration, \\.providerCalls, \\.staleProviderCalls) { start(call) }', 'start(call); status.withLock { $0.counters.providerCalls += 1 }'),
 (['providers'], HR, '            if isCurrent { body() }\n        }\n', '            guard isCurrent else { return }\n        }\n        if status.withLock({ $0.document == documentGeneration }) { body() }\n'),
 (['providers'], HR, '''        guard isServing(call.documentGeneration) else {
            count { $0.staleProviderAnswers += 1 }
            return
        }
''', ''),
 (['providers'], HR, 'if text == nil { count { $0.failedProviderCalls += 1 } }\n', ''),
 (['providers'], HR, '(text.map { [$0] } ?? [])', '[text ?? "null"]'),
 (['providers'], HR, 'status.withLock { $0.counters.staleProviderAnswers += 1 }\n            }\n        }\n', '}\n        }\n'),
 (['providers'], HR, 'miniAppId = configuration.miniAppId\n', 'miniAppId = "com.example.provider.a"\n'),
 (['providers', 'bridge'], HR, '        case "invalid manifest":\n            retire(.manifestInvalid)\n', ''),
 (['providers'], BP, 'cause == .manifestInvalid ? .manifestInvalid : .hostRuntimeFailed', '.hostRuntimeFailed'),
 (['services'], HR, 'let isCurrent = { @Sendable [weak self] in self?.isServing(call.documentGeneration) ?? false }', 'let isCurrent = { @Sendable in true }'),
 (['services'], HR, 'self?.isServing(call.documentGeneration) ?? false', 'self?.isServing(call.documentGeneration) ?? true'),
 (['services'], HR, 'call.method.hasPrefix("http.") || call.method.hasPrefix("cookies.")', 'call.method.hasPrefix("http.")'),
 (['services'], HR, '(service == nil ? [] : ["nativeService"])', '["nativeService"]'),
 (['services'], BP, 'NativeSessions.shared.of(app.identity.id)', 'NativeSessions().of(app.identity.id)'),
 (['services'], BP, 'NativeSessions.shared.of(app.identity.id)', 'NativeSessions.shared.of("")'),
 (['services'], PW, 'guard let services = ServiceOrigins(registration.services) else { throw .invalidServiceRegistration }', 'guard let services = ServiceOrigins(registration.services) ?? ServiceOrigins([]) else { throw .invalidServiceRegistration }'),
 (['services'], CC, 'configuration.urlCredentialStorage = nil', 'configuration.urlCredentialStorage = .shared'),
 (['loader'], None),
 (['loader'], CC, 'configuration.protocolClasses = []\n', ''),
 (['loader'], CC, 'configuration.urlCredentialStorage = nil', 'configuration.urlCredentialStorage = .shared'),
 (['loader'], CC, 'configuration.httpCookieStorage = nil\n        configuration.httpShouldSetCookies = false\n        configuration.httpCookieAcceptPolicy = .never\n', 'configuration.httpCookieStorage = .shared\n'),
 (['loader'], CC, 'configuration.timeoutIntervalForRequest = secondsWithoutProgress\n', ''),
 (['loader'], CC, 'SecTrustSetNetworkFetchAllowed(trust, false) == errSecSuccess', 'SecTrustSetNetworkFetchAllowed(trust, true) == errSecSuccess'),
 (['loader'], CC, 'configuration.usesClassicLoadingMode = true', 'configuration.usesClassicLoadingMode = false'),
 (['loader'], CC, 'configuration.tlsMinimumSupportedProtocolVersion = .TLSv12\n', ''),
 (['services'], NS, '        guard let publicSuffixes = PublicSuffixList.packaged else { return nil }\n        // SPEC section 5.2: nobody hears this answer. The first call waits some time for the list, so\n        // this comes after it.\n        guard call.isCurrent() else { return Outcome.network }\n', '        guard call.isCurrent() else { return Outcome.network }\n        guard let publicSuffixes = PublicSuffixList.packaged else { return nil }\n'),
]
def prepare(n):
    started = time.time(); kinds, file, *change = M[n] if len(M[n]) > 2 else (*M[n], None)[:2]
    ios = tree(W / f'm{n:02d}')
    if file:
        old, new = change; path = ios / file; text = path.read_text()
        if text.count(old) != 1: return n, f'not placed: {text.count(old)}'
        path.write_text(text.replace(old, new))
    result = drive(ios, KINDS[kinds[0]][0], '--jobs', '4')
    if result.returncode: return n, 'does not build: ' + next((line for line in (result.stdout + result.stderr).splitlines() if 'error:' in line), (result.stdout + result.stderr)[-300:])[-300:]
    return n, None
def judge(n):
    ios = W / f'm{n:02d}/native/ios'; verdicts = []
    for kind in M[n][0]:
        _, run, verify, report = KINDS[kind]
        ran = drive(ios, run, '--run', 'first')
        if ran.returncode: verdicts.append(f'{kind}: stopped: {(ran.stdout + ran.stderr).strip().splitlines()[-1][-200:]}'); continue
        verdicts.append(f'{kind}: ' + (drive(ios, verify, report, 'first').stdout.strip() or '?')[:240])
    return verdicts
if __name__ == '__main__':
    numbers = [int(a) for a in sys.argv[1:]] or list(range(len(M)))
    started = time.time(); W.mkdir(parents=True, exist_ok=True); missed = []
    with cf.ThreadPoolExecutor(BUILDERS) as pool:
        for n, failed in pool.map(prepare, numbers):
            verdicts = [failed] if failed else judge(n)
            what = 'as it is' if len(M[n]) < 3 else f'{M[n][1].split("/")[-1]} {M[n][2][:70]!r} -> {M[n][3][:70]!r}'
            if all(verdict.endswith('PASSES') for verdict in verdicts) and len(M[n]) > 2: missed.append(n)
            print(n, what, ':', verdicts, f'{time.time() - started:.0f} s', flush=True)
            shutil.rmtree(W / f'm{n:02d}', ignore_errors=True)
    print(f'{len(numbers)} defects, missed {missed}, {time.time() - started:.0f} s')
