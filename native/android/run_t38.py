"""Run the T38 loader scenarios on the owned emulator and export the report.

Requires local-results/android-ownership.json naming the emulator this task
booted ({"owned": serial, "avd": name, "protected": [...]}) and the build
metadata from build_t38.py. Never targets a device the record does not own.

The first run starts from cleared app data, so it takes the registry's
creation path; the repeat run keeps that data and takes the verification path.
"""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import time

from build_t38 import source_files

ROOT = Path(__file__).resolve().parent
PACKAGE = 'org.moonpool.android.loader'
APK = ROOT / 'loader-app/build/outputs/apk/debug/loader-app-debug.apk'
REPORT = 'files/t38-report.json'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', choices=['first', 'repeat'], required=True)
    parser.add_argument('--install', action='store_true', help='install the built APK first')
    args = parser.parse_args()

    ownership = json.loads((ROOT / 'local-results/android-ownership.json').read_text(encoding='utf-8'))
    serial = ownership['owned']
    if not serial.startswith('emulator-') or serial in [d['serial'] for d in ownership['protected']]:
        raise SystemExit('the ownership record does not name an owned emulator')

    def adb(*parts, check=True):
        return subprocess.run(['adb', '-s', serial, *parts], capture_output=True, text=True,
                              timeout=60, check=check)

    if adb('emu', 'avd', 'name').stdout.splitlines()[:1] != [ownership['avd']]:
        raise SystemExit('the emulator is not the owned AVD')
    metadata = json.loads((ROOT / 'local-results/t38-build-metadata.json').read_text(encoding='utf-8'))
    current = {str(path.relative_to(ROOT)) for path in source_files()}
    if current != set(metadata['sources']):
        raise SystemExit('source files were added or removed after the build')
    for name, digest in metadata['sources'].items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f'{name} changed after the build')
    if args.install:
        adb('install', '-r', str(APK))
    paths = adb('shell', 'pm', 'path', PACKAGE).stdout.split()
    if len(paths) != 1:
        raise SystemExit('expected one installed APK for the loader app')
    installed = paths[0].removeprefix('package:')
    installed_sha = adb('shell', 'sha256sum', installed).stdout.split()[0]
    if installed_sha != metadata['apkSha256']:
        raise SystemExit('the installed APK is not the recorded build')

    adb('shell', 'am', 'force-stop', PACKAGE)
    if args.run == 'first':
        # Removes this app's registrations and WebView Profiles; nothing else.
        if adb('shell', 'pm', 'clear', PACKAGE).stdout.strip() != 'Success':
            raise SystemExit('could not clear the loader app data')
    adb('shell', 'run-as', PACKAGE, 'rm', '-f', REPORT)
    adb('shell', 'am', 'start', '-n', f'{PACKAGE}/.LoaderActivity', '--es', 'run', args.run)
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        result = adb('exec-out', 'run-as', PACKAGE, 'cat', REPORT, check=False)
        # Until the app renames its finished report into place, `cat` prints an error.
        try:
            report = json.loads(result.stdout)
        except json.JSONDecodeError:
            report = {}
        if report.get('complete') and report.get('run') == args.run:
            break
        time.sleep(0.5)
    else:
        raise SystemExit('no T38 report')
    adb('shell', 'am', 'force-stop', PACKAGE)

    report['installedApkSha256'] = installed_sha
    report['avd'] = ownership['avd']
    report['buildMetadata'] = metadata
    out = ROOT / 'results' / f'loader-{args.run}.json'
    out.parent.mkdir(exist_ok=True)
    # Manifest vectors carry lone surrogates, which only an escaped form can hold.
    out.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    # Retained results follow the workspace formatter, so `pnpm run lint` stays clean.
    subprocess.run(['pnpm', 'exec', 'biome', 'format', '--write', str(out)], cwd=ROOT.parents[1],
                   capture_output=True, check=True)
    state = 'stopped at ' + report['error']['stage'] if 'error' in report else 'complete'
    print(f'Loader/{args.run}: {state}; exported {out.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
