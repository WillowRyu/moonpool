"""Run the T40 bridge scenarios on the owned emulator and export the report.

Requires local-results/android-ownership.json naming the emulator this task
booted ({"owned": serial, "avd": name, "protected": [...]}) and the build
metadata from build_t40.py. Never targets a device the record does not own.

The first run starts from cleared app data, so its Portals create their stores;
the repeat run keeps that data and verifies them.
"""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import time

from build_t40 import APK, source_files
from t38_fixture import certificates

ROOT = Path(__file__).resolve().parent
PACKAGE = 'org.moonpool.android.bridge'


def collect(adb, task, run, ports, meanwhile=lambda adb: None):
    """
    Runs the scenarios of the task and returns the finished report. The device reaches each of `ports` as its own.
    `meanwhile` is called again and again until then.
    """
    adb('shell', 'run-as', PACKAGE, 'rm', '-f', f'files/{task}-report.json')
    extras = [part for name, port in ports.items() for part in ['--ei', f'{name}Port', str(port)]]
    for port in ports.values():
        adb('reverse', f'tcp:{port}', f'tcp:{port}')
    adb('shell', 'am', 'start', '-n', f'{PACKAGE}/.BridgeActivity', '--es', 'task', task, '--es', 'run', run, *extras)
    deadline = time.monotonic() + 420
    while time.monotonic() < deadline:
        result = adb('exec-out', 'run-as', PACKAGE, 'cat', f'files/{task}-report.json', check=False)
        # Until the app renames its finished report into place, `cat` prints an error.
        try:
            report = json.loads(result.stdout)
        except json.JSONDecodeError:
            report = {}
        if report.get('complete') and report.get('run') == run:
            return report
        meanwhile(adb)
        time.sleep(0.5)
    raise SystemExit(f'no {task} report')


def main(task, name, description, fixture=None, meanwhile=lambda adb: None, collect_all=None):
    """
    Collects one run of the task and exports it as results/<name>-<run>.json, with what the fixture received.
    `collect_all(adb, run, ports)` may take the place of `collect`, for a task of several processes.
    """
    parser = argparse.ArgumentParser(description=description)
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
    metadata = json.loads((ROOT / 'local-results/t40-build-metadata.json').read_text(encoding='utf-8'))
    if {str(path.relative_to(ROOT)) for path in source_files()} != set(metadata['sources']):
        raise SystemExit('source files were added or removed after the build')
    for source, digest in metadata['sources'].items():
        if hashlib.sha256((ROOT / source).read_bytes()).hexdigest() != digest:
            raise SystemExit(f'{source} changed after the build')
    if fixture and hashlib.sha256((certificates() / 'ca.pem').read_bytes()).hexdigest() != metadata['fixtureCaSha256']:
        raise SystemExit('the fixture has new certificates; build the app again')
    if args.install:
        adb('install', '-r', str(APK))
    paths = adb('shell', 'pm', 'path', PACKAGE).stdout.split()
    if len(paths) != 1:
        raise SystemExit('expected one installed APK for the bridge app')
    installed_sha = adb('shell', 'sha256sum', paths[0].removeprefix('package:')).stdout.split()[0]
    if installed_sha != metadata['apkSha256']:
        raise SystemExit('the installed APK is not the recorded build')

    adb('shell', 'am', 'force-stop', PACKAGE)
    if args.run == 'first' or collect_all:
        # Removes this app's registrations and WebView Profiles; nothing else.
        if adb('shell', 'pm', 'clear', PACKAGE).stdout.strip() != 'Success':
            raise SystemExit('could not clear the bridge app data')
    ports = fixture.ports if fixture else {}
    try:
        report = collect_all(adb, args.run, ports) if collect_all else collect(adb, task, args.run, ports, meanwhile)
    finally:
        adb('shell', 'am', 'force-stop', PACKAGE)
        for port in ports.values():
            adb('reverse', '--remove', f'tcp:{port}', check=False)
    if fixture:
        report['fixture'] = {'ports': ports, 'events': fixture.receipts}

    report['installedApkSha256'] = installed_sha
    report['avd'] = ownership['avd']
    report['buildMetadata'] = metadata
    out = ROOT / 'results' / f'{name}-{args.run}.json'
    # The app escapes non-ASCII units and so does this, so no reader can replace one.
    out.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    # Retained results follow the workspace formatter, so `pnpm run lint` stays clean.
    subprocess.run(['pnpm', 'exec', 'biome', 'format', '--write', str(out)], cwd=ROOT.parents[1],
                   capture_output=True, check=True)
    state = 'stopped at ' + report['error']['stage'] if 'error' in report else 'complete'
    print(f'{task}/{args.run}: {state}; exported {out.relative_to(ROOT)}')


if __name__ == '__main__':
    main('t40', 'bridge', __doc__)
