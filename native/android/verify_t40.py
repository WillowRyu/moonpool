"""Verify retained T40 bridge reports against the README criteria G01-G15.

Usage: python3 native/android/verify_t40.py [results-directory]
Reads bridge-first.json and bridge-repeat.json. Origins, sessions, answers and
digests are recomputed here from the sources and vectors, not taken from the
reports. Run `pnpm run build:native` first: G01 compares both packaged bundles.
"""
from pathlib import Path
import base64
import hashlib
import json
import re
import sys

from build_t40 import MODULES, packaged_digests, source_files

ROOT = Path(__file__).resolve().parent
APPS = ROOT / 'bridge-app/src/main/assets/moonpool-apps'
VECTORS = json.loads((ROOT / 'reference-app/src/main/assets/t36-vectors.json').read_text(encoding='utf-8'))
TEXTS = json.loads((ROOT.parents[1] / 'packages/protocol/test/fixtures/native-text-vectors.json')
                   .read_text(encoding='utf-8'))['text']
A, B, P, PAGE = (f'com.example.bridge.{name}' for name in ['a', 'b', 'p', 'page'])
CLOSED = 'moonpool:portal-closed'
UNBOUND = {'record': False, 'owner': False, 'profile': False}
BOUND = {'record': True, 'owner': True, 'profile': True}
PONG = {'pong': True}
ENDED = {'error': {'name': 'MoonpoolError', 'code': -32008}}
MALFORMED = next(json.loads(vector['outputs'][0]) for vector in VECTORS['a'] if vector['input'] == '{bad')
checks = 0


def require(condition, label):
    global checks
    if not condition:
        raise AssertionError(label)
    checks += 1


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def host(app_id):
    digest = hashlib.sha256(app_id.encode('ascii')).digest()
    return f"mp-{base64.b32encode(digest).decode('ascii').rstrip('=').lower()}.invalid"


def origin(app_id):
    return 'https://' + host(app_id)


def bootstrap(generation):
    """The first text of a document: its generation and nothing else (SPEC §9.1)."""
    return json.dumps({'documentGeneration': str(generation)}, separators=(',', ':'))


def session(app_id, locale='ko-KR', scheme='light'):
    """SPEC §5: what initialize gives an app under the bridge app's host configuration."""
    manifest = json.loads((APPS / app_id / 'moonpool.json').read_text(encoding='utf-8'))
    return {
        'protocolVersion': '0.2',
        'miniApp': {'id': app_id, 'version': manifest['version']},
        'host': {'name': 'Moonpool bridge', 'version': '0.4.0', 'platform': 'android'},
        'grantedScopes': [scope for scope in ['profile', 'storage'] if scope in manifest['permissions']],
        'environment': {'locale': locale, 'colorScheme': scheme},
    }


def frames(log, generation, label):
    """G04: the first text of a document is its generation; the rest are kernel frames of that generation."""
    require(log[0] == bootstrap(generation), f'{label} G04 the first text is generation {generation}')
    rest = [json.loads(text) for text in log[1:]]
    require(all(frame['jsonrpc'] == '2.0' and frame['documentGeneration'] == str(generation) for frame in rest),
            f'{label} G04 every later text is a frame of generation {generation}')
    return rest


def document(url, channel='object', api='object'):
    """How a freshly loaded document at app A's origin describes itself; the test script holds the channel."""
    return {'url': url, 'origin': origin(A), 'channel': channel, 'api': api, 'persisted': False}


def described(seen):
    return {name: seen[name] for name in document('')}


