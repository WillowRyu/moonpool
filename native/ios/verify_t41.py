"""Verify retained T41 bridge reports against the README criteria IG01-IG18.

Usage: python3 native/ios/verify_t41.py [results-directory]
Reads bridge-first.json and bridge-repeat.json. Origins, sessions, answers and
digests are recomputed here from the sources and vectors, not taken from the
reports. Run `pnpm run build:native` first: IG01 compares both packaged bundles.
"""
from pathlib import Path
import hashlib
import json
import re
import sys

from build_t41 import CONFIGURATIONS, FIXTURES, LIBRARY_FILES, PACKAGES, ROOT, source_files
from simulator import evidence

VECTORS = json.loads(FIXTURES['t36-vectors.json'].read_text(encoding='utf-8'))
TEXTS = json.loads(FIXTURES['native-text-vectors.json'].read_text(encoding='utf-8'))['text']
A, B, P, PAGE = (f'com.example.bridge.{name}' for name in ['a', 'b', 'p', 'page'])
KEY = re.compile(r'[0-9A-F]{8}-[0-9A-F]{4}-4[0-9A-F]{3}-[89AB][0-9A-F]{3}-[0-9A-F]{12}')
UNBOUND = {'record': False, 'store': False}
PONG = {'pong': True}
ENDED = {'error': {'name': 'MoonpoolError', 'code': -32008}}
REFUSED = {'refused': 'Error: closed'}
NO_HANDLER = 'InvalidAccessError: The object does not support the operation or argument.'
MALFORMED = next(json.loads(vector['outputs'][0]) for vector in VECTORS['a'] if vector['input'] == '{bad')
# What a runtime counts. No mini app of T41 calls a provider.
COUNTERS = dict.fromkeys(['staleGuestTexts', 'guestTextsWithoutRoom', 'tooLongGuestTexts', 'staleHostTexts', 'receiveEvaluations',
                          'hostTexts', 'providerCalls', 'staleProviderCalls', 'failedProviderCalls', 'staleProviderAnswers'], 0)
checks = 0
owners = {}


def require(condition, label):
    global checks
    if not condition:
        raise AssertionError(label)
    checks += 1


def sha256(text):
    """Over the UTF-16LE code units, as the app computes it."""
    return hashlib.sha256(text.encode('utf-16-le', 'surrogatepass')).hexdigest()


def origin(app_id):
    return f'moonpool://{app_id}'


INDEX = origin(A) + '/index.html'
BLOB = re.compile(re.escape(f'blob:{origin(A)}/') + '[0-9a-f-]{36}')


def session(app_id, locale='ko-KR', scheme='light'):
    """SPEC §5: what initialize gives an app under the bridge app's host configuration."""
    manifest = json.loads((PACKAGES / app_id / 'moonpool.json').read_text(encoding='utf-8'))
    return {
        'protocolVersion': '0.2',
        'miniApp': {'id': app_id, 'version': manifest['version']},
        'host': {'name': 'Moonpool "bridge" \\ 🌊', 'version': '0.4.0', 'platform': 'ios'},
        'grantedScopes': [scope for scope in ['profile', 'storage'] if scope in manifest['permissions']],
        'environment': {'locale': locale, 'colorScheme': scheme},
    }


def frames(log, generation, label):
    """IG04: every host text is a kernel frame of the document's generation."""
    rest = [json.loads(text) for text in log]
    require(all(frame['jsonrpc'] == '2.0' and frame['documentGeneration'] == str(generation) for frame in rest),
            f'{label} IG04 every text is a frame of generation {generation}')
    return rest


def owned(key, generation, label):
    """IG04: a key belongs to one generation of one stage. A document may describe itself twice."""
    owner = (*label.split()[:2], generation)
    require(KEY.fullmatch(key) and owners.setdefault(key, owner) == owner, f'{label} IG04 its key is its own')


def page(seen, generations, label, url=INDEX, refused=(), origin=None, api='object', persisted=False):
    """
    A main document as it describes itself: one start text for each generation, each answered with a new key. The host's
    message handler is not in the world of the page (ADR 0058).
    """
    seen = dict(seen)
    starts = seen.pop('starts')
    require([start[0] for start in starts] == [str(generation) for generation in generations]
            and all(len(start) == 2 for start in starts),
            f'{label} IG04 its start was answered with exactly a generation and a key: {generations}')
    for generation, key in starts:
        owned(key, generation, label)
    require(seen == {'url': url, 'origin': origin or '/'.join(url.split('/')[:3]), 'handler': 'undefined', 'api': api,
                     'persisted': persisted, 'refused': list(refused)}, label + ': the document itself')


