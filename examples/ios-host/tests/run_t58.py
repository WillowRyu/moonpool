"""
Uses the example app as people do, in a simulator, and writes down what they see (IH01 to IH14 of docs/host-integration-contract.md).

    python3 examples/ios-host/prepare.py
    python3 examples/ios-host/tests/run_t58.py --device <udid> --build debug

Nothing is judged here. tests/results/<build>.json gets what was on the screen, what the shop's service has received and what is in
the files of the app, and verify_t58.py judges. Take a simulator that nobody needs, boot it right before, and run no other one
meanwhile: the checks empty its keychain, trust the certificate of the shop's service on it, install the app anew, and put the
settings back at the end.
"""
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import argparse
import hashlib
import json
import os
import plistlib
import signal
import sys
import threading
import time

from audit import audit
from device import HERE, HOST, SCRATCH, Device, processes, run
from packages import with_files

sys.path.insert(0, str(HOST.parent))
from checks import (  # noqa: E402
    APP_PORT, EXAMPLES, FIELD, LINK, OPEN, PUBLIC_PORT, RECIPE, ROOT, STORES_UNTIL_ITS_END, USERS, WANTS_THE_LOGIN, Service, digests, shared_files,
)

APP = 'com.example.corner'
# The button says where it leads.
BACK = 'Corner'
SCRIPT, MANIFEST, ENTRY = [f'com.example.shopping/{name}' for name in ('app.js', 'moonpool.json', 'index.html')]
PRODUCTS = SCRATCH / 'build/Build/Products'
# A page has a process of its own. The stores of all pages are kept by another one.
PAGE, STORES = 'com.apple.WebKit.WebContent', 'com.apple.WebKit.Networking'
SAFARI = 'com.apple.SafariViewService'
LIBRARY = 'Library/Application Support/Moonpool'
CERTIFICATE = EXAMPLES / 'shop-service/local/res/raw/shop_ca.pem'
GERMAN = ['-AppleLanguages', '(de-DE)', '-AppleLocale', 'de_DE']


def build(kind):
    """The app and the driver, as the sources are now. Xcode sees what has changed."""
    run('xcodebuild', 'build-for-testing', '-project', HOST / 'Corner.xcodeproj', '-scheme', 'Corner', '-configuration', kind.title(),
        '-destination', 'generic/platform=iOS Simulator', '-derivedDataPath', SCRATCH / 'build', 'ARCHS=arm64')
    return PRODUCTS / f'{kind.title()}-iphonesimulator/Corner.app', next(PRODUCTS.glob('Corner_*.xctestrun'))