def portal(texts, answers, generation='1', admitted=1, failures=0, **providers):
    """
    All that is observed of a real Portal which had to drop no text. Without a generation it has ended. The load
    check leaves one diagnostic, and so does each failure. No provider is called unless `providers` counts it.
    """
    counts = {name: count for name, count in {'DELIVERED': texts, 'SENT': answers, 'ADMITTED': admitted}.items() if count}
    return {
        'phase': 'CONFIGURED' if generation else 'RETIRED',
        'isolate': generation and {'phase': 'configured', 'document': generation, 'port': True,
                                   'diagnostics': 1 + failures},
        'runtime': {'staleGuestTexts': 0, 'staleHostTexts': 0, 'receiveEvaluations': texts, 'hostTexts': answers,
                    'providerCalls': 0, 'staleProviderCalls': 0, 'failedProviderCalls': 0, 'staleProviderAnswers': 0,
                    **providers},
        'channel': counts,
    }


def observed(seen):
    return {name: value for name, value in seen.items() if name != 'runtimeId'}


def accounted(seen, label):
    """Which texts a replacement catches on the way depends on timing. All of them are accounted for."""
    channel, runtime = seen['channel'], seen['runtime']
    require(channel['DELIVERED'] == runtime['receiveEvaluations'] + runtime['staleGuestTexts'],
            label + ': every guest text was evaluated or dropped as stale')
    require(runtime['receiveEvaluations'] == runtime['hostTexts'] + runtime['staleHostTexts'],
            label + ': every evaluated text had its answer, which passed the runtime or was dropped as stale')
    require(channel['SENT'] + channel.get('STALE', 0) == runtime['hostTexts'],
            label + ': every such answer was sent or dropped as stale')


def build(report, label, case='G01'):
    at = f'{label} {case}'
    require(report.get('complete') is True and 'error' not in report, at + ' every stage completed')
    meta = report['buildMetadata']
    require(report['installedApkSha256'] == meta['apkSha256'], at + ' the installed APK is the build')
    require(set(meta['sources']) == {str(path.relative_to(ROOT)) for path in source_files()},
            at + ' every source is recorded')
    for name, digest in meta['sources'].items():
        require(sha256((ROOT / name).read_bytes()) == digest, f'{at} source {name}')
    require(meta['packaged'] == packaged_digests(),
            at + ' the APK packages both bundles, both adapters and every fixture byte for byte')
    require(list(meta['libraryAssets']) == ['assets/PublicSuffixDatabase.list'],
            at + ' the only other asset is the one OkHttp packages')
    require(set(meta['lint']) == set(MODULES), at + ' every module under test linted')
    for module, counts in meta['lint'].items():
        require(counts.get('Error', 0) == 0 and counts.get('Fatal', 0) == 0, f'{at} lint {module}')
    require(report['features'] == {name: True for name in [
        'WEB_MESSAGE_LISTENER', 'DOCUMENT_START_SCRIPT', 'MULTI_PROFILE', 'CREATE_WEB_MESSAGE_CHANNEL',
        'WEB_MESSAGE_ARRAY_BUFFER']}, at + ' WebView features')
    require(report['avd'] == 'Moonpool_C10_Retirement_API37' and report['device'] == {
        'release': '17', 'sdk': 37, 'model': 'sdk_gphone16k_arm64', 'webView': '145.0.7632.218',
    }, at + ' the owned AVD in the claimed configuration')


def refusals(report, label):
    expected = {
        'no WEB_MESSAGE_LISTENER': 'BRIDGE_UNSUPPORTED', 'no DOCUMENT_START_SCRIPT': 'BRIDGE_UNSUPPORTED',
        'legacy': 'PROTOCOL_UNSUPPORTED', 'unversioned': 'PROTOCOL_UNSUPPORTED',
        'unusable': 'MANIFEST_INVALID',
    }
    seen = report['refusals'] | {'closedEngine': report['runtimeLoss']['closedEngine']}
    require(seen.pop('runtimesLeft') == 0, label + ' G02 a refused preparation leaves no runtime behind')
    lost = {'record': True, 'owner': True, 'profile': False}
    require(seen.pop('lost') == {'outcomes': ['STORE_MISSING'], 'asPromised': [True], 'before': lost, 'after': lost},
            label + ' G02 a store that is gone is neither used nor made again')
    for name, refusal in (expected | {'closedEngine': 'HOST_RUNTIME_FAILED'}).items():
        require(seen.pop(name) == {'outcomes': [refusal], 'asPromised': [True], 'before': UNBOUND, 'after': UNBOUND},
                f'{label} G02 {name}: {refusal} once, later on the UI thread, and nothing bound')
    require(seen == {}, label + ' G02 every refusal checked')
    require(report['runtimeLoss']['preparedBefore']
            == {'outcome': 'HOST_RUNTIME_FAILED', 'url': None, 'before': BOUND, 'after': BOUND},
            label + ' G02 a Portal whose runtime has ended is not opened')
    require(report['runtimeLoss']['waiting'] == {'outcomes': ['HOST_RUNTIME_FAILED'], 'asPromised': [True]},
            label + ' G02 a runtime that ends while the store is being emptied is reported, and nothing after it')


