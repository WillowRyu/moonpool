"""Runs the service cases on the desktop JVM. Usage: desk.py [--no-build] [case-prefix…]"""
from pathlib import Path
import json, os, subprocess, sys, time
HERE = Path(__file__).resolve().parent; A = HERE.parent; W = A.parents[1]
# Everything this writes goes to an ignored folder.
S = A / 'build/t42-desktop'; S.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(A))
from t42_fixture import Fixture
from t38_fixture import TLS
import verify_t42_services as V
import verify_t40
G = Path.home() / '.gradle/caches/modules-2/files-2.1'
def jar(pattern): return str(next(G.glob(pattern)))
LIBS = [str(W / 'experiments/native-cookie-parser-comparison/local-results/deps/okhttp-jvm-5.5.1.jar'),
        jar('com.squareup.okio/okio-jvm/3.18.1/*/okio-jvm-3.18.1.jar'), jar('org.json/json/*/*/json-*.jar')]
ANDROID = str(Path.home() / 'Library/Android/sdk/platforms/android-37.0/android.jar')
KOTLINC = '/Applications/Android Studio.app/Contents/plugins/Kotlin/kotlinc/bin/kotlinc'
def build(out, http=A / 'native-http/src/main/kotlin/org/moonpool/android/http'):
    sources = [*map(str, sorted(http.glob('*.kt'))), str(A / 'bridge-app/src/main/kotlin/org/moonpool/android/bridge/ServiceCases.kt'), str(HERE / 'Main.kt')]
    r = subprocess.run(['nice', '-n', '15', KOTLINC, '-jvm-target', '17', '-cp', ':'.join([*LIBS, ANDROID]), '-include-runtime', '-d', str(out), *sources],
                       capture_output=True, text=True)
    if r.returncode: raise SystemExit(r.stderr)
    if 'warning' in r.stderr: print(r.stderr)
def trust():
    store = S / 'trust.p12'
    store.unlink(missing_ok=True)
    subprocess.run(['keytool', '-importcert', '-noprompt', '-alias', 'ca', '-file', str(TLS / 'ca.pem'), '-keystore', str(store), '-storetype', 'PKCS12', '-storepass', 'changeit'], check=True, capture_output=True)
    return store
KERNEL = ('scope', 'unknown', 'unavailable')
def on_desktop(step):
    e = step.get('error')
    return not (e in KERNEL or (e == 'invalidParams' and step.get('call') != 'cookies.delete'))
def file_for(prefixes):
    file = json.loads(json.dumps(V.SERVICES))
    file['cases'] = [c for c in file['cases'] if 'by' not in c and (not prefixes or c['id'].startswith(tuple(prefixes)))]
    for c in file['cases']: c['steps'] = [s for s in c['steps'] if on_desktop(s)]
    return file
def run(jarfile, file, store, name='out'):
    f = Fixture(file['cases'])
    places = f.places
    (S / f'{name}-in.json').write_text(json.dumps({'file': file, 'places': places}))
    out = S / f'{name}.json'; out.unlink(missing_ok=True)
    cp = ':'.join([str(jarfile), *LIBS])
    r = subprocess.run(['nice', '-n', '15', 'java', '-Xmx256m', f'-Djavax.net.ssl.trustStore={store}', '-Djavax.net.ssl.trustStorePassword=changeit', '-cp', cp,
                        'org.moonpool.android.bridge.MainKt', str(S / f'{name}-in.json'), str(W / 'native/shared/assets/moonpool/public_suffix_list.dat'), str(out)],
                       capture_output=True, text=True, timeout=170)
    f.close()
    return r, places, json.loads(out.read_text()) if out.exists() else None, f.receipts
def compared(outcomes):
    """In the shape a page sees: the kernel turns the kinds into errors."""
    return {k: [V.error(o['kind'], 'http.request') if o and o.get('kind', 'failed') != 'failed' else o for o in v] for k, v in outcomes.items()}
if __name__ == '__main__':
    args = sys.argv[1:]
    t = time.time()
    if '--no-build' in args: args.remove('--no-build')
    else: build(S / 'svc.jar'); print(f'built in {time.time()-t:.0f} s')
    file = file_for(args)
    t = time.time()
    r, places, outcomes, receipts = run(S / 'svc.jar', file, trust())
    print(r.stdout[-3000:], r.stderr[-3000:], f'ran in {time.time()-t:.1f} s')
    # Failures of the checks are listed, all of them.
    failed = []
    def require(ok, text):
        verify_t40.checks += 1
        if not ok: failed.append(text)
    V.require = require
    V.outcomes(file['cases'], V.Expected(places), compared(outcomes), 'desktop')
    V.receipts(file['cases'], V.Expected(places), receipts, 'desktop')
    print(verify_t40.checks, 'checks,', len(failed), 'failed'); print('\n'.join(failed[:40]))
