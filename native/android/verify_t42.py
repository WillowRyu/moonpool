"""Verify retained T42 provider reports against the README criteria P01-P13.

Usage: python3 native/android/verify_t42.py [results-directory]
Reads providers-first.json and providers-repeat.json. Texts, calls and digests
come from the vectors, the packages and SPEC.md, not from the reports. Run
`pnpm run build:native` first: P01 compares both packaged bundles.
"""
from pathlib import Path
import json
import re
import sys

import verify_t40 as bridge
from verify_t40 import APPS, PONG, ROOT, UNBOUND, bootstrap, observed, portal, require, sha256

VECTORS = json.loads((ROOT / 'bridge-app/src/main/assets/t42-vectors.json').read_text(encoding='utf-8'))
A, B, NOTES = (f'com.example.provider.{name}' for name in ['a', 'b', 'notes'])


def text(value):
    """What JSON.stringify gives for a value without numbers that Python writes in another way."""
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def frame(number, result, generation=1):
    return f'{{"jsonrpc":"2.0","id":{number},"result":{result},"documentGeneration":"{generation}"}}'


def session(app, generation=1, number=1, name='Moonpool bridge', version='0.4.0', scopes=('profile', 'storage')):
    """SPEC section 5: the exact answer to `portal.initialize`."""
    manifest = json.loads((APPS / app / 'moonpool.json').read_text(encoding='utf-8'))
    return frame(number, text({
        'protocolVersion': '0.2',
        'miniApp': {'id': app, 'version': manifest['version']},
        'host': {'name': name, 'version': version, 'platform': 'android'},
        'grantedScopes': [scope for scope in scopes if scope in manifest['permissions']],
        'environment': {'locale': 'ko-KR', 'colorScheme': 'light'},
    }), generation)


def value(stored):
    """The outcome in a page that read a stored value."""
    return {'value': {'value': {'value': stored}}}


def manifests(report, label):
    require(set(report['manifests']) == {'name', 'version', 'scope'}, label + ' P02 every rule tried')
    for field, seen in report['manifests'].items():
        require(seen == {'outcomes': ['MANIFEST_INVALID'], 'asPromised': [True], 'before': UNBOUND, 'after': UNBOUND},
                f'{label} P02 {field}: refused once, later on the UI thread, and nothing bound')


def page(report, label):
    seen = report['page']
    note = {'text': 'Buy milk 🥛', 'done': False}
    require(seen['page'] == {'value': {
        'grantedScopes': ['profile', 'storage'], 'profile': {'displayName': 'Mina 🌙 민아'},
        'before': None, 'kept': note, 'after': None,
    }}, label + ' P03 the profile without a picture, no note, the note, and none again')
    read = ['storage.get', NOTES, 'note']
    require(seen['calls'] == [['profile.get'], read, ['storage.set', NOTES, 'note', text(note)], read,
                              ['storage.delete', NOTES, 'note'], read],
            label + ' P03 the providers heard exactly these calls, for the registered app')
    require(observed(seen['observed']) == portal(7, 7, providerCalls=6), label + ' P03 and nothing else happened')


def exchanges(report, label):
    require(len(report['vectors']) == len(VECTORS['portals']), label + ' P04 every Portal of the vectors')
    for described, seen in zip(VECTORS['portals'], report['vectors']):
        at = f"{label} P04 {described['about']}"
        app = described['app']
        outputs = [exchange['output'] for exchange in described['exchanges'] if 'output' in exchange]
        calls = [exchange['call'] for exchange in described['exchanges'] if 'call' in exchange]
        require(seen['log'] == [bootstrap(1)] + outputs, at + ': exactly the texts of the vectors')
        # The page never names the app. The library does.
        named = [[method, *([app] if method.startswith('storage.') else []), *arguments] for method, *arguments in calls]
        require(seen['calls'] == named, at + ': exactly the calls of the vectors')
        require(observed(seen['observed']) == portal(len(described['exchanges']), len(outputs), providerCalls=len(calls)),
                at + ': every text reached the kernel')
    codes = {error['code'] for described in VECTORS['portals'] for exchange in described['exchanges']
             if (error := json.loads(exchange.get('output', '{}')).get('error'))}
    require(codes == {-32700, -32600, -32601, -32602, -32000, -32001, -32004, -32005},
            label + ' P05 every error that the kernel itself produces')