class Example:
    def __init__(self, device, app, service):
        self.device, self.app, self.service = device, app, service
        self.seen, self.begun = {}, datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    def note(self, name, value=None):
        """Without a value: what can be read on the screen."""
        self.seen[self.case][name] = self.device.read() if value is None else value

    def install(self, app=None):
        self.stop()
        self.device.simctl('install', app or self.app)

    def start(self, *arguments):
        """As a tap on its picture does it: what was there comes back, and only without that the app starts anew."""
        self.device.simctl('launch', APP, *arguments)

    def stop(self):
        """As iOS does it when it needs the memory. An app that ends in front, or by `simctl terminate`, would never get back the screen
        that the user has left, until the simulator is started anew."""
        if processes('Corner'):
            self.leave()
            self.end('Corner')

    def restart(self, *arguments):
        self.stop()
        self.start(*arguments)

    def leave(self, seconds=1):
        """Goes to the home screen."""
        self.device.ask('home')
        time.sleep(seconds)

    def end(self, name):
        for pid in processes(name):
            os.kill(pid, signal.SIGKILL)
        while processes(name):
            time.sleep(0.01)

    def count(self):
        return {'page': len(processes(PAGE)), 'stores': len(processes(STORES))}

    def end_pages(self):
        """Also those of Safari's view, which stay for a while after somebody has used it. So what is counted later belongs to the app."""
        self.stop()
        for name in ['SafariViewService', PAGE, STORES]:
            self.end(name)

    @contextmanager
    def opening_held(self):
        """No mini app can open until the end, because the process that keeps the stores stands still as soon as it is there."""
        over, held = threading.Event(), set()

        def hold():
            while not over.wait(0.001):
                for pid in set(processes(STORES)) - held:
                    os.kill(pid, signal.SIGSTOP)
                    held.add(pid)

        holder = threading.Thread(target=hold, daemon=True)
        holder.start()
        try:
            yield
        finally:
            over.set()
            holder.join()
            for pid in held & set(processes(STORES)):
                os.kill(pid, signal.SIGCONT)

    def touch_field(self):
        self.device.tap(self.device.reach(FIELD))
        self.device.keyboard()

    def write(self, text):
        """Puts [text] into the field of the mini app. The keyboard goes away again."""
        self.touch_field()
        self.device.type(text)
        self.device.put_keyboard_away()

    def add_over_keyboard(self, thing):
        """Types [thing] and touches the button next to it, while the keyboard covers a part of the screen. Returns how many points
        of the field can be seen as soon as the keyboard is there, and then those of the field and of the button, and how the list
        names the thing afterwards."""
        def in_sight(line):
            nodes = self.device.nodes()
            node, bar = self.device.find(line, nodes), next(node for node in nodes if node.kind == 'Toolbar' and node.seen)
            return round(min(node.bottom, bar.top) - node.top) if node else 0

        self.touch_field()
        seen = [in_sight(f'field {FIELD}: ')]
        self.device.type(thing)
        self.device.wait(f'field {FIELD}: {thing}')
        seen += [in_sight(line) for line in [f'field {FIELD}: {thing}', 'button: Add']]
        self.device.tap('button: Add')
        self.device.wait(f'field {FIELD}: ')
        self.device.put_keyboard_away()
        return {'points in sight': seen, 'then': str(self.device.reach(f'[ ] {thing}'))}

    def add(self, *things):
        self.touch_field()
        for thing in things:
            self.device.type(thing + '\n')
        self.device.put_keyboard_away()
        self.device.wait(f'[ ] {things[-1]}')

    def data(self):
        """The folder of the app on this computer. Each installation can give it another one."""
        return Path(self.device.simctl('get_app_container', APP, 'data'))

    def files_with(self, text):
        """The files of the app that contain [text]."""
        folder = self.data()
        found = [file for file in folder.rglob('*') if file.is_file() and not file.is_symlink() and text.encode() in file.read_bytes()]
        return sorted(str(file.relative_to(folder)) for file in found)

    def with_script(self, change, name):
        """Installs the same app with another script in its mini app. Its data stays."""
        self.install(with_files(self.app, {SCRIPT: change}, SCRATCH / name))


def ih01_build(example):
    """What the library brings along. The size that it adds is in the verification document, because that takes a second build.
    What has changed in the libraries says something only as long as the example is on a branch of its own."""
    info = plistlib.loads((example.app / 'Info.plist').read_bytes())
    example.note('versions', {name: info[name] for name in ['MinimumOSVersion', 'DTPlatformVersion', 'DTXcode']})
    example.note('asks the user for', sorted(name for name in info if name.endswith('UsageDescription')))
    example.note('bytes', sum(file.stat().st_size for file in example.app.rglob('*') if file.is_file()))
    names = [str(file.relative_to(example.app)) for file in example.app.rglob('*') if file.is_file()]
    example.note('files of the library', sorted(name for name in names if name.startswith('Moonpool') and '/moonpool/' in name))
    example.note('frameworks and extensions', sorted(name for name in names if name.split('/')[0] in ['Frameworks', 'PlugIns', 'Extensions']))
    changed = run('git', '-C', ROOT, 'diff', '--name-only', 'origin/master', '--', 'native', 'packages')
    example.note('changed outside', [file for file in changed.split() if not file.endswith('.md')])


