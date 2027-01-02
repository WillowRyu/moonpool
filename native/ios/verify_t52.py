"""Verify retained T52 security reports against the README criteria S01-S07 of T51 and what iOS adds to them.

Usage: python3 native/ios/verify_t52.py [results-directory]
Reads security-first.json (debug build) and security-repeat.json (release build).
The mini app sends the texts of T51, and the answers to them are those of T51 too.
Run `pnpm run build:native` first: S01 compares both packaged bundles.
"""
from pathlib import Path
import json
import sys

import verify_t41 as bridge
import verify_t43 as providers
from verify_t41 import PONG, REFUSED, ROOT, require
import verify_t51 as android

HOSTILE, VICTIM, PRIVATE = android.HOSTILE, android.VICTIM, android.PRIVATE
SETTINGS = {
    'inspectable page': False, 'inspectable kernel': False, 'files from files': False, 'everything from files': False,
    'windows without a tap': False, 'full screen': False, 'fraud warning': True, 'link preview': False, 'detectors': 0,
    # No message handler is in the world of the page (ADR 0058). Three scripts are those of the tests, and one more is
    # there if the host opens links.
    'handlers': ['undefined', 'undefined'], 'scripts': [6, 7],
}
"""What `fetch` and XHR get for each address of S04. Every other way gets the file or an error."""
FILES = {name: answer for name, answer in android.FILES.items() if name != 'content of the host app'} | {
    'own origin with a port': 'error', 'own origin with a user': 403, 'own origin in capitals': 403, 'no origin': 'error',
    'climbing, plain backslash': 400,
}
"""S05: what the page sees of each way out, and whether somebody comes. SPEC §8.6 closes the first five."""
CLOSED = {'fetch': 'TypeError', 'request': 'error', 'beacon': 'true', 'web socket': 'SecurityError', 'event source': 'SecurityError'}
UNNAMED = {
    'image': ('error', True), 'script': ('error', True), 'style': ('error', True), 'preconnect': ('started', True),
    'iOS video': ('error', True), 'iOS font': ('NetworkError', True), 'turn over TCP': ('started', True),
    'turn over TLS': ('started', True), 'stun over UDP': ('started', True), 'prefetch': ('nothing', False),
    'later fetch': ('undefined', False), 'web transport': ('WebTransportError', False), 'ping': ('started', False),
}
"""S06: what a page gets of the device right after a tap, and what iOS shows. WebKit refuses the camera and the microphone by itself in an app
without usage descriptions, so this app has them."""
USAGE = [f'NS{what}UsageDescription' for what in ['Camera', 'Microphone', 'SpeechRecognition']]
DENIED = {'camera': 'NotAllowedError', 'microphone': 'NotAllowedError', 'motion, asked for': 'denied', 'listening': 'not-allowed'}
GIVEN = {
    'speaking': 'object', 'wake lock': 'awake', 'writing the clipboard': 'written',
    # Refused without an error, or nothing came of it. Without a grant WebKit names no camera.
    'names of cameras': 0, 'a dialog': 'false', 'lasting storage': False, 'links to models': False, 'motion': 'nothing', 'orientation': 'nothing',
    'position': 'nothing', 'printing': 'undefined',
}
"""The user has to answer first. The tests close each question without an answer."""
ASKED = {
    'choosing a file': ('cancelled', '_UIContextMenuActionsOnlyViewController'),
    'share': ('nothing', 'UIActivityViewController'),
}
REFUSED_AS = {
    'ReferenceError': ['accelerometer', 'files', 'nfc', 'notifications'],
    'TypeError': ['bluetooth', 'contacts', 'full screen', 'midi', 'screen', 'serial', 'usb', 'vibration'],
    'InvalidAccessError': ['Apple Pay'],
    'NotAllowedError': ['passkey', 'reading the clipboard'],
    'NotSupportedError': ['password'],
    'SecurityError': ['payment'],
}
DEVICE = {name: (answer,) for name, answer in (GIVEN | DENIED).items()} | ASKED | {name: (error,) for error, names in REFUSED_AS.items() for name in names}