def failures(report, label):
    section = report['failures']
    gets = ['throws', 'fails', 'is cancelled', 'is not JSON', 'names a member twice', 'is not finite']
    methods = {key: 'storage.get' for key in gets}
    methods |= {'set': 'storage.set', 'delete': 'storage.delete', 'profile': 'profile.get'}
    errors = {name: {'code': -32603, 'message': method + ' failed inside the host'} for name, method in methods.items()}
    require(section['outcomes'] == {'value': {name: {'name': 'MoonpoolError', **error} for name, error in errors.items()}
                                    | {'works': {'value': {'value': 'works'}}}},
            label + ' P06 one fixed error for each, and the next call is answered')
    frames = [f'{{"jsonrpc":"2.0","id":{number},"error":{text(error)},"documentGeneration":"1"}}'
              for number, error in enumerate(errors.values(), 2)]
    require(section['log'] == [bootstrap(1), session(A), *frames, frame(11, '{"value":"works"}')],
            label + ' P06 nothing of what failed reaches the page')
    # The three answers that are no JSON value fail in the adapter. The provider itself had answered.
    require(observed(section['observed']) == portal(11, 11, failures=9, providerCalls=10, failedProviderCalls=6),
            label + ' P06 each failure is counted once and the Portal goes on')


def counters(**seen):
    return dict.fromkeys(['receiveEvaluations', 'staleGuestTexts', 'providerCalls', 'staleProviderCalls',
                          'staleProviderAnswers', 'staleHostTexts', 'lateMessagesDropped'], 0) | seen


def documents(report, label):
    section = report['documents']
    stored = 'by the first document'
    require(section['early'] == [bootstrap(2)], label + ' P07 the next document hears nothing of them')
    require(section['session'] == value(stored), label + ' P07 the write that was accepted has its effect')
    require(section['log'] == [bootstrap(2), session(A, 2), frame(2, text({'value': stored}), 2)],
            label + ' P07 only its own answers, from id 1')
    require(section['calls'] == [['storage.get', A, 'left'], ['storage.set', A, 'left', text(stored)],
                                 ['storage.get', A, 'left']], label + ' P07 each call was made once')
    require(observed(section['observed'])
            == portal(5, 3, '2', admitted=2, providerCalls=3, staleProviderAnswers=2),
            label + ' P07 both late answers were dropped')

    host = {'name': VECTORS['host']['hostInfo']['name'], 'version': VECTORS['host']['hostInfo']['version']}
    require(report['replaced'] == {
        'asked': ['first'], 'texts': [session(A, generation, scopes=['storage'], **host) for generation in [1, 3]],
        'otherWaited': True,
        'counters': counters(receiveEvaluations=3, staleGuestTexts=1, providerCalls=1, staleProviderAnswers=1),
    }, label + ' P07 a document is replaced before a provider starts or after it has returned, and its later texts are not read')
    section = report['underWay']
    for name, seen in {
        'host text': {'staleHostTexts': 1}, 'provider call': {'staleProviderCalls': 1},
        # The answer, and that the text has been read.
        'after the end': {'lateMessagesDropped': 2},
    }.items():
        require(section[name] == {'before': 6, 'asked': [str(number) for number in range(1, 8)], 'answers': 2,
                                  'counters': counters(receiveEvaluations=9, providerCalls=7, **seen)},
                f'{label} P07 {name}: what was under way is dropped')

    section = report['busy']
    heard = [call[2] for call in section['calls']]
    require(section['calls'] == [['storage.set', A, key, text(key)] for key in heard] and section['stored'] == heard
            and len(set(heard)) == len(heard), label + ' P07 what was started is exactly what is stored, once each')
    visits = 5
    states = [[seen['phase'], seen['isolate']] for seen in [section['observed'], portal(0, 0, str(visits + 1))]]
    require(states[0] == states[1], label + ' P07 the sixth document is the current one')
    runtime, channel = section['observed']['runtime'], section['observed']['channel']
    require(0 <= runtime['providerCalls'] - len(heard) <= runtime['staleProviderAnswers'] and runtime['failedProviderCalls'] == 0
            and channel['ADMITTED'] == visits + 1, label + ' P07 five documents left, and a call that waited then was not started')
    require(channel['DELIVERED'] == runtime['receiveEvaluations'] + runtime['staleGuestTexts']
            and runtime['receiveEvaluations'] == visits + runtime['providerCalls'] + runtime['staleProviderCalls']
            and runtime['hostTexts'] + runtime['staleHostTexts']
            == visits + runtime['providerCalls'] - runtime['staleProviderAnswers']
            and channel['SENT'] + channel.get('STALE', 0) == runtime['hostTexts'],
            label + ' P07 every call of theirs is accounted for')
    require(sum(runtime[name] for name in ['staleGuestTexts', 'staleProviderCalls', 'staleProviderAnswers',
                                           'staleHostTexts']) + channel.get('STALE', 0) > 0,
            label + ' P07 and the host still had some when a document left')

    section = report['engineClosed']
    require(section['endings'] == [{'app': A, 'refusal': 'HOST_RUNTIME_FAILED'}] and section['stored'] == '1'
            and section['calls'] == [['storage.set', A, 'k', '1']]
            and observed(section['observed']) == portal(2, 1, None, providerCalls=1),
            label + ' P07 a provider that finishes after the engine has closed does its work and disturbs nobody')


