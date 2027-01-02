"""
What the checks need from an emulator: adb, what is on the screen, and a finger.

The screen is read as a screen reader reads it, and touched where it says that something is. The app knows nothing of this.
"""
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

from packages import HERE, SDK, compiled


class Missing(Exception):
    """Something that should be on the screen is not there."""


class Node:
    def __init__(self, element):
        self.kind = element['class'].rsplit('.')[-1]
        # TalkBack reads the description, and only without one the text. A field is known by its hint.
        self.label = element['content-desc'] or (element.get('hint') if self.kind == 'EditText' else element['text'])
        self.text = element['text']
        self.clickable = element['clickable'] == 'true'
        self.left, self.top, self.right, self.bottom = map(int, re.findall(r'-?\d+', element['bounds']))
        self.ticked = False

    def __eq__(self, other):
        return vars(self) == vars(other)

    @property
    def seen(self):
        return self.right > self.left and self.bottom > self.top

    @property
    def center(self):
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2

    def __str__(self):
        if self.kind == 'CheckBox':
            return f'[{"x" if self.ticked else " "}] {self.label}'
        if self.kind == 'EditText':
            return f'field {self.label}: {self.text}'
        if self.kind == 'View' and self.clickable:
            return f'link: {self.label}'
        return {'Button': 'button: ', 'Image': 'picture: '}.get(self.kind, '') + self.label


