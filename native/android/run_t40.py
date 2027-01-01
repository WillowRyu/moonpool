"""Run the T40 bridge scenarios on the owned emulator and export the report.

Requires local-results/android-ownership.json naming the emulator this task
booted ({"owned": serial, "avd": name, "protected": [...]}) and the build
metadata from build_t40.py. Never targets a device the record does not own.

The first run installs the debug build and starts from cleared app data, so its
Portals create their stores. The repeat run installs the release build of the same
sources, keeps that data and verifies the stores.
"""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import time

from build_t40 import APKS, source_files
from t38_fixture import certificates

ROOT = Path(__file__).resolve().parent
PACKAGE = 'org.moonpool.android.bridge'
VARIANTS = {'first': 'debug', 'repeat': 'release'}


def inside(adb, *command, check=False):
    """
    Runs a command whose last part is a path in the app's data directory. `run-as` works for a debug build only,
    so this takes the root account of the owned emulator.
    """
    return adb('shell', 'su', '0', *command[:-1], f'/data/data/{PACKAGE}/{command[-1]}', check=check)


def collect(adb, task, run, ports, helpers=None):
    """
    Runs the scenarios of the task and returns the finished report. The device reaches each of `ports` as its own.

    What the app cannot do or see itself, it asks for: files/asked has the name of a helper and the rest of its line for
    it. The app goes on when that file is gone. The report gets what the helper returns.
    """
    def help_out():
        asked = inside(adb, 'cat', 'files/asked')
        if asked.returncode == 0:
            name, _, rest = asked.stdout.strip().partition(' ')
            answers[asked.stdout.strip()] = helpers[name](adb, rest)
            inside(adb, 'rm', 'files/asked', check=True)

    answers = {}
    inside(adb, 'rm', '-f', 'files/asked', check=True)
    inside(adb, 'rm', '-f', f'files/{task}-report.json', check=True)
    extras = [part for name, port in ports.items() for part in ['--ei', f'{name}Port', str(port)]]
    for port in ports.values():
        adb('reverse', f'tcp:{port}', f'tcp:{port}')
    adb('shell', 'am', 'start', '-n', f'{PACKAGE}/.BridgeActivity', '--es', 'task', task, '--es', 'run', run, *extras)
    deadline = time.monotonic() + 420
    while time.monotonic() < deadline:
        result = inside(adb, 'cat', f'files/{task}-report.json')
        # Until the app renames its finished report into place, `cat` prints an error.
        try:
            report = json.loads(result.stdout)
        except json.JSONDecodeError:
            report = {}
        if report.get('complete') and report.get('run') == run:
            return report | {'asked': answers} if helpers else report
        if helpers:
            help_out()
        time.sleep(0.2 if helpers else 0.5)
    raise SystemExit(f'no {task} report')


def main(task, name, description, fixture=None, helpers=None, collect_all=None):
    """
    Collects one run of the task and exports it as results/<name>-<run>.json, with what the fixture received.
    `collect_all(adb, run, ports)` may take the place of `collect`, for a task of several processes.
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--run', choices=['first', 'repeat'], required=True)
    args = parser.parse_args()
    variant = VARIANTS[args.run]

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
    adb('install', '-r', str(APKS[variant]))
    paths = adb('shell', 'pm', 'path', PACKAGE).stdout.split()
    if len(paths) != 1:
        raise SystemExit('expected one installed APK for the bridge app')
    installed_sha = adb('shell', 'sha256sum', paths[0].removeprefix('package:')).stdout.split()[0]
    if installed_sha != metadata['apkSha256'][variant]:
        raise SystemExit('the installed APK is not the recorded build')

    adb('shell', 'am', 'force-stop', PACKAGE)
    if args.run == 'first' or collect_all:
        # Removes this app's registrations and WebView Profiles; nothing else.
        if adb('shell', 'pm', 'clear', PACKAGE).stdout.strip() != 'Success':
            raise SystemExit('could not clear the bridge app data')
    ports = fixture.ports if fixture else {}
    try:
        report = collect_all(adb, args.run, ports) if collect_all else collect(adb, task, args.run, ports, helpers)
    finally:
        adb('shell', 'am', 'force-stop', PACKAGE)
        for port in ports.values():
            adb('reverse', '--remove', f'tcp:{port}', check=False)
    if fixture:
        report['fixture'] = {'ports': ports, 'events': fixture.receipts}

    report['variant'] = variant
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