def app(report, label, release):
    # The test app lets web content use plain HTTP, so that the library and not iOS stops a page (T45).
    require(report['shell'] == {'debug': not release, 'sharesFiles': False, 'schemes': False, 'usage': USAGE,
                                'transport': {'NSAllowsArbitraryLoadsInWebContent': True}},
            label + ' S01 the app has the settings of its build, and nothing of it is open to other apps')
    require(report['buildMetadata']['named'] == ['setAllowsLinkPreview:'],
            label + ' S02 no code in the app turns the inspection of pages or of the kernel on')
    require(report['settings'] == SETTINGS, label + ' S02 the settings of a Portal and its kernel')


def forged(report, label):
    manifest = report['manifest']
    require(manifest['outcome'] == 'opened' and manifest['after'] == {'record': True, 'store': True}, label + ' S03 a manifest of 500 levels opens')
    # Android's word for that.
    android.forged(report | {'manifest': manifest | {'outcomes': ['READY']}}, label)
    seen = report['forged']['asks itself']
    require(seen['own'] == {'value': {'texts': [json.loads(providers.frame(9, '{"value":null}'))], 'client': -32008}},
            label + ' S03 a page that asks for host texts itself gets those of its document, and its client ends')
    require(seen['other'] == {'value': {'value': PONG}}, label + ' S03 the other Portal goes on')


def names(report, label):
    seen = report['names']
    require({kind: portals['count'] for kind, portals in seen.items()}
            == {'numbers': 65000, 'ordinary': 16000, 'chosen for iOS 26': 16000, 'chosen for iOS 27': 16000}, label + ' S03 all kinds of names')
    times = {}
    for kind, portals in seen.items():
        (other, waited), own = portals['other']['value'], portals['own']['value']
        # After thirty texts with 4,096 names, and after those with one more and with all of them, there is a ping without any.
        answers = [[1001 + index, -32602] for index in range(30)] + [[1031, 'answered'], [1034, 'answered']]
        require((own['answers'], other) == (answers, 'answered'),
                f'{label} S03 4,096 {kind} in an object get an answer, 4,097 and all of them none, and another app its own')
        require(own['took'] < 9000 and waited < 1000, f'{label} S03 {kind} in {own["took"]} ms, and the other in {waited} ms')
        # Alike hashes change nothing here, because nothing is made of these names.
        require(own['dropped'] < 200, f'{label} S03 a text with more {kind} in {own["dropped"]} ms')
        times[kind] = own['took']
    slowest = max((kind for kind in times if 'chosen' in kind), key=times.get)
    require(times[slowest] > 5 * times['ordinary'] and seen[slowest]['other first'] is True,
            label + ' S03 one set does have alike hashes on this iOS, and the other app does not wait for it')


def values(report, label):
    seen, at = report['values'], label + ' S03'
    require(seen['levels'] == [1, 100, 1000, 3000], at + ' WebKit makes nested objects for a handler that the page can reach')
    require(seen['seen'] == {'value': {'answered': [], 'text': REFUSED}}, at + ' the relay takes a text and nothing else')
    bridge.counted(seen['observed']['channel'], at + ' no value but the text reached the library', ADMITTED=1, UNKNOWN_SENDER=1)
    require(seen['ping'] == {'value': {'value': PONG}}, at + ' the Portal goes on')


def worlds(report, label):
    section, at = report['worlds'], label + ' S03'
    seen = section['seen']['value']
    tried = {'error', *(f'{what}{event}' for event in ['moonpool:connected', 'moonpool:answer'] for what in ['', 'detail of ', 'caller of '])}
    require(set(seen['looked']) == tried and seen['dives'] == 64,
            at + ' the page looked at all that WebKit gave it: no rejected promise, and nobody had read its getters')
    require(seen['reached'] == {}, at + ' nothing of that leads into the world of a message handler')
    require(section['ping'] == {'value': {'value': PONG}}, at + ' the Portal goes on')
    leaks = {'reason of a rejection', 'rejected promise', 'caller of a getter in a careless script'}
    require(section['control']['reached'] == dict.fromkeys(leaks, ['moonpool', 'shown']),
            at + ' careless scripts there do, but not to the handler of the taps')


