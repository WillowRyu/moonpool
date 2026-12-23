"""Build the T36 reference app and record what it packages.

Runs `pnpm run build:native`, then a Gradle debug build and lint of both
modules. Writes local-results/build-metadata.json with the APK hash, the
hashes of the scripts packaged inside it and the hashes of every source file.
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
APK = ROOT / 'reference-app/build/outputs/apk/debug/reference-app-debug.apk'
PACKAGED = {
    'assets/moonpool/host.js': WORKSPACE / 'native-runtime/dist/host/host.js',
    'assets/moonpool/host-adapter.js': ROOT / 'host-runtime/src/main/assets/moonpool/host-adapter.js',
    'assets/t36-vectors.json': ROOT / 'reference-app/src/main/assets/t36-vectors.json',
    'assets/t36-documents.json': ROOT / 'reference-app/src/main/assets/t36-documents.json',
}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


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
                'build.py', 'run_t36.py', 'verify_t36.py']
    # Only the T36 modules: later tasks' modules have their own build records.
    for module in ['host-runtime', 'reference-app']:
        patterns += [f'{module}/build.gradle.kts', f'{module}/src/main/AndroidManifest.xml',
                     f'{module}/src/main/kotlin/**/*.kt', f'{module}/src/main/assets/**/*']
    return sorted({path for pattern in patterns for path in ROOT.glob(pattern) if path.is_file()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--online', action='store_true', help='allow Gradle dependency resolution')
    args = parser.parse_args()

    subprocess.run(['pnpm', 'run', 'build:native'], cwd=WORKSPACE, check=True)
    env = os.environ.copy()
    env['JAVA_HOME'] = JAVA_HOME
    command = [str(ROOT / 'gradlew'), '-p', str(ROOT), '--no-daemon',
               ':host-runtime:assembleDebug', ':reference-app:assembleDebug',
               ':host-runtime:lintDebug', ':reference-app:lintDebug']
    if not args.online:
        command.append('--offline')
    subprocess.run(command, env=env, check=True)

    with zipfile.ZipFile(APK) as apk:
        packaged = {name: sha256(apk.read(name)) for name in PACKAGED}
    for name, source in PACKAGED.items():
        if packaged[name] != sha256(source.read_bytes()):
            raise SystemExit(f'{name} in the APK differs from {source}')

    metadata = {
        'apkSha256': sha256(APK.read_bytes()),
        'packaged': packaged,
        'lint': {module: lint_counts(module) for module in ['host-runtime', 'reference-app']},
        'sources': {str(path.relative_to(ROOT)): sha256(path.read_bytes()) for path in source_files()},
    }
    out = ROOT / 'local-results'
    out.mkdir(exist_ok=True)
    (out / 'build-metadata.json').write_text(json.dumps(metadata, indent=2) + '\n')
    print('T36 reference app built; packaged scripts match their sources.')


if __name__ == '__main__':
    main()