def counted(counts, label, **expected):
    """A document asks once when it starts and once after each answer, which may hold several texts."""
    counts = dict(counts)
    asked = counts.pop('ASKED', 0)
    require(counts == expected, label + ': what became of every message')
    require(('SENT' in counts) <= asked <= expected.get('ADMITTED', 0) + counts.get('SENT', 0), label + ': never two open requests')


def serves(seen, label, generation, failures=0):
    """
    What a configured runtime and its kernel say themselves: the current document, or none. The load check
    leaves one diagnostic, and so does each failure of a provider.
    """
    require((seen['phase'], seen['context']) == (
        'CONFIGURED', {'phase': 'configured', 'document': generation, 'sink': True, 'diagnostics': 1 + failures}),
        f'{label}: the kernel serves {f"document {generation}" if generation else "no document"}')


def kernel(seen, label, texts, answers, generation='1', failures=0, providers={}, **channel):
    """All that is observed of a real Portal which had to drop no text. Without a generation it has ended."""
    if generation:
        serves(seen, label, generation, failures)
    else:
        require((seen['phase'], seen['context']) == ('RETIRED', None), label + ': the kernel has ended')
    require(seen['runtime'] == COUNTERS | {'receiveEvaluations': texts, 'hostTexts': answers, **providers},
            label + ': every text reached the kernel, every answer left it, and what became of each provider call')
    counted(seen['channel'], label, **{name: count for name, count in
                                       {'DELIVERED': texts, 'SENT': answers, **channel}.items() if count})


def accounted(seen, label):
    """Which texts a replacement catches on the way depends on timing. All of them are accounted for."""
    channel, runtime = seen['channel'], seen['runtime']
    require(channel['DELIVERED'] == runtime['receiveEvaluations'] + runtime['staleGuestTexts'],
            label + ': every guest text was evaluated or dropped as stale')
    require(runtime['receiveEvaluations'] == runtime['hostTexts'] + runtime['staleHostTexts'],
            label + ': every evaluated text had its answer, which passed the runtime or was dropped as stale')
    require(channel['SENT'] + channel.get('STALE', 0) == runtime['hostTexts'],
            label + ': every such answer was sent or dropped as stale')


def build(report, label, case='IG01'):
    for name, passed in evidence(report, LIBRARY_FILES | FIXTURES, source_files(), CONFIGURATIONS[label]).items():
        require(passed, f'{label} {case} {name}')


def both_builds(first, repeat):
    """The first run takes the debug build, and the repeat run the release build of the same files."""
    debug, release = first['buildMetadata'], repeat['buildMetadata']
    require(all(debug[name] == release[name] for name in ['sources', 'packaged', 'toolchain']), 'both builds have the same files')
    require(debug['executableSha256'] != release['executableSha256'], 'the release build is another one')


def refusals(report, label):
    seen = report['refusals'] | {'closedEngine': report['runtimeLoss']['closedEngine']}
    for name, refusal in {'legacy': 'protocolUnsupported', 'unversioned': 'protocolUnsupported',
                          'unusable': 'manifestInvalid', 'closedEngine': 'hostRuntimeFailed'}.items():
        require(seen.pop(name) == {'outcome': refusal, 'handlers': 0, 'before': UNBOUND, 'after': UNBOUND},
                f'{label} IG02 {name}: {refusal}, and nothing bound')
    require(seen == {}, label + ' IG02 every refusal checked')


def surfaces(report, label):
    section = report['strangers']
    nothing = {'handler': 'undefined', 'api': 'undefined'}
    require(section['initial'] == {'url': 'about:blank', 'origin': 'null', 'relay': False} | nothing,
            label + ' IG03 the initial empty document has no API and no way to the host')
    counted(section['countsAfterInitial'], label + ' IG03 nothing came from it', ADMITTED=1)
    require(section['foreign'] == {'url': 'https://other.example/', 'origin': 'https://other.example', 'relay': True,
                                   'answers': [[2, None, 'not admitted'], [1, None, REFUSED['refused']]]} | nothing,
            label + ' IG03 a foreign main document has no API, and what it sends is refused')
    require(section['past the relay'] == REFUSED['refused'], label + ' IG03 the host refuses it as well')
    require(section['generation'] == 'none' and section['calls'] == ['admit 1', 'end', 'admit 2'],
            label + ' IG03 IG09 the foreign document ended the previous generation and got none')
    page(section['back'], [2], label + ' IG03 IG09 back in the package a new document is admitted')
    counted(section['counts'], label + ' IG03 two messages of a stranger', ADMITTED=2, OTHER_ORIGIN=2, STALE=1)

    section = report['page']
    require(section['created'] == [report['run'] == 'first', False],
            label + ' IG01 the first run made the store of this app, and nothing made it again')
    require(section['phaseAtFirstRequest'] == 'CONFIGURED', label + ' IG03 the runtime was ready at the first guest request')
    require(section['page']['atStart'] == {'readyState': 'loading', 'api': 'object', 'members': ['connect'],
                                           'handler': 'undefined', 'bundle': 'undefined'},
            label + ' IG03 the first page script finds the API, and not the bundle')
    require(section['added'] == ['moonpool'] and section['missing'] == [] and section['globals'] > 500,
            label + ' IG03 the bridge adds one global to the page')
    require(section['control'] == {'atStart': {'readyState': 'loading', 'api': 'undefined', 'members': [],
                                               'handler': 'undefined', 'bundle': 'undefined'}, 'error': 'TypeError'},
            label + ' IG03 the same page without a bridge has no API')
    require(section['page'].get('value') == {'session': session(PAGE), 'ping': PONG, 'collected': True, 'later': PONG},
            label + ' IG04 the page connected, initialized, pinged, and pinged again after a garbage collection')
    kernel(section['observed'], label + ' IG04 one document, three requests and three answers', 3, 3, ADMITTED=1)
    require(report['named'] == {'value': {'session': session(A), 'ping': PONG}},
            label + ' IG03 a page with its own classes under the names of what the adapter uses keeps its client')