def surfaces(report, label):
    nothing = {'channel': 'undefined', 'api': 'undefined', 'hook': 'undefined'}
    strangers = report['strangers']
    require(strangers['initial'] == {'url': 'about:blank', 'origin': 'null'} | nothing,
            label + ' G03 the initial empty document has neither the channel nor the API')
    require(strangers['foreign'] == {'url': 'https://other.example/', 'origin': 'https://other.example'} | nothing,
            label + ' G03 a foreign main document has neither the channel nor the API')
    require(strangers['calls'] == ['admit 1', 'admit 2'] and strangers['back'] == [bootstrap(2)]
            and strangers['counts'] == {'ADMITTED': 2, 'SENT': 1},
            label + ' G03 back in the package a new document is admitted')

    ordinary = report['page']
    page, control = ordinary['page'], ordinary['control']
    require(ordinary['phaseBefore'] == 'CONFIGURED', label + ' G03 the runtime was configured before a WebView existed')
    require(page['atStart'] == {'readyState': 'loading', 'api': 'object', 'members': ['connect'],
                                'channel': 'undefined', 'bundle': 'undefined'},
            label + ' G03 the first page script finds the API only')
    require(ordinary['added'] == ['moonpool'] and ordinary['missing'] == [] and ordinary['globals'] > 500,
            label + ' G03 the bridge adds one global to the page')
    require(control['atStart'] == {'readyState': 'loading', 'api': 'undefined', 'members': [],
                                   'channel': 'undefined', 'bundle': 'undefined'} and control['error'] == 'TypeError',
            label + ' G03 the same page without a bridge has no API')
    require(page.get('value') == {'session': session(PAGE), 'ping': PONG, 'collected': True, 'later': PONG},
            label + ' G04 the page connected, initialized, pinged, and pinged again after a garbage collection')
    require(observed(ordinary['observed']) == portal(3, 3),
            label + ' G04 one document, three requests and three answers')


def samples():
    units = [chr(unit) for unit in range(0x10000)]
    messages = [f'message {index}' for index in range(1000)]
    texts = [''.join(units), 'x'.join(units), '0123456789abcdef' * (1 << 18), '\n'.join(messages)]
    return {'count': 3 + len(messages),
            'digests': [sha256(text.encode('utf-16-le', 'surrogatepass')) for text in texts]}


def exactness(report, label):
    expected = samples()
    require(report['exact']['fromPage'] == expected, label + ' G05 every code unit, 4 MiB and 1,000 texts from the page')
    require(report['exact']['fromHost'] == expected, label + ' G05 every code unit, 4 MiB and 1,000 texts from the host')
    outputs = [text for vector in VECTORS['a'] for text in vector['outputs']]
    # SPEC §4.8 and §4.2: malformed text is answered. A text without an id, or with a member twice, is not.
    malformed = [json.dumps(MALFORMED, separators=(',', ':'))] * sum(vector['kind'] == 'malformed' for vector in TEXTS)
    last = '{"jsonrpc":"2.0","id":93,"result":{"pong":true},"documentGeneration":"1"}'
    answers = outputs + malformed + [last]
    require(len(malformed) == 2 and report['vectors']['log'] == [bootstrap(1)] + answers,
            label + ' G05 exact answers to the T36 and T34 vectors, and none to the requests with two ids')
    every = portal(len(VECTORS['a']) + len(TEXTS) + 3, len(answers))
    require(observed(report['vectors']['observed']) == every, label + ' G05 every text reached the kernel')
    order = report['order']['value']
    require(order['settled'] == list(range(500)) and order['answered'] == list(range(2, 503)),
            label + ' G05 500 calls answered in order, and then one request of 4 MiB')


