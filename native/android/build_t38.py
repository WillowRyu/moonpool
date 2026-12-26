"""Build the T38 loader reference app and record what it packages.

Runs a Gradle debug build and lint of the portal-web library with its client in
native-http and the loader app, offline unless given --online. The app trusts the fixture CA that
t38_fixture.py creates, and its host half owns the fixture's client certificate;
both go into generated raw resources. Writes local-results/t38-build-metadata.json
with the APK hash, the hash of every packaged fixture asset, the lint counts and
the hashes of every T38 source file.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import xml.etree.ElementTree as ElementTree
import zipfile

from t38_fixture import certificates

ROOT = Path(__file__).resolve().parent
JAVA_HOME = '/Applications/Android Studio.app/Contents/jbr/Contents/Home'
APK = ROOT / 'loader-app/build/outputs/apk/debug/loader-app-debug.apk'
ASSETS = ROOT / 'loader-app/src/main/assets'
# OkHttp and native-http package their public suffix lists as assets, outside every package root.
LIBRARY_ASSETS = ['assets/PublicSuffixDatabase.list', 'assets/moonpool/public_suffix_list.dat']
MODULES = ['native-http', 'portal-web', 'loader-app']


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def entry_name(info):
    """The stored name's UTF-8 text. aapt2 omits the zip UTF-8 flag, so Python decodes it as CP437."""
    if info.flag_bits & 0x800:
        return info.filename
    return info.filename.encode('cp437').decode('utf-8')


def lint_counts(module):
    """Issue counts by severity from the module's lint XML report."""
    report = ROOT / module / 'build/reports/lint-results-debug.xml'
    counts = {}
    for issue in ElementTree.parse(report).getroot().iter('issue'):
        severity = issue.get('severity')
        counts[severity] = counts.get(severity, 0) + 1
    return counts


def source_files():
    patterns = ['*.gradle.kts', 'gradle.properties', 'gradle/wrapper/gradle-wrapper.properties',
                'build_t38.py', 'run_t38.py', 'run_t38_stores.py', 'verify_t38.py', 't38_fixture.py']
    for module in MODULES:
        patterns += [f'{module}/build.gradle.kts', f'{module}/src/main/AndroidManifest.xml',
                     f'{module}/src/main/kotlin/**/*.kt', f'{module}/src/main/assets/**/*',
                     f'{module}/src/main/res/**/*']
    return sorted({path for pattern in patterns for path in ROOT.glob(pattern) if path.is_file()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--online', action='store_true', help='allow Gradle dependency resolution')
    args = parser.parse_args()

    authority = (certificates() / 'ca.pem').read_bytes()
    raw = ROOT / 'loader-app/build/t38-res/raw'
    raw.mkdir(parents=True, exist_ok=True)
    (raw / 't38_ca.pem').write_bytes(authority)
    (raw / 't38_client.pem').write_bytes((certificates() / 'client.pem').read_bytes())
    (raw / 't38_client_key.der').write_bytes((certificates() / 'client.der').read_bytes())

    env = os.environ.copy()
    env['JAVA_HOME'] = JAVA_HOME
    command = [str(ROOT / 'gradlew'), '-p', str(ROOT), '--no-daemon']
    command += [f':{module}:{task}' for module in MODULES for task in ['assembleDebug', 'lintDebug']]
    if not args.online:
        command.append('--offline')
    subprocess.run(command, env=env, check=True)

    # L01: every fixture asset is packaged byte for byte, and nothing is dropped.
    expected = {'assets/' + str(path.relative_to(ASSETS)): sha256(path.read_bytes())
                for path in ASSETS.rglob('*') if path.is_file()}
    with zipfile.ZipFile(APK) as apk:
        packaged = {entry_name(info): sha256(apk.read(info)) for info in apk.infolist()
                    if info.filename.startswith('assets/')}
    library = {name: packaged.pop(name) for name in LIBRARY_ASSETS if name in packaged}
    if packaged != expected:
        raise SystemExit('the APK assets differ from loader-app/src/main/assets')

    metadata = {
        'apkSha256': sha256(APK.read_bytes()),
        'fixtureCaSha256': sha256(authority),
        'packaged': packaged,
        'libraryAssets': library,
        'lint': {module: lint_counts(module) for module in MODULES},
        'sources': {str(path.relative_to(ROOT)): sha256(path.read_bytes()) for path in source_files()},
    }
    out = ROOT / 'local-results'
    out.mkdir(exist_ok=True)
    (out / 't38-build-metadata.json').write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + '\n',
                                                 encoding='utf-8')
    print(f'T38 loader app built; {len(packaged)} packaged assets match their sources.')


if __name__ == '__main__':
    main()
