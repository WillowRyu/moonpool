"""Run the capacity cases on the owned emulator and write results/android-<run>.json.

    python3 run_android.py --run first|repeat [case …]

With cases named, the result goes to local-results/ instead. The device is that of native/android/local-results/android-ownership.json.
The app gets its commands through `adb reverse`, and memory is read as root of the emulator.
"""
import argparse
import hashlib
import json
import select
import socket
import time

import host as shared
from build_android import ANDROID, APK, METADATA, ROOT, WORKSPACE, sources
from host import read

PACKAGE = 'org.moonpool.android.capacity'


class Emulator(shared.Host):
    def __init__(self):
        ownership = json.loads((ANDROID / 'local-results/android-ownership.json').read_text())
        self.serial, self.name = ownership['owned'], ownership['avd']
        if not self.serial.startswith('emulator-') or self.serial in [device['serial'] for device in ownership['protected']]:
            raise SystemExit('the ownership record does not name an owned emulator')
        if self.adb('emu', 'avd', 'name').splitlines()[:1] != [self.name]:
            raise SystemExit('the emulator is not the owned AVD')
        self.adb('install', '-r', str(APK))
        self.adb('shell', 'am', 'force-stop', PACKAGE)
        self.adb('shell', 'pm', 'clear', PACKAGE)
        self.server = socket.create_server(('127.0.0.1', 0))
        self.port = self.server.getsockname()[1]
        self.adb('reverse', f'tcp:{self.port}', f'tcp:{self.port}')
        self.connection = None

    def adb(self, *parts, check=True):
        return read('adb', '-s', self.serial, *parts, check=check)

    def root(self, script):
        return self.adb('shell', 'su', '0', 'sh', '-c', f"'{script}'", check=False)

    def launch(self):
        if self.connection:
            self.connection.close()
        self.adb('shell', 'am', 'force-stop', PACKAGE)
        time.sleep(1)
        # Other apps of the emulator can have a WebView too.
        self.others = set(self.webview())
        self.adb('shell', 'am', 'start', '-n', f'{PACKAGE}/.CapacityActivity', '--ei', 'port', str(self.port))
        self.server.settimeout(20)
        self.connection, _ = self.server.accept()
        self.received = b''
        self.process = int(self.adb('shell', 'pidof', PACKAGE))

    def put(self, number, text):
        self.connection.sendall(text.encode() + b'\n')

    def take(self, number):
        if select.select([self.connection], [], [], 0)[0]:
            self.received += self.connection.recv(1 << 20)
        if not self.received.endswith(b'\n'):
            return None
        line, self.received = self.received, b''
        return line.decode()

    def is_running(self):
        return self.exists(self.process)

    def exists(self, process):
        return self.root(f'[ -d /proc/{process} ] && echo yes').strip() == 'yes'

    def webview(self):
        """The processes that WebView starts for apps, and what each is for."""
        rows = [row.split(None, 1) for row in self.adb('shell', 'ps', '-A', '-o', 'PID,ARGS').splitlines()[1:]]
        found = {}
        for pid, name in [row for row in rows if len(row) == 2 and 'webview' in row[1]]:
            kind = 'kernels' if 'js_sandbox' in name.lower() or 'jssandbox' in name.lower() else 'pages' if 'sandboxed_process' in name else 'service'
            found[int(pid)] = (kind, name)
        return found

    def memory(self):
        """Megabytes of the host app and of the processes that WebView has started for it (PSS), and what the host app says of its own heaps."""
        ours = {pid: kind for pid, (kind, name) in self.webview().items() if pid not in self.others}
        output = self.root('; '.join(f'echo {pid} $(grep ^Pss: /proc/{pid}/smaps_rollup)' for pid in [self.process, *ours]))
        sizes = {int(row.split()[0]): int(row.split()[2]) / 1024 for row in output.splitlines() if len(row.split()) > 2}
        found = {'host': sizes[self.process], 'pages': [], 'spare': [], 'kernels': []}
        for pid, kind in ours.items():
            if pid in sizes:
                found.setdefault('spare' if kind == 'pages' and pid not in self.pages.values() else kind, []).append(sizes[pid])
        heaps = self.ask('memory')
        return found | {'javaHeap': heaps['host'], 'nativeHeap': heaps['native']}

    def has_room(self):
        found = self.memory()
        return found['javaHeap'] < self.most / 2 and max(found['pages'] + found['kernels']) < shared.MOST / 2

    def ticks(self, processes):
        output = self.root('; '.join(f'cat /proc/{process}/stat' for process in processes))
        return {int(row.split()[0]): sum(int(part) for part in row.rsplit(')', 1)[1].split()[11:13]) for row in output.splitlines() if ')' in row}

    def open(self, app):
        found = self.ask('open', app)
        # Android does not tell which process shows a page, so the page keeps its own busy.
        pages = [pid for pid, (kind, name) in self.webview().items() if kind == 'pages' and pid not in self.others]
        before = self.ticks(pages)
        self.run(app, 'capacity.burn(250); return null')
        after = self.ticks(pages)
        self.pages[app] = max(pages, key=lambda pid: after.get(pid, 0) - before.get(pid, 0))
        return found

    def peak(self, process):
        """The highest resident memory. It counts pages that the process shares with others."""
        return int(self.root(f'grep VmHWM /proc/{process}/status').split()[1]) / 1024

    def load(self, processes, seconds):
        processes, start = list(processes), time.monotonic()
        before = self.ticks(processes)
        time.sleep(seconds)
        after, elapsed = self.ticks(processes), time.monotonic() - start
        # A tick is a hundredth of a second, so this is how many percent of one core each process uses.
        return [(after[process] - before[process]) / elapsed for process in processes]

    other_ways_to_hide = {'told and waived': {'told': True, 'waived': True}}

    def standing(self):
        """The scores of the host app and of its pages. The system ends the process with the highest one first."""
        return {'scores': [int(self.root(f'cat /proc/{process}/oom_score_adj')) for process in [self.process, *self.pages.values()]]}

    def warn(self):
        """What the system tells an app in front when memory is short."""
        said = self.adb('shell', 'am', 'send-trim-memory', PACKAGE, 'RUNNING_CRITICAL', check=False)
        time.sleep(1)
        return {'warnings': self.ask('memory')['warnings'], 'said': said.strip()}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--run', choices=['first', 'repeat'], required=True)
    parser.add_argument('cases', nargs='*')
    options = parser.parse_intermixed_args()
    build = json.loads(METADATA.read_text())
    if build['sources'] != sources() or hashlib.sha256(APK.read_bytes()).hexdigest() != build['apkSha256']:
        raise SystemExit('the build is not that of these sources')
    host = Emulator()
    cases = {name: getattr(shared, name) for name in ['capacity', 'kernels', 'opening', 'hidden', 'pressure', 'texts', 'waiting', 'closing']} | {
        'members': lambda host: shared.members(host, ['ordinary', 'numbers'])}
    host.begin()
    device = host.ask('describe')
    host.most = device['mostJavaHeap']
    report = {'run': options.run, 'device': device | {'memory': int(host.adb('shell', 'cat', '/proc/meminfo').split()[1]) / 1024, 'avd': host.name}, 'build': build,
              'scripts': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in ['host.py', 'run_android.py']}}
    out = ROOT / ('local-results' if options.cases else 'results') / f'android-{options.run}.json'
    out.parent.mkdir(exist_ok=True)
    seconds = {}
    try:
        for name in options.cases or cases:
            start = time.monotonic()
            report[name] = shared.rounded(cases[name](host))
            seconds[name] = round(time.monotonic() - start)
            out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
            print(name, seconds[name], 's', flush=True)
    finally:
        host.adb('shell', 'am', 'force-stop', PACKAGE)
        host.adb('reverse', '--remove', f'tcp:{host.port}', check=False)
    shared.export(out, report, WORKSPACE)
    print(f'exported {out.relative_to(ROOT)} after {sum(seconds.values())} s')


if __name__ == '__main__':
    main()
