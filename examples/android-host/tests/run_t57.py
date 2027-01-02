"""
Uses the example app as people do, on an emulator, and writes down what they see (H01 to H14 of docs/host-integration-contract.md).

    pnpm run build:native
    python3 examples/android-host/tests/run_t57.py --device emulator-5554 --build debug

Nothing is judged here. tests/results/<build>.json gets what was on the screen, what the shop's service has received and what is in
the files of the app, and verify_t57.py judges. The emulator has to be one without Google's store, because processes are ended
and files read with its root account. The checks install the app anew, delete its data, add two small apps, and put the
settings back at the end.
"""
from contextlib import contextmanager
import argparse
import hashlib
import json
import re
import sys
import time

from audit import audit
from device import Device
from packages import HERE, TOOLS, neighbour, run, with_files

HOST = HERE.parent
SCRATCH = HOST / 'local-results'
sys.path.insert(0, str(HOST.parent))
from checks import APP_PORT, EXAMPLES, FIELD, LINK, PUBLIC_PORT, RECIPE, ROOT, USERS, Service, digests, shared_files  # noqa: E402

APP = 'com.example.corner'
DATA = f'/data/data/{APP}'
OPEN = 'Open the shopping list'
SCRIPT, MANIFEST, ENTRY = [f'assets/com.example.shopping/{name}' for name in ('app.js', 'moonpool.json', 'index.html')]
CHROME, WEBVIEW = 'com.android.chrome', 'com.google.android.webview'
# How `pgrep -f` finds the two processes that WebView has for an app. The brackets keep it from finding itself.
ENGINE, PAGE = 'js_[s]andboxed', 'webview:[s]andboxed'
# What the settings of Android write when somebody chooses other colors.
PALETTE = 'theme_customization_overlay_packages'
VIOLET = {f'android.theme.customization.{name}': value for name, value in [
    ('system_palette', 'B52755'), ('accent_color', 'B52755'), ('theme_style', 'VIBRANT')]}


class Example:
    def __init__(self, device, build):
        self.device = device
        self.apk = HOST / f'build/outputs/apk/{build}/Corner-{build}.apk'
        self.service = Service()
        self.service.begin()
        self.seen = {}

    def note(self, name, value=None):
        """Without a value: what can be read on the screen."""
        self.seen[self.case][name] = self.device.read() if value is None else value

    def install(self, apk=None):
        self.device.adb('install', '-r', apk or self.apk)

    def start(self):
        """As the launcher does it: what was there comes back, and only without that the app starts anew."""
        self.device.shell(f'am start -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -f 0x10200000 -n {APP}/.HomeActivity')

    def restart(self):
        self.device.shell(f'am force-stop {APP}')
        self.start()

    def leave(self):
        """Goes to the home screen. Android needs a second or so to stop the app, and who comes back before has never been away."""
        self.device.key('HOME')
        while 'TOP' in self.device.shell(f'cmd activity get-uid-state $(cmd package list packages -U {APP} | sed "s/.*://")'):
            time.sleep(0.1)

    def end(self, process):
        self.device.root(f'kill -9 $(pgrep -f "{process}")')

    def processes(self):
        return {name: len(self.device.root(f'pgrep -f "{pattern}"').split()) for name, pattern in [('engine', ENGINE), ('page', PAGE)]}

    @contextmanager
    def engine_held(self):
        """The engine cannot start until the end: Android makes its process out of another one, and that is stopped meanwhile."""
        while self.device.root(f'pgrep -f "{ENGINE}"'):
            time.sleep(0.1)
        self.device.root('kill -STOP $(pidof webview_zygote)')
        try:
            yield
        finally:
            self.device.root('kill -CONT $(pidof webview_zygote)')

    def touch_field(self):
        """Touches the field of the mini app, and waits until the keyboard has come to rest. Everybody does that who types, and
        WebView 145 can lose the field for a text that comes earlier. Returns where the keyboard begins."""
        self.device.tap(self.device.reach(f'field {FIELD}: '))
        keyboard = self.device.keyboard()
        time.sleep(0.5)
        return keyboard

    def write(self, text):
        """Puts [text] into the field of the mini app. The keyboard goes away again."""
        self.touch_field()
        self.device.type(text)
        self.device.put_keyboard_away()

    def add(self, *things):
        self.touch_field()
        for thing in things:
            self.device.type(thing)
            self.device.key('ENTER')
        self.device.put_keyboard_away()
        self.device.wait(f'[ ] {things[-1]}')

    def add_over_keyboard(self, thing):
        """Types [thing] and touches the button next to it, while the keyboard covers a part of the screen. Returns how many
        units of the field and of the button can be seen then, and how the list names the thing afterwards."""
        keyboard = self.touch_field()
        self.device.type(thing)
        field, button = self.device.wait(f'field {FIELD}: {thing}'), self.device.wait('button: Add')
        unit = self.device.unit()
        seen = [round((min(node.bottom, keyboard) - node.top) / unit) for node in (field, button)]
        self.device.tap(button)
        self.device.wait(f'field {FIELD}: ')
        self.device.put_keyboard_away()
        return {'units in sight': seen, 'then': str(self.device.reach(f'[ ] {thing}'))}

    def files_with(self, text):
        """The files of the app that contain [text], without the folder that all of them are in."""
        found = self.device.root(f'read -r text; grep -rlF -- "$text" {DATA} /data/user_de/0/{APP}', given=text + '\n')
        return sorted(line.removeprefix(DATA + '/') for line in found.splitlines())

    def with_script(self, change, name):
        """Installs the same app with another script in its mini app. It is signed like the first, so its data stays."""
        self.install(with_files(self.apk, {SCRIPT: change}, SCRATCH / f'{name}.apk'))


