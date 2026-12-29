"""What both collections share: the probe's commands, its cases and how it stops."""
import json
import re
import subprocess
import time

KIB, MIB = 1024, 1024 * 1024
APPS = [f'com.example.capacity.{letter}' for letter in 'abcdefghijkl']
MOST = 1024.0
"""Megabytes that any process may hold before a case stops. A host app on Android has less room than that and says so."""


def rounded(value):
    """Three digits are more than a collection can repeat."""
    if isinstance(value, dict):
        return {name: rounded(item) for name, item in value.items()}
    if isinstance(value, list):
        return [rounded(item) for item in value]
    return round(value, 1) if isinstance(value, float) else value


class Host:
    """The probe's app on one device. A subclass starts it, carries the commands, and reads memory and processor time."""

    other_ways_to_hide = {}

    def standing(self):
        """How much the system wants to keep each process, where it says so."""
        return {}

    def begin(self):
        """Ends the last process with every page of it and starts the next."""
        self.number, self.pages = 0, {}
        self.launch()

    def ask(self, do, app='', seconds=60, **more):
        self.number += 1
        self.put(self.number, json.dumps({'do': do, 'app': app, **more}))
        deadline = time.monotonic() + seconds
        while (answer := self.take(self.number)) is None:
            if time.monotonic() > deadline or not self.is_running():
                raise SystemExit(f'no answer to {do} {app} {more}, and the app {"runs" if self.is_running() else "has ended"}')
            time.sleep(0.01)
        answer = json.loads(answer)
        if 'error' in answer:
            raise SystemExit(f'{do} {app} {more}: {answer["error"]}')
        return answer

    def open(self, app):
        found = self.ask('open', app)
        self.pages[app] = found.pop('process')
        return found

    def close(self, app):
        del self.pages[app]
        return self.ask('close', app)

    def run(self, app, code, seconds=60):
        return self.ask('run', app, seconds, code=code)

    def answers(self, app):
        """The control: the page still gets an answer."""
        value = self.run(app, 'return capacity.ping()')['value']
        if 'code' in value:
            raise SystemExit(f'{app} got {value}')
        return value['milliseconds']


def capacity(host):
    found = {}
    for count in [1, 2, 4, 8, 12]:
        host.begin()
        time.sleep(1)
        empty = host.memory()
        opened = [host.open(app)['shown'] for app in APPS[:count]]
        for app in host.pages:
            host.answers(app)
        time.sleep(3)
        pages, loaded = dict(host.pages), host.memory()
        for app in list(host.pages):
            host.answers(app)
        for app in list(host.pages):
            host.close(app)
        time.sleep(10)
        found[count] = {'empty': empty, 'open': loaded, 'afterTenSeconds': host.memory(), 'shownAfter': opened,
                        'pagesLeft': sum(host.exists(process) for process in pages.values()), 'processes': len(set(pages.values()))}
    return found


def kernels(host):
    host.begin()
    time.sleep(1)
    found = {'0': {'memory': host.memory()}}
    for count in [1, 2, 4, 8, 12]:
        found[count] = {'milliseconds': host.ask('kernels', count=count)['milliseconds']}
        time.sleep(1)
        found[count]['memory'] = host.memory()
    return found


def opening(host):
    """Five new processes for each way, because the first Portal of a process is the slow one."""
    found = {'cold': [], 'other': [], 'again': [], 'warmWebView': [], 'warmBoth': []}
    for _ in range(5):
        host.begin()
        time.sleep(1)
        found['cold'].append(host.open(APPS[0]))
        found['other'].append(host.open(APPS[1]))
        host.close(APPS[0])
        time.sleep(1)
        found['again'].append(host.open(APPS[0]))
        for way, engine in [('warmWebView', False), ('warmBoth', True)]:
            host.begin()
            time.sleep(1)
            host.ask('warm', engine=engine)
            time.sleep(1)
            found[way].append(host.open(APPS[0]))
    return found


def hidden(host):
    found = {}
    ways = {'hidden': {'told': False}, 'told': {'told': True}, 'told and polite': {'told': True}} | host.other_ways_to_hide
    for way, how in ways.items():
        polite = way == 'told and polite'
        host.begin()
        for app in APPS[:4]:
            host.open(app)
            host.run(app, f'capacity.animate({json.dumps(polite)}); return null')
        time.sleep(1)
        shown = {'load': host.load(host.pages.values(), 3)} | host.standing()
        for app in APPS[1:4]:
            host.ask('hide', app, **how)
        time.sleep(1)
        before = [host.run(app, 'return capacity.worked()')['value'] for app in APPS[:4]]
        load = host.load(host.pages.values(), 3)
        after = [host.run(app, 'return capacity.worked()')['value'] for app in APPS[:4]]
        time.sleep(30)
        found[way] = {'shown': shown, 'load': load, 'worked': [
            {'beats': then['beats'] - first['beats'], 'frames': then['frames'] - first['frames'], 'visibility': then['visibility']}
            for first, then in zip(before, after)], 'loadLater': host.load(host.pages.values(), 3)} | host.standing()
        for app in APPS[:4]:
            host.answers(app)
    return found


