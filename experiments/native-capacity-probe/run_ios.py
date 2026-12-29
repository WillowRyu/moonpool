"""Run the capacity cases on one booted simulator of this project and write results/ios-<run>.json.

    python3 run_ios.py <udid> --run first|repeat [case …]

With cases named, the result goes to local-results/ instead.
"""
from pathlib import Path
import argparse
import json
import time

import host as shared
from build_ios import APP, BUNDLE_ID, METADATA, ROOT, WORKSPACE, ios, sources
from host import footprints, read


def simctl(*parts, check=True):
    return read('xcrun', 'simctl', *parts, check=check).strip()


class Simulator(shared.Host):
    def __init__(self, udid):
        booted = [device for group in json.loads(simctl('list', 'devices', '--json'))['devices'].values() for device in group
                  if device['state'] == 'Booted']
        # The pages' processes do not say to which simulator they belong.
        if [device['udid'] for device in booted] != [udid] or not booted[0]['name'].startswith('Moonpool '):
            raise SystemExit('not the only booted simulator, or not one of this project')
        self.udid, self.name = udid, booted[0]['name']
        simctl('terminate', udid, BUNDLE_ID, check=False)
        simctl('uninstall', udid, BUNDLE_ID, check=False)
        simctl('install', udid, str(APP))
        self.documents = Path(simctl('get_app_container', udid, BUNDLE_ID, 'data')) / 'Documents'

    def launch(self):
        simctl('terminate', self.udid, BUNDLE_ID, check=False)
        for name in ['commands', 'answers']:
            (self.documents / name).mkdir(parents=True, exist_ok=True)
            for file in (self.documents / name).iterdir():
                file.unlink()
        deadline = time.monotonic() + 20
        while self.webkit() and time.monotonic() < deadline:
            time.sleep(0.1)
        self.process = int(simctl('launch', self.udid, BUNDLE_ID).split()[-1])

    def put(self, number, text):
        path = self.documents / 'commands' / f'{number}.json'
        path.with_suffix('.new').write_text(text)
        path.with_suffix('.new').rename(path)

    def take(self, number):
        path = self.documents / 'answers' / f'{number}.json'
        return path.read_text() if path.exists() else None

    def is_running(self):
        return self.exists(self.process)

    def exists(self, process):
        state = read('ps', '-o', 'state=', '-p', str(process), check=False).strip()
        return bool(state) and not state.startswith('Z')

    def webkit(self):
        """The processes of WebKit in the simulator, and what each is for."""
        rows = [row.split(None, 1) for row in read('ps', '-axo', 'pid=,command=').splitlines()]
        return {int(pid): command.split('com.apple.WebKit.')[1].split()[0].split('.')[0] for pid, command in rows
                if 'CoreSimulator' in command and 'com.apple.WebKit.' in command}

    def memory(self):
        """Megabytes of the host app and of each process of WebKit."""
        found = {'host': footprints(read('footprint', '-f', 'bytes', '-p', str(self.process)))[0], 'pages': [], 'spare': []}
        for pid, kind in self.webkit().items():
            output = read('footprint', '-f', 'bytes', '-p', str(pid), check=False)
            if 'phys_footprint' not in output:
                continue  # It has ended meanwhile.
            size = footprints(output)[0]
            if kind == 'WebContent':
                found['pages' if pid in self.pages.values() else 'spare'].append(size)
            else:
                found[kind] = size
        return found

    def has_room(self):
        found = self.memory()
        return max(found['host'], *found['pages']) < shared.MOST / 2

    def peak(self, process):
        return footprints(read('footprint', '-f', 'bytes', '-p', str(process)))[1]

    def load(self, processes, seconds):
        """How many percent of one core each process uses."""
        def used(process):
            minutes, rest = read('ps', '-o', 'time=', '-p', str(process)).strip().rsplit(':', 1)
            return int(minutes.split(':')[-1]) * 60 + float(rest)
        processes, start = list(processes), time.monotonic()
        before = [used(process) for process in processes]
        time.sleep(seconds)
        return [100 * (used(process) - then) / (time.monotonic() - start) for process, then in zip(processes, before)]

    def warn(self):
        """What the Simulator's menu does to an app, and WebKit's own notification for its processes."""
        self.ask('warn')
        simctl('spawn', self.udid, 'notifyutil', '-p', 'org.WebKit.lowMemory')
        time.sleep(1)
        return self.ask('memory')['warnings']


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('udid')
    parser.add_argument('--run', choices=['first', 'repeat'], required=True)
    parser.add_argument('cases', nargs='*')
    options = parser.parse_intermixed_args()
    build = json.loads(METADATA.read_text())
    if build['sources'] != sources():
        raise SystemExit('a source file changed after the build')
    host = Simulator(options.udid)
    cases = {name: getattr(shared, name) for name in ['capacity', 'kernels', 'opening', 'hidden', 'pressure', 'texts', 'waiting', 'closing']} | {
        'members': lambda host: shared.members(host, ['ordinary', 'chosen for iOS 26', 'chosen for iOS 27'])}
    host.begin()
    report = {'run': options.run, 'device': host.ask('describe'), 'simulator': host.name, 'build': build,
              'scripts': {name: ios.sha256((ROOT / name).read_bytes()) for name in ['host.py', 'run_ios.py']},
              'mac': {'memory': int(read('sysctl', '-n', 'hw.memsize')), 'model': read('sysctl', '-n', 'hw.model').strip()}, 'seconds': {}}
    out = ROOT / ('local-results' if options.cases else 'results') / f'ios-{options.run}.json'
    out.parent.mkdir(exist_ok=True)
    for name in options.cases or cases:
        start = time.monotonic()
        report[name] = shared.rounded(cases[name](host))
        report['seconds'][name] = round(time.monotonic() - start)
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
        print(name, report['seconds'][name], 's', flush=True)
    simctl('terminate', options.udid, BUNDLE_ID, check=False)
    seconds = report.pop('seconds')
    shared.export(out, report, WORKSPACE)
    print(f'exported {out.relative_to(ROOT)} after {sum(seconds.values())} s')


if __name__ == '__main__':
    main()