class Device:
    def __init__(self, serial):
        self.command = [str(SDK / 'platform-tools/adb'), '-s', serial]
        if self.shell('getprop ro.boot.qemu') != '1':
            raise SystemExit(f'{serial} is not an emulator, and these checks delete things and change settings')
        tool = '/data/local/tmp/corner-reader.jar'
        with tempfile.TemporaryDirectory() as folder:
            self.adb('push', compiled(HERE / 'reader', Path(folder) / 'reader.jar'), tool)
        # Android runs no code from a file that can be written to.
        self.shell(f'chmod 444 {tool}')
        self.reader = subprocess.Popen(
            [*self.command, 'shell', '-T', f'CLASSPATH=/system/framework/uiautomator.jar:{tool} app_process / Reader'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        # The short messages that Android has shown above the apps, and that nobody has asked for yet.
        self.messages = []

    def adb(self, *arguments, check=True, given=''):
        return subprocess.run(
            [*self.command, *map(str, arguments)], check=check, input=given.encode(), capture_output=True, timeout=120).stdout

    def shell(self, command, check=False):
        return self.adb('shell', command, check=check).decode(errors='replace').strip()

    def root(self, command, given=''):
        """The apps of a release cannot be looked into otherwise. Every emulator without Google's store has this. Android writes
        each command into the log of the device, so what must not be there is [given] for the command to read."""
        return self.adb('shell', 'su', '0', 'sh', '-c', f"'{command}'", check=False, given=given).decode(errors='replace').strip()

    def ask_reader(self, what):
        self.reader.stdin.write(f'{what}\n'.encode())
        self.reader.stdin.flush()
        text = b''
        while not text.endswith(b'<!-- end -->\n'):
            line = self.reader.stdout.readline()
            if not line:
                raise Missing('the screen cannot be read any more')
            text += line
        return text

    # --- what is on the screen

    def look(self):
        """Everything that the app in front shows at this moment."""
        text = self.ask_reader('')
        self.messages += re.findall('<!-- said (.*) -->', text.decode(errors='replace'))
        found = re.search(rb'<hierarchy.*</hierarchy>', text, re.DOTALL)
        return [Node(element.attrib) for element in ET.fromstring(found[0]).iter('node')] if found else []

    def nodes(self, seconds=15):
        """The same, as soon as it stays so for half a second."""
        end, last = time.monotonic() + seconds, None
        while True:
            nodes = self.look()
            if nodes and nodes == last:
                return nodes
            if time.monotonic() > end:
                raise Missing('the screen does not come to rest')
            last = nodes
            time.sleep(0.5)

    def read(self, nodes=None):
        """What can be read on the screen, from top to bottom. The text inside a box, a link or a heading is there only once."""
        nodes, lines, last = nodes or self.nodes(), [], None
        self.look_at_boxes(nodes)
        for node in nodes:
            said = node.kind == 'TextView' and node.label == last
            if node.seen and node.kind != 'WebView' and (node.label or node.kind in ['CheckBox', 'EditText']) and not said:
                last = node.label
                lines.append(str(node))
        return lines

    def look_at_boxes(self, nodes):
        """WebView tells a screen reader whether a box is ticked, and nobody else. But one can see it: the box is filled then."""
        boxes = [node for node in nodes if node.kind == 'CheckBox' and node.seen]
        points = [(box.left + by, (box.top + box.bottom) // 2) for box in boxes for by in (-8, 10)]
        colors = [bytes.fromhex(color[1:]) for color in self.colors(points)] if points else []
        for box, beside, inside in zip(boxes, colors[::2], colors[1::2]):
            # An empty one is a little lighter than the paper.
            box.ticked = sum(abs(a - b) for a, b in zip(beside, inside)) > 200

    def find(self, line, nodes):
        """What `read` would show as [line], or has it as its label."""
        if line.startswith('['):
            self.look_at_boxes(nodes)
        return next((node for node in reversed(nodes) if node.seen and line in [str(node), node.label]), None)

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
        """What can be read until [line] is there, each time that it has changed. Without a look at the boxes, which takes long."""
        end, states = time.monotonic() + seconds, []
        while True:
            nodes = self.look()
            state = [node.label for node in nodes if node.seen and node.label]
            if state and state not in states[-1:]:
                states.append(state)
            if self.find(line, nodes):
                return states
            if time.monotonic() > end:
                raise Missing(f'{line!r} is not among {states[-1:]}')

    def message(self, seconds=15):
        """The next short message that Android shows above an app."""
        end = time.monotonic() + seconds
        while not self.messages:
            if time.monotonic() > end:
                raise Missing('no message')
            self.look()
            time.sleep(0.1)
        return self.messages.pop(0)

    def unit(self):
        """How many pixels a unit (dp) has now."""
        return int(re.findall(r'\d+', self.shell('wm density'))[-1]) / 160

    def reach(self, line):
        """Scrolls until [line] is there and enough of it for a finger, first down and then up. A box is 22 units high."""
        enough = 20 * self.unit()
        for share in [0.6] * 9 + [-0.6] * 18:
            nodes = self.nodes()
            found = self.find(line, [node for node in nodes if node.bottom - node.top >= enough])
            if found:
                return found
            self.swipe(next((node for node in nodes if node.kind == 'WebView' and node.seen), nodes[0]), share)
        raise Missing(f'{line!r} cannot be reached')

    def colors(self, points):
        """The colors of the screen at these points."""
        picture = self.adb('exec-out', 'screencap')
        width, _, form = struct.unpack_from('<3I', picture)
        assert form == 1, 'not RGBA'
        return ['#' + picture[16 + 4 * (y * width + x):][:3].hex() for x, y in points]

    def picture(self, file):
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(self.adb('exec-out', 'screencap', '-p'))

    # --- a finger and a keyboard

    def tap(self, target):
        node = target if isinstance(target, Node) else self.wait(target)
        self.shell('input tap {} {}'.format(*node.center))

    def click_twice(self, label):
        """At once, as a screen reader clicks. Of two quick touches Android drops the second one most of the time."""
        self.wait(label)
        self.ask_reader(label)

    def type(self, text):
        self.shell('input text ' + text.replace(' ', '%s'))

    def key(self, *names):
        self.shell('input keyevent ' + ' '.join(f'KEYCODE_{name}' for name in names))

    def keyboard(self):
        """Where the keyboard begins, from the top of the screen. It is a window of its own and covers the app."""
        end = time.monotonic() + 15
        while time.monotonic() < end:
            frame = re.search(r'type=ime frame=\[\d+,(\d+)\]\S* (?:visibleFrame=\S+ )?visible=true', self.shell('dumpsys window'))
            if frame:
                return int(frame[1])
        raise Missing('no keyboard')

    def put_keyboard_away(self):
        if 'mInputShown=true' in self.shell('dumpsys input_method'):
            self.key('BACK')

    def swipe(self, node, share):
        """Pulls the content of [node] up by this share of its height, or down if it is negative."""
        x = (node.left + node.right) // 2
        middle, way = (node.top + node.bottom) // 2, int((node.bottom - node.top) * share / 2)
        self.shell(f'input swipe {x} {middle + way} {x} {middle - way} 400')