def json_string(units):
    """SPEC section 4.8: the JSON text of a string, with every unpaired surrogate escaped."""
    paired = ''.join(units).encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')
    return re.sub('[\ud800-\udfff]', lambda lone: f'\\u{ord(lone.group()):04x}', json.dumps(paired, ensure_ascii=False))


def digest(string):
    return sha256(string.encode('utf-16-le', 'surrogatepass'))


def values(report, label):
    section = report['values']
    units = [chr(unit) for unit in range(0x10000)]
    samples = {'everyUnit': ''.join(units), 'apart': 'x'.join(units), 'large': '0123456789abcdef' * (1 << 15),
               'wide': '\uac00' * (1 << 18)}
    require(section['result'] == {'value': {
        'digests': {name: digest(sample) for name, sample in samples.items()}, 'underEveryUnit': 'under every unit',
    }}, label + ' P08 every code unit and long texts come back')
    entries = [(name, json_string(sample)) for name, sample in samples.items()]
    entries.append((samples['apart'], '"under every unit"'))
    heard = [call for key, stored in entries for call in [['storage.set', A, digest(key), digest(stored)],
                                                          ['storage.get', A, digest(key)]]]
    require(section['heard'] == heard, label + ' P08 the host keeps exactly the JSON text, under exactly the key')
    require(section['small'] == {} and section['calls'] == [
        call for stored in VECTORS['values'] for call in [['storage.set', A, 'small', stored], ['storage.get', A, 'small']]
    ], label + ' P08 the same for the values that JavaScript is careless with')
    numbers = iter(range(12, 12 + 2 * len(VECTORS['values'])))
    require(section['log'] == [frame(next(numbers), result) for stored in VECTORS['values']
                               for result in ['{}', f'{{"value":{stored}}}']],
            label + ' P08 and each comes back as the same text')
    texts = 11 + 2 * len(VECTORS['values'])
    require(observed(section['observed']) == portal(texts, texts, providerCalls=texts - 1), label + ' P08 nothing else')


def longest(report, label):
    """ADR 0053: 1 MiB for one entry, with the UTF-8 form of the value's JSON text and two octets for each unit of the key."""
    section = report['longest']
    longest = '\u00e9' * ((1 << 19) - 2)
    require(len(text(longest).encode()) + 2 == 1 << 20, 'the longest entry has 1 MiB')
    refused = {'name': 'MoonpoolError', 'code': -32602, 'message': 'the entry is larger than this host allows'}
    done = {'value': {}}
    require(section['outcomes'] == {'value': [done, refused, refused, digest(longest), done]},
            label + ' P08 an entry of 1 MiB comes back, and a longer value or key is refused')
    key = digest('k')
    require(section['heard'] == [['storage.set', A, key, digest(text(longest))], ['storage.get', A, key], ['storage.delete', A, key]],
            label + ' P08 no provider hears of the entries that are too large')
    require(observed(section['observed']) == portal(6, 6, providerCalls=3), label + ' P08 the Portal goes on')