def ih02_first_start(example):
    device = example.device
    example.end_pages()
    device.simctl('uninstall', APP)
    # A login in the keychain outlives its app.
    device.simctl('keychain', 'reset')
    device.simctl('keychain', 'add-root-cert', CERTIFICATE)
    example.install()
    example.start()
    device.wait('Sign in as Mina')
    example.note('signed out')
    example.note('processes', example.count())
    with example.opening_held():
        device.tap('Sign in as Mina')
        device.wait('120 points')
        example.note('while it opens')
    device.wait('Hello Mina, nothing to buy')
    example.note('the first list')


def ih03_two_places(example):
    device = example.device
    device.tap_twice(OPEN)
    example.add('Oat milk', 'Bread')
    example.note('added in the full screen')
    device.tap(BACK)
    device.wait('Hello Mina, 2 things to buy')
    example.note('the card afterwards')
    device.tap('[ ] Bread')
    device.wait('Hello Mina, 1 thing to buy')
    device.tap_twice(OPEN)
    device.wait('[x] Bread')
    example.note('ticked off in the card')
    device.tap(BACK)
    example.restart()
    device.wait('Hello Mina, 1 thing to buy')
    example.note('the card of a new process')
    device.tap_twice(OPEN)
    device.wait('[x] Bread')
    example.note('the full screen of a new process')
    device.tap(BACK)


def ih04_ways_back(example):
    """The card is opened up and gets a text that it has not stored. Only the same document still has it."""
    device = example.device
    device.tap('Add, offers and recipes')
    example.write('unsent')
    example.note('before')
    for way in ['Done', BACK, 'a finger from the edge']:
        device.tap_twice(OPEN)
        device.wait(RECIPE)
        device.swipe_back() if way.startswith('a finger') else device.tap(device.reach(way))
        device.wait('Mina')
        example.note(way)
    device.tap(device.reach('Done'))
    device.wait('Add, offers and recipes')
    example.note('Done in the card')


def ih05_service(example):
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
    example.note('colors of the picture', device.colors([(frame.left + x * scale, frame.top + y * scale) for x, y in points]))
    device.tap(BACK)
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
    device.wait('Tomatoes €1.49')
    example.note('the service is there again when the user comes back')
    device.tap(BACK)


def ih06_link(example):
    """Safari shows the link, in a window of the app that belongs to another process. What it was given is copied there, and pasted
    into the page."""
    device = example.device
    device.tap(OPEN)
    example.write('unsent')
    device.tap(device.reach(f'link: {RECIPE}'))
    address = device.named('URL', SAFARI)
    example.note('the browser', address.text.strip('\u200e'))
    device.tap(device.named('ShareButton', SAFARI))
    time.sleep(2)
    # The places in this sheet are counted from its own corner, and Copy comes first.
    sheet, copy = (device.named(name, SAFARI) for name in ['ShareSheet.RemoteContainerView', 'actionGroupCell'])
    x, y = copy.center
    device.ask('tap', points=[sheet.left + x, sheet.top + y])
    time.sleep(1)
    bar = device.named('TopBrowserBar', SAFARI)
    device.tap(next(node for node in device.look(app=SAFARI) if node.kind == 'Button' and node.top >= bar.top))
    device.reach(f'field {FIELD}: unsent')
    example.note('back again')
    example.touch_field()
    device.ask('press', points=device.wait(f'field {FIELD}: unsent').center, seconds=1)
    device.tap('Paste')
    example.note('what was copied', next(node.text for node in device.nodes() if node.kind == 'Field'))
    device.put_keyboard_away()
    device.tap(BACK)
    # This one follows its link only after two seconds. Nobody looks at the card any more then.
    example.with_script(lambda text: text + LEADS_AWAY_LATE, 'late')
    example.start()
    device.tap(device.reach('Add, offers and recipes'))
    device.tap(device.reach(f'link: {RECIPE}'))
    device.tap(device.reach(OPEN))
    time.sleep(4)
    example.note('a link that comes late')
    device.tap(BACK)
    device.wait('Open again')
    example.note('and the page that it came from')
    example.end_pages()
    example.install()
    example.start()


