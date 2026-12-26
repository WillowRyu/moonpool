"""Plants defects in the iOS host adapter, one at a time, and runs its Node tests against each copy."""
import os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
REPO = Path(__file__).resolve().parents[3]; W = Path(__file__).resolve().parent / 'build/adapter'
ADAPTER = 'native/ios/Sources/MoonpoolHostRuntime/Resources/moonpool/host-adapter.js'
source = (REPO / ADAPTER).read_text()
M = [
 ("if (typeof nativeSink !== 'function' || typeof nativeAsk !== 'function') {", "if (typeof nativeSink !== 'function') {"),
 ("if (typeof nativeSink !== 'function' || typeof nativeAsk !== 'function') {", "if (typeof nativeAsk !== 'function') {"),
 ("root.MoonpoolNativeHost.parseNativeHostConfig(text)", "JSON.parse(text)"),
 ("providers = JSON.parse(providersText);", "providers = ['profile', 'storage', 'nativeService'];"),
 ("idle = createEndpoint({ documentGeneration: '1', isActive: () => false, sendText() {} });", "idle = null;"),
 ("if (error?.name === 'ManifestError') {", "if (false) {"),
 ("if (error?.name === 'ManifestError') {", "if (true) {"),
 ("      // A configuration failure is terminal for this runtime.\n      retire();\n", ""),
 ("return current?.documentGeneration === documentGeneration ? null : 'stale';", "return null;"),
 ("return current?.documentGeneration === documentGeneration ? null : 'stale';", "return current ? null : 'stale';"),
 ("return phase === 'retired' ? 'retired' : 'refused';", "return 'refused';"),
 ("      return refusal(documentGeneration);\n    }\n    endDocument();\n", "      return refusal(documentGeneration);\n    }\n"),
 ("const isActive = () => current === admitted;", "const isActive = () => true;"),
 ("const isActive = () => current === admitted;", "const isActive = () => current !== null;"),
 ("calls += 1;", "calls = admitted.calls.size + 1;"),
 ("ask(documentGeneration, call, method, args);", "ask('1', call, method, args);"),
 ("ask(documentGeneration, call, method, args);", "ask(documentGeneration, '1', method, args);"),
 ("ask(documentGeneration, call, method, args);", "ask(documentGeneration, call, method, args.map((text) => text.toWellFormed()));"),
 ("admitted.calls.set(call, { resolve, reject });", ""),
 ("            if (isActive()) {\n              send(documentGeneration, text);\n            }\n", "            send(documentGeneration, text);\n"),
 ("    } catch (error) {\n      retire();\n      throw error;\n    }\n    return 'admitted';", "    } catch (error) {\n      throw error;\n    }\n    return 'admitted';"),
 ("    if (refused !== null) {\n      return refused;\n    }\n    const pending", "    const pending"),
 ("return 'unknown';", "return 'answered';"),
 ("current.calls.delete(call);", ""),
 ("if (text === undefined) {\n      pending.reject", "if (!text) {\n      pending.reject"),
 ("pending.reject(new Error('the native provider failed'));", "pending.resolve('null');"),
 ("pending.reject(new Error('the native provider failed'));", ""),
 ("if (typeof text === 'string' && isWellFormed.call(text)) {", "if (typeof text === 'string') {"),
 ("isWellFormed.call(text)", "text.isWellFormed()"),
 ("    retire();\n    target(documentGeneration, undefined);", "    target(documentGeneration, undefined);"),
 ("    retire();\n    target(documentGeneration, undefined);", "    retire();"),
 ("    phase = 'retired';\n    sink = null;", "    sink = null;"),
 ("    phase = 'retired';\n    sink = null;", "    phase = 'retired';"),
 ("    ask = null;\n    config = null;", "    config = null;"),
 ("    config = null;\n    idle = null;\n    endDocument();", "    idle = null;\n    endDocument();"),
 ("    idle = null;\n    endDocument();\n  }", "    endDocument();\n  }"),
 ("    idle = null;\n    endDocument();\n  }", "    idle = null;\n  }"),
 ("await (current?.endpoint ?? idle).notifyEnvironmentChanged(changes);", "await current?.endpoint.notifyEnvironmentChanged(changes);"),
 ("await (current?.endpoint ?? idle).notifyEnvironmentChanged(changes);", "await idle.notifyEnvironmentChanged(changes);"),
 ("config.environment = { ...config.environment, ...changes };", ""),
 ("config.environment = { ...config.environment, ...changes };", "config.environment = changes;"),
 ("        get environment() {\n          return config.environment;\n        },\n", "        environment: config.environment,\n"),
 ("createNativeProviders(providers, callNative)", "createNativeProviders(['profile'], callNative)"),
 ("    current = null;\n    ending?.endpoint?.close();", "    ending?.endpoint?.close();\n    current = null;"),
 ("    ending?.endpoint?.close();\n", ""),
 (".catch(capture);", ".catch(() => {});"),
 ("        throw new TypeError('queueMicrotask requires a function');\n", ""),
 ("          callback();\n", "          return callback();\n"),
 ("typeof isWellFormed === 'function'", "true"),
 ("    if (phase !== 'loaded') {\n      throw new Error('load check runs before configuration');\n    }\n", ""),
 ("    if (phase === 'retired') {\n      throw new Error('runtime is retired');\n    }\n", ""),
 ("    if (phase !== 'loaded') {\n      throw new Error('runtime is already configured');\n    }\n", ""),
 ("sink: sink !== null,", "sink: true,"),
 ("document: current?.documentGeneration ?? null,", "document: null,"),
 ("      await current.endpoint.notifyLifecycle(state);\n", ""),
 ("      await current.endpoint.notifyLifecycle(state);\n", "      current.endpoint.notifyLifecycle(state);\n"),
 ("value: Object.freeze({", "value: ({"),
 ("captur" + "edDiagnostics: diagnostics - before", "capturedDiagnostics: 1"),
]
def tree(n, text):
    folder = W / f'm{n:02d}'; shutil.rmtree(folder, ignore_errors=True)
    (folder / ADAPTER).parent.mkdir(parents=True); (folder / ADAPTER).write_text(text)
    shutil.copyfile(REPO / 'native/ios/host-adapter.test.mjs', folder / 'native/ios/host-adapter.test.mjs')
    (folder / 'native/ios/LoaderApp').symlink_to(REPO / 'native/ios/LoaderApp')
    (folder / 'native/android').symlink_to(REPO / 'native/android'); (folder / 'native-runtime').symlink_to(REPO / 'native-runtime')
    (folder / 'packages').symlink_to(REPO / 'packages')
    return folder
def judge(n):
    if n < 0: text = source
    else:
        old, new = M[n]
        if source.count(old) != 1: return n, f'NOT PLACED {source.count(old)}'
        text = source.replace(old, new)
    folder = tree(n + 1, text)
    r = subprocess.run(['nice', '-n', '15', 'node', '--test', 'native/ios/host-adapter.test.mjs'], cwd=folder, capture_output=True, text=True, timeout=120)
    failed = [line.strip()[:110] for line in r.stdout.splitlines() if line.strip().startswith(('✖', 'not ok'))]
    return n, 'passes' if r.returncode == 0 else f'{len(failed)} fail: {failed[:1]}'
numbers = [int(a) for a in sys.argv[1:]] or list(range(-1, len(M)))
missed = []
with ThreadPoolExecutor(3) as pool:
    for n, verdict in pool.map(judge, numbers):
        what = 'as it is' if n < 0 else f'{M[n][0].strip()[:60]!r} -> {M[n][1].strip()[:50]!r}'
        if n >= 0 and verdict in ('passes',): missed.append(n)
        print(n, what, ':', verdict)
print(len(M), 'defects, missed', missed)