def exactness(report, label):
    def digests(units):
        messages = '\n'.join(f'message {index}' for index in range(1000))
        return [sha256(text) for text in [''.join(units), 'x'.join(units), '0123456789abcdef' * (1 << 18), messages]]
    units = [chr(unit) for unit in range(0x10000)]
    scalars = [chr(scalar) for scalar in range(0x110000) if not 0xd800 <= scalar < 0xe000]
    require(report['exact']['fromPage'] == {'count': 1003, 'digests': digests(units), 'answers': ['undefined'], 'from': ['1']},
            label + ' IG05 every code unit, 4 MiB and 1,000 texts from the page, none of them answered with anything')
    require(report['exact']['fromHost'] == {'count': 1003, 'digests': digests(scalars)},
            label + ' IG05 every scalar, 4 MiB and 1,000 texts from the host')

    outputs = [text.replace('"platform":"android"', '"platform":"ios"') for vector in VECTORS['a'] for text in vector['outputs']]
    # SPEC §4.8 and §4.2: malformed text is answered. A text without an id, or with a member twice, is not.
    # Two names that differ only in an unpaired surrogate are no member twice, but no params of a ping.
    malformed = [json.dumps(MALFORMED, separators=(',', ':'))] * sum(vector['kind'] == 'malformed' for vector in TEXTS)
    pings = ['"id":92,"error":{"code":-32602,"message":"params contains unsupported fields"}', '"id":93,"result":{"pong":true}']
    answers = outputs + malformed + ['{"jsonrpc":"2.0",%s,"documentGeneration":"1"}' % ping for ping in pings]
    require(len(malformed) == 2 and report['vectors']['log'] == answers,
            label + ' IG05 exact answers to the T36 and T34 vectors and the two pings, and none to those with two ids')
    kernel(report['vectors']['observed'], label + ' IG05', len(VECTORS['a']) + len(TEXTS) + 4, len(answers), ADMITTED=1)
    require(report['order'] == {'value': {'settled': [[index, -32001 if index % 5 else {'pong': True}] for index in range(500)],
                                          'answered': list(range(1, 503))}},
            label + ' IG05 500 calls answered in order, and then one request of 4,194,304 characters')


def admission(seen, label):
    """The generation and the key that answered one start text."""
    answer = next(iter(seen['answers']), None)
    require(isinstance(answer, list) and len(answer) == 2, f'{label}: the start text brought a generation and a key, not {answer}')
    owned(answer[1], answer[0], label)
    return answer