def h01_build(example):
    """What the library brings along. The size that it adds is in the verification document, because that takes a second build.
    What has changed in the libraries says something only as long as the example is on a branch of its own."""
    manifest = run(TOOLS / 'aapt2', 'dump', 'badging', example.apk)
    example.note('sdk', dict(re.findall(r"\b(\w+SdkVersion)[:=]'(\d+)'", manifest)))
    example.note('permissions', re.findall(r"uses-permission: name='([^']+)'", manifest))
    example.note('components', components(example.apk))
    example.note('bytes', example.apk.stat().st_size)
    names = run('unzip', '-Z1', example.apk).split()
    example.note('files of the library', sorted(name for name in names if name.startswith('assets/moonpool/')))
    classes = run(TOOLS / 'dexdump', '-f', example.apk)
    example.note('names of the library', "'Lorg/moonpool/android/guest/BridgedPortals;'" in classes)
    changed = run('git', '-C', ROOT, 'diff', '--name-only', 'origin/master', '--', 'native', 'packages')
    example.note('changed outside', [file for file in changed.split() if not file.endswith('.md')])


def components(apk):
    """{kind and name: whether other apps can reach it}"""
    found, kind, last = {}, None, None
    for line in run(TOOLS / 'aapt2', 'dump', 'xmltree', '--file', 'AndroidManifest.xml', apk).splitlines():
        element = re.match(r'\s*E: (\S+)', line)
        if element:
            kind = element[1] if element[1] in ['activity', 'activity-alias', 'service', 'receiver', 'provider'] else None
        elif kind and ':name(' in line:
            last = f'{kind} {re.search(chr(34) + "([^" + chr(34) + "]+)", line)[1]}'
            found.setdefault(last, False)
        elif kind and ':exported(' in line:
            found[last] = line.rstrip().endswith('=true')
    return found


def h02_first_start(example):
    device = example.device
    device.adb('uninstall', APP, check=False)
    example.install()
    example.start()
    device.wait('Sign in as Mina')
    example.note('signed out')
    example.note('processes', example.processes())
    with example.engine_held():
        device.tap('Sign in as Mina')
        device.wait('120 points')
        example.note('while the engine starts')
    device.wait('Hello Mina, nothing to buy')
    example.note('the first list')