def pressure(host):
    host.begin()
    for app in APPS[:4]:
        host.open(app)
    for app in APPS[1:4]:
        host.ask('hide', app, told=False)
    time.sleep(3)
    pages, before = dict(host.pages), host.memory()
    warned = host.warn()
    time.sleep(5)
    after = host.memory()
    left = [host.exists(process) for process in pages.values()]
    return {'before': before, 'after': after, 'warned': warned, 'pagesLeft': left,
            'answered': [host.answers(app) for app, there in zip(APPS, left) if there]}


def texts(host):
    """Each size in a process of its own, because no process gives back all that it has once held."""
    found = {}
    for kind, units in [('plain', 1), ('control', 6)]:
        for size in [64 * KIB, 256 * KIB, MIB, 4 * MIB, 16 * MIB]:
            host.begin()
            host.open(APPS[0])
            host.answers(APPS[0])
            time.sleep(1)
            entry, expected = {}, 0
            for way in ['up', 'down']:
                before = host.peak(host.pages[APPS[0]])
                seen = host.run(APPS[0], f"return capacity.{way}({size // units - 64}, '{kind}')", 120)
                entry[way] = seen | {'page': [before, host.peak(host.pages[APPS[0]])]}
                # The next size has four times as much, and needs that much room.
                expected = max(expected, *(4 * (highest - first) + first - 0.75 * most for first, highest, most in [
                    (seen['host']['before'], seen['host']['highest'], seen['host'].get('most', MOST)), (*entry[way]['page'], MOST)]))
            entry['memory'] = host.memory()
            entry['afterwards'] = host.answers(APPS[0])
            found[f'{kind} {size // KIB} KiB'] = entry
            if expected > 0 and size < 16 * MIB:
                entry['stopped'] = 'the next size could be too much'
                break
    return found


def waiting(host):
    """What the calls hold is known only afterwards, so they are sent in ten parts, and none is sent past half of the room."""
    found = {}
    for length in [16, 16 * KIB]:
        for count in [100, 1000, 10000]:
            host.begin()
            host.open(APPS[0])
            host.open(APPS[1])
            alone = sorted(host.answers(APPS[1]) for _ in range(9))[4]
            time.sleep(1)
            seen, sent, parts = {'before': host.memory()}, 0, []
            while sent < count and host.has_room():
                parts.append(host.ask('waiting', APPS[0], 120, count=count // 10, length=length))
                sent += count // 10
            seen |= {'sent': sent, 'milliseconds': sum(part['milliseconds'] for part in parts), 'mainLongest': max(part['mainLongest'] for part in parts),
                     'mainBusy': sum(part['mainBusy'] for part in parts),
                     'memory': host.memory(), 'otherAlone': alone, 'otherMeanwhile': sorted(host.answers(APPS[1]) for _ in range(9))[4],
                     'own': sorted(host.answers(APPS[0]) for _ in range(9))[4]}
            host.close(APPS[0])
            time.sleep(3)
            seen['afterClosing'] = host.memory()
            found[f'{count} of {length}'] = seen
    return found


def closing(host):
    """Whether what a Portal has used comes back once it has ended, or adds up."""
    host.begin()
    host.open(APPS[1])
    time.sleep(2)
    found = [host.memory()]
    for _ in range(5):
        host.open(APPS[0])
        host.ask('waiting', APPS[0], 120, count=1000, length=16 * KIB)
        host.close(APPS[0])
        time.sleep(5)
        found.append(host.memory())
    host.answers(APPS[1])
    return found


def members(host, kinds):
    host.begin()
    host.open(APPS[0])
    found = {}
    for kind in kinds:
        found[kind] = {}
        for count in [1000, 2000, 4000, 8000, 16000]:
            found[kind][count] = host.run(APPS[0], f"return capacity.names('{kind}', {count})")['value']
    host.answers(APPS[0])
    return found


def export(out, report, workspace):
    """Retained results follow the workspace formatter, which leaves out what Git ignores."""
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    if out.parent.name == 'results':
        subprocess.run(['pnpm', 'exec', 'biome', 'format', '--write', str(out)], cwd=workspace, capture_output=True, check=True)


def footprints(output):
    """The bytes in the output of `footprint -f bytes`, now and at the highest, in megabytes."""
    return [int(re.search(rf'{name}: (\d+) B', output)[1]) / MIB for name in ['phys_footprint', 'phys_footprint_peak']]


def read(*command, check=True):
    return subprocess.run(command, capture_output=True, text=True, timeout=60, check=check).stdout
