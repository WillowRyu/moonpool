"""Run the probe's app for an iPhone and bring its report back.

The app does everything by itself. This script builds, signs and installs it, puts Settings in front of
it for a while when the app asks for that, and copies the report. Writes results/phone-<version>.json for
an iPhone and local-results/phone-<version>.json for a simulator, which only shows that the app works.
"""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import tempfile
import time

from run_probe import named, simctl

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT / 'phone.swiftpm'
DERIVED = ROOT / 'build/phone'
BUNDLE_ID = 'org.moonpool.ios.phoneprobe'
SETTINGS = 'com.apple.Preferences'
LIBRARY = ROOT.parents[1] / 'native/ios/PortalWeb/Sources'


def sources():
    """What the report depends on, by its hash."""
    files = [ROOT / 'run_phone.py', *PROJECT.rglob('*'), *LIBRARY.rglob('*')]
    return {str(file.relative_to(ROOT.parents[1])): hashlib.sha256(file.read_bytes()).hexdigest()
            for file in sorted(files) if file.is_file() and '.build' not in file.parts and '.swiftpm' not in file.parts[-2:]}


def build(platform, *settings):
    command = ['nice', '-n', '15', 'xcodebuild', 'build', '-quiet', '-scheme', 'MoonpoolPhone', '-configuration', 'Release',
               '-destination', f'generic/platform={platform}', '-derivedDataPath', str(DERIVED), 'ARCHS=arm64', *settings]
    if subprocess.run(command, cwd=PROJECT).returncode:
        raise SystemExit('the build failed')
    folder = 'Release-iphoneos' if platform == 'iOS' else 'Release-iphonesimulator'
    return DERIVED / f'Build/Products/{folder}/MoonpoolPhone.app'


class Simulator:
    def __init__(self, udid):
        named(udid)
        self.udid = udid

    def build(self, _):
        return build('iOS Simulator')

    def install(self, app):
        simctl('uninstall', self.udid, BUNDLE_ID, check=False)
        simctl('install', self.udid, str(app))

    def show(self, app):
        simctl('launch', self.udid, app)

    def report(self):
        file = Path(simctl('get_app_container', self.udid, BUNDLE_ID, 'data')) / 'Documents/phone.json'
        return json.loads(file.read_text()) if file.exists() else {}

    def remove(self):
        simctl('uninstall', self.udid, BUNDLE_ID)


class Phone:
    """An iPhone in developer mode that trusts this Mac."""

    def __init__(self, device):
        self.device = device

    def ask(self, *parts, check=True):
        found = subprocess.run(['xcrun', 'devicectl', *parts], capture_output=True, text=True, timeout=120)
        if check and found.returncode:
            raise SystemExit(f'devicectl {" ".join(parts[:3])} failed:\n{found.stderr.strip()}')
        return found.returncode == 0

    def build(self, team):
        # Xcode may register the app's id and the iPhone with this team.
        return build('iOS', '-allowProvisioningUpdates', 'CODE_SIGN_STYLE=Automatic', f'DEVELOPMENT_TEAM={team}')

    def install(self, app):
        self.remove()
        self.ask('device', 'install', 'app', '--device', self.device, str(app))

    def show(self, app):
        self.ask('device', 'process', 'launch', '--device', self.device, app)

    def report(self):
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / 'phone.json'
            self.ask('device', 'copy', 'from', '--device', self.device, '--domain-type', 'appDataContainer',
                     '--domain-identifier', BUNDLE_ID, '--source', 'Documents/phone.json', '--destination', str(copy), check=False)
            return json.loads(copy.read_text()) if copy.exists() else {}

    def remove(self):
        self.ask('device', 'uninstall', 'app', '--device', self.device, BUNDLE_ID, check=False)


def wait(target, what, seconds, done):
    deadline = time.monotonic() + seconds
    while not done(report := target.report()):
        if time.monotonic() > deadline:
            raise SystemExit(f'timed out waiting for {what}; the report has {list(report)}')
        time.sleep(2)
    return report


def asks_for_background(report):
    return any(moment['event'] == 'waiting for the background' for moment in report.get('moments', []))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument('--phone', metavar='DEVICE', help='as `xcrun devicectl list devices` names it')
    where.add_argument('--simulator', metavar='UDID')
    parser.add_argument('--team', help='the development team that signs the app for an iPhone')
    parser.add_argument('--away', type=int, default=60, help='seconds in the background')
    arguments = parser.parse_args()
    if arguments.phone and not arguments.team:
        parser.error('an iPhone needs --team')
    target, before = Phone(arguments.phone) if arguments.phone else Simulator(arguments.simulator), sources()
    app = target.build(arguments.team)
    if sources() != before:
        raise SystemExit('a source file changed during the build')
    target.install(app)
    try:
        target.show(BUNDLE_ID)
        wait(target, 'the cases in the foreground', 240, asks_for_background)
        target.show(SETTINGS)
        time.sleep(arguments.away)
        target.show(BUNDLE_ID)
        report = wait(target, 'the end', 60, lambda report: report.get('complete'))
    finally:
        target.remove()
    folder = ROOT / ('results' if arguments.phone else 'local-results')
    folder.mkdir(exist_ok=True)
    file = folder / f'phone-{report["device"]["os"]}.json'
    file.write_text(json.dumps({'away': arguments.away, 'sources': before} | report, indent=2, sort_keys=True) + '\n')
    print(f'wrote {file.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