LEADS_AWAY_LATE = b"""
document.addEventListener('click', (event) => {
  const link = event.target.closest('a');
  if (link) {
    event.preventDefault();
    setTimeout(() => { location.href = link.href; }, 2000);
  }
});
"""


def ih07_users(example):
    device, service = example.device, example.service

    def sign_out(name):
        device.tap(name)
        device.tap('Sign out')

    since = len(service.requests)
    device.wait('Hello Mina, 2 things to buy')
    example.note('processes before', example.count())
    sign_out('Mina')
    device.wait('Sign in as Ben')
    example.note('signed out')
    example.note('processes after', example.count())
    service.replaced = True
    device.tap('Sign in as Ben')
    example.note('something else answers', [device.message(), *device.read()])
    service.replaced = False
    device.tap('Sign in as Ben')
    example.note('on the way to the next user', device.watch('Hello Ben, nothing to buy'))
    example.note('the next user')
    device.tap(OPEN)
    example.add('Green tea')
    device.tap(BACK)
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
    for when in ['over the first screen', 'while nobody looks', 'right before the process does']:
        # The app asks for the points each time it is seen. The shop does not know the login any more, and says so when
        # the full screen is there already, or after that, when nobody looks.
        example.leave()
        service.ready.clear()
        service.secret = b'another'
        example.start()
        device.tap(OPEN)
        time.sleep(0.7)
        shown = BACK in {node.label for node in device.look()}
        if when != 'over the first screen':
            example.leave()
        service.ready.set()
        if when != 'over the first screen':
            time.sleep(1)
            if when != 'while nobody looks':
                example.end('Corner')
            example.start()
        device.wait('Sign in as Mina')
        example.note(f'the login ends {when}', {'the full screen was there': shown, 'then': device.read()})
        service.secret = secret
        device.tap('Sign in as Mina')
        device.wait('Hello Mina, 2 things to buy')
    example.stop()
    with example.opening_held():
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
    (example.data() / LIBRARY).chmod(0o500)
    delete(device)
    example.note('it cannot be deleted', [device.message(), *device.read()])
    (example.data() / LIBRARY).chmod(0o755)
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


