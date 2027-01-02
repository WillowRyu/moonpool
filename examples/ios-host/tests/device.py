"""
What the checks need from a simulator: what is on the screen, and a finger.

The screen is read as a screen reader reads it, and touched where it says that something is. The app knows nothing of this. The
eyes and the finger are a UI test that never ends by itself (driver/Driver.swift).
"""
from pathlib import Path
import ctypes
import json
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import time

HERE = Path(__file__).resolve().parent
HOST = HERE.parent
SCRATCH = HOST / 'local-results'
PORT = 47445
# XCUIElement.ElementType. Those of the second line only hold others, and what they are called says nothing to the user.
KINDS = {9: 'Button', 12: 'CheckBox', 40: 'CheckBox', 42: 'Link', 43: 'Image', 48: 'Text', 49: 'Field', 50: 'Field', 54: 'MenuItem',
         1: 'Other', 2: 'App', 4: 'Window', 7: 'Alert', 19: 'Keyboard', 21: 'Bar', 24: 'Toolbar', 32: 'Collection', 46: 'Scroll',
         58: 'WebView', 75: 'Cell'}
AROUND = ['Other', 'App', 'Window', 'Alert', 'Keyboard', 'Bar', 'Toolbar', 'Collection', 'Scroll', 'WebView', 'Cell']


class Missing(Exception):
    """Something that should be on the screen is not there."""


class Node:
    def __init__(self, element):
        self.kind = KINDS.get(element['kind'], str(element['kind']))
        self.label, self.text, self.name = element['label'] or element['hint'], element['value'], element['name']
        self.ticked = self.kind == 'CheckBox' and element['value'] == '1'
        # The part that can be seen, and where the whole of it is.
        self.left, self.top, width, height, self.begin, self.end = element['frame']
        self.right, self.bottom = self.left + width, self.top + height
        self.of_page = element['page']

    def __eq__(self, other):
        return vars(self) == vars(other)

    @property
    def seen(self):
        return self.right > self.left and self.bottom > self.top

    @property
    def legible(self):
        """Something to read, and at least half of it can be seen. So what stands in one row can be read together or not at all."""
        return self.seen and self.kind not in AROUND and self.bottom - self.top >= (self.end - self.begin) / 2

    @property
    def center(self):
        return (self.left + self.right) / 2, (self.top + self.bottom) / 2

    def __str__(self):
        if self.kind == 'CheckBox':
            return f'[{"x" if self.ticked else " "}] {self.label}'
        if self.kind == 'Field':
            return f'field {self.label}: {"" if self.text == self.label else self.text}'
        return {'Button': 'button: ', 'Image': 'picture: ', 'Link': 'link: '}.get(self.kind, '') + self.label


def run(*command, check=True, **options):
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, errors='replace', **options)
    if check and done.returncode:
        raise SystemExit(f'{command[0]} {command[1]} failed: {done.stdout[-3000:]}{done.stderr[-3000:]}')
    return done.stdout.strip()


LIBPROC = ctypes.CDLL('/usr/lib/libproc.dylib')


def processes(name):
    """The processes of this name that belong to a simulator, so only one of them may run while the checks do. `ps` takes ten
    times as long, and some processes have to be caught as soon as they are there."""
    pids, path, found = (ctypes.c_int * 10000)(), ctypes.create_string_buffer(4096), []
    for pid in pids[:LIBPROC.proc_listallpids(pids, ctypes.sizeof(pids))]:
        if LIBPROC.proc_pidpath(pid, path, 4096) > 0 and b'/CoreSimulator/' in path.value and path.value.endswith(f'/{name}'.encode()):
            found.append(pid)
    return found