def h03_two_places(example):
    device = example.device
    # Here and in H04 always twice. One way back has to lead home all the same.
    device.click_twice(OPEN)
    example.add('Oat milk', 'Bread')
    example.note('added in the full screen')
    device.tap('Close')
    device.wait('Hello Mina, 2 things to buy')
    example.note('the card afterwards')
    device.tap('[ ] Bread')
    device.wait('Hello Mina, 1 thing to buy')
    device.click_twice(OPEN)
    device.wait('[x] Bread')
    example.note('ticked off in the card')
    example.restart()
    device.wait('Hello Mina, 1 thing to buy')
    example.note('the card of a new process')
    device.click_twice(OPEN)
    device.wait('[x] Bread')
    example.note('the full screen of a new process')
    device.tap('Close')


def h04_ways_back(example):
    """The card is opened up and gets a text that it has not stored. Only the same document still has it."""
    device = example.device
    device.tap('Add, offers and recipes')
    example.write('unsent')
    example.note('before')
    for way in ['Done', 'Close', 'Back']:
        device.click_twice(OPEN)
        device.wait(RECIPE)
        device.key('BACK') if way == 'Back' else device.tap(device.reach(way))
        device.wait('Mina')
        example.note(way)
    device.tap(device.reach('Done'))
    device.wait('Add, offers and recipes')
    example.note('Done in the card')


def h05_service(example):
    device, service = example.device, example.service
    device.tap(OPEN)
    device.wait("picture: Today's vegetables")
    time.sleep(1)
    nodes = device.nodes()
    example.note('offers', device.read(nodes))
    frame = next(node for node in nodes if node.kind == 'Image')
    # Points of today.svg, which is 600 wide and 200 high: the wall, the shelf, a tomato, a courgette and a pepper.
    points = [(20, 20), (300, 185), (92, 140), (300, 135), (480, 115)]
    scale = (frame.right - frame.left) / 600
    example.note('colors of the picture', device.colors([(round(frame.left + x * scale), round(frame.top + y * scale)) for x, y in points]))
    device.tap('Close')
    example.restart()
    device.wait('Hello Mina, 1 thing to buy')
    example.note('received', service.received())
    # Like the sign-in page of a hotel's network: it says yes to everything, and none of it is from the shop.
    service.replaced = True
    example.restart()
    device.wait('Hello Mina, 1 thing to buy')
    time.sleep(1)
    example.note('the card if something else answers')
    service.replaced = False
    service.end()
    example.restart()
    device.wait('Hello Mina, 1 thing to buy')
    example.note('the card without the service')
    device.tap(OPEN)
    example.add('Salt')
    device.reach('No offers right now.')
    example.note('the full screen without the service')
    service.begin()
    example.leave()
    example.start()
    # The field still has the focus, so the keyboard is back too.
    time.sleep(1)
    device.put_keyboard_away()
    device.wait('Tomatoes €1.49')
    example.note('the service is there again when the user comes back')
    device.tap('Close')


def h06_link(example):
    """A browser and an app that has claimed the address are there. Both show what they were given."""
    device = example.device
    for name in ['browser', 'claimer']:
        device.adb('install', '-r', neighbour(name, SCRATCH / f'{name}.apk'))
    device.shell('cmd role add-role-holder --user 0 android.app.role.BROWSER com.example.browser')
    device.shell('pm set-app-links-user-selection --user 0 --package com.example.claimer true corner.example')
    device.shell(f'am start -a android.intent.action.VIEW -c android.intent.category.BROWSABLE -d {LINK}')
    device.wait('claimer')
    example.note('who gets it otherwise')
    example.start()
    device.tap(OPEN)
    example.write('unsent')
    device.tap(device.reach(f'link: {RECIPE}'))
    device.wait('browser')
    example.note('who gets it')
    device.key('BACK')
    device.reach(f'field {FIELD}: unsent')
    example.note('back again')
    # Nobody takes the address now. A page that leads away and goes nowhere must not stay (SPEC §9.2).
    device.shell(f'pm disable-user --user 0 {CHROME}; pm disable-user --user 0 com.example.browser')
    device.tap(device.reach(f'link: {RECIPE}'))
    device.wait('Open again')
    example.note('without a browser')
    device.shell(f'pm enable {CHROME}; pm enable com.example.browser')
    device.tap('Open again')
    device.wait('Hello Mina, 2 things to buy')
    example.note('without a browser, and opens again')
    device.tap('Close')