def ih08_changes(example):
    """Each change meets a page with a text that it has not stored. Only the same document still has it. The phone on its side, with
    the largest letters and the keyboard, leaves less room than the smallest phone does."""
    device = example.device

    def look(name):
        time.sleep(1)
        nodes = device.nodes()
        page, text = device.page(nodes), next((node for node in nodes if node.kind == 'Text' and node.label == FIELD), None)
        example.note(name, {
            # iOS puts a shadow over the upper part of a page.
            'screen': device.read(nodes), 'paper': device.colors([(page.left + 8, page.bottom - 8)])[0],
            'letters': text and text.end - text.begin, 'turned': page.right > page.bottom,
        })

    def pull_page(share):
        """As far as it goes, with the finger on the page. Returns where that is then."""
        last = None
        while (nodes := device.nodes()) != last:
            last, page = nodes, device.page(nodes)
            device.pull(page, share * (page.bottom - page.top))
        return page.begin

    def reached(name, *lines):
        example.note(name, [str(device.reach(line)) for line in lines])

    example.stop()
    with example.opening_held():
        example.start()
        device.wait('Your list is opening…')
        device.simctl('ui', 'appearance', 'dark')
        time.sleep(1)
    device.wait('Hello Mina, 2 things to buy')
    look('dark before the card was open')
    device.simctl('ui', 'appearance', 'light')
    look('the card in the light')
    device.tap(OPEN)
    example.write('Rice')
    look('before')
    device.turn('landscape')
    look('turned')
    device.turn('portrait')
    device.simctl('ui', 'appearance', 'dark')
    look('dark')
    device.simctl('ui', 'appearance', 'light')
    device.simctl('ui', 'content_size', 'accessibility-extra-extra-extra-large')
    look('the largest letters')
    device.picture(SCRATCH / 'letters.png')
    device.turn('landscape')
    reached('reached in the smallest window', f'field {FIELD}: Rice', 'Add', 'Remove what is bought', "picture: Today's vegetables",
            'Add Peppers to the list', f'link: {RECIPE}', 'Done', '[ ] Oat milk', BACK)
    device.tap(device.reach('Add'))
    device.tap(device.reach('Add Peppers to the list'))
    example.note('added over the keyboard', example.add_over_keyboard('Soap'))
    device.tap(device.reach('Done'))
    device.wait(OPEN)
    device.tap(device.reach('3 more, offers and recipes'))
    example.note('added over the keyboard in the card', example.add_over_keyboard('Yeast'))
    reached('reached in the card', '[ ] Peppers', f'link: {RECIPE}', 'Done', OPEN, 'Mina')
    device.tap(device.reach('Done'))
    device.turn('portrait')
    device.reach('Mina')
    # Where the page ends, a finger on it moves the screen.
    page, window = device.page(device.nodes()), device.look()[0]
    example.note('a finger on the card', {
        'moves the screen': pull_page(0.8) < page.begin, 'and back': pull_page(-0.8) == page.begin,
        'percent of the window': round(100 * (page.end - page.begin) / window.bottom),
    })
    device.simctl('ui', 'content_size', 'large')
    # Another language starts the app anew, as the settings of iOS do it.
    example.restart(*GERMAN)
    device.wait('Hello Mina, 6 things to buy')
    example.note('German', device.read())
    device.tap('Einkaufsliste öffnen')
    device.reach('Tomatoes 1,49\u00a0€')
    example.note('German, in the full screen', device.read())
    device.tap(BACK)
    example.restart()
    device.wait('Hello Mina, 6 things to buy')
    example.note('afterwards')


def ih09_background(example):
    device = example.device
    device.tap(OPEN)
    example.write('unsent')
    example.leave()
    example.start()
    device.wait(f'field {FIELD}: unsent')
    device.reach('Hello Mina, 6 things to buy')
    example.note('back again')
    example.restart()
    device.wait(f'field {FIELD}: ')
    example.note('after its process was ended')
    device.tap(BACK)
    device.wait('Hello Mina, 6 things to buy')
    example.note('and the screen below')


def ih10_lost(example):
    device = example.device
    there = 'Hello Mina, 6 things to buy'
    example.end(PAGE)
    device.wait('Open again')
    example.note('the page ends')
    device.tap('Open again')
    device.wait(there)
    example.note('the page ends, and opens again')
    device.tap(OPEN)
    device.wait(f'field {FIELD}: ')
    example.end(PAGE)
    device.wait('Open again')
    example.note('in both places')
    device.tap(BACK)
    device.wait(there)
    example.note('the card comes back by itself')
    for name, seconds in [('the page', 1), ('the page, after a while', 20)]:
        example.leave(seconds)
        example.end(PAGE)
        time.sleep(1)
        example.start()
        example.note(f'{name} in the background', {'on the way': device.watch(there), 'then': device.read()})
    # iOS tells nobody that a page hangs. XCTest can neither read nor touch anything then, so the finger has to be down before.
    example.with_script(lambda text: text + HANGS_SOON, 'hangs')
    example.start()
    device.wait(there)
    device.tap(OPEN)
    device.tap(there)
    hangs, watcher = [], threading.Timer(3, lambda: hangs.append(max(share(pid) for pid in processes(PAGE)) > 50))
    watcher.start()
    device.swipe_back(rest=4)
    watcher.join()
    time.sleep(1)
    example.note('a page that hangs', {'it did': hangs, 'the native way out': device.read(), 'pages': example.count()['page']})
    example.with_script(lambda text: text + STORES_UNTIL_ITS_END, 'stores')
    example.start()
    device.wait(there)
    device.tap(OPEN)
    time.sleep(2)
    device.tap(BACK)
    device.wait('Hello Mina, 1 thing to buy')
    time.sleep(1)
    shown = device.read()
    example.restart()
    device.wait('Hello Mina, 1 thing to buy')
    example.note('a page that stores until its end', {'in the card': shown, 'after a restart': device.read()})