def partitions(report, label):
    section = report['partitions']
    outcome = lambda stored: {'value': {'value': stored}}
    require(section['steps'] == {
        'empty': outcome(None), 'B before': outcome(None), 'A1': outcome('dark'), 'A2': outcome('dark'),
        'B': outcome('light'), 'A2 after B deleted': outcome('dark'), 'B after B deleted': outcome(None),
        'A2 after A1 closed': outcome('blue'), 'A reopened': outcome('blue'),
    }, label + ' P09 Portals of one app share their data, and another app has its own')
    require(section['writes'] == [['storage.set', A, 'theme', '"dark"'], ['storage.set', B, 'theme', '"light"'],
                                  ['storage.set', A, 'theme', '"blue"']], label + ' P09 each write names its own app')
    require(observed(section['closed']) == portal(5, 4, None, providerCalls=4),
            label + ' P07 P09 A1 was closed before its last write was done')


def order(report, label):
    section = report['order']
    calls = range(500)
    require(section['running'] == 6 and section['heard'] == [str(call) for call in calls],
            label + ' P10 the provider hears the calls in their order, and of six at a time')
    require(section['meanwhile'] == {'same Portal': {'value': {'value': PONG}}, 'other Portal': value(None)},
            label + ' P10 nobody else waits for them')
    settled = section['settled']['value']
    require(all(call == answer for call, answer in settled)
            and [call for call, _ in settled if call < 6] == [5, 4, 3, 2, 1, 0]
            and [call for call, _ in settled if call >= 6] == list(calls)[6:],
            label + ' P10 each call gets its own answer, as soon as there is one')
    require(observed(section['observed']) == portal(502, 502, providerCalls=500), label + ' P10 nothing else')


def timeout(report, label):
    require(report['unanswered'] == {'outcome': 'pending'}, label + ' P11 the provider does not answer')
    section = report['timeout']
    require(section['outcome'] == {'value': {'name': 'MoonpoolError', 'code': -32003,
                                             'message': 'no response to storage.get within 30000 ms'}},
            label + ' P11 the client ends the call after 30 seconds')
    require(section['log'] == [bootstrap(1), session(A), frame(2, '{"value":null}')] and section['after'] == value(None),
            label + ' P11 the late answer changes nothing, and the next call is answered')
    require(section['calls'] == [['storage.get', A, 'late']] * 2
            and observed(section['observed']) == portal(3, 3, providerCalls=2), label + ' P11 nothing else')


def first_request(report, label):
    section = report['firstRequest']
    require(section['closed'] == 0, label + ' P12 no request is sent for a Portal that closed while the list was read')
    require(section['clientReady'] == [True, True],
            label + ' P12 each request asks for its document once, when nothing slow is left to do before it is sent')
    # The control. A late connection of the closed Portal would be a second one here.
    require(section['open']['connections'] == 1
            and section['open']['outcome'] == {'value': {'name': 'MoonpoolError', 'code': -32007, 'message': 'Host unavailable',
                                                         'data': {'reason': 'network'}}},
            label + ' P12 the next Portal sends its request')


LIMITS = 'com.example.limits'
LONGEST = 4_194_304