def sender(report, label):
    section = report['sender']
    require(section['fromPage']['texts'] == ['probe'] and section['fromPage']['counts']
            == {'ADMITTED': 1, 'NOT_PLAIN_TEXT': 2, 'DELIVERED': 1},
            label + ' G06 a buffer and a port that the page sent were dropped, its text was not')
    app, other = host(A), host(B)
    origins = [f'https://{other}', f'http://{app}', f'https://{app}:8443', f'https://{app}.', f'https://{app}/',
               f'https://sub.{app}', 'null', '']
    reasons = {'webView': 'OTHER_WEB_VIEW', 'frame': 'SUBFRAME', 'type': 'NOT_PLAIN_TEXT', 'port': 'NOT_PLAIN_TEXT'}
    reasons |= {f'origin {value}': 'OTHER_ORIGIN' for value in origins}
    accepted = {'text': {'counted': ['DELIVERED'], 'texts': 1, 'calls': []},
                'start': {'counted': ['ADMITTED'], 'texts': 0, 'calls': ['admit 2']}}
    dropped = lambda reason: {'counted': [reason], 'texts': 0, 'calls': []}
    for kind, control in accepted.items():
        cases = dict(section[kind])
        require(cases.pop('unchanged') == control, f'{label} G06 {kind}: accepted when nothing is changed')
        require(set(cases) == set(reasons), f'{label} G06 {kind}: every detail tried')
        for name, seen in cases.items():
            require(seen == dropped(reasons[name]), f'{label} G06 {kind}: another {name} is dropped as {reasons[name]}')
    require(section['strangersText'] == dropped('UNKNOWN_SENDER'),
            label + " G06 G11 another Portal's reply object is unknown")
    for kind in accepted:
        require(section['replaced'][kind] == dropped('UNKNOWN_SENDER'), f'{label} G06 G08 {kind} of a replaced document')
        require(section['ended'][kind] == dropped('PORTAL_ENDED'), f'{label} G06 G13 {kind} after the end of the Portal')


def subframes(report, label):
    section = report['frames']
    seen = section['frames']
    require(list(seen) == ['initial', 'child', 'srcdoc', 'blank', 'sandboxed'], label + ' G07 every kind of frame')
    for kind, url in {'child': origin(A) + '/child.html', 'srcdoc': 'about:srcdoc', 'blank': 'about:blank'}.items():
        require(seen[kind] == {'url': url, 'channel': 'object', 'onWindow': 'undefined', 'api': 'undefined'},
                f'{label} G07 {kind}: a channel object that the adapter took off the window, and no API')
    require(seen['initial'] == {'url': 'about:blank', 'channel': 'undefined', 'onWindow': 'undefined', 'api': 'undefined'}
            and seen['sandboxed'] == {'channel': 'undefined', 'hook': 'undefined', 'api': 'undefined'},
            label + ' G07 an initial empty document and a sandboxed frame have no channel')
    require(section['texts'] == ['from the main frame'] and section['calls'] == ['admit 1']
            and section['counts'] == {'ADMITTED': 1, 'SUBFRAME': 6, 'DELIVERED': 1},
            label + ' G07 both texts of each subframe channel were dropped, the main frame still delivers')
    require(section['logs'] == {'initial': [], 'child': [], 'srcdoc': [], 'blank': []},
            label + ' G07 no subframe got a reply')


