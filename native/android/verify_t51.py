"""Verify retained T51 security reports against the README criteria S01-S07.

Usage: python3 native/android/verify_t51.py [results-directory]
Reads security-first.json (debug build) and security-repeat.json (release build).
The expected answers follow from the SPEC sections named here, not from a report.
Run `pnpm run build:native` first: S01 compares both packaged bundles.
"""
from pathlib import Path
import hashlib
import json
import sys

import verify_t40 as bridge
from verify_t40 import PONG, ROOT, origin, require, session

HOSTILE, VICTIM = 'com.example.hostile.a', 'com.example.hostile.victim'
PRIVATE = 't51-private-text'
SESSION, NOTHING, NONE = 'session', {'value': None}, []
"""
What each text of `t51-frames.json` gets: a result, an error with the id of the text, an error with `null` for its
id (in a list), or no answer at all.
"""
ANSWERS = {
    'first': {
        'call before the handshake': -32005,                 # §5
        'handshake with grants': -32602,                     # §4.2: no member that the method does not have
        'handshake for another app': -32602,
        'handshake with claims beside it': SESSION,          # §4.2 allows more members in an envelope; §9.1 ignores them
        'scope that is not granted': -32000,                 # §9.3
        'own entry': NOTHING,
        "another app's entry": -32602,
        'entry through the prototype': -32602,
        'key that looks like a path': NOTHING,
        'method of every object': -32601,
        'scope of every object': -32000,
        'scope of the prototype': -32600,                    # §6.1
        'portal in capitals': -32600,
        'method of the adapter': -32600,
        'next generation': NONE,                             # §5.2
        'generation as a number': NONE,
        'no generation': NONE,
        'generation twice': NONE,                            # §4.8
        "answer to the host's own call": NONE,
        'notification of the host': NONE,
        'first text of the host': NONE,
        'last text of the host': [-32700],
        'start of a document, used ticket': [-32700],        # only the first text of a document can be a ticket
        'start of a document, no ticket': [-32700],
        'id that was used': [-32600],                        # §4.1
        'several at once': [-32600],
        'second handshake': SESSION,                         # §5.2
        'still there': PONG,
    },
    'nested': {
        'open brackets': [-32700],
        'open objects': [-32700],
        'nested value': {},
        'nested value, read back': 'nested',
        'nested parameter': -32602,
        'nested id': NONE,
        'number too large': -32602,                          # §4.8
        'member twice, deep inside': NONE,
        'empty text': [-32700],
        'text with a byte order mark': [-32700],
        'still there': PONG,
    },
    'second': {
        'text of the first document': NONE,                  # §5.2
        'call before the handshake': -32005,
        'handshake': SESSION,
        'scope that the address names': -32000,              # §9.1
    },
    'less': {
        'handshake': SESSION,
        'grant of the other Portal': -32000,
        'shared data': {},
    },
}