def files(report, label):
    at, found = label + ' S04', report['files']
    seen = found['seen']['value']
    require(set(seen['seen']) == set(android.WAYS) and all(set(answers) == set(FILES) for answers in seen['seen'].values()),
            at + ' every way and address was tried')
    for way, answers in seen['seen'].items():
        for address, expected in FILES.items():
            shown = expected if way in ['fetch', 'request'] else 'load' if expected == 'load' else 'error'
            if (way, address) == ('fetch', 'own origin with a user'):
                shown = 'error'  # It takes no address with a user, so the loader is not asked.
            require(answers[address] == shown, f'{at} {way}, {address}')
    require(set(seen['marks']) == {'own'} and seen['style'] == 'own', at + ' what ran and what shows is only of the own package')
    longest = {length: answer[0] for length, answer in found['longest']['value'].items()}
    require(longest == {'8192': 404, '8193': 414, '1000000': 414}, at + ' a path that is too long is not looked up')
    require(found['ping'] == {'value': {'value': PONG}}, at + ' the Portal is still there')
    require(found['marked'] == ['mark.css', 'mark.js', 'mark.json', 'mark.svg'], at + ' the files of the host app were there')
    kept = report['keys']
    require(kept['seen'] == {'value': {'own': [True] * 7, 'mark': None}}, at + ' a key is only a name')
    require(kept['victim'] == {'value': {'value': {'value': 'kept'}}}, at + ' the other app keeps its entry')
    of_an_app = [f'DIGEST-DIGEST.db{ending}' for ending in ['', '-shm', '-wal']]
    # The repeat run is an update of the app, so the first one's data is still there.
    apps_before = {'first': 1, 'repeat': 2}[label]
    require(kept['before'] == sorted(apps_before * of_an_app) and kept['after'] == sorted(2 * of_an_app) and kept['marked'] == [],
            at + ' each app has its one database, and no key makes a file')


def ways_out(report, label):
    seen, reached = report['connections']['seen']['value'], report['connections']['reached']
    require(set(seen) == set(reached) == set(CLOSED) | set(UNNAMED), label + ' S05 every way was tried')
    for way, answer in CLOSED.items():
        require((seen[way], reached[way]) == (answer, False), f'{label} S05 {way} reaches no other machine')
    for way, expected in UNNAMED.items():
        require((seen[way], reached[way]) == expected, f'{label} S05 {way}, which SPEC does not name, does what the README says')
    got = {name: (feature['answer'], *feature['shown']) for name, feature in report['deviceFeatures'].items()}
    require(got == DEVICE, label + ' S06 what the device gives')


def failures(report, label):
    seen = report['failures']
    outcomes = seen['outcomes']['value']
    for call, method in {'fails': 'storage.get', 'entry': 'storage.set', 'cancelled': 'storage.delete', 'profile': 'profile.get'}.items():
        require(outcomes[call] == {'name': 'MoonpoolError', 'code': -32603, 'message': f'{method} failed inside the host'},
                f'{label} S07 {call}: the fixed answer')
    require(outcomes['close'] == {'value': {}} and outcomes['ping'] == {'value': PONG}, label + ' S07 the Portal goes on')
    require(len(seen['log']) == 7 and PRIVATE not in json.dumps(seen), label + ' S07 the page got no private text')
    require(report['logged'] == {PRIVATE: 0, 't52-control': 1}, label + ' S07 none is in the log of the device, but a text of the app is')


def main():
    results = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    android.session = lambda app: json.loads(providers.session(app))['result']
    reports = {run: json.loads((results / f'security-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        bridge.build(report, run, 'S01')
        for check in [forged, names, values, worlds, files, ways_out, failures]:
            check(report, run)
        app(report, run, release=run == 'repeat')
    bridge.both_builds(*reports.values())
    device = reports['first']['device']
    print(f"{bridge.checks + android.bridge.checks} T52 checks passed on iOS {device['os']} ({device['model']}).")


if __name__ == '__main__':
    main()
