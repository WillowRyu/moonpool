"""Run the T39 loader scenarios on the owned simulator and export the report.

`--run first` removes the loader app with its data and installs the build, so
every binding is new. `--run repeat` starts the same installation again. Both
make the simulator trust the certificate authority of the image fixture.
Requires local-results/ios-ownership.json (see run_t37.py) and the build
metadata from build_t39.py. Never targets a simulator the record does not own.
"""
from pathlib import Path
import argparse
import json
import os
import shutil
import subprocess
import time

from build_t39 import APP, BUNDLE_ID, EXECUTABLE, METADATA, ROOT, packaged, sha256
from t39_fixture import Fixture
from t39_image_fixture import IDENTITY, ImageFixture

REPORT = 'Documents/t39-report.json'


def is_running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', choices=['first', 'repeat'], required=True)
    args = parser.parse_args()

    ownership = json.loads((ROOT / 'local-results/ios-ownership.json').read_text())
    udid = ownership['owned']
    if udid in [device['id'] for device in ownership['protected']]:
        raise SystemExit('the ownership record does not name an owned simulator')

    def simctl(*parts, check=True):
        return subprocess.run(['xcrun', 'simctl', *parts], capture_output=True, text=True,
                              timeout=60, check=check).stdout

    devices = json.loads(simctl('list', 'devices', '--json'))['devices']
    device = next(d for runtime in devices.values() for d in runtime if d['udid'] == udid)
    if device['name'] != ownership['name'] or device['state'] != 'Booted':
        raise SystemExit('the owned simulator is not booted under its recorded name')
    metadata = json.loads(METADATA.read_text())
    for name, digest in metadata['sources'].items():
        if sha256((ROOT / name).read_bytes()) != digest:
            raise SystemExit(f'{name} changed after the build')

    simctl('terminate', udid, BUNDLE_ID, check=False)
    if args.run == 'first':
        simctl('uninstall', udid, BUNDLE_ID, check=False)
        simctl('install', udid, str(APP))
    app = Path(simctl('get_app_container', udid, BUNDLE_ID, 'app').strip())
    report_path = Path(simctl('get_app_container', udid, BUNDLE_ID, 'data').strip()) / REPORT
    report_path.unlink(missing_ok=True)

    fixture, images = Fixture(), ImageFixture()
    simctl('keychain', udid, 'add-root-cert', str(IDENTITY.with_name('ca.pem')))
    shutil.copyfile(IDENTITY, report_path.with_name('t39-client.p12'))
    started = time.monotonic()
    pid = int(simctl('launch', udid, BUNDLE_ID, '--run', args.run, '--guarded', fixture.guarded.origin,
                     '--control', fixture.control.origin, '--images', json.dumps(images.ports)).split()[-1])
    # The app moves its finished report into place in one step.
    while not report_path.exists():
        if not is_running(pid) and not report_path.exists():
            raise SystemExit('the loader app ended without a report')
        if time.monotonic() > started + 180:
            raise SystemExit('no T39 report')
        time.sleep(0.2)
    report = json.loads(report_path.read_text())
    # How long each stage took is printed, not retained: it differs in every run.
    stages = ', '.join(f'{name} {seconds:.1f}' for name, seconds in report.pop('seconds').items() if seconds >= 1)
    simctl('terminate', udid, BUNDLE_ID, check=False)
    fixture.close()
    images.close()

    report |= {'simulator': device['name'], 'fixture': fixture.report(), 'imageFixture': images.report(), 'buildMetadata': metadata,
               'installed': {'executable': sha256((app / EXECUTABLE).read_bytes()), 'packaged': packaged(app)}}
    out = ROOT / 'results' / f'loader-{args.run}.json'
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    # Retained results follow the workspace formatter, so `pnpm run lint` stays clean.
    subprocess.run(['pnpm', 'exec', 'biome', 'format', '--write', str(out)], cwd=ROOT.parents[1],
                   capture_output=True, check=True)
    state = f"stopped at {report['error']}" if 'error' in report else 'complete'
    print(f'loader/{args.run}: {state}; exported {out.relative_to(ROOT)}. Stages over a second: {stages}')


if __name__ == '__main__':
    main()
