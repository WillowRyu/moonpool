"""Run the T36 scenarios on the owned emulator and export the report.

Requires local-results/android-ownership.json naming the emulator this task
booted ({"owned": serial, "avd": name, "protected": [...]}) and the build
metadata from build.py. Never targets a device the record does not own.
"""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import time

ROOT = Path(__file__).resolve().parent
PACKAGE = 'org.moonpool.android.reference'
APK = ROOT / 'reference-app/build/outputs/apk/debug/reference-app-debug.apk'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', choices=['first', 'repeat'], required=True)
    parser.add_argument('--install', action='store_true', help='install the built APK first')
    args = parser.parse_args()

    ownership = json.loads((ROOT / 'local-results/android-ownership.json').read_text())
    serial = ownership['owned']
    if not serial.startswith('emulator-') or serial in [d['serial'] for d in ownership['protected']]:
        raise SystemExit('the ownership record does not name an owned emulator')

    def adb(*parts, check=True):
        return subprocess.run(['adb', '-s', serial, *parts], capture_output=True, text=True,
                              timeout=60, check=check)

    if adb('emu', 'avd', 'name').stdout.splitlines()[0] != ownership['avd']:
        raise SystemExit('the emulator is not the owned AVD')
    metadata = json.loads((ROOT / 'local-results/build-metadata.json').read_text())
    for name, digest in metadata['sources'].items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f'{name} changed after the build')
    if args.install:
        adb('install', '-r', str(APK))
    installed = adb('shell', 'pm', 'path', PACKAGE).stdout.strip().removeprefix('package:')
    if adb('shell', 'sha256sum', installed).stdout.split()[0] != metadata['apkSha256']:
        raise SystemExit('the installed APK is not the recorded build')

    adb('shell', 'am', 'force-stop', PACKAGE)
    adb('shell', 'run-as', PACKAGE, 'rm', '-f', 'files/t36-report.json')
    adb('shell', 'am', 'start', '-n', f'{PACKAGE}/.HostRuntimeActivity', '--es', 'run', args.run)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        result = adb('exec-out', 'run-as', PACKAGE, 'cat', 'files/t36-report.json', check=False)
        # Until the app renames its finished report into place, `cat` prints an error.
        try:
            report = json.loads(result.stdout)
        except json.JSONDecodeError:
            report = {}
        if report.get('complete') and report.get('run') == args.run:
            break
        time.sleep(0.5)
    else:
        raise SystemExit('no T36 report')
    adb('shell', 'am', 'force-stop', PACKAGE)

    report['buildMetadata'] = metadata
    out = ROOT / 'results' / f'android-{args.run}.json'
    out.parent.mkdir(exist_ok=True)
    # The app escapes non-ASCII units, and host text never carries a lone surrogate
    # (JSON.stringify escapes it), so a raw one here fails loudly instead of being replaced.
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    # Retained results follow the workspace formatter, so `pnpm run lint` stays clean.
    subprocess.run(['pnpm', 'exec', 'biome', 'format', '--write', str(out)], cwd=ROOT.parents[1],
                   capture_output=True, check=True)
    state = 'stopped at ' + report['error']['stage'] if 'error' in report else 'complete'
    print(f'Android/{args.run}: {state}; exported {out.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