def h07_users(example):
    device, service = example.device, example.service

    def sign_out(name):
        device.tap(name)
        device.tap('Sign out')

    since = len(service.requests)
    device.wait('Hello Mina, 2 things to buy')
    example.note('processes before', example.processes())
    sign_out('Mina')
    device.wait('Sign in as Ben')
    example.note('signed out')
    example.note('processes after', example.processes())
    service.replaced = True
    device.tap('Sign in as Ben')
    example.note('something else answers', [device.message(), *device.read()])
    service.replaced = False
    device.tap('Sign in as Ben')
    example.note('on the way to the next user', device.watch('Hello Ben, nothing to buy'))
    example.note('the next user')
    device.tap(OPEN)
    example.add('Green tea')
    device.tap('Close')
    device.wait('Hello Ben, 1 thing to buy')
    sign_out('Ben')
    # Both are touched before the shop has answered. The first one counts.
    service.ready.clear()
    device.tap('Sign in as Mina')
    device.tap('Sign in as Ben')
    service.ready.set()
    device.wait('Hello Mina, 2 things to buy')
    time.sleep(1)
    example.note('the first user again')
    example.note('received', service.received(since))
    secret = service.secret
    for leave in [False, True]:
        # The app asks for the points each time it is seen. The shop does not know the login any more, and says so when
        # the full screen is there already, or after that, when nobody looks.
        example.leave()
        service.ready.clear()
        service.secret = b'another'
        example.start()
        device.tap(OPEN)
        time.sleep(0.7)
        shown = 'Close' in {node.label for node in device.look()}
        if leave:
            example.leave()
        service.ready.set()
        if leave:
            time.sleep(1)
            example.start()
        device.wait('Sign in as Mina')
        example.note(f'the login ends {"while nobody looks" if leave else "over the first screen"}',
                     {'the full screen was there': shown, 'then': device.read()})
        service.secret = secret
        device.tap('Sign in as Mina')
        device.wait('Hello Mina, 2 things to buy')
    device.shell(f'am force-stop {APP}')
    with example.engine_held():
        example.start()
        device.wait('Your list is opening…')
        sign_out('Mina')
        device.tap('Sign in as Ben')
        device.wait('35 points')
        example.note('another user while it opens')
    device.wait('Hello Ben, 1 thing to buy')
    example.note('and then')
    # What is stored for each of them, and the cookie by which the service knows Ben.
    texts = {'of Ben': 'Green tea', 'cookie of Ben': service.cookies[-1].partition('=')[2], 'of Mina': 'Oat milk'}
    example.note('files before', {name: example.files_with(text) for name, text in texts.items()})
    # Nothing can be written down here now, so the erasing cannot begin.
    device.root(f'chmod 500 {DATA}/shared_prefs')
    device.messages.clear()
    delete(device)
    example.note('it cannot be deleted', [device.message(), *device.read()])
    device.root(f'chmod 771 {DATA}/shared_prefs')
    delete(device)
    example.note('deleted', [device.message(), *device.read()])
    example.note('files after', {name: example.files_with(text) for name, text in texts.items()})
    device.tap('Sign in as Ben')
    device.wait('Hello Ben, nothing to buy')
    sign_out('Ben')
    device.tap('Sign in as Mina')
    device.wait('Hello Mina, 2 things to buy')
    example.note('the other user still has a list')


def delete(device):
    device.tap('Ben')
    device.tap('Delete my list')
    device.tap('button: Delete')


