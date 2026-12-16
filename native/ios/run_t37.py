"""Run the T37 scenarios on the owned simulator and export the report.

Requires local-results/ios-ownership.json naming the simulator this task booted
({"owned": udid, "name": name, "protected": [{"id": udid, "state": state}]})
and the build metadata from build.py. Never targets a simulator the record does
not own.
"""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import time

ROOT = Path(__file__).resolve().parent
BUNDLE_ID = 'org.moonpool.ios.reference'
APP = ROOT / 'build/MoonpoolReference.app'
REPORT = 'Documents/t37-report.json'


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', choices=['first', 'repeat'], required=True)
    parser.add_argument('--install', action='store_true', help='install the built app first')
    args = parser.parse_args()

    ownership = json.loads((ROOT / 'local-results/ios-ownership.json').read_text())
    udid = ownership['owned']
    if udid in [device['id'] for device in ownership['protected']]:
        raise SystemExit('the ownership record does not name an owned simulator')

    def simctl(*parts, check=True):
        return subprocess.run(['xcrun', 'simctl', *parts], capture_output=True, text=True,
                              timeout=60, check=check)

    devices = json.loads(simctl('list', 'devices', '--json').stdout)['devices']
    device = next(d for runtime in devices.values() for d in runtime if d['udid'] == udid)
    if device['name'] != ownership['name'] or device['state'] != 'Booted':
        raise SystemExit('the owned simulator is not booted under its recorded name')
    metadata = json.loads((ROOT / 'local-results/build-metadata.json').read_text())
    for name, digest in metadata['sources'].items():
        if sha256(ROOT / name) != digest:
            raise SystemExit(f'{name} changed after the build')
    if args.install:
        simctl('install', udid, str(APP))
    installed = Path(simctl('get_app_container', udid, BUNDLE_ID, 'app').stdout.strip())
    if sha256(installed / 'MoonpoolReference') != metadata['executableSha256']:
        raise SystemExit('the installed app is not the recorded build')
    for name, digest in metadata['packaged'].items():
        if sha256(installed / name) != digest:
            raise SystemExit(f'the installed {name} is not the recorded build')

    simctl('terminate', udid, BUNDLE_ID, check=False)
    report_path = Path(simctl('get_app_container', udid, BUNDLE_ID, 'data').stdout.strip()) / REPORT
    report_path.unlink(missing_ok=True)
    simctl('launch', udid, BUNDLE_ID, '--run', args.run)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        # The app moves its finished report into place in one step.
        try:
            report = json.loads(report_path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            report = {}
        if report.get('complete') and report.get('run') == args.run:
            break
        time.sleep(0.5)
    else:
        raise SystemExit('no T37 report')
    simctl('terminate', udid, BUNDLE_ID, check=False)

    report['buildMetadata'] = metadata
    out = ROOT / 'results' / f'ios-{args.run}.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    # Retained results follow the workspace formatter, so `pnpm run lint` stays clean.
    subprocess.run(['pnpm', 'exec', 'biome', 'format', '--write', str(out)], cwd=ROOT.parents[1],
                   capture_output=True, check=True)
    state = 'stopped at ' + report['error']['stage'] if 'error' in report else 'complete'
    print(f'iOS/{args.run}: {state}; exported {out.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