def sender(report, label):
    section = report['sender']
    require(section['fromPage'] == {}, label + ' IG06 what the page sends that is no text gets no answer')
    counted(section['countsFromPage'], label + ' IG06 and does not reach the host app', ADMITTED=1, DELIVERED=1)
    dropped = lambda reason: {'counted': [reason], 'answers': ['closed'], 'texts': [], 'calls': []}
    reasons = {'other WebView': 'OTHER_WEB_VIEW', 'no WebView': 'OTHER_WEB_VIEW', 'port': 'OTHER_ORIGIN', 'frame': 'SUBFRAME'}
    reasons |= {f'scheme {value}': 'OTHER_ORIGIN' for value in ['https', 'upper', 'none']}
    reasons |= {f'host {value}': 'OTHER_ORIGIN' for value in ['other', 'sub', 'parent', 'dot', 'upper', 'none']}
    reasons |= dict.fromkeys(['number', 'null', 'list', 'object'], 'NOT_PLAIN_TEXT')
    key = admission(section['start']['unchanged'], label + ' IG06')[1]
    accepted = {
        'text': {'counted': ['DELIVERED'], 'answers': ['nothing'], 'texts': ['probe from 1'], 'calls': []},
        'request': {'counted': ['ASKED'], 'answers': [], 'texts': [], 'calls': []},
        'start': {'counted': ['ADMITTED'], 'answers': [['2', key]], 'texts': [], 'calls': ['admit 2']},
    }
    for kind, control in accepted.items():
        cases = dict(section[kind])
        require(cases.pop('unchanged') == control, f'{label} IG06 {kind}: accepted when nothing is changed')
        require(set(cases) == set(reasons), f'{label} IG06 {kind}: every detail tried')
        for name, seen in cases.items():
            require(seen == dropped(reasons[name]), f'{label} IG06 {kind}: {name} is dropped as {reasons[name]}')
    require(section['strangers'] == dict.fromkeys(
        ['text', 'request', 'text of the twin', 'request of the twin', 'no key', 'part of the key'], dropped('UNKNOWN_SENDER')),
            label + " IG06 IG11 the keys of two other Portals, none and a part of the key open nothing")
    require(section['lengths'] == [{'counted': [kind], 'answers': [answer], 'calls': []}
                                   for kind, answer in [('DELIVERED', 'nothing'), ('TOO_LONG', 'closed')]],
            label + ' IG06 a text of 4,194,304 units reaches the host, and one more unit does not')
    unknown, unexpected = dropped('UNKNOWN_SENDER'), dropped('UNEXPECTED_START')
    require(section['unexpected'] == {'start': unexpected | {'calls': ['end']}, 'open request': ['closed'],
                                      'then': {'text': unknown, 'request': unknown, 'start': unexpected}},
            label + ' IG06 a start without a new document ends the admitted one, and nobody is admitted')
    require(section['replaced'] == {'text': unknown, 'request': unknown}, label + ' IG06 IG08 nothing from the replaced document')
    require(section['admitted'] == accepted['text'] | {'texts': ['probe from 2']}, label + ' IG06 the new key opens its generation')
    require(section['documents'] == dict.fromkeys(['failure', 'made'], unexpected),
            label + ' IG06 IG09 a document that the loader did not serve does not start, and one from the page cache may be such')
    key = admission(section['again'], label + ' IG06 IG09')[1]
    require(section['again'] == accepted['start'] | {'answers': [['3', key]], 'calls': ['admit 3']},
            label + ' IG06 IG09 one that the loader has served does')
    require(section['ended'] == dict.fromkeys(['text', 'request', 'start'], dropped('PORTAL_ENDED')),
            label + ' IG06 IG13 nothing after the end of the Portal')
    for name in ['other', 'twin']:
        bystander, at = section[name], f'{label} IG06 IG11 the Portal of the {name}'
        require(bystander['calls'] == ['admit 1'] and bystander['texts'] == 0, at + ': nothing reached it')
        counted(bystander['counts'], at, ADMITTED=1)


def subframes(report, label):
    section = report['frames']
    urls = {'initial': 'about:blank', 'child': origin(A) + '/child.html', 'srcdoc': 'about:srcdoc', 'blank': 'about:blank',
            'sandboxed': 'sandboxed'}
    for kind, url in urls.items():
        require(section['frames'].pop(kind) == {'url': url, 'handler': 'undefined', 'relay': False, 'api': 'undefined'},
                f'{label} IG07 {kind}: no API and no way to the host')
    require(section['frames'] == {} and section['texts'] == ['from the main frame'] and section['calls'] == ['admit 1']
            and section['log'] == ['to the main frame'], label + ' IG07 only the main frame sent and received')
    page(section['page'], [1], label + ' IG07 the main document')
    closed = 'Error: closed'
    require(section['spoken'] == {'value': [closed] * 4} and json.loads(section['value']) == [closed],
            label + ' IG07 a frame that has the key and the handler is refused, and so is a value of the main frame that is no text')
    counted(section['counts'], label + ' IG07', ADMITTED=1, DELIVERED=1, SENT=1, SUBFRAME=4, NOT_PLAIN_TEXT=1)


