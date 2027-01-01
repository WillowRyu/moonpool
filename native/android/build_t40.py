"""Build the bridge reference app of T40 to T54 and record what it packages.

Runs `pnpm run build:native` and writes what the app takes from elsewhere: the
CA of the T42 fixture and the cases of the cookie profile. Then follows a Gradle
debug build and lint of the bridge app and the libraries under test, and a release
build of the app, offline unless given --online. Writes local-results/t40-build-metadata.json
with the hashes of both APKs, the hash of every packaged asset, the lint counts and the
hashes of every source the app contains.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import xml.etree.ElementTree as ElementTree
import zipfile

from check_cookies import LIST, corpus, inputs
from t38_fixture import certificates

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
JAVA_HOME = '/Applications/Android Studio.app/Contents/jbr/Contents/Home'
APKS = {variant: ROOT / f'bridge-app/build/outputs/apk/{variant}/bridge-app-{variant}.apk' for variant in ['debug', 'release']}
MODULES = ['native-http', 'host-runtime', 'guest-bridge', 'bridge-app']
# bridge-app/build.gradle.kts names both folders below it.
GENERATED = ROOT / 'bridge-app/build/t42'


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def cookie_cases():
    """C04: what the app replays. The expected results stay here."""
    return json.dumps({'cases': inputs(*corpus())}).encode()


def nested_manifest():
    """S03: a manifest of 500 levels. The loader stops reading at 512. A formatter would make half a megabyte of it."""
    manifest = json.loads((ROOT / 'bridge-app/src/main/assets/moonpool-apps/com.example.hostile.a/moonpool.json').read_text(encoding='utf-8'))
    levels = '[' * 499 + ']' * 499
    return json.dumps(manifest | {'id': 'com.example.hostile.nested', 'levels': None}).replace('null', levels).encode()


def generated_assets():
    return {'assets/t42-cookies.json': cookie_cases(),
            'assets/moonpool-apps/com.example.hostile.nested/moonpool.json': nested_manifest(),
            # E13: a file of 4 MiB.
            'assets/moonpool-apps/com.example.kept.a/large.json': b'"' + b'0123456789abcdef' * (1 << 18) + b'"'}


def packaged_digests():
    """G01, P01: every asset of the APK with the digest that it must have."""
    sources = {
        'assets/moonpool/public_suffix_list.dat': LIST,
        'assets/moonpool/client.js': WORKSPACE / 'native-runtime/dist/client/client.js',
        'assets/moonpool/host.js': WORKSPACE / 'native-runtime/dist/host/host.js',
        'assets/moonpool/guest-adapter.js': ROOT / 'guest-bridge/src/main/assets/moonpool/guest-adapter.js',
        'assets/moonpool/host-adapter.js': ROOT / 'host-runtime/src/main/assets/moonpool/host-adapter.js',
    }
    for assets in [ROOT / 'bridge-app/src/main/assets', ROOT / 'reference-app/src/main/assets',
                   WORKSPACE / 'packages/protocol/test/fixtures']:
        sources |= {'assets/' + str(path.relative_to(assets)): path for path in assets.rglob('*') if path.is_file()}
    return ({name: sha256(path.read_bytes()) for name, path in sources.items()}
            | {name: sha256(data) for name, data in generated_assets().items()})


def source_files():
    patterns = ['*.gradle.kts', 'bridge-app/names-for-tests.pro', 'gradle.properties', 'gradle/wrapper/gradle-wrapper.properties',
                'build_t40.py', 'run_t40.py', 'verify_t40.py', 'run_t42.py', 'verify_t42.py',
                'run_t42_services.py', 'verify_t42_services.py', 'run_t44.py', 'verify_t44.py', 'run_t46.py', 'verify_t46.py',
                'run_t49.py', 'verify_t49.py', 'run_t51.py', 'verify_t51.py', 'run_t54.py', 'verify_t54.py',
                'run_t54_load.py', 'verify_t54_load.py', 't42_fixture.py', 't38_fixture.py',
                'check_calls.*', 'check_cookies.py', 'check_limits.*', 'check_responses.mjs', 'check_sessions.*',
                'guest-adapter.test.mjs', 'host-adapter.test.mjs']
    # The app contains the loader library too, so its evidence depends on those sources as well.
    for module in ['portal-web', *MODULES]:
        patterns += [f'{module}/build.gradle.kts', f'{module}/src/main/AndroidManifest.xml',
                     f'{module}/src/main/kotlin/**/*.kt', f'{module}/src/main/assets/**/*', f'{module}/src/main/res/**/*']
    return sorted({path for pattern in patterns for path in ROOT.glob(pattern) if path.is_file()})


def lint_counts(module):
    """Issue counts by severity from the module's lint XML report."""
    report = ROOT / module / 'build/reports/lint-results-debug.xml'
    counts = {}
    for issue in ElementTree.parse(report).getroot().iter('issue'):
        severity = issue.get('severity')
        counts[severity] = counts.get(severity, 0) + 1
    return counts


