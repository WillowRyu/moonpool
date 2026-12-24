"""Build the bridge reference app of T40 and T42 and record what it packages.

Runs `pnpm run build:native`, then a Gradle debug build and lint of the bridge
app and the libraries under test, offline unless given --online. Writes
local-results/t40-build-metadata.json with the APK hash, the hash of every
packaged asset, the lint counts and the hashes of every source the app contains.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import xml.etree.ElementTree as ElementTree
import zipfile

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
JAVA_HOME = '/Applications/Android Studio.app/Contents/jbr/Contents/Home'
APK = ROOT / 'bridge-app/build/outputs/apk/debug/bridge-app-debug.apk'
MODULES = ['host-runtime', 'guest-bridge', 'bridge-app']


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def packaged_sources():
    """G01, P01: every asset of the APK and the file it must equal."""
    sources = {
        'assets/moonpool/client.js': WORKSPACE / 'native-runtime/dist/client/client.js',
        'assets/moonpool/host.js': WORKSPACE / 'native-runtime/dist/host/host.js',
        'assets/moonpool/guest-adapter.js': ROOT / 'guest-bridge/src/main/assets/moonpool/guest-adapter.js',
        'assets/moonpool/host-adapter.js': ROOT / 'host-runtime/src/main/assets/moonpool/host-adapter.js',
    }
    for assets in [ROOT / 'bridge-app/src/main/assets', ROOT / 'reference-app/src/main/assets',
                   WORKSPACE / 'packages/protocol/test/fixtures']:
        sources |= {'assets/' + str(path.relative_to(assets)): path for path in assets.rglob('*') if path.is_file()}
    return sources


def source_files():
    patterns = ['*.gradle.kts', 'gradle.properties', 'gradle/wrapper/gradle-wrapper.properties',
                'build_t40.py', 'run_t40.py', 'verify_t40.py', 'run_t42.py', 'verify_t42.py',
                'guest-adapter.test.mjs', 'host-adapter.test.mjs']
    # The app contains the loader library too, so its evidence depends on those sources as well.
    for module in ['portal-web', *MODULES]:
        patterns += [f'{module}/build.gradle.kts', f'{module}/src/main/AndroidManifest.xml',
                     f'{module}/src/main/kotlin/**/*.kt', f'{module}/src/main/assets/**/*']
    return sorted({path for pattern in patterns for path in ROOT.glob(pattern) if path.is_file()})


def lint_counts(module):
    """Issue counts by severity from the module's lint XML report."""
    report = ROOT / module / 'build/reports/lint-results-debug.xml'
    counts = {}
    for issue in ElementTree.parse(report).getroot().iter('issue'):
        severity = issue.get('severity')
        counts[severity] = counts.get(severity, 0) + 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--online', action='store_true', help='allow Gradle dependency resolution')
    args = parser.parse_args()

    subprocess.run(['pnpm', 'run', 'build:native'], cwd=WORKSPACE, check=True)
    env = os.environ.copy()
    env['JAVA_HOME'] = JAVA_HOME
    command = [str(ROOT / 'gradlew'), '-p', str(ROOT), '--no-daemon']
    command += [f':{module}:{task}' for module in MODULES for task in ['assembleDebug', 'lintDebug']]
    if not args.online:
        command.append('--offline')
    subprocess.run(command, env=env, check=True)

    with zipfile.ZipFile(APK) as apk:
        packaged = {info.filename: sha256(apk.read(info)) for info in apk.infolist()
                    if info.filename.startswith('assets/')}
    # OkHttp packages its public suffix list as an asset, outside every package root.
    library = {'assets/PublicSuffixDatabase.list': packaged.pop('assets/PublicSuffixDatabase.list')}
    if packaged != {name: sha256(path.read_bytes()) for name, path in packaged_sources().items()}:
        raise SystemExit('the APK assets differ from their sources')

    metadata = {
        'apkSha256': sha256(APK.read_bytes()),
        'packaged': packaged,
        'libraryAssets': library,
        'lint': {module: lint_counts(module) for module in MODULES},
        'sources': {str(path.relative_to(ROOT)): sha256(path.read_bytes()) for path in source_files()},
    }
    out = ROOT / 'local-results'
    out.mkdir(exist_ok=True)
    (out / 't40-build-metadata.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
    print(f'Bridge app built; {len(packaged)} packaged assets match their sources.')


if __name__ == '__main__':
    main()