def documents(report, label):
    section = report['documents']
    base = origin(A) + '/'
    visits = {'entry': 'index.html', 'reload': 'index.html', 'link': 'second.html', 'replace': 'index.html?replaced',
              'form': 'form.html?q=1', 'back': 'index.html?replaced', 'host': 'index.html'}
    require([seen.pop('how') for seen in section['documents']] == list(visits), label + ' IG08 every kind of replacement')
    dropped = [seen.pop('stale') for seen in section['documents']]
    require(dropped[0] == 0 and all(earlier < later for earlier, later in zip(dropped, dropped[1:])),
            label + ' IG08 each document left while the host still had calls of it')
    for number, (seen, how) in enumerate(zip(section['documents'], visits), 1):
        at = f'{label} IG08 {how}'
        opening, log = seen.pop('opening'), seen.pop('log')
        if how == 'back':
            # The page cache gave this one back. An answer may have taken its open request before it left.
            require(seen['refused'] in ([], ['request']), at + ': its first client had at most one open request')
            page(seen, [4, 6], at, base + visits[how], refused=seen['refused'], persisted=True)
        else:
            page(seen, [number], at, base + visits[how])
        malformed, first, second = frames(log, number, at)
        require(malformed == MALFORMED | {'documentGeneration': str(number)}, at + ': malformed text is answered in its generation')
        require(first['id'] == 1 and first['error']['code'] == -32005 and second['id'] == 2
                and opening == {'value': {'first': -32005, 'session': session(A)}},
                at + ": uninitialized, id 1 is free, and then the Portal's own session")
    before, after = section['before'], section['after']
    last = str(len(visits))
    for when, seen in [('before', before), ('after', after)]:
        serves(seen, f'{label} IG08 {when}', last)
        require(seen['channel']['ADMITTED'] == len(visits), f'{label} IG08 {when}: one admission per document')
        accounted(seen, f'{label} IG08 {when}')
    require(section['kept'] == {'value': {'moved': PONG, 'rewritten': PONG, 'title': 'Rewritten',
                                          'url': base + 'pushed.html#part', 'same': True}}
            and section['generations'] == [last] * 5,
            label + ' IG08 pushState, a fragment and document.open keep the client and answer a pending call')
    page(section['page'], [last], label + ' IG08 they keep the generation', base + 'pushed.html#part')
    # Exactly those two calls, in the same runtime.
    two = {'DELIVERED', 'SENT', 'ASKED', 'receiveEvaluations', 'hostTexts'}
    require(after == before | {part: {name: count + 2 * (name in two) for name, count in before[part].items()}
                               for part in ['channel', 'runtime']}, label + ' IG08 and nothing else happens meanwhile')


def unpackaged(report, label):
    section = report['unpackaged']
    calls, refused = ['admit 1'], [[REFUSED, {'refused': 'not admitted'}], REFUSED['refused']]
    for number, url in enumerate(['blob:', 'about:blank'], 2):
        seen, at = section[url], f'{label} IG09 {url}'
        calls.append('end')
        require(seen.pop('answers') == refused and seen.pop('generation') == 'none' and seen.pop('calls') == calls,
                at + ': no generation, and the previous one has ended')
        require(seen.pop('whileLoading') == {'url': INDEX, 'answers': refused},
                at + ': also not while WebKit already names the next package document')
        page(seen.pop('next'), [number], at + ' the next package document is admitted')
        calls.append(f'admit {number}')
        blob = BLOB.fullmatch(seen['url'])
        require(blob if url == 'blob:' else seen['url'] == url, at + ': its URL')
        page(seen, [], at, seen['url'], origin=origin(A) if blob else 'null', api='undefined')
    # WebKit reports no new document for this one. Its start text tells the host that the previous one is gone.
    made = section['javascript:']
    calls.append('end')
    require((made.pop('title'), made.pop('connecting'), made.pop('generation'), made.pop('calls')) == (
        'Made by script', 'pending', 'none', calls), label + ' IG09 javascript: no generation, and the previous one has ended')
    page(made.pop('next'), [4], label + ' IG09 javascript: the next package document is admitted')
    page(made, [], label + ' IG09 javascript:', refused=['start'])
    require(section['calls'] == calls + ['admit 4'] and section['texts'] == 0, label + ' IG09 no text reached the host')
    # The texts of `about:blank` come from another origin. Those of `blob:` do not.
    counted(section['counts'], label + ' IG09', ADMITTED=4, UNEXPECTED_START=3, OTHER_ORIGIN=4, UNKNOWN_SENDER=2)

    # The same with the real kernel, which the previous document left calls with.
    section = report['outside']
    require(section['before'] == section['after'] == {'value': session(A)}, label + ' IG09 a session before and a new one after')
    require(section['start'] == REFUSED, label + ' IG09 no generation for a blob: document')
    for when, generation, admitted, unexpected in [('outside', None, 1, 1), ('back', '2', 2, 1), ('made', None, 2, 2)]:
        seen = section[when]
        serves(seen, f'{label} IG09 {when}', generation)
        require((seen['channel']['ADMITTED'], seen['channel']['UNEXPECTED_START']) == (admitted, unexpected),
                f'{label} IG09 {when}: only package documents that WebKit reports were admitted')
        accounted(seen, f'{label} IG09 {when}')