def documents(report, label):
    section = report['documents']
    base = origin(A) + '/'
    visits = {'entry': 'index.html', 'reload': 'index.html', 'link': 'second.html', 'replace': 'index.html?replaced',
              'form': 'form.html?q=1', 'back': 'index.html?replaced'}
    require([seen['how'] for seen in section['documents']] == list(visits), label + ' G08 every kind of replacement')
    for number, seen in enumerate(section['documents'], 1):
        at = f"{label} G08 {seen['how']}"
        require(described(seen) == document(base + visits[seen['how']]), at + ': a new document')
        malformed, first, second = frames(seen['log'], number, at)
        require(malformed == MALFORMED | {'documentGeneration': str(number)},
                at + ': malformed text is answered in its generation')
        require(first['id'] == 1 and first['error']['code'] == -32005 and second['id'] == 2
                and seen['opening'] == {'value': {'first': -32005, 'session': session(A)}},
                at + ": uninitialized, id 1 is free, and then the Portal's own session")
    before, after = section['before'], section['after']
    last = str(len(visits))
    for when, seen in [('before', before), ('after', after)]:
        require((seen['phase'], seen['isolate'], seen['channel']['ADMITTED']) ==
                ('CONFIGURED', portal(0, 0, last)['isolate'], len(visits)),
                f'{label} G08 {when}: one admission per document')
        accounted(seen, f'{label} G08 {when}')
    stale = before['runtime']['staleGuestTexts'] + before['runtime']['staleHostTexts'] + before['channel'].get('STALE', 0)
    require(stale > 0, label + ' G08 documents left while the host still had their calls')
    require(section['kept'] == {'value': {'moved': PONG, 'rewritten': PONG, 'title': 'Rewritten',
                                          'url': base + 'pushed.html#part', 'same': True}}
            and section['generations'] == [last] * 6,
            label + ' G08 pushState, a fragment and document.open keep the generation, the client and a pending call')
    # Exactly those two calls, in the same runtime.
    two = {'DELIVERED', 'SENT', 'receiveEvaluations', 'hostTexts'}
    require(after == before | {part: {name: count + 2 * (name in two) for name, count in before[part].items()}
                               for part in ['channel', 'runtime']}, label + ' G08 and nothing else happens meanwhile')


def unpackaged(report, label):
    section = report['unpackaged']
    policy = {'value': ['connect-src', 'frame-src', 'worker-src']}
    calls = ['admit 1']
    for number, url in enumerate(['blob:', 'about:blank'], 2):
        seen = section[url]
        calls.append('end')
        require(re.fullmatch(re.escape(f'blob:{origin(A)}/') + '[0-9a-f-]{36}' if url == 'blob:' else url, seen['url'])
                and seen['webViewUrl'] == seen['url'] and described(seen) == document(seen['url']),
                f"{label} G09 {url}: a main document with the app's origin, the channel and the API, but another URL")
        require(seen['log'] == [] and seen['connecting'] == 'pending' and seen['calls'] == calls,
                f'{label} G09 {url}: no generation, and the previous one has ended')
        calls.append(f'admit {number}')
        require(seen['next'] == [bootstrap(number)], f'{label} G09 {url}: the next package document is admitted')
        require(seen['policy'] == policy, f"{label} G09 {url}: still under the package's policy")
    require(section['texts'] == [] and section['counts'] == {'ADMITTED': 4, 'UNPACKAGED_DOCUMENT': 2, 'UNKNOWN_SENDER': 2},
            label + ' G09 their texts reached nobody')
    # Recorded as it is: the bridge admits this document, and the guards of T44 have to decide about it.
    made = section['javascript:']
    require(described(made) == document(origin(A) + '/index.html') and made['title'] == 'Made by script'
            and made['log'] == [bootstrap(4)] and made['calls'] == calls + ['admit 4'],
            label + ' G09 a javascript: document has the package URL and the next generation')
    require(made['policy'] == policy, label + " G09 a javascript: document is still under the package's policy")
    require(report['pending'] == {'counted': ['UNPACKAGED_DOCUMENT'], 'texts': 0, 'calls': ['end'],
                                  'webViewUrl': origin(A) + '/index.html'},
            label + ' G09 a load that has not been committed does not count, although the WebView gives its URL')
    # The same with the real kernel, which the previous document left calls with.
    section = report['outside']
    require(section['before'] == section['after'] == {'value': session(A)},
            label + ' G09 a session before and a new one after')
    for when, generation, channel in [('outside', None, {'ADMITTED': 1, 'UNPACKAGED_DOCUMENT': 1}),
                                      ('back', '2', {'ADMITTED': 2, 'UNPACKAGED_DOCUMENT': 1})]:
        seen = section[when]
        configured = portal(0, 0)['isolate'] | {'document': generation}
        require((seen['phase'], seen['isolate']) == ('CONFIGURED', configured)
                and {name: seen['channel'][name] for name in channel} == channel,
                f'{label} G09 {when}: the kernel has {generation and "the new" or "no"} document')
        accounted(seen, f'{label} G09 {when}')


