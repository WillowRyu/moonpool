"""Runs the service cases of T43 on the desktop. Usage: desk.py [case-prefix…]"""
from pathlib import Path
import json, os, shutil, subprocess, sys, tempfile, time
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
IOS, ANDROID = REPO / 'native/ios', REPO / 'native/android'
sys.path[:0] = [str(IOS), str(ANDROID)]
from t38_fixture import certificates
LIBRARY = IOS / 'NativeHTTP/Sources/MoonpoolNativeHTTP'
WORK = HERE / 'build'  # not in Git
OUT = WORK / 'out'
KERNEL = ('scope', 'unknown', 'unavailable')
def on_desktop(step):
    error = step.get('error')
    return not (error in KERNEL or (error == 'invalidParams' and step.get('call') != 'cookies.delete'))
def desktop_library(folder, changes=()):
    """A copy whose trust question is answered for the fixture's own CA, with `changes` (file, old, new)."""
    sources = folder / 'MoonpoolNativeHTTP'
    shutil.rmtree(sources, ignore_errors=True); shutil.copytree(LIBRARY, sources, ignore=shutil.ignore_patterns('Resources'))
    trust = ('CredentialFreeClient.swift', '        return (.performDefaultHandling, nil)\n', '''        let anchor = SecCertificateCreateWithData(nil, try! Data(contentsOf: URL(fileURLWithPath: ProcessInfo.processInfo.environment["CA"]!)) as CFData)!
        SecTrustSetAnchorCertificates(trust, [anchor] as CFArray)
        guard SecTrustEvaluateWithError(trust, nil) else { return (.cancelAuthenticationChallenge, nil) }
        return (.useCredential, URLCredential(trust: trust))
''')
    for file, old, new in [trust, *changes]:
        text = (sources / file).read_text(); assert text.count(old) == 1, (file, old, text.count(old))
        (sources / file).write_text(text.replace(old, new))
    return sorted(sources.glob('*.swift'))
def build(folder, changes=(), extra=()):
    folder.mkdir(parents=True, exist_ok=True)
    swiftc = ['nice', '-n', '10', 'swiftc', '-swift-version', '6', '-warnings-as-errors', '-parse-as-library', '-target', 'arm64-apple-macos15.4']
    name = 'MoonpoolNativeHTTP'
    for command in [
        [*swiftc, '-module-name', name, '-emit-library', '-static', '-emit-module', '-emit-module-path', str(folder / f'{name}.swiftmodule'), '-o', str(folder / f'lib{name}.a'), *map(str, desktop_library(folder, changes))],
        [*swiftc, '-module-name', 'Bench', '-I', str(folder), '-L', str(folder), f'-l{name}', '-o', str(folder / 'bench'), str(HERE / 'Main.swift'), str(IOS / 'BridgeApp/ServiceCases.swift'), *extra],
    ]:
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode: raise SystemExit(result.stderr)
    bundle = folder / f'{name}_{name}.bundle/moonpool'; bundle.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO / 'native/shared/assets/moonpool/public_suffix_list.dat', bundle / 'public_suffix_list.dat')
    der = folder / 'ca.der'
    subprocess.run(['openssl', 'x509', '-in', str(certificates() / 'ca.pem'), '-outform', 'DER', '-out', str(der)], check=True)
    return folder / 'bench'
def run(program, file, fixture_type, timeout=170):
    fixture = fixture_type(file['cases'])
    folder = program.parent
    (folder / 'in.json').write_text(json.dumps({'file': file, 'places': fixture.places}))
    out = folder / 'out.json'; out.unlink(missing_ok=True)
    result = subprocess.run(['nice', '-n', '10', str(program), str(folder / 'in.json'), str(out)], capture_output=True, text=True, timeout=timeout, env=os.environ | {'CA': str(folder / 'ca.der')})
    fixture.close()
    outcomes = json.loads(out.read_text()) if out.exists() else None
    receipts = Receipts(event for event in fixture.receipts if event['case'] != 'C10-host')
    receipts.left, receipts.asked, receipts.registrations = fixture.left, fixture.asked, outcomes and outcomes.pop('registrations')
    return result, fixture.places, outcomes, receipts
class Receipts(list): pass
def selected(file, prefixes):
    file = json.loads(json.dumps(file))
    file['cases'] = [c for c in file['cases'] if 'by' not in c and (not prefixes or c['id'].startswith(tuple(prefixes)))]
    for c in file['cases']: c['steps'] = [s for s in c['steps'] if on_desktop(s)]
    return file