def late(report, label):
    section = report['late']
    require(section['log'] == ['in time', 'with the request'] and section['calls'] == ['admit 1', 'end'],
            label + ' IG10 the replaced document received nothing more')
    page(section['page'], [1], label + ' IG10 its next request was refused', refused=['request'])
    counted(section['counts'], label + ' IG10 the text it had not asked for and the late one were dropped',
            ADMITTED=1, SENT=2, STALE=2, UNKNOWN_SENDER=1)
    section = report['emitted']
    seen = section['observed']
    require(section['emitted'] is True and section['session'] == {'value': session(A)},
            label + ' IG10 the kernel had spoken before the document was replaced')
    require(frames(section['log'], 1, label + ' IG10')[0]['result'] == session(A) and len(section['log']) == 1
            and seen['runtime'] == COUNTERS | {'receiveEvaluations': 1, 'hostTexts': 2},
            label + ' IG10 its text left the kernel and reached no document')
    serves(seen, label + ' IG10', None)
    page(section['page'], [1], label + ' IG10 the replaced document', refused=['request'])
    counted(seen['channel'], label + ' IG10 the text was dropped on the main thread', ADMITTED=1, DELIVERED=1, SENT=1, STALE=1)


def several(report, label):
    section = report['several']
    require(len({seen['observed']['runtimeId'] for seen in section.values()}) == 3, label + ' IG11 one runtime per Portal')
    require(len({seen['page']['starts'][0][1] for seen in section.values()}) == 3, label + ' IG11 one key per Portal')
    another = {'host': {'name': 'Another host', 'version': '5.0.0', 'platform': 'ios'}}
    for name, (app, own) in {'A1': (A, session(A)), 'A2': (A, session(A)), 'B1': (B, session(B, 'en-US', 'dark') | another)}.items():
        seen, at = section[name], f'{label} IG11 {name}'
        require(seen['session'] == {'value': own}, at + ': its own session')
        page(seen['page'], [1], at + ' IG12: nobody ended this document', origin(app) + '/index.html')
        if name == 'A1':
            require(seen['webView'] is False, at + ': closed')
            kernel(seen['observed'], at + ' IG13', 2, 2, None, ADMITTED=1)
            continue
        require(seen['afterA1'] == {'value': PONG} and seen['webView'] is True, at + ': still answered')
        kernel(seen['observed'], at, 3, 3, ADMITTED=1)
        require([answer['id'] for answer in frames(seen['log'], 1, at)] == [1, 2, 3], at + ' IG12: its own answers')


def closed(report, label):
    require(set(report['closed']) == {'waiting', 'in time'}, label + ' IG12 an end with an open request and one right after a text')
    for name, section in report['closed'].items():
        at, texts = f'{label} IG12 {name}', ['in time'] if name == 'in time' else []
        require(section['before'] == 'pending' and section['pending'] == ENDED and section['later'] == ENDED,
                at + ': the pending call and a later one end with -32008')
        require(section['log'] == texts and section['texts'] == 1 and section['calls'] == ['admit 1', 'retire'],
                at + ': nothing passes in either direction after the end')
        require(section['posted'] == {'refused': NO_HANDLER}, at + ': the handler is gone, also for the relay')
        # The bridge refuses an open request. The one that follows a last text comes too late for it. WebKit
        # then refuses that request, or answers it with nothing if it was on its way.
        refused = section['page']['refused']
        require(refused in ([[f'request: {NO_HANDLER}'], ['request without a handler']] if texts else [['request']]),
                at + ': how its request ended')
        page(section['page'], [1], at, refused=refused)
        counted(section['counts'], at, ADMITTED=1, DELIVERED=1, STALE=1, **({'SENT': 1} if texts else {}))
        require(section['next'] == {'old': False, 'state': 'complete', 'url': INDEX, 'api': 'undefined', 'handler': 'undefined',
                                    'hook': 'undefined'}, at + ': a later document has neither the handler nor the API')