def h08_changes(example):
    """Each change meets a page with a text that it has not stored. Only the same document still has it."""
    device = example.device

    def look(name):
        time.sleep(1)
        nodes = device.nodes()
        page = next(node for node in nodes if node.kind == 'WebView')
        thing = next(node for node in nodes if node.kind == 'TextView' and node.label == 'Oat milk')
        example.note(name, {
            'screen': device.read(nodes), 'paper': device.colors([(page.left + 8, page.top + 8)])[0],
            'letters': thing.right - thing.left, 'turned': page.right > page.bottom,
        })

    device.shell(f'am force-stop {APP}')
    with example.engine_held():
        example.start()
        device.wait('Your list is opening…')
        device.shell('cmd uimode night yes')
        time.sleep(1)
    device.wait('Hello Mina, 2 things to buy')
    look('dark before the card was open')
    device.shell('cmd uimode night no')
    look('the card in the light')
    device.tap(OPEN)
    example.write('Rice')
    look('before')
    device.shell('settings put system accelerometer_rotation 0; settings put system user_rotation 1')
    look('turned')
    device.shell('settings put system user_rotation 0; cmd uimode night yes')
    look('dark')
    device.shell(f'cmd uimode night no; cmd locale set-app-locales {APP} --locales de-DE')
    look('German')
    # Another wallpaper brings other colors for the buttons and menus of every app. Android counts such changes.
    count = 'dumpsys window | grep -m 1 mGlobalConfiguration | grep -o " as[.][0-9]*"'
    before = device.shell(count)
    device.shell(f"cmd locale set-app-locales {APP} --locales en-US; settings put secure {PALETTE} '{json.dumps(VIOLET)}'")
    look('another palette')
    example.seen['H08']['another palette']['changed'] = device.shell(count) != before
    device.shell('settings put system font_scale 2.0')
    look('the largest letters')
    device.picture(SCRATCH / 'letters.png')
    # 320 by 569 units: about the smallest phone that there is.
    device.shell('wm size 720x1280; wm density 360')
    time.sleep(1)
    reached = []
    for line in [f'field {FIELD}: Rice', 'Add', 'Remove what is bought', "picture: Today's vegetables", 'Add Peppers to the list',
                 f'link: {RECIPE}', 'Done', '[ ] Oat milk', 'Close']:
        reached.append(str(device.reach(line)))
    example.note('reached in the smallest window', reached)
    device.tap(device.reach('Add'))
    device.tap(device.reach('Add Peppers to the list'))
    example.note('added over the keyboard', example.add_over_keyboard('Soap'))
    device.tap(device.reach('Done'))
    device.picture(SCRATCH / 'small.png')
    # The page is short here, so a finger on it has to move the screen around it.
    cards = []
    for share in [0, 0.6, -0.6]:
        for _ in range(3 if share else 0):
            device.swipe(cards[-1], share)
        cards.append(next(node for node in device.nodes() if node.kind == 'WebView'))
    before, moved, back = cards
    example.note('a finger on the card', {'moves the screen': moved.top < before.top, 'and back': back.top == before.top,
                                          'percent of the window': round((moved.bottom - moved.top) / 12.8)})
    # With a lower window the keyboard leaves less than the card is high, and the card has scrolled by itself.
    device.shell('wm size 720x1000')
    device.tap(device.reach('3 more, offers and recipes'))
    example.note('added over the keyboard in the card', example.add_over_keyboard('Yeast'))
    reached = []
    for line in ['[ ] Peppers', f'link: {RECIPE}', 'Done', OPEN, 'Mina']:
        reached.append(str(device.reach(line)))
    example.note('reached in the card', reached)
    device.tap(device.reach('Done'))
    device.shell(f'wm size reset; wm density reset; settings put system font_scale 1.0; settings delete secure {PALETTE}')
    device.wait('Hello Mina, 6 things to buy')
    example.note('afterwards')


def h09_background(example):
    device = example.device
    device.tap(OPEN)
    example.write('unsent')
    example.leave()
    example.start()
    device.wait(f'field {FIELD}: unsent')
    # The keyboard may have come back too, and then the page has moved.
    device.put_keyboard_away()
    device.reach('Hello Mina, 6 things to buy')
    example.note('back again')
    example.leave()
    device.shell(f'am kill {APP}')
    time.sleep(1)
    example.note('the process is gone', device.shell(f'pidof {APP}') == '')
    example.start()
    device.wait(f'field {FIELD}: ')
    example.note('after its process was killed')
    device.key('BACK')
    device.wait('Hello Mina, 6 things to buy')
    example.note('and the screen below')