def share(pid):
    """Of one processor, in percent."""
    return float(run('ps', '-o', 'pcpu=', '-p', pid))


HANGS_SOON = b"""
document.querySelector('h1').addEventListener('click', () => setTimeout(() => { for (;;) {} }, 1500));
"""

def ih11_broken(example):
    device = example.device
    example.install(with_files(example.app, {MANIFEST: lambda text: b'{'}, SCRATCH / 'broken'))
    example.start()
    device.wait('Open again')
    example.note('without a manifest')
    device.tap(OPEN)
    device.wait('Open again')
    example.note('without a manifest, in the full screen')
    device.tap(BACK)
    example.install(with_files(example.app, {ENTRY: lambda text: None}, SCRATCH / 'broken'))
    example.start()
    time.sleep(5)
    example.note('without its page')
    device.tap(OPEN)
    time.sleep(5)
    example.note('without its page, in the full screen')
    device.tap(BACK)
    example.stop()
    example.install()
    # Without its record the library cannot know who has written into the store.
    (example.data() / LIBRARY / 'portal-registrations.json').unlink()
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
    device.tap(BACK)
    # It must not offer to delete this one too.
    device.wait('Hello Mina, 1 thing to buy')
    example.note('and the card')


def ih12_login(example):
    device, service, users = example.device, example.service, {name: example.service.private(name) for name in USERS}
    log = device.simctl('spawn', 'log', 'show', '--start', example.begun, '--info', '--debug', '--style', 'compact')
    example.note('received', service.received())
    example.note('headers', service.headers())
    example.note('requests that say more', service.telling())
    example.note('files', {name: example.files_with(text) for name, text in zip(['login', 'id', 'address'], users['mina'])})
    example.note('log', {'of the app': APP in log, 'says more': [
        kind for parts in users.values() for kind, part in zip(['login', 'id', 'address'], parts) if part in log
    ]})
    example.with_script(lambda text: WANTS_THE_LOGIN, 'wants')
    since = len(service.requests)
    example.start()
    device.tap(OPEN)
    device.wait('field Password: ')
    example.note('what it gets')
    example.note('what the service has heard', service.received(since))
    device.tap('field Password: ')
    device.keyboard()
    example.note('the keyboard offers passwords', 'Passwords' in [node.label for node in device.look()])
    device.put_keyboard_away()
    device.tap(BACK)


def ih13_writers(example):
    """The debug build still says who sends each message."""
    example.note('messages', audit(PRODUCTS / 'Debug-iphonesimulator/Corner.app'))
    sources = [line for file in sorted(HOST.glob('Corner/*.swift')) for line in file.read_text().splitlines()]
    example.note('what the source brings in', sorted({line.split()[-1] for line in sources if line.startswith('import ')}))


def ih14_others(example):
    """What iOS would put into a backup, by the marks at the files and by what Apple says of the folders, and what other apps can reach.
    No simulator makes a backup."""
    info = plistlib.loads((example.app / 'Info.plist').read_bytes())
    example.note('open to others', {name: info[name] for name in [
        'CFBundleURLTypes', 'CFBundleDocumentTypes', 'UIFileSharingEnabled', 'LSSupportsOpeningDocumentsInPlace', 'UTExportedTypeDeclarations',
    ] if name in info})
    folder = example.data()
    marked = [line.rsplit(': ', 1)[0].removeprefix(f'{folder}/') for line in run('xattr', '-r', folder).splitlines()
              if line.endswith('backup_excludeItem')]

    def place(name):
        out = any(name.startswith(one + '/') or name == one for one in [*marked, 'tmp', 'Library/Caches'])
        return 'left out' if out else 'in a backup'

    example.note('marked by the library', sorted(name for name in marked if name.startswith(LIBRARY)))
    example.note('the record of the store', place(f'{LIBRARY}/portal-registrations.json'))
    login, user, address = example.service.private('mina')
    texts = {'login': login, 'id': user, 'address': address, 'cookie': example.service.cookies[-1].partition('=')[2], 'list': 'Milk'}
    example.note('files with', {name: {file: place(file) for file in example.files_with(text)} for name, text in texts.items()})