def ending(report, label):
    section = report['ending']
    live, inactive, gone = ({'active': active, 'webView': web_view}
                            for active, web_view in [(True, True), (False, True), (False, False)])
    before = {'alone': gone, 'first': inactive, 'second': inactive, 'bystander': live}
    after = {'alone': gone, 'first': gone, 'second': gone, 'bystander': live}
    require(section['endings'] == [
        {'bridge': 'alone', 'portals': {'alone': inactive}},
        {'bridge': 'first', 'portals': before},
        {'bridge': 'second', 'portals': before},
        {'told': 'first', 'refusal': 'policyLost', 'portals': after},
        {'told': 'second', 'refusal': 'policyLost', 'portals': after},
        {'bridge': 'bystander', 'portals': after | {'bystander': inactive}},
    ], label + ' IG13 every Portal inactive first, then the bridges, then the WebViews, then the hosts')
    require(section['alone'] == {'alone': gone} and section['calls'] == ['admit 1', 'retire']
            and section['refused'] == 'policyLost' and section['afterRefusal'] == after,
            label + ' IG13 closing one and refusing a store')
    require(section['bystander'] == ['still here'], label + ' IG13 a Portal of another store is untouched')

    section = report['leftovers']
    require(section['earlier'] == 0, label + ' IG13 no runtime was left by the earlier stages')
    for name, during in {'closed': 1, 'let go': 1, 'cancelled': 1, 'refused': 2}.items():
        require((section[name]['during'], section[name]['after']) == (during, 0),
                f'{label} IG13 the runtime ends with a Portal: {name}')
    require(section['let go']['released'] is True, label + ' IG18 a bridge that was let go is gone with its runtime')
    for name in ['closed', 'refused']:
        kernel(section[name]['observed'], f'{label} IG13 {name}', 0, 0, None, ADMITTED=1)
    require(section['cancelled']['outcome'] == 'cancelled' and section['refused']['outcome'] == 'policyLost',
            label + ' IG13 one opening was cancelled and one refused')


def runtime_loss(report, label):
    section = report['runtimeLoss']
    require(section['endings'] == [{'app': app, 'refusal': refusal, 'active': False} for app, refusal in [
        (P, 'policyLost'), (A, 'hostRuntimeFailed'), (B, 'hostRuntimeFailed')]], label + ' IG14 the host hears of each Portal once')
    for name in ['a', 'b']:
        require(section[name] == {'active': False, 'webView': False}, f'{label} IG14 Portal {name} ended with its runtime')
    require(section['survivor'] == {'value': session(B)}, label + ' IG14 B still answers after the runtime of A has ended')
    require(section['opening'] == 'hostRuntimeFailed', label + ' IG14 a Portal whose runtime ends while it opens is refused')
    section = report['hostEnded']
    require(section['generation'] == 'none' and section['calls'] == ['admit 1', 'end'],
            label + ' IG14 a document that starts after its host side has ended gets no generation')
    page(section['page'], [], label + ' IG14 that document', refused=['start'])
    counted(section['counts'], label + ' IG14', ADMITTED=1, HOST_ENDED=1)


def notifications(report, label):
    section = report['notifications']
    environment = 'portal.environmentChanged'
    expected = [['portal.lifecycle', {'state': 'resumed'}], [environment, {'colorScheme': 'light'}],
                [environment, {'locale': 'en-GB', 'colorScheme': 'light'}]]
    require(section['before'] == {}, label + ' IG15 the first change came before any document')
    # en-US was reported before there was a document, dark before the first two initialized, and the rest to them.
    known = {'first': ('en-US', 'dark'), 'second': ('en-GB', 'dark'), 'third': ('en-GB', 'light')}
    for number, name in enumerate(known, 1):
        seen, at = section[name], f'{label} IG15 {name}'
        require(seen['early'] == [], at + ': none before it initialized')
        require(seen['session'] == {'value': session(B, *known[name])}, at + ': the handshake has every change until then')
        require(seen['notes'] == expected, at + ': exactly the later ones')
        answer, *notes = frames(seen['log'], number, at)
        require(answer['result'] == seen['session']['value']
                and [[note['method'], note['params']] for note in notes] == expected
                and not any('id' in note for note in notes), at + ': notifications without an id')


def restored(report, label):
    section = report['restored']
    seen = section['seen']
    page(section['between'], [2], label + ' IG16 the document in between', origin(A) + '/second.html')
    page(section['page'], [1, 3], label + ' IG16 the page cache gave the first one back', refused=['request'], persisted=True)
    require(section['ready'] == {'value': 'ready'} and seen['pageshow'] == {'persisted': True, 'same': False}
            and seen['next'] == {'same': False}, label + ' IG16 the page finds a new client in its own pageshow listener')
    require(seen['old'] == seen['pending'] == -32008, label + ' IG16 a pending and a new call of the old client end with -32008')
    # The README names this as a limit: WebKit tells the page so before it says `pageshow`.
    require(seen['hidden'] == seen['visible'] == {'same': True}, label + ' IG16 visibilitychange still has the old client')
    require(section['texts'] == [{'from': generation, 'text': json.dumps(
        {'jsonrpc': '2.0', 'id': 1, 'method': 'portal.ping', 'documentGeneration': generation}, separators=(',', ':'))}
        for generation in ['1', '3']], label + ' IG16 the new client starts with id 1 in its own generation')
    require(section['log'] == ['for the third'] and section['calls'] == ['admit 1', 'end', 'admit 2', 'end', 'admit 3'],
            label + ' IG16 text that was sent while it was away is gone')
    counted(section['counts'], label + ' IG16', ADMITTED=3, DELIVERED=2, SENT=1, STALE=1)