def forged(report, label):
    seen, at = report['forged'], label + ' S03'
    nested = report['manifest']
    require(nested['outcomes'] == ['READY'] and nested['other'] == {'value': {'value': PONG}},
            at + ' a manifest of 500 levels opens, and the other Portal is still there')
    texts = json.loads((ROOT / 'bridge-app/src/main/assets/t51-frames.json').read_text(encoding='utf-8'))
    require({part: [frame['name'] for frame in frames] for part, frames in texts.items()}
            == {part: list(answers) for part, answers in ANSWERS.items()}, at + ' every text has an expected answer')
    messages = {}
    for part, answers in ANSWERS.items():
        generation = '2' if part == 'second' else '1'
        host = session(HOSTILE) | ({'grantedScopes': ['storage']} if part == 'less' else {})
        earlier = len(ANSWERS['first']) if part == 'nested' else 0
        for place, (name, expected) in enumerate(answers.items(), start=earlier):
            # The text after each one has the next id.
            number, got, here = 2 * place + 1, seen[part][name], f'{at} {part}, {name}'
            if expected == NONE:
                require(got == [], here + ': no answer')
                continue
            require(len(got) == 1, here + ': one answer')
            answer = got[0]
            if expected == 'nested':
                value = '[' * 100_000 + ']' * 100_000
                text = f'{{"jsonrpc":"2.0","id":{number},"result":{{"value":{value}}},"documentGeneration":"1"}}'
                require(answer == {'length': len(text), 'digest': hashlib.sha256(text.encode('utf-16-le')).hexdigest()}, here + ': unchanged')
                continue
            code = expected[0] if isinstance(expected, list) else expected
            identifier = None if isinstance(expected, list) else number
            require((answer['jsonrpc'], answer['documentGeneration'], answer['id']) == ('2.0', generation, identifier),
                    here + ': for this text and this document')
            if isinstance(code, int):
                require(set(answer) == {'jsonrpc', 'documentGeneration', 'id', 'error'} and answer['error']['code'] == code
                        and set(answer['error']) <= {'code', 'message', 'data'}, f'{here}: refused with {code}')
                messages.setdefault(code, set()).add(answer['error']['message'])
            else:
                require(answer.get('result') == (host if expected == SESSION else expected), here + ': its result')
    require(messages == MESSAGES, at + ' each error has its fixed text')
    # An answer that came late would be missing above, but not here. After each text the page asks once more.
    for portal, parts in {'hostile': ['first', 'nested', 'second'], 'less': ['less']}.items():
        sent = sum(len(seen[part]) for part in parts)
        answers = sum(len(got) for part in parts for got in seen[part].values())
        channel = seen['observed'][portal]['channel']
        require((channel['DELIVERED'], channel['SENT']) == (2 * sent, answers + sent), f'{at} {portal}: no answer besides these')
    require(seen['victim'] == {'value': session(VICTIM)}, at + ' the other app has its own session')
    require(seen['kept'] == f'"{PRIVATE}"' and PRIVATE not in json.dumps({part: seen[part] for part in ANSWERS}),
            at + ' its entry is still there, and nothing of it was told')
    require(seen['calls'] == [
        ['storage.get', HOSTILE, 'mark'], ['storage.get', HOSTILE, f'../{VICTIM}/mark'],
        ['storage.set', HOSTILE, 'nested', '[' * 60], ['storage.get', HOSTILE, 'nested'], ['storage.set', HOSTILE, 'mine', '1'],
    ], at + ' only five texts reached a provider, all of them for the app itself')



# Android 17 adds the first one to an app that uses the network and targets an older version.
PERMISSIONS = ['android.permission.ACCESS_LOCAL_NETWORK', 'android.permission.INTERNET']
COMPONENTS = {'org.moonpool.android.bridge.BridgeActivity': True, 'org.moonpool.android.bridge.MarkProvider': False,
              'androidx.startup.InitializationProvider': False}
SETTINGS = {'files': False, 'content': False, 'files from files': False, 'everything from files': False, 'windows': False,
            'windows without a tap': False, 'mixed content': 1, 'safe browsing': True}  # 1: never