class Device:
    def __init__(self, udid, tests):
        """[tests] is the file that Xcode has written for the driver (.xctestrun)."""
        self.udid = udid
        shutil.rmtree(SCRATCH / 'driver.xcresult', ignore_errors=True)
        self.log = (SCRATCH / 'driver.log').open('wb')
        self.driver = subprocess.Popen(
            ['xcodebuild', 'test-without-building', '-xctestrun', tests, '-destination', f'platform=iOS Simulator,id={udid}',
             '-parallel-testing-enabled', 'NO', '-resultBundlePath', SCRATCH / 'driver.xcresult'],
            env=os.environ | {'TEST_RUNNER_DRIVER_PORT': str(PORT)}, stdout=self.log, stderr=subprocess.STDOUT)
        end = time.monotonic() + 120
        while True:
            try:
                self.connection = socket.create_connection(('127.0.0.1', PORT))
                break
            except ConnectionRefusedError:
                if self.driver.poll() is not None or time.monotonic() > end:
                    raise SystemExit(f'the driver has not begun, see {self.log.name}')
                time.sleep(0.2)
        self.lines = self.connection.makefile('rwb')

    def end(self):
        """The driver ends when nobody asks it any more."""
        self.lines.close()
        self.connection.close()
        self.driver.wait(60)

    def simctl(self, command, *arguments, check=True, **options):
        return run('xcrun', 'simctl', command, self.udid, *arguments, check=check, **options)

    def ask(self, verb, **more):
        self.lines.write(json.dumps({'verb': verb} | more).encode() + b'\n')
        self.lines.flush()
        answer = self.lines.readline()
        if not answer:
            raise Missing('the driver has gone')
        answer = json.loads(answer)
        if 'failed' in answer:
            raise Missing(answer['failed'])
        return answer

    # --- what is on the screen

    def look(self, **more):
        """Everything that the app shows at this moment. Nothing if it is not in front."""
        return [Node(element) for element in self.ask('look', **more)['nodes']]

    def nodes(self, seconds=15):
        """The same, as soon as it stays so for a moment."""
        end, last = time.monotonic() + seconds, None
        while True:
            nodes = self.look()
            if nodes and nodes == last:
                return nodes
            if time.monotonic() > end:
                raise Missing('the screen does not come to rest')
            last = nodes
            time.sleep(0.3)

    def read(self, nodes=None):
        """What can be read on the screen. The text inside a box or a link is there only once."""
        nodes, lines, last = nodes or self.nodes(), [], None
        for node in nodes:
            said = node.kind == 'Text' and node.label == last
            if node.legible and (node.label or node.kind in ['CheckBox', 'Field']) and not said:
                last = node.label
                lines.append(str(node))
        return lines

    def find(self, line, nodes):
        """What `read` would show as [line], or has it as its label."""
        return next((node for node in reversed(nodes) if node.legible and line in [str(node), node.label]), None)

    def wait(self, line, seconds=15):
        """Waits until [line] can be seen and nothing moves."""
        end = time.monotonic() + seconds
        while True:
            nodes = self.look()
            found = self.find(line, nodes) and self.find(line, self.nodes())
            if found:
                return found
            if time.monotonic() > end:
                raise Missing(f'{line!r} is not among {self.read(nodes)}')
            time.sleep(0.1)

    def watch(self, line, seconds=15):
        """What can be read until [line] is there, each time that it has changed."""
        end, states = time.monotonic() + seconds, []
        while True:
            nodes = self.look()
            state = nodes and self.read(nodes)
            if state and state not in states[-1:]:
                states.append(state)
            if self.find(line, nodes):
                return states
            if time.monotonic() > end:
                raise Missing(f'{line!r} is not among {states[-1:]}')

    def named(self, name, app, seconds=15):
        """Something that another app shows, by the name that its developers have given it. Its words are in the language of the device."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            found = next((node for node in self.look(app=app) if node.name == name and node.seen), None)
            if found:
                return found
            time.sleep(0.1)
        raise Missing(f'{app} shows no {name}')

    def reach(self, line):
        """Scrolls until [line] is there and enough of it for a finger. A screen reader also knows where the things are that cannot be
        seen, so this takes the shortest way."""
        last, still = None, 0
        while True:
            nodes = self.nodes()
            found = self.find(line, [node for node in nodes if node.bottom - node.top >= 20])
            if found:
                return found
            hidden = next((node for node in nodes if node.kind not in AROUND and line in [str(node), node.label]), None)
            # Once in a while a finger moves nothing, so this gives up only after the second one in a row.
            still = still + 1 if nodes == last else 0
            if not hidden or still == 2:
                raise Missing(f'{line!r} cannot be reached')
            last, page = nodes, self.page(nodes)
            # The native screen around the mini app, if it scrolls.
            area = next((node for node in nodes if node.kind == 'Scroll' and node.bottom - node.top > 100), page)
            middle = (hidden.begin + hidden.end) / 2
            if hidden.of_page and not page.begin < middle < page.end:
                if page.bottom - page.top > 100:
                    area = page
                else:
                    middle = (page.begin + page.end) / 2
            self.pull(area, middle - (area.top + area.bottom) / 2)

    def page(self, nodes):
        """The web view of the mini app."""
        return next((node for node in nodes if node.kind == 'WebView'), None)

    def colors(self, points):
        """The colors of the screen at these points."""
        file = SCRATCH / 'screen.bmp'
        self.simctl('io', 'screenshot', '--type=bmp', file)
        picture = file.read_bytes()
        begin, width, height, bits = *struct.unpack_from('<I4xii', picture, 10), struct.unpack_from('<H', picture, 28)[0]
        row, scale = (bits * width + 31) // 32 * 4, width / self.width()
        found = []
        for x, y in points:
            x, y = int(x * scale), int(y * scale)
            at = begin + (height - 1 - y if height > 0 else y) * row + x * bits // 8
            found.append('#' + picture[at:at + 3][::-1].hex())
        return found

    def width(self):
        """Of the window, in points."""
        window = self.look()[0]
        return window.right - window.left

    def picture(self, path):
        self.simctl('io', 'screenshot', '--type=png', path)

    # --- a finger and a keyboard

    def tap(self, target):
        node = target if isinstance(target, Node) else self.wait(target)
        self.ask('tap', points=node.center)

    def tap_twice(self, line):
        self.ask('tap twice', points=self.wait(line).center)

    def type(self, text):
        self.ask('type', text=text)

    def turn(self, way):
        """Only while the app runs. XCTest would take it for ended from then on, also after its next start."""
        self.ask('turn', text=way)
        time.sleep(1)

    def keyboard(self, seconds=15):
        """The keyboard, once it has come to rest."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            found = next((node for node in self.nodes() if node.kind == 'Keyboard' and node.seen), None)
            if found:
                return found
        raise Missing('no keyboard')

    def pull(self, area, way):
        """Moves what scrolls in [area] up by this number of points, or down if it is negative. At the left side a native screen has
        its margin, and not the mini app."""
        most = 0.8 * (area.bottom - area.top)
        way = max(-most, min(most, way + (20 if way > 0 else -20)))
        x, middle = area.left + 8, (area.top + area.bottom) / 2
        self.ask('drag', points=[x, middle + way / 2, x, middle - way / 2])

    def swipe_back(self, rest=0.05):
        """From the left edge to the right, as people go back on iOS. The finger comes down and rests for so many seconds first."""
        window = self.look()[0]
        middle = (window.top + window.bottom) / 2
        self.ask('drag', points=[1, middle, 0.8 * window.right, middle], seconds=rest)

    def put_keyboard_away(self):
        """With the last button of the bar above the keys. The mini app can have one with the same name."""
        nodes = self.look()
        bar = next((node for node in nodes if node.kind == 'Toolbar' and node.seen), None)
        if bar:
            self.tap([node for node in nodes if node.kind == 'Button' and bar.top <= node.top and node.bottom <= bar.bottom][-1])
            while any(node.kind == 'Toolbar' and node.seen for node in self.nodes()):
                time.sleep(0.1)

    def message(self):
        """What the app tells the user in a window of its own, which is closed then."""
        self.wait('button: OK')
        said = [node.label for node in self.look() if node.kind == 'Text' and node.seen and node.label]
        self.tap('button: OK')
        while self.find('button: OK', self.look()):
            time.sleep(0.1)
        return said[-1]