def swapped(report, label):
    """IG17: `phases` has the messages of each generation that came after a commit or a start."""
    for name, path in {'same URL': 'index.html', 'another URL': 'second.html'}.items():
        section, at = report['swapped'][name], f'{label} IG17 {name}'
        dropped = 0
        for number, seen in enumerate(section['rounds']):
            leaving, back = str(2 + 2 * number), str(3 + 2 * number)
            page(seen['leaving'], [leaving], at + ': the document that is left', f'{origin(A)}/{path}')
            page(seen['back'], [back], at + ': the one that follows it, in its own process', persisted=False)
            require([(phase['event'], phase['generation']) for phase in seen['phases']] == [
                ('commit', 'none'), ('commit', 'none'), ('start', leaving), ('commit', 'none'), ('start', back)],
                at + ': the blob: document in between was reported too')
            *earlier, current, gap, after = [phase['messages'] for phase in seen['phases']]
            require(set(after) <= {f'{kind} {generation}' for kind in ['text', 'request'] for generation in [leaving, back]}
                    and f'text {back}' not in after, at + ': no other sender')
            require(current.get(f'text {leaving}', 0) == section['texts'].get(leaving, 0),
                    at + ': the host has every text that came in time, and no other')
            texts, requests = after.get(f'text {leaving}', 0), after.get(f'request {leaving}', 0)
            require(seen['log'] == [f'for generation {back}'], at + ': the new document received its own text only')
            dropped += texts + requests + sum(sum(phase.values()) for phase in [*earlier, gap])
        require(texts > 0 and requests > 0, f'{at}: {texts} texts and {requests} requests of the old document came late')
        counts, rounds = section['counts'], len(section['rounds'])
        admissions = 1 + 2 * rounds
        require(set(section['texts']) <= {str(2 + 2 * number) for number in range(rounds)}
                and (counts['ADMITTED'], counts['SENT'], counts.get('DELIVERED', 0)) == (admissions, rounds, sum(section['texts'].values())),
                at + ': nothing else was accepted')
        require(counts['UNKNOWN_SENDER'] == dropped, at + ': every late message was dropped, and no other')
        require(section['calls'] == [call for number in range(1, admissions + 1) for call in (['end'] if number > 1 else []) + [f'admit {number}']],
                at + ': one admission for each document')

    # IG09: here the page says the start text until its end, and a `blob:` document follows it.
    section, at = report['swapped']['outside'], label + ' IG09 a page that insists on its start'
    refused = 0
    for number, seen in enumerate(section['rounds'], 2):
        page(seen['leaving'], [number], at + ': the document that is left')
        back = seen['back']
        require(BLOB.fullmatch(back['url']), at + ': a blob: document follows it')
        page(back, [], at + ': the document that follows it', back['url'], origin=origin(A), api='undefined', persisted=back['persisted'])
        require([(phase['event'], phase['generation']) for phase in seen['phases']] == [
            ('commit', 'none'), ('commit', 'none'), ('start', str(number)), ('commit', 'none')] and seen['log'] == [],
            at + ': WebKit reported each document, and only the package has a generation')
        late = seen['phases'][-1]['messages'].get('start', 0)
        refused += sum(phase['messages'].get('start', 0) for phase in seen['phases'])
    require(late > 0, f'{at}: {late} start texts came while the blob: document was there')
    rounds = len(section['rounds'])
    # The host sends one text for each `blob:` document, and none of them is there to take it.
    counted(section['counts'], at + ': none of them was taken', ADMITTED=1 + rounds, UNEXPECTED_START=refused, STALE=rounds)
    require(section['calls'] == ['admit 1'] + [call for number in range(2, 2 + rounds) for call in ['end', f'admit {number}']] + ['end']
            and section['texts'] == {}, at + ': the host hears of the package only')


def released(report, label):
    for name in ['closed', 'let go']:
        seen = report['released'][name]
        require(seen['before']['pending'] == 'pending' and seen['released'] is True, f'{label} IG18 {name}: all of it is gone')
        require(seen['shown'] == INDEX, f'{label} IG13 {name}: its page was still there when the bridge ended')
        counted(seen['before']['counts'], f'{label} IG18 {name}: with an open request and a call without an answer', ADMITTED=1, DELIVERED=1)
        require(seen['before']['counts']['ASKED'] == 1, f'{label} IG18 {name}: the request was open')


def verify(report, label):
    for check in [build, refusals, surfaces, exactness, sender, subframes, documents, unpackaged, late, several,
                  closed, ending, runtime_loss, notifications, restored, swapped, released]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'bridge-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    both_builds(first, repeat)
    print(f"{checks} T41 checks passed on iOS {first['device']['os']} ({first['device']['model']}).")


if __name__ == '__main__':
    main()
