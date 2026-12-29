"""The one simulator that the iOS scripts may use, and how they run an app on it.

local-results/ios-ownership.json names the simulator that this work created and
the devices that belong to someone else:
{"owned": udid, "name": name, "protected": [{"id": udid, "state": state}]}.
"""
from pathlib import Path
import argparse
import json
import os
import plistlib
import subprocess
import time

from build import ROOT, content, packaged, sha256


def requested_run(description):
    """The argument of every run script."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--run', choices=['first', 'repeat'], required=True)
    return parser.parse_args().run


def owned_simulator():
    """Returns `simctl` bound to the owned simulator, and its name.

    Refuses a record that names a protected device, and a simulator that is not
    booted under the recorded name. The returned function puts the owned device
    into every command, so a caller cannot reach another one.
    """
    ownership = json.loads((ROOT / 'local-results/ios-ownership.json').read_text())
    udid = ownership['owned']
    if udid in [device['id'] for device in ownership['protected']]:
        raise SystemExit('the ownership record does not name an owned simulator')

    def execute(*parts, check=True):
        return subprocess.run(['xcrun', 'simctl', *parts], capture_output=True, text=True,
                              timeout=60, check=check).stdout.strip()

    devices = json.loads(execute('list', 'devices', '--json'))['devices']
    device = next(d for runtime in devices.values() for d in runtime if d['udid'] == udid)
    if device['name'] != ownership['name'] or device['state'] != 'Booted':
        raise SystemExit('the owned simulator is not booted under its recorded name')

    def simctl(command, *parts, check=True):
        return execute(command, udid, *parts, check=check)

    return simctl, device['name']


def is_running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class InstalledApp:
    """A recorded build on the owned simulator, for one run."""

    def __init__(self, builds, run, keeps_data=True):
        """
        `builds` has the app and its metadata for each run. `first` removes the app with its data and installs the build.
        `repeat` keeps the data, and the installation too unless it has a build of its own: that one then comes as an update.
        """
        self.run = run
        app, metadata = builds[run]
        self.metadata = json.loads(metadata.read_text())
        for name, digest in self.metadata['sources'].items():
            if sha256((ROOT / name).read_bytes()) != digest:
                raise SystemExit(f'{name} changed after the build')
        info = plistlib.loads((app / 'Info.plist').read_bytes())
        self.bundle_id, self.executable = info['CFBundleIdentifier'], info['CFBundleExecutable']
        self.simctl, self.simulator = owned_simulator()
        self.simctl('terminate', self.bundle_id, check=False)
        if run == 'first' or not keeps_data:
            self.simctl('uninstall', self.bundle_id, check=False)
        if run == 'first' or not keeps_data or app != builds['first'][0]:
            self.simctl('install', str(app))
        self.documents = Path(self.simctl('get_app_container', self.bundle_id, 'data')) / 'Documents'

    def collect(self, name, *arguments, before_the_end=lambda report: None):
        """
        Launches the app and returns its report, with the simulator, the build and what is installed. The app runs until
        `before_the_end` has returned, which can add to the report.
        """
        path = self.documents / name
        path.unlink(missing_ok=True)
        started = time.monotonic()
        pid = int(self.simctl('launch', self.bundle_id, '--run', self.run, *arguments).split()[-1])
        # The app may write its report more than once, always in one step. The last one is complete.
        while True:
            running = is_running(pid)
            report = json.loads(path.read_text()) if path.exists() else {}
            if report.get('complete'):
                break
            if not running or time.monotonic() > started + 180:
                raise SystemExit(f'the app {"hangs" if running else "ended"} with {sorted(report) or "no report"}')
            time.sleep(0.2)
        before_the_end(report)
        self.simctl('terminate', self.bundle_id, check=False)
        app = Path(self.simctl('get_app_container', self.bundle_id, 'app'))
        return report | {
            'simulator': self.simulator,
            'buildMetadata': self.metadata,
            'installed': {'executable': sha256((app / self.executable).read_bytes()),
                          'packaged': packaged(app, self.executable)},
        }

    def export(self, report, prefix):
        """Retains a report. How long each stage took is only printed: it differs in every run."""
        seconds = report.pop('seconds', {})
        out = ROOT / 'results' / f'{prefix}-{self.run}.json'
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
        # Retained results follow the workspace formatter, so `pnpm run lint` stays clean.
        subprocess.run(['pnpm', 'exec', 'biome', 'format', '--write', str(out)], cwd=ROOT.parents[1],
                       capture_output=True, check=True)
        state = f"stopped at {report['error']}" if 'error' in report else 'complete'
        stages = ', '.join(f'{name} {value:.1f}' for name, value in seconds.items() if value >= 1)
        print(f'{prefix}/{self.run}: {state}; exported {out.relative_to(ROOT)}.', f'Stages over a second: {stages}' if stages else '')


def evidence(report, packages, sources, configuration='debug'):
    """What every verifier checks of the build, the installation and the simulator: each check's name and result."""
    meta, device, text = report['buildMetadata'], report['device'], json.dumps(report)
    return {
        'every stage completed': report.get('complete') is True and 'error' not in report,
        'the build is the one of this run': meta['configuration'] == configuration,
        'every source is recorded': set(meta['sources']) == {os.path.relpath(path, ROOT) for path in sources},
        'the sources are the recorded ones': all(
            sha256((ROOT / name).read_bytes()) == digest for name, digest in meta['sources'].items()),
        'the app packages exactly these files': meta['packaged'] == {
            name: sha256(content(source)) for name, source in packages.items()},
        'the installed app is the build': report['installed'] == {
            'executable': meta['executableSha256'], 'packaged': meta['packaged']},
        'built without warnings': meta['warnings'] == {'library': [], 'app': []},
        'deployment target': meta['toolchain']['target'] == 'arm64-apple-ios17.0-simulator',
        'the owned simulator': device['name'] == report['simulator'] == 'Moonpool C10 Retirement',
        'the claimed iOS version and model': (device['os'], device['model']) == ('26.4.1', 'iPhone18,1'),
        'no path of the host computer': '/Users/' not in text and 'CoreSimulator' not in text,
    }