# IH12 comes before the stores are deleted in IH11, because it looks into them.
CASES = [ih01_build, ih02_first_start, ih03_two_places, ih04_ways_back, ih05_service, ih06_link, ih07_users, ih08_changes,
         ih09_background, ih10_lost, ih12_login, ih11_broken, ih13_writers, ih14_others]


def sources():
    """The digest of each file that the results come from. What judges them is not among these."""
    made = {'results', 'local-results', '__pycache__', 'xcuserdata', 'project.xcworkspace'}
    files = [file for file in HOST.rglob('*') if file.is_file() and not made & set(file.relative_to(HOST).parts)]
    return digests([file for file in files if file.name not in ['verify_t58.py', 'README.md', '.gitignore', '.DS_Store']] + shared_files())


def library():
    """One digest for everything of Moonpool that goes into the app."""
    ios = ROOT / 'native/ios'
    folders = [ios / 'Sources/MoonpoolHostRuntime', *(ios / name / 'Sources' for name in ['GuestBridge', 'NativeHTTP', 'PortalWeb'])]
    files = [file for folder in folders for file in folder.rglob('*') if file.is_file() and file.name != '.DS_Store']
    files += [ios / 'Package.swift', *ios.glob('*/Package.swift')]
    return hashlib.sha256(json.dumps(digests(files)).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--device', required=True, help='the identifier of the simulator, as `xcrun simctl list` shows it. It has to be booted')
    parser.add_argument('--build', choices=['debug', 'release'], required=True)
    arguments = parser.parse_args()
    SCRATCH.mkdir(exist_ok=True)
    pins = sources(), library()
    build('debug')
    app, tests = build(arguments.build)
    service = Service()
    service.begin()
    device = Device(arguments.device, tests)
    example = Example(device, app, service)
    settings = {name: device.simctl('ui', name) for name in ['appearance', 'content_size']}
    begun = time.monotonic()
    try:
        device.simctl('ui', 'appearance', 'light')
        device.simctl('ui', 'content_size', 'large')
        for case in CASES:
            example.case = case.__name__[:4].upper()
            example.seen[example.case] = {}
            case(example)
            print(f'{case.__name__} at {time.monotonic() - begun:.0f}s', flush=True)
    except BaseException:
        device.picture(SCRATCH / 'failed.png')
        print(json.dumps(example.seen.get(example.case), indent=1, ensure_ascii=False))
        raise
    finally:
        for name, value in settings.items():
            device.simctl('ui', name, value)
        device.turn('portrait')
        device.end()
        service.end()
    if (sources(), library()) != pins:
        raise SystemExit('the sources have changed meanwhile')
    known = json.loads(run('xcrun', 'simctl', 'list', 'devices', '--json'))['devices']
    runtime, model = next(
        (runtime, one['deviceTypeIdentifier']) for runtime, devices in known.items() for one in devices if one['udid'] == device.udid)
    report = {
        'build': arguments.build,
        'environment': {'runtime': runtime.rsplit('.', 1)[-1], 'model': model.rsplit('.', 1)[-1], 'xcode': run('xcodebuild', '-version').split()[1]},
        'seconds': round(time.monotonic() - begun), 'sources': pins[0], 'library': pins[1], 'seen': example.seen,
    }
    target = HERE / f'results/{arguments.build}.json'
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False))
    run('pnpm', 'exec', 'biome', 'format', '--write', target, cwd=ROOT)
    print(f'wrote {target.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
