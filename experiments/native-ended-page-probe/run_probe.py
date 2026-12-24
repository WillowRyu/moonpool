"""Open and close real Portals on one simulator and watch what stays of their pages.

The app only carries out commands. This script decides the order, reads the web
processes with `ps` from outside, and counts the images that the pages ask its
loopback server for. Writes results/ios-<version>.json, or local-results/ for a
run of single cases.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse
import json
import re
import subprocess
import threading
import time

from build_probe import APP, BUNDLE_ID, METADATA, ROOT, sources


def simctl(*parts, check=True):
    return subprocess.run(['xcrun', 'simctl', *parts], capture_output=True, text=True, timeout=60, check=check).stdout.strip()


def named(udid):
    """The simulator's name. Only simulators that Moonpool made may be used."""
    devices = json.loads(simctl('list', 'devices', '--json'))['devices']
    device = next(device for group in devices.values() for device in group if device['udid'] == udid)
    if not device['name'].startswith('Moonpool ') or device['state'] != 'Booted':
        raise SystemExit('not a booted simulator of this project')
    return device['name']


class Images(ThreadingHTTPServer):
    """Notes when each page asked for an image. Answers without one."""

    def __init__(self):
        self.asked = []
        super().__init__(('127.0.0.1', 0), self.Answer)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    class Answer(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.asked.append((time.monotonic(), self.path.split('/')[1]))
            self.send_response(404)
            self.send_header('Content-Length', '0')
            self.end_headers()

        def log_message(self, *_):
            pass

    def count(self, label, since=0.0):
        return sum(1 for at, asked in self.asked if asked == label and at > since)


def usage(process):
    """CPU seconds that a process has used so far, or None once it has ended."""
    row = subprocess.run(['ps', '-o', 'time=,state=', '-p', str(process)], capture_output=True, text=True).stdout.split()
    if not row or row[1].startswith('Z'):
        return None
    minutes, seconds = row[0].rsplit(':', 1)
    return int(minutes.split(':')[-1]) * 60 + float(seconds)


def footprint(process):
    """The megabytes that iOS would hold against the process's limit. `ps` also counts what it shares with others."""
    found = subprocess.run(['footprint', '-p', str(process)], capture_output=True, text=True).stdout
    return int(re.search(r'phys_footprint: (\d+) MB', found)[1])


def load(processes, seconds=1.0):
    """For each process the share of a core it used during `seconds` and its megabytes, or None if it has ended."""
    start, before = time.monotonic(), [usage(process) for process in processes]
    time.sleep(seconds)
    after, elapsed = [usage(process) for process in processes], time.monotonic() - start
    return [None if then is None or now is None else {'cores': round((now - then) / elapsed, 2), 'megabytes': footprint(process)}
            for process, then, now in zip(processes, before, after)]


def ended(process, seconds):
    """How many seconds passed until the process ended, or None if it did not within `seconds`."""
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        if usage(process) is None:
            return round(time.monotonic() - start, 2)
        time.sleep(0.02)
    return None


class Host:
    """The probe's app on one simulator. Each start is a new process that opens a mini app of its own."""

    def __init__(self, udid, images):
        self.udid, self.images = udid, images
        simctl('terminate', udid, BUNDLE_ID, check=False)
        simctl('uninstall', udid, BUNDLE_ID, check=False)
        simctl('install', udid, str(APP))
        self.documents = Path(simctl('get_app_container', udid, BUNDLE_ID, 'data')) / 'Documents'

    def start(self, app):
        """Ends the last process with every page of it, and starts the next."""
        simctl('terminate', self.udid, BUNDLE_ID, check=False)
        self.app, self.number, self.processes, self.closed = f'com.example.ended.{app}', 0, {}, {}
        self.images.asked = []
        for name in ['commands', 'answers']:
            (self.documents / name).mkdir(parents=True, exist_ok=True)
            for file in (self.documents / name).iterdir():
                file.unlink()
        self.show()

    def show(self):
        """Starts the app, or brings it back to the front."""
        self.process = int(simctl('launch', self.udid, BUNDLE_ID).split()[-1])

    def leave(self):
        """Puts another app in front."""
        simctl('launch', self.udid, 'com.apple.Preferences')

    def ask(self, do, **more):
        self.number += 1
        command, answer = (self.documents / name / f'{self.number}.json' for name in ['commands', 'answers'])
        command.with_suffix('.new').write_text(json.dumps({'do': do, 'app': self.app, **more}))
        command.with_suffix('.new').rename(command)
        deadline = time.monotonic() + 20
        while not answer.exists():
            if time.monotonic() > deadline:
                raise SystemExit(f'no answer to {do} {more}')
            time.sleep(0.01)
        return json.loads(answer.read_text())

    def expect(self, do, **more):
        found = self.ask(do, **more)
        if 'error' in found:
            raise SystemExit(f'{do} {more}: {found["error"]}')
        return found

    @property
    def server(self):
        return f'http://localhost:{self.images.server_port}'

    def open(self, label, role, **more):
        found = self.expect('open', label=label, role=role, server=self.server, **more)
        self.processes[label] = found['process']
        return found

    def close(self, label):
        found = self.expect('close', label=label)
        self.closed[label] = (time.monotonic(), found['messages'])
        return found['released']

    def read(self, label):
        """What the app's next page finds."""
        found = self.open(label, 'read')
        self.close(label)
        return json.loads(found['reading'])

    def end(self, label, seconds=3):
        """Closes a Portal whose page has run for a second, and waits for its page's process to end."""
        time.sleep(1)
        running, images = load([self.processes[label]])[0], self.images.count(label)
        released = self.close(label)
        return {'running': running, 'images': images, 'released': released,
                'ended': ended(self.processes[label], seconds)}

    def reached(self, label):
        """What came from a page after its Portal had ended. The first moments do not count: it may have been under way."""
        moment, messages = self.closed[label]
        return {'messages': self.expect('messages', label=label)['messages'] - messages,
                'images': self.images.count(label, moment + 0.5)}


# What each case leaves behind ends with the next start.

def returning(host):
    """Control: the script returns after every beat."""
    host.open('A', 'returning')
    found = host.end('A') | {'next': host.read('B'), 'reached': host.reached('A')}
    return found | {'removal': host.ask('remove')}


def leaving(host):
    """The script hangs only when its page is closed."""
    host.open('A', 'leaving')
    return host.end('A') | {'next': host.read('B')}


def slow(host):
    """The script returns five seconds after the page has loaded."""
    host.open('A', 'slow')
    return host.end('A', 8) | {'next': host.read('B')}


def stuck(host):
    """The script never returns."""
    host.open('A', 'stuck')
    found = host.end('A')
    if found['ended'] is None:
        # WebKit ends a process that it has told to stop after 30 seconds at the latest.
        time.sleep(host.closed['A'][0] + 35 - time.monotonic())
    found |= {'later': load([host.processes['A']])[0], 'next': host.read('B'), 'reached': host.reached('A')}
    simctl('terminate', host.udid, BUNDLE_ID)
    return found | {'endedWithHost': ended(host.processes['A'], 5)}


def holding(host):
    """The script never returns, and holds a lock and an unfinished transaction."""
    host.open('A', 'holding')
    return host.end('A') | {'next': host.read('B')}


def several(host):
    """Five Portals of one app are opened and closed, each with a script that never returns."""
    def opening():
        times = []
        for _ in range(3):
            times.append(host.open('plain', 'returning')['milliseconds'])
            host.close('plain')
        return sorted(times)[1]

    opening()
    before = opening()
    for label in 'ABCDE':
        host.open(label, 'stuck')
        host.close(label)
    time.sleep(3)
    return {'openingBefore': before, 'later': load([host.processes[label] for label in 'ABCDE'], 3), 'openingAfter': opening()}


def cleared(host):
    """The host deletes the app's data after the end of its Portal."""
    host.open('A', 'stuck')
    found = host.end('A')
    host.expect('clear')
    time.sleep(1)
    return found | {'next': host.read('B')}


def removed(host):
    """The host removes the app's store after the end of its Portal."""
    host.open('A', 'stuck')
    found = host.end('A') | {'removal': host.ask('remove')}
    # A new process. It opens another app first, because WebKit must have started before anyone asks about stores.
    host.start('removed')
    host.open('other', 'returning', app='com.example.ended.other')
    return found | {'removalByNextHost': host.ask('remove')}


def background(host):
    """The host app leaves the front. A second hung page, whose Portal stays open, shows what the system stops by itself."""
    host.open('A', 'stuck')
    found, process = host.end('A'), host.process
    host.open('open', 'stuck')
    host.leave()
    time.sleep(8)
    ended_page, open_page = load([host.processes['A'], host.processes['open']], 2)
    host.show()
    return found | {'away': ended_page, 'openAway': open_page, 'sameHost': host.process == process}


WAYS = ['nothing', 'stopLoading', 'blank document', 'data URL', 'another site', 'simulated site',
        'suspended when inactive', 'private call']


def ways(host):
    """What a host could do to a hung page before it closes the Portal."""
    found = {}
    for number, way in enumerate(WAYS):
        host.start(f'way{number}')
        host.open('A', 'stuck')
        time.sleep(0.5)
        left = host.expect('try', label='A', way=way, server=host.server)['leftPage']
        host.close('A')
        found[way] = {'leftPage': left, 'ended': ended(host.processes['A'], 2)}
    return found


CASES = {case.__name__: case for case in [
    returning, slow, leaving, stuck, holding, several, cleared, removed, background, ways]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--udid', required=True)
    parser.add_argument('--case', choices=CASES, nargs='+', help='only these, into local-results/')
    arguments = parser.parse_args()
    name, build = named(arguments.udid), json.loads(METADATA.read_text())
    if build['sources'] != sources():
        raise SystemExit('a source file changed after the build')
    runs, images = [], Images()
    for _ in range(1 if arguments.case else 2):
        host, run = Host(arguments.udid, images), {}
        for case in arguments.case or CASES:
            host.start(case)
            device = host.expect('describe')
            run[case] = CASES[case](host)
            print(f'{device["os"]} {case}: {json.dumps(run[case])}', flush=True)
        simctl('uninstall', arguments.udid, BUNDLE_ID)
        runs.append(run)
    folder = ROOT / ('local-results' if arguments.case else 'results')
    folder.mkdir(exist_ok=True)
    report = {'device': device | {'name': name}, 'build': build, 'runs': runs}
    (folder / f'ios-{device["os"]}.json').write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