WAYS = ['image', 'script', 'module', 'style', 'fetch', 'request']
"""What `fetch` gets for each address of S04. Every other way gets the file or an error."""
FILES = {
    'own': 'load', 'own with a query': 'load',
    'packaged file of another app': 'error', 'packaged file of this app': 'error', 'file of the host app': 'error',
    'content of the host app': 'error', "another app's origin": 'error',
    'climbing': 404, 'climbing, encoded dots': 404, 'climbing, encoded slash': 400, 'climbing, encoded backslash': 400,
    'climbing, encoded twice': 404, 'climbing, overlong': 400, 'climbing, wide': 404, 'absolute': 'error', 'cut off': 400,
}
"""S05: what the page sees of each way out, and whether somebody comes. SPEC §8.6 closes the first five."""
CLOSED = {'fetch': 'TypeError', 'request': 'error', 'beacon': 'true', 'web socket': 'started', 'event source': 'started'}
UNNAMED = {
    'image': ('error', True), 'script': ('error', True), 'style': ('error', True), 'prefetch': ('error', True),
    'preconnect': ('started', True), 'turn over TCP': ('started', True), 'turn over TLS': ('started', True),
    'stun over UDP': ('started', True), 'later fetch': ('[object FetchLaterResult]', False),
    'web transport': ('WebTransportError', False), 'ping': ('started', False),
}
"""S06: what a page gets of the device right after a tap. The app has no permission for any of it."""
DEVICE = {
    'camera': 'NotAllowedError', 'microphone': 'NotAllowedError', 'screen': 'TypeError', 'names of cameras': 0,
    'position': 'code 1', 'notifications': 'ReferenceError', 'reading the clipboard': 'NotAllowedError', 'midi': 'MIDIAccess',
    'passkey': 'NotSupportedError', 'password': 'NotSupportedError', 'payment': 'ReferenceError', 'motion': 'events',
    'orientation': 'events', 'accelerometer': 'reading', 'contacts': 'TypeError', 'bluetooth': 'TypeError', 'usb': 'TypeError',
    'serial': 'TypeError', 'nfc': 'NotAllowedError', 'files': 'AbortError', 'share': 'TypeError', 'wake lock': 'awake',
    'writing the clipboard': 'written', 'vibration': True, 'speaking': 'undefined', 'listening': 'not-allowed',
}
"""The fixed texts of the kernel's errors: what a page learns of each code."""
MESSAGES = {
    -32700: {'Parse error'},
    -32600: {'malformed request: expected a JSON envelope with valid jsonrpc, id, and method',
             'request ids must increase within a document', 'batch requests are not supported'},
    -32601: {'unknown method: storage.constructor'},
    -32602: {'params contains unsupported fields', 'params must contain only JSON data'},
    -32005: {'portal.initialize must be the first request on the connection'},
    -32000: {f"scope '{scope}' not granted to this mini app" for scope in ['http', 'constructor', 'profile']},
}


def app(report, label, release):
    require(report['shell'] == {'debuggable': not release, 'backup': False, 'cleartext': False, 'permissions': PERMISSIONS,
                                'components': COMPONENTS, 'renamed': release},
            label + ' S01 the package has the settings of its build, and nothing else is open to other apps')
    require(report['runAs'] is not release, label + ' S01 only the debug build lets the shell act as the app')
    require(report['buildMetadata']['named'] == dict.fromkeys(['debug', 'release'], ['setAllowFileAccess']),
            label + ' S02 no code in the package turns the debugging of web pages on')
    # On a test image of Android, WebView opens this socket for every app. A device for users is T59.
    require(report['sockets'] == ['webview_devtools_remote_PID'] and report['image'] == 'userdebug',
            label + ' S02 the one debugging socket is that of the test image')
    require(report['settings'] == SETTINGS, label + ' S02 the settings of a Portal')


def files(report, label):
    at, found = label + ' S04', report['files']
    seen = found['seen']['value']
    require(list(seen['seen']) == WAYS and all(list(answers) == list(FILES) for answers in seen['seen'].values()), at + ' every way and address was tried')
    for way, answers in seen['seen'].items():
        for address, expected in FILES.items():
            shown = expected if way in ['fetch', 'request'] else 'load' if expected == 'load' else 'error'
            require(answers[address] == shown, f'{at} {way}, {address}')
    require(set(seen['marks']) == {'own'} and seen['style'] == 'own', at + ' what ran and what shows is only of the own package')
    require(all(status != 200 or address.startswith(origin(HOSTILE) + '/') and '/com.example' not in address.split('?')[0]
                for address, status in found['requests']), at + ' the loader gave only files of the own package')
    longest = {length: answer[0] for length, answer in found['longest']['value'].items()}
    require(longest == {'8192': 404, '8193': 414, '1000000': 414}, at + ' a path that is too long is not looked up')
    require(found['ping'] == {'value': {'value': PONG}}, at + ' the Portal is still there')

    require(found['marked'] == ['mark.css', 'mark.js', 'mark.json', 'mark.svg'], at + ' the files of the host app were there')

    kept = report['keys']
    require(kept['seen'] == {'value': {'own': [True] * 7, 'mark': None}}, at + ' a key is only a name')
    of_an_app = [f'DIGEST-DIGEST.db{ending}' for ending in ['', '-shm', '-wal']]
    require(kept['before'] == of_an_app and kept['after'] == sorted(2 * of_an_app) and kept['marked'] == [],
            at + ' each app has its one database, and no key makes a file')
    require(kept['victim'] == {'value': {'value': {'value': 'kept'}}}, at + ' the other app keeps its entry')