def h10_lost(example):
    device = example.device
    there = 'Hello Mina, 6 things to buy'
    for name, process in [('the page', PAGE), ('the engine', ENGINE)]:
        example.end(process)
        device.wait('Open again')
        example.note(f'{name} ends')
        device.tap('Open again')
        device.wait(there)
        example.note(f'{name} ends, and opens again')
    device.tap(OPEN)
    device.wait(f'field {FIELD}: ')
    example.end(PAGE)
    device.wait('Open again')
    example.note('in both places')
    device.tap('Close')
    device.wait(there)
    example.note('the card comes back by itself')
    # After ten seconds or so in the background Android lets an app do nothing at all until it is seen again.
    for name, seconds, processes in [
        ('the engine', 1, [ENGINE]), ('the page and then the engine', 1, [PAGE, ENGINE]), ('the page, after a while', 20, [PAGE]),
    ]:
        example.leave()
        time.sleep(seconds)
        for process in processes:
            example.end(process)
            time.sleep(1)
        example.start()
        example.note(f'{name} in the background', {'on the way': device.watch(there), 'then': device.read()})
    hang = b"\ndocument.querySelector('h1').addEventListener('click', () => { for (;;) {} });\n"
    example.with_script(lambda text: text + hang, 'hangs')
    example.start()
    device.wait(there)
    button = device.wait('4 more, offers and recipes')
    device.tap(there)
    device.tap(button)
    device.wait('Open again', seconds=30)
    example.note('a page that hangs')
    device.tap('Open again')
    device.wait(there)
    example.note('a page that hangs, and opens again')
    # In a high window this one stores something else all the time, until somebody takes the page away.
    example.with_script(lambda text: text + STORES_UNTIL_ITS_END, 'stores')
    example.start()
    device.wait(there)
    device.tap(OPEN)
    time.sleep(2)
    device.tap('Close')
    device.wait('Hello Mina, 1 thing to buy')
    time.sleep(1)
    shown = device.read()
    example.restart()
    device.wait('Hello Mina, 1 thing to buy')
    example.note('a page that stores until its end', {'in the card': shown, 'after a restart': device.read()})


STORES_UNTIL_ITS_END = b"""
if (innerHeight > 500) {
  const client = await window.moonpool.connect();
  let changes = 0;
  setInterval(() => client.call('storage.set', { key: 'list', value: [{ name: `change ${++changes}`, done: false }] }), 20);
}
"""


def h11_broken(example):
    device = example.device
    for name, file, change, line in [
        ('without a manifest', MANIFEST, lambda text: b'{', 'Open again'),
        ('without its page', ENTRY, lambda text: None, 'net::ERR_HTTP_RESPONSE_CODE_FAILURE'),
    ]:
        example.install(with_files(example.apk, {file: change}, SCRATCH / 'broken.apk'))
        example.start()
        device.wait(line)
        example.note(name)
        device.tap(OPEN)
        device.wait(line)
        example.note(f'{name}, in the full screen')
        device.tap('Close')
    example.install()
    # Without its record the library cannot know who has written into the store.
    device.root(f'rm {DATA}/shared_prefs/moonpool-portal-registrations.xml')
    example.start()
    device.wait('Delete it and start anew')
    example.note('a store without a record')
    device.tap(OPEN)
    device.tap('Delete it and start anew')
    device.wait('button: Delete')
    example.note('the question')
    device.tap('button: Delete')
    device.wait('Hello Mina, nothing to buy')
    example.note('started anew in the full screen')
    example.add('Milk')
    device.tap('Close')
    # It must not offer to delete this one too.
    device.wait('Hello Mina, 1 thing to buy')
    example.note('and the card')
    device.shell(f'am force-stop {APP}')
    # Android turns it on again by itself, once after each start of the device.
    while 'enabled=3' not in device.shell(f'dumpsys package {WEBVIEW}'):
        device.shell(f'pm disable-user --user 0 {WEBVIEW}')
        time.sleep(2)
    example.start()
    device.wait('Open again')
    example.note('without a WebView')
    device.shell(f'am force-stop {APP}; pm enable {WEBVIEW}')
    time.sleep(2)
    example.start()
    device.wait('Hello Mina, 1 thing to buy')