def late(report, label):
    section = report['late']
    require(section['log'] == [bootstrap(1), 'in time'] and section['calls'] == ['admit 1', 'admit 2'],
            label + ' G10 the replaced document received nothing more')
    require(section['counts'] == {'ADMITTED': 2, 'SENT': 1, 'STALE': 2}, label + ' G10 its later texts were dropped')


def several(report, label):
    section = report['several']
    require(len({seen['observed']['runtimeId'] for seen in section.values()}) == 3, label + ' G11 one runtime per Portal')
    for name, app in {'A1': A, 'A2': A, 'B1': B}.items():
        seen = section[name]
        require(seen['session'] == {'value': session(app)}, f'{label} G11 {name}: its own session')
        if name == 'A1':
            require(seen['destroyed'] is True and observed(seen['observed']) == portal(2, 2, None),
                    f'{label} G11 G13 {name}: closed, and its runtime with it')
            continue
        require(seen['afterA1'] == {'value': PONG} and seen['destroyed'] is False
                and observed(seen['observed']) == portal(3, 3), f'{label} G11 {name}: still answered')
        answers = frames(seen['log'], 1, f'{label} G11 {name}')
        require([answer['id'] for answer in answers] == [1, 2, 3], f'{label} G12 {name}: its own answers and no control')


def closed(report, label):
    section = report['closed']
    require(section['before'] == 'pending' and section['pending'] == ENDED and section['later'] == ENDED,
            label + ' G12 the pending call and a later one end with -32008')
    require(section['log'] == [bootstrap(1), 'in time', CLOSED],
            label + ' G12 the control comes after every earlier text and is the last')
    require(section['texts'] == 1 and section['calls'] == ['admit 1', 'retire']
            and section['counts'] == {'ADMITTED': 1, 'DELIVERED': 1, 'SENT': 1, 'STALE': 1},
            label + ' G12 nothing passes in either direction afterwards')
    index = origin(A) + '/index.html'
    require(section['next'] == document(index, 'undefined', 'undefined') | {'log': []},
            label + ' G12 a later document has neither the channel nor the API')
    require(section['withChannel'] == document(index, 'object', 'undefined') | {'log': []},
            label + ' G12 the start script is gone too')