def names(report, label):
    # After thirty texts with 4,096 names, and after those with one more and with all of them, there is a ping without any.
    answers = [[1001 + index, -32602] for index in range(30)] + [[1031, 'answered'], [1034, 'answered']]
    require(set(report['names']) == {'numbers', 'ordinary'}, label + ' S03 both kinds of names')
    for kind, portals in report['names'].items():
        (other, waited), own = portals['other']['value'], portals['own']['value']
        require((own['answers'], other) == (answers, 'answered'),
                f'{label} S03 4,096 {kind} in an object get an answer, 4,097 and 65,000 none, and another app its own')
        require(own['took'] < 2000 and own['dropped'] < 1000 and waited < 1000,
                f'{label} S03 {kind} in {own["took"]} and {own["dropped"]} ms, and the other in {waited} ms')
    # While V8 could not tell the numbers apart, they took twenty times as long.
    numbers, ordinary = (report['names'][kind]['own']['value']['took'] for kind in ['numbers', 'ordinary'])
    require(numbers < 5 * ordinary, f'{label} S03 numbers in {numbers} ms, and ordinary names in {ordinary}')


def ways_out(report, label):
    seen, reached = report['connections']['seen']['value'], report['connections']['reached']
    require(set(seen) == set(reached) == set(CLOSED) | set(UNNAMED), label + ' S05 every way was tried')
    for way, answer in CLOSED.items():
        require((seen[way], reached[way]) == (answer, False), f'{label} S05 {way} reaches no other machine')
    for way, expected in UNNAMED.items():
        require((seen[way], reached[way]) == expected, f'{label} S05 {way}, which SPEC does not name, does what the README says')
    require(report['deviceFeatures'] == DEVICE, label + ' S06 what the device gives')


def failures(report, label):
    seen = report['failures']
    outcomes = seen['outcomes']['value']
    for call, method in {'throws': 'storage.get', 'fails': 'storage.get', 'profile': 'profile.get'}.items():
        require(outcomes[call] == {'name': 'MoonpoolError', 'code': -32603, 'message': f'{method} failed inside the host'},
                f'{label} S07 {call}: the fixed answer')
    require(outcomes['close'] == {'value': {}} and outcomes['ping'] == {'value': PONG}, label + ' S07 the Portal goes on')
    require(len(seen['log']) == 7 and PRIVATE not in json.dumps(seen), label + ' S07 the page got no private text')
    require(report['logged'] == [f'E/Moonpool: java.lang.IllegalStateException: {PRIVATE} of a listener'],
            label + ' S07 only the failure of the host\'s own listener is in the log of the device')


def main():
    results = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    for run in ['first', 'repeat']:
        report = json.loads((results / f'security-{run}.json').read_text(encoding='utf-8'))
        bridge.build(report, run, 'S01')
        app(report, run, release=run == 'repeat')
        forged(report, run)
        names(report, run)
        files(report, run)
        ways_out(report, run)
        failures(report, run)
    print(f'{bridge.checks} T51 checks passed on Android {report["device"]["release"]} / WebView {report["device"]["webView"]}.')


if __name__ == '__main__':
    main()