def limits(report, label):
    """SPEC section 4.8.1. The page sends past the client, which would refuse most of it."""
    section = report['lengths']
    failed = lambda method: {'error': {'code': -32603, 'message': method + ' failed inside the host'}}
    absent = {'result': {'value': None}}
    short = {'11': {'result': PONG}, '13': {'result': {}}, '16': failed('storage.get'), '17': absent, '18': absent}
    require(section['answers'].pop('15') == {'length': LONGEST}
            and {number: {name: part for name, part in answer.items() if name != 'length'}
                 for number, answer in section['answers'].items()} == short,
            label + ' P13 the longest texts and the largest objects pass in both directions, and nothing beyond')
    require(section['heard'] == [['storage.set', LIMITS, 'members'], ['storage.get', LIMITS, 'longest'],
                                 ['storage.get', LIMITS, 'longer'], ['storage.get', LIMITS, 'next']],
            label + ' P13 no provider hears of what is too large')
    seen = observed(section['observed'])
    require(seen['channel'].pop('TOO_LONG') == 2 and seen == portal(8, 7, failures=1, providerCalls=4),
            label + ' P13 and nobody hears that it was dropped')

    section = report['calls']
    full = portal(1201, 1, receiveEvaluations=1107, guestTextsWithoutRoom=94, providerCalls=1106)
    require(observed(section['full']) == full, label + ' P13 1,100 calls wait besides the six that run')
    require(section['waits'] == {'outcome': 'pending', 'heard': 6} and section['next'] == value(None),
            label + ' P13 the calls that run keep their places when their document has ended')
    require(section['calls'] == [['storage.get', LIMITS, key] for key in [*'123456', 'next']],
            label + ' P13 those that waited have never begun')
    require(observed(section['observed']) == portal(1203, 3, '2', admitted=2, receiveEvaluations=1109,
                                                    guestTextsWithoutRoom=94, providerCalls=1107, staleProviderAnswers=1106),
            label + ' P13 every text is accounted for')

    section = report['units']
    require(section['running'] == 1 and observed(section['full'])
            == portal(6, 1, receiveEvaluations=5, guestTextsWithoutRoom=1, providerCalls=4),
            label + ' P13 one of the longest texts takes all the places, and the host holds 9,437,184 units besides')
    require(section['calls'] == [['storage.get', LIMITS, key] for key in '1234']
            and observed(section['observed']) == portal(6, 5, receiveEvaluations=5, guestTextsWithoutRoom=1, providerCalls=4),
            label + ' P13 all that had room are answered')

    section = report['requests']
    refused = lambda reason: {'name': 'MoonpoolError', 'code': -32007, 'message': 'Host unavailable', 'data': {'reason': reason}}
    require(section['meanwhile'] == value(None), label + ' P13 no other call waits for a request')
    require(section['reset'] == {'value': {'value': {}}}
            and section['one'] == section['two'] == {'value': [refused('sessionReset')] * 10},
            label + ' P13 a reset ends the requests of the whole app, and also those that wait')
    require(section['connections'] == {'running': 6, 'after the reset': 6, 'in all': 7}
            and section['next'] == {'value': refused('network')},
            label + ' P13 one that runs keeps its place until it has ended, and one that waited was never sent')
    require([observed(seen) for seen in section['observed']]
            == [portal(14, 14, providerCalls=13), portal(11, 11, providerCalls=10)], label + ' P13 nothing else')

    section = report['longAnswers']
    arrived = lambda name: [number for number, _ in section[name]]
    require(arrived('short') == [1, 2, 3], label + ' P13 short answers do not wait for each other')
    require(arrived('long') == [1, 2, 3, 4] and section['long'][-1][1] > 100_000
            and arrived('one has gone') == [1, 2, 3, 4, 5],
            label + ' P13 one long answer is on its way at a time, and what comes after it waits')
    require(arrived('next document') == [1, 2, 3, 4, 5, 1], label + ' P13 but not the next document')


def threads(report, label):
    sections = [report[name] for name in ['page', 'documents', 'busy', 'values', 'timeout', 'engineClosed', 'calls', 'units']]
    require(all(section['onRuntimeThread'] is True for section in sections + report['vectors']),
            label + " P04 each call comes on its runtime's own thread")


def verify(report, label):
    bridge.build(report, label, 'P01')
    for check in [manifests, page, exchanges, failures, documents, values, longest, partitions, order, timeout,
                  first_request, limits, threads]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'providers-{run}.json').read_text(encoding='utf-8'))
               for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    require(first['device'] == repeat['device'] and first['avd'] == repeat['avd'], 'both runs used the same device')
    print(f"{bridge.checks} T42 checks passed on Android {first['device']['release']} / "
          f"WebView {first['device']['webView']}.")


if __name__ == '__main__':
    main()