def h12_login(example):
    device, service, users = example.device, example.service, {name: example.service.private(name) for name in USERS}
    log = device.shell('logcat -d -v raw')
    example.note('received', service.received())
    example.note('headers', {path: sorted({name for request in service.requests if request['path'] == path for name in request['headers']})
                             for path in sorted({request['path'] for request in service.requests})})
    private = [part for parts in users.values() for part in parts]
    example.note('requests that say more', [
        request['path'] for request in service.requests
        if any(part in value for name, value in request['headers'].items() if name != 'authorization' for part in private)
    ])
    example.note('files', {name: example.files_with(text) for name, text in zip(['login', 'id', 'address'], users['mina'])})
    example.note('log', {'whole': LOG_BEGINS in log, 'says more': [
        kind for parts in users.values() for kind, part in zip(['login', 'id', 'address'], parts) if part in log
    ]})
    # Another app stands in for a password manager. It writes down for which apps Android asks it to fill in something.
    device.shell(f'settings put secure autofill_service com.example.claimer/{PASSWORDS}')
    example.with_script(lambda text: WANTS_THE_LOGIN, 'wants')
    since = len(service.requests)
    example.start()
    device.tap(OPEN)
    device.wait('field Password: ')
    example.note('what it gets')
    example.note('what the service has heard', service.received(since))
    device.tap('field User: ')
    time.sleep(2)
    device.shell('am start -n com.example.browser/com.example.neighbour.Neighbour')
    device.wait('browser')
    device.tap('User')
    time.sleep(2)
    example.note('who asks for passwords', device.shell('logcat -d -v raw -s Passwords | grep -v "^---"').split())
    example.install()


PASSWORDS = 'com.example.neighbour.Passwords'
# A mini app that tries to get the login of the host app: from the service, where the app itself gets it, and by a form.
WANTS_THE_LOGIN = b"""
const client = await window.moonpool.connect();
await client.initialize();
const ask = (url, more) => client.call('http.request', { url, ...more }).then((answer) => answer.status, (error) => error.code);
const login = await ask('https://localhost:47443/login', { method: 'POST', body: 'mina' });
const points = await ask('https://localhost:47443/me');
const offers = await ask('https://localhost:47444/offers');
document.body.innerHTML = `<h1>login ${login}, points ${points}, offers ${offers}</h1><form>
  <input autocomplete="username" placeholder="User"><input type="password" autocomplete="current-password" placeholder="Password">
</form>`;
"""


def h13_writers(example):
    example.note('calls', audit(HOST / 'build/outputs/apk/debug/Corner-debug.apk'))
    sources = [line for file in sorted(HOST.glob('src/**/*.kt')) for line in file.read_text().splitlines()]
    example.note('what the source names', sorted({line.split()[-1] for line in sources if re.match(r'import android(x)?\.webkit\.', line)}))


def h14_backup(example):
    """Android's own transport for tests writes a backup as it would go to Google, and as it would go to a new phone."""
    device = example.device
    transport, folder = 'com.android.localtransport/.LocalTransport', '/data/data/com.android.localtransport'
    before = device.shell('bmgr list transports | grep "\\*"').strip('* ')
    enabled = 'currently enabled' in device.shell('bmgr enabled')
    device.shell(f'bmgr enable true; bmgr transport {transport}')
    # One file that no rule names, so that an empty backup cannot pass.
    device.root(f'mkdir -p {DATA}/files; echo here > {DATA}/files/control.txt; '
                f'chown -R $(stat -c %u:%g {DATA}) {DATA}/files; restorecon -R {DATA}/files')
    try:
        for name, transfer in [('to the cloud', 'false'), ('to a new phone', 'true')]:
            example.start()
            device.wait('Hello Mina, 1 thing to buy')
            example.leave()
            device.shell(f'settings put secure backup_local_transport_parameters is_device_transfer={transfer}')
            device.shell(f'bmgr init {transport}')
            result = device.shell(f'bmgr backupnow {APP}')
            files = device.root(f'tar -tf {folder}/files/1/_full/{APP}').splitlines()
            example.note(name, {'result': re.findall(rf'{APP} with result: (.*)', result),
                                'files': sorted(file.removeprefix(f'apps/{APP}/') for file in files)})
    finally:
        device.shell(f'settings delete secure backup_local_transport_parameters; bmgr transport {before}; bmgr enable {str(enabled).lower()}')
    example.note('on the device meanwhile', device.root(f'cd {DATA}; ls -d app_webview/* shared_prefs/*').splitlines())
    example.note('components', components(example.apk))


