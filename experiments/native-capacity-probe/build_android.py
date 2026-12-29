"""Build the Android app of the capacity probe with the real libraries, as a release build, and record what was built.

Writes the twelve mini apps to build/packages first, and local-results/android-build.json afterwards.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess

from build_ios import APPS, ROOT, WORKSPACE, packages

ANDROID = WORKSPACE / 'native/android'
JAVA_HOME = '/Applications/Android Studio.app/Contents/jbr/Contents/Home'
APK = ROOT / 'android/build/outputs/apk/release/android-release.apk'
METADATA = ROOT / 'local-results/android-build.json'


def sources():
    own = [ROOT / name for name in ['build_android.py', 'build_ios.py', 'settings.gradle.kts', 'build.gradle.kts', 'gradle.properties',
                                    'android/build.gradle.kts']] + sorted((ROOT / 'page').iterdir())
    own += sorted(path for path in (ROOT / 'android/src').rglob('*') if path.is_file())
    library = [path for module in ['host-runtime', 'native-http', 'portal-web', 'guest-bridge']
               for path in [ANDROID / module / 'build.gradle.kts', *(ANDROID / module / 'src/main').rglob('*')] if path.is_file()]
    return {str(path.relative_to(WORKSPACE)): hashlib.sha256(path.read_bytes()).hexdigest() for path in [*own, *sorted(library)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--online', action='store_true', help='allow Gradle dependency resolution')
    options = parser.parse_args()
    subprocess.run(['pnpm', 'run', 'build:native'], cwd=WORKSPACE, check=True, capture_output=True)
    before = sources()
    shutil.rmtree(ROOT / 'build/packages', ignore_errors=True)
    for name, content in packages().items():
        path = ROOT / 'build/packages/packages' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    command = [str(ANDROID / 'gradlew'), '-p', str(ROOT), '--no-daemon', '--max-workers=4', ':android:assembleRelease']
    subprocess.run(command + ([] if options.online else ['--offline']), env=os.environ | {'JAVA_HOME': JAVA_HOME}, check=True)
    if sources() != before:
        raise SystemExit('a source file changed during the build')
    METADATA.parent.mkdir(exist_ok=True)
    METADATA.write_text(json.dumps({'sources': before, 'configuration': 'release', 'apkSha256': hashlib.sha256(APK.read_bytes()).hexdigest()}, indent=2) + '\n')
    print(f'Built {APK.name} with {len(APPS)} mini apps')


if __name__ == '__main__':
    main()