def assets(path):
    with zipfile.ZipFile(path) as apk:
        # The build tools add profiles for the compiler of the device to a release build.
        return {info.filename: sha256(apk.read(info)) for info in apk.infolist()
                if info.filename.startswith('assets/') and not info.filename.startswith('assets/dexopt/')}


def named(path):
    """Which of these methods of a web view the app's code names at all. The first one must be found, as a proof of the search."""
    with zipfile.ZipFile(path) as apk:
        code = [apk.read(name) for name in apk.namelist() if name.endswith('.dex')]
    return [name for name in ['setAllowFileAccess', 'setWebContentsDebuggingEnabled']
            if any(name.encode() in part for part in code)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--online', action='store_true', help='allow Gradle dependency resolution')
    args = parser.parse_args()

    subprocess.run(['pnpm', 'run', 'build:native'], cwd=WORKSPACE, check=True)
    ca = (certificates() / 'ca.pem').read_bytes()
    for name, data in (generated_assets() | {'res/raw/t38_ca.pem': ca}).items():
        (GENERATED / name).parent.mkdir(parents=True, exist_ok=True)
        (GENERATED / name).write_bytes(data)
    env = os.environ.copy()
    env['JAVA_HOME'] = JAVA_HOME
    command = [str(ROOT / 'gradlew'), '-p', str(ROOT), '--no-daemon']
    command += [f':{module}:{task}' for module in MODULES for task in ['assembleDebug', 'lintDebug']]
    command.append(':bridge-app:assembleRelease')
    if not args.online:
        command.append('--offline')
    subprocess.run(command, env=env, check=True)

    packaged = assets(APKS['debug'])
    if assets(APKS['release']) != packaged:
        raise SystemExit('the two APKs have different assets')
    # OkHttp packages its public suffix list as an asset, outside every package root.
    library = {'assets/PublicSuffixDatabase.list': packaged.pop('assets/PublicSuffixDatabase.list')}
    if packaged != packaged_digests():
        raise SystemExit('the APK assets differ from their sources')

    metadata = {
        'apkSha256': {variant: sha256(apk.read_bytes()) for variant, apk in APKS.items()},
        'packaged': packaged,
        'libraryAssets': library,
        'named': {variant: named(apk) for variant, apk in APKS.items()},
        'fixtureCaSha256': sha256(ca),
        'lint': {module: lint_counts(module) for module in MODULES},
        'sources': {str(path.relative_to(ROOT)): sha256(path.read_bytes()) for path in source_files()},
    }
    out = ROOT / 'local-results'
    out.mkdir(exist_ok=True)
    (out / 't40-build-metadata.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
    print(f'Bridge app built; {len(packaged)} packaged assets match their sources.')


if __name__ == '__main__':
    main()