# H12 comes before the stores are deleted in H11, because it looks into them.
CASES = [h01_build, h02_first_start, h03_two_places, h04_ways_back, h05_service, h06_link, h07_users, h08_changes, h09_background,
         h10_lost, h12_login, h11_broken, h13_writers, h14_backup]


def sources():
    """The digest of each file that the results come from. What judges them is not among these."""
    files = [HOST / name for name in ['build.gradle.kts', 'settings.gradle.kts', 'gradle.properties']]
    files += [file for folder in [HOST / 'src', HERE] for file in folder.rglob('*') if file.is_file()]
    made = {'results', '__pycache__'}
    return digests([file for file in files if not made & set(file.parts) and file.name != 'verify_t57.py'] + shared_files())


def library():
    """One digest for everything of Moonpool that goes into the app."""
    modules = [ROOT / 'native/android' / name for name in ['guest-bridge', 'host-runtime', 'native-http', 'portal-web']]
    files = [file for module in modules for file in (module / 'src/main').rglob('*') if file.is_file()]
    files += [module / 'build.gradle.kts' for module in modules]
    files += [ROOT / name for name in [
        'native-runtime/dist/host/host.js', 'native-runtime/dist/client/client.js', 'native/shared/assets/moonpool/public_suffix_list.dat']]
    return hashlib.sha256(json.dumps(digests(files)).encode()).hexdigest()


LOG_BEGINS = 'the checks of T57 begin'
SETTINGS = ['system font_scale', 'system accelerometer_rotation', 'system user_rotation', 'secure autofill_service', f'secure {PALETTE}']


def restore(device, settings):
    for name, value in settings.items():
        device.shell(f'settings delete {name}' if value == 'null' else f"settings put {name} '{value}'")
    device.shell(f'wm size reset; wm density reset; cmd uimode night no; pm enable {WEBVIEW}; pm enable {CHROME}')
    for name in ['browser', 'claimer']:
        device.adb('uninstall', f'com.example.{name}', check=False)


def build():
    """Both kinds, as the sources are now. Gradle sees what has changed."""
    run(ROOT / 'native/android/gradlew', '-p', HOST, '--console=plain', 'assembleDebug', 'assembleRelease')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--device', required=True, help='the serial number of the emulator, as `adb devices` shows it')
    parser.add_argument('--build', choices=['debug', 'release'], required=True)
    arguments = parser.parse_args()
    SCRATCH.mkdir(exist_ok=True)
    device = Device(arguments.device)
    # The app needs the certificate of the service, so the service comes first.
    example = Example(device, arguments.build)
    pins = sources(), library()
    build()
    for port in [APP_PORT, PUBLIC_PORT]:
        device.adb('reverse', f'tcp:{port}', f'tcp:{port}')
    device.shell(f'logcat -G 16M; logcat -c; log "{LOG_BEGINS}"')
    settings = {name: device.shell(f'settings get {name}') for name in SETTINGS}
    begun = time.monotonic()
    try:
        for case in CASES:
            example.case = case.__name__[:3].upper()
            example.seen[example.case] = {}
            case(example)
            print(f'{case.__name__} at {time.monotonic() - begun:.0f}s', flush=True)
    except BaseException:
        device.picture(SCRATCH / 'failed.png')
        print(json.dumps(example.seen.get(example.case), indent=1, ensure_ascii=False))
        raise
    finally:
        restore(device, settings)
    if (sources(), library()) != pins:
        raise SystemExit('the sources have changed meanwhile')
    report = {
        'build': arguments.build,
        'environment': {
            'android': device.shell('getprop ro.build.version.release'), 'image': device.shell('getprop ro.build.fingerprint'),
            'webview': re.findall(r'versionName=(\S+)', device.shell('dumpsys package com.google.android.webview'))[0],
        },
        'seconds': round(time.monotonic() - begun), 'sources': pins[0], 'library': pins[1], 'seen': example.seen,
    }
    target = HERE / f'results/{arguments.build}.json'
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False))
    run('pnpm', 'exec', 'biome', 'format', '--write', target, cwd=ROOT)
    print(f'wrote {target.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