def ending(report, label):
    section = report['ending']
    live = {'active': True, 'attached': True, 'destroyed': False}
    inactive = {'active': False, 'attached': True, 'destroyed': False}
    gone = {'active': False, 'attached': False, 'destroyed': True}
    both = {'alone': gone, 'first': inactive, 'second': inactive, 'bystander': live}
    require(section['endings'] == [
        {'bridge': 'alone', 'portals': {'alone': inactive}},
        {'bridge': 'first', 'portals': both},
        {'bridge': 'second', 'portals': both},
        {'told': 'first', 'refusal': 'POLICY_LOST', 'portals': both},
        {'told': 'second', 'refusal': 'POLICY_LOST', 'portals': both | {'first': gone}},
        {'bridge': 'bystander', 'portals': {'alone': gone, 'first': gone, 'second': gone, 'bystander': inactive}},
    ], label + ' G13 every Portal inactive first, then the bridges, then the WebViews')
    require(section['alone'] == {'alone': gone} and section['refused'] == 'POLICY_LOST'
            and section['afterRefusal'] == {'alone': gone, 'first': gone, 'second': gone, 'bystander': live},
            label + ' G13 a failing bridge does not stop the cleanup')
    require(section['bystander'] == 'still here', label + ' G13 a Portal of another store is untouched')
    require(section['uninstalled'] == {'refusal': 'BRIDGE_UNSUPPORTED', 'url': None, 'calls': ['retire']},
            label + ' G13 without its bridge a Portal loads nothing')
    section = report['leftovers']
    require(section['refusal'] == 'POLICY_LOST' and section['failure'] == 'IllegalStateException',
            label + ' G13 one Portal was refused, and opening one in a destroyed WebView failed')
    for name, admitted in {'unopened': 0, 'failed': 0, 'refused': 0, 'retired': 1}.items():
        require(observed(section[name]) == portal(0, 0, None, admitted),
                f'{label} G13 the runtime ends with a Portal: {name}')


def runtime_loss(report, label):
    section = report['runtimeLoss']
    require(section['endings'] == [{'app': P, 'refusal': 'POLICY_LOST'}, {'app': A, 'refusal': 'HOST_RUNTIME_FAILED'},
                                   {'app': B, 'refusal': 'HOST_RUNTIME_FAILED'}],
            label + ' G14 the host hears of each Portal once')
    for name in ['a', 'b']:
        require(section[name] == {'retiredBy': 'HOST_RUNTIME_FAILED', 'attached': False, 'destroyed': True},
                f'{label} G14 Portal {name} ended with its runtime')
    require(section['survivor'] == {'value': session(B)}, label + ' G14 B still answers after the runtime of A has ended')
    require(report['hostEnded'] == {'log': [], 'texts': 0, 'counts': {'ADMITTED': 1, 'HOST_ENDED': 1, 'UNKNOWN_SENDER': 1}},
            label + ' G14 a document that starts after its host side has ended gets no generation')


def notifications(report, label):
    environment = 'portal.environmentChanged'
    expected = [['portal.lifecycle', {'state': 'resumed'}], [environment, {'colorScheme': 'light'}],
                [environment, {'locale': 'en-GB', 'colorScheme': 'light'}]]
    # en-US was reported before there was a document, dark before the first two initialized, and the rest to them.
    known = {'first': ('en-US', 'dark'), 'second': ('en-GB', 'dark'), 'third': ('en-GB', 'light')}
    for number, name in enumerate(known, 1):
        seen = report['notifications'][name]
        require(seen['early'] == [bootstrap(number)], f'{label} G15 {name}: none before it initialized')
        require(seen['session'] == {'value': session(B, *known[name])},
                f'{label} G15 {name}: the handshake has every change until then')
        require(seen['notes'] == expected, f'{label} G15 {name}: exactly the later ones')
        answer, *notes = frames(seen['log'], number, f'{label} G15 {name}')
        require(answer['result'] == seen['session']['value']
                and [[note['method'], note['params']] for note in notes] == expected
                and not any('id' in note for note in notes), f'{label} G15 {name}: notifications without an id')


def verify(report, label):
    for check in [build, refusals, surfaces, exactness, sender, subframes, documents, unpackaged, late, several,
                  closed, ending, runtime_loss, notifications]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'bridge-{run}.json').read_text(encoding='utf-8'))
               for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    require(first['device'] == repeat['device'] and first['avd'] == repeat['avd'], 'both runs used the same device')
    print(f"{checks} T40 checks passed on Android {first['device']['release']} / WebView {first['device']['webView']}.")


if __name__ == '__main__':
    main()
