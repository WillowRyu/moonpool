"""Verify retained T43 provider reports against the README criteria IP01-IP12.

Usage: python3 native/ios/verify_t43.py [results-directory]
Reads providers-first.json and providers-repeat.json. Texts, calls and digests
come from the vectors, the packages and SPEC.md, not from the reports. Run
`pnpm run build:native` first: IP01 compares both packaged bundles.
"""
from pathlib import Path
import json
import re
import sys

import verify_t41 as bridge
from build_t41 import ANDROID, FIXTURES, ROOT
from verify_t41 import PONG, UNBOUND, kernel, require, serves, sha256

VECTORS = json.loads(FIXTURES['t42-vectors.json'].read_text(encoding='utf-8'))
A, B, NOTES = (f'com.example.provider.{name}' for name in ['a', 'b', 'notes'])


def text(value):
    """What JSON.stringify gives for a value without numbers that Python writes in another way."""
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def frame(number, result, generation=1):
    return f'{{"jsonrpc":"2.0","id":{number},"result":{result},"documentGeneration":"{generation}"}}'


def session(app, generation=1):
    """SPEC section 5: the exact answer to the first request of a document, `portal.initialize`."""
    manifest = json.loads((ANDROID / 'moonpool-apps' / app / 'moonpool.json').read_text(encoding='utf-8'))
    return frame(1, text({
        'protocolVersion': '0.2',
        'miniApp': {'id': app, 'version': manifest['version']},
        'host': {'name': 'Moonpool bridge', 'version': '0.4.0', 'platform': 'ios'},
        'grantedScopes': [scope for scope in ['profile', 'storage'] if scope in manifest['permissions']],
        'environment': {'locale': 'ko-KR', 'colorScheme': 'light'},
    }), generation)


def value(stored):
    """The outcome in a page that read a stored value."""
    return {'value': {'value': {'value': stored}}}


def manifests(report, label):
    require(set(report['manifests']) == {'name', 'version', 'scope'}, label + ' IP02 every rule tried')
    for field, seen in report['manifests'].items():
        require(seen == {'outcome': 'manifestInvalid', 'handlers': 0, 'before': UNBOUND, 'after': UNBOUND},
                f'{label} IP02 {field}: refused, and nothing bound')


def page(report, label):
    seen = report['page']
    note = {'text': 'Buy milk 🥛', 'done': False}
    require(seen['page'] == {'value': {
        'grantedScopes': ['profile', 'storage'], 'profile': {'displayName': 'Mina 🌙 민아'},
        'before': None, 'kept': note, 'after': None,
    }}, label + ' IP03 the profile without a picture, no note, the note, and none again')
    read = ['storage.get', NOTES, 'note']
    require(seen['calls'] == [['profile.get'], read, ['storage.set', NOTES, 'note', text(note)], read,
                              ['storage.delete', NOTES, 'note'], read],
            label + ' IP03 the providers heard exactly these calls, for the registered app')
    kernel(seen['observed'], label + ' IP03', 7, 7, providers={'providerCalls': 6}, ADMITTED=1)


def exchanges(report, label):
    sections = report['vectors']['portals']
    require(len(sections) == len(VECTORS['portals']), label + ' IP04 every Portal of the vectors')
    for described, seen in zip(VECTORS['portals'], sections):
        at = f"{label} IP04 {described['about']}"
        app = described['app']
        outputs = [exchange['output'] for exchange in described['exchanges'] if 'output' in exchange]
        calls = [exchange['call'] for exchange in described['exchanges'] if 'call' in exchange]
        require(seen['log'] == [output.replace('"platform":"android"', '"platform":"ios"') for output in outputs],
                at + ': exactly the texts of the vectors')
        # The page never names the app. The library does.
        named = [[method, *([app] if method.startswith('storage.') else []), *arguments] for method, *arguments in calls]
        require(seen['calls'] == named, at + ': exactly the calls of the vectors')
        kernel(seen['observed'], at, len(described['exchanges']), len(outputs), providers={'providerCalls': len(calls)}, ADMITTED=1)
    codes = {error['code'] for described in VECTORS['portals'] for exchange in described['exchanges']
             if (error := json.loads(exchange.get('output', '{}')).get('error'))}
    require(codes == {-32700, -32600, -32601, -32602, -32000, -32001, -32004, -32005},
            label + ' IP05 every error that the kernel itself produces')


def failures(report, label):
    section = report['failures']
    gets = ['throws', 'throws later', 'is cancelled', 'is not JSON', 'names a member twice', 'is not finite']
    methods = {key: 'storage.get' for key in gets}
    methods |= {'set': 'storage.set', 'delete': 'storage.delete', 'profile': 'profile.get'}
    errors = {name: {'code': -32603, 'message': method + ' failed inside the host'} for name, method in methods.items()}
    require(section['outcomes'] == {'value': {name: {'name': 'MoonpoolError', **error} for name, error in errors.items()}
                                    | {'works': {'value': {'value': 'works'}}}},
            label + ' IP06 one fixed error for each, and the next call is answered')
    frames = [f'{{"jsonrpc":"2.0","id":{number},"error":{text(error)},"documentGeneration":"1"}}'
              for number, error in enumerate(errors.values(), 2)]
    require(section['log'] == [session(A), *frames, frame(11, '{"value":"works"}')],
            label + ' IP06 nothing of what failed reaches the page')
    # The three answers that are no JSON value fail in the shared bundle. The provider itself had answered.
    kernel(section['observed'], label + ' IP06', 11, 11, failures=9,
           providers={'providerCalls': 10, 'failedProviderCalls': 6}, ADMITTED=1)


def counters(**seen):
    return dict.fromkeys(['receiveEvaluations', 'hostTexts', 'staleGuestTexts', 'providerCalls', 'staleProviderCalls',
                          'staleProviderAnswers', 'staleHostTexts', 'lateTextsDropped', 'droppedAfterRetirement'], 0) | seen


def documents(report, label):
    section, at = report['documents'], label + ' IP07'
    stored = 'by the first document'
    require(section['early'] == [], at + ' the next document hears nothing of them')
    require(section['session'] == value(stored), at + ' the write that was accepted has its effect')
    require(section['log'] == [session(A, 2), frame(2, text({'value': stored}), 2)], at + ' only its own answers, from id 1')
    require(section['calls'] == [['storage.get', A, 'left'], ['storage.set', A, 'left', text(stored)],
                                 ['storage.get', A, 'left']], at + ' each call was made once')
    kernel(section['observed'], at + ' both late answers were dropped', 5, 3, '2',
           providers={'providerCalls': 3, 'staleProviderAnswers': 2}, ADMITTED=2)

    section = report['replaced']
    require([(json.loads(answer)['id'], json.loads(answer)['documentGeneration'], 'result' in json.loads(answer))
             for answer in section.pop('texts')] == [(1, generation, True) for generation in ['1', '3']],
            at + ' two of the three documents asked, and each was answered as a new one')
    require(section == {'asked': ['first'], 'otherWaited': True, 'counters': counters(
                receiveEvaluations=3, hostTexts=2, staleGuestTexts=1, providerCalls=1, staleProviderAnswers=1)},
            at + ' a document is replaced before a provider starts or after it has returned, and its later texts are not read')
    section = report['underWay']
    for name, seen in {
        'host text': {'receiveEvaluations': 3, 'hostTexts': 2, 'staleHostTexts': 1},
        'provider call': {'receiveEvaluations': 3, 'hostTexts': 2, 'staleProviderCalls': 1},
        'after the end': {'receiveEvaluations': 2, 'hostTexts': 1, 'lateTextsDropped': 1, 'droppedAfterRetirement': 1},
    }.items():
        require(section[name] == {'asked': [], 'answers': seen['hostTexts'], 'counters': counters(**seen)},
                f'{at} {name}: what the kernel sends for a document that has ended meanwhile reaches nobody')

    section = report['busy']
    heard = [call[2] for call in section['calls']]
    require(section['calls'] == [['storage.set', A, key, text(key)] for key in heard] and section['stored'] == heard
            and len(set(heard)) == len(heard), at + ' what was started is exactly what is stored, once each')
    visits = 5
    serves(section['observed'], at + ' after five documents', str(visits + 1))
    runtime, channel = section['observed']['runtime'], section['observed']['channel']
    require(0 <= runtime['providerCalls'] - len(heard) <= runtime['staleProviderAnswers'] and runtime['failedProviderCalls'] == 0
            and channel['ADMITTED'] == visits + 1, at + ' five documents left, and a call that waited then was not started')
    require(channel['DELIVERED'] == runtime['receiveEvaluations'] + runtime['staleGuestTexts']
            and runtime['receiveEvaluations'] == visits + runtime['providerCalls'] + runtime['staleProviderCalls']
            and runtime['hostTexts'] + runtime['staleHostTexts']
            == visits + runtime['providerCalls'] - runtime['staleProviderAnswers']
            and channel['SENT'] + channel.get('STALE', 0) == runtime['hostTexts'],
            at + ' every call of theirs is accounted for')
    require(sum(runtime[name] for name in ['staleGuestTexts', 'staleProviderCalls', 'staleProviderAnswers',
                                           'staleHostTexts']) + channel.get('STALE', 0) > 0,
            at + ' and the host still had some when a document left')

    section = report['engineClosed']
    require(section['endings'] == [{'app': A, 'refusal': 'hostRuntimeFailed', 'active': False}] and section['stored'] == '1'
            and section['calls'] == [['storage.set', A, 'k', '1']],
            at + ' a provider that finishes after the engine has closed does its work and disturbs nobody')
    kernel(section['observed'], at + ' the engine closed', 2, 1, None,
           providers={'providerCalls': 1, 'staleProviderAnswers': 1}, ADMITTED=1)


def json_string(units):
    """SPEC section 4.8: the JSON text of a string, with every unpaired surrogate escaped."""
    paired = ''.join(units).encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')
    return re.sub('[\ud800-\udfff]', lambda lone: f'\\u{ord(lone.group()):04x}', json.dumps(paired, ensure_ascii=False))


def values(report, label):
    section, at = report['values'], label + ' IP08'
    units = [chr(unit) for unit in range(0x10000)]
    samples = {'everyUnit': ''.join(units), 'apart': 'x'.join(units), 'large': '0123456789abcdef' * (1 << 15),
               'wide': '\uac00' * (1 << 18)}
    names = [samples['apart'], '\u00e9', 'e\u0301', '\ud800', '\udc00', '\ufffd']
    require(section['result'] == {'value': {
        'digests': {name: sha256(sample) for name, sample in samples.items()}, 'isLongest': True,
        'refused': {'name': 'MoonpoolError', 'code': -32602, 'message': 'the entry is larger than this host allows'},
        'named': list(range(len(names))),
    }}, at + ' every code unit, long texts and an entry of 1 MiB come back, each under its own name, and a larger one is refused')
    entries = [(name, json_string(sample)) for name, sample in samples.items()]
    entries.append(('k', '"' + '\u00e9' * ((1 << 19) - 2) + '"'))
    heard = [call for key, stored in entries for call in [['storage.set', A, sha256(key), sha256(stored)],
                                                          ['storage.get', A, sha256(key)]]]
    heard += [['storage.set', A, sha256(name), sha256(str(index))] for index, name in enumerate(names)]
    heard += [['storage.get', A, sha256(name)] for name in names]
    require(section['heard'] == heard, at + ' the host gets exactly the JSON text, under exactly the key')
    require(section['small'] == {} and section['calls'] == [
        call for stored in VECTORS['values'] for call in [['storage.set', A, 'small', stored], ['storage.get', A, 'small']]
    ], at + ' the same for the values that JavaScript is careless with')
    # The session, the calls and the one that no provider hears of.
    earlier = 2 + len(heard)
    numbers = iter(range(earlier + 1, earlier + 1 + 2 * len(VECTORS['values'])))
    require(section['log'] == [frame(next(numbers), result) for stored in VECTORS['values']
                               for result in ['{}', f'{{"value":{stored}}}']],
            at + ' and each comes back as the same text')
    texts = earlier + 2 * len(VECTORS['values'])
    kernel(section['observed'], at + ' nothing else', texts, texts, providers={'providerCalls': texts - 2}, ADMITTED=1)


def partitions(report, label):
    section = report['partitions']
    outcome = lambda stored: {'value': {'value': stored}}
    require(section['steps'] == {
        'empty': outcome(None), 'B before': outcome(None), 'A1': outcome('dark'), 'A2': outcome('dark'),
        'B': outcome('light'), 'A2 after B deleted': outcome('dark'), 'B after B deleted': outcome(None),
        'A2 after A1 closed': outcome('blue'), 'A reopened': outcome('blue'),
    }, label + ' IP09 Portals of one app share their data, and another app has its own')
    require(section['writes'] == [['storage.set', A, 'theme', '"dark"'], ['storage.set', B, 'theme', '"light"'],
                                  ['storage.set', A, 'theme', '"blue"']], label + ' IP09 each write names its own app')
    kernel(section['closed'], label + ' IP07 IP09 A1 was closed before its last write was done', 5, 4, None,
           providers={'providerCalls': 4, 'staleProviderAnswers': 1}, ADMITTED=1)


def order(report, label):
    section = report['order']
    calls = list(range(500))
    require(section['running'] == 6 and section['heard'] == [str(call) for call in calls],
            label + ' IP10 the provider hears the calls in their order, and of six at a time')
    require(section['meanwhile'] == {'same Portal': {'value': {'value': PONG}}, 'other Portal': value(None)},
            label + ' IP10 nobody else waits for them')
    settled = section['settled']['value']
    require(all(call == answer for call, answer in settled) and [call for call, _ in settled[:6]] == [5, 4, 3, 2, 1, 0]
            and sorted(call for call, _ in settled[6:]) == calls[6:],
            label + ' IP10 each call gets its own answer, as soon as there is one')
    kernel(section['observed'], label + ' IP10 nothing else', 502, 502, providers={'providerCalls': 500}, ADMITTED=1)


def timeout(report, label):
    require(report['unanswered'] == {'outcome': 'pending'}, label + ' IP11 the provider does not answer')
    section = report['timeout']
    require(section['outcome'] == {'value': {'name': 'MoonpoolError', 'code': -32003,
                                             'message': 'no response to storage.get within 30000 ms'}},
            label + ' IP11 the client ends the call after 30 seconds')
    require(section['log'] == [session(A), frame(2, '{"value":null}')] and section['after'] == value(None),
            label + ' IP11 the late answer changes nothing, and the next call is answered')
    require(section['calls'] == [['storage.get', A, 'late']] * 2, label + ' IP11 each call was made once')
    kernel(section['observed'], label + ' IP11 nothing else', 3, 3, providers={'providerCalls': 2}, ADMITTED=1)


LIMITS = 'com.example.limits'
LONGEST = 4_194_304


def limits(report, label):
    """SPEC section 4.8.1. The page sends past the client, which would refuse most of it."""
    at = label + ' IP12'
    section = report['lengths']
    failed = lambda method: {'error': {'code': -32603, 'message': method + ' failed inside the host'}}
    absent = {'result': {'value': None}}
    short = {'11': {'result': PONG}, '13': {'result': {}}, '16': failed('storage.get'), '17': absent, '18': absent}
    require(section['answers'].pop('15') == {'length': LONGEST}
            and {number: {name: part for name, part in answer.items() if name != 'length'}
                 for number, answer in section['answers'].items()} == short,
            at + ' the longest texts and the largest objects pass in both directions, and nothing beyond')
    require(section['sent'] == {'value': ['taken', 'too long', *['taken'] * 6]}, at + ' the library sends no longer text to the host')
    require(section['heard'] == [['storage.set', LIMITS, 'members'], ['storage.get', LIMITS, 'longest'],
                                 ['storage.get', LIMITS, 'longer'], ['storage.get', LIMITS, 'next']],
            at + ' no provider hears of what is too large')
    kernel(section['observed'], at + ' and nobody hears that it was dropped', 8, 7, failures=1, providers={'providerCalls': 4}, ADMITTED=1)

    section = report['calls']
    kernel(section['full'], at + ' 1,100 calls wait besides the six that run', 1107, 1,
           providers={'providerCalls': 1106, 'guestTextsWithoutRoom': 94}, DELIVERED=1201, ADMITTED=1)
    require(section['waits'] == {'outcome': 'pending', 'heard': 6} and section['next'] == value(None),
            at + ' the calls that run keep their places when their document has ended')
    require(section['calls'] == [['storage.get', LIMITS, key] for key in [*'123456', 'next']],
            at + ' those that waited have never begun')
    kernel(section['observed'], at + ' every text is accounted for', 1109, 3, '2',
           providers={'providerCalls': 1107, 'guestTextsWithoutRoom': 94, 'staleProviderAnswers': 1106}, DELIVERED=1203, ADMITTED=2)

    section = report['units']
    require(section['running'] == 1, at + ' one of the longest texts takes all the places')
    kernel(section['full'], at + ' the host holds 9,437,184 units besides', 5, 1,
           providers={'providerCalls': 4, 'guestTextsWithoutRoom': 1}, DELIVERED=6, ADMITTED=1)
    require(section['calls'] == [['storage.get', LIMITS, key] for key in '1234'], at + ' all that had room are carried out')
    kernel(section['observed'], at + ' and answered', 5, 5, providers={'providerCalls': 4, 'guestTextsWithoutRoom': 1}, DELIVERED=6, ADMITTED=1)

    section = report['requests']
    refused = lambda reason: {'name': 'MoonpoolError', 'code': -32007, 'message': 'Host unavailable', 'data': {'reason': reason}}
    require(section['meanwhile'] == value(None), at + ' no other call waits for a request')
    require(section['reset'] == {'value': {'value': {}}}
            and section['one'] == section['two'] == {'value': [refused('sessionReset')] * 10},
            at + ' a reset ends the requests of the whole app, and also those that wait')
    require(section['connections'] == {'running': 6, 'after the reset': 6} and section['next'] == {'value': refused('network')},
            at + ' one that runs keeps its place until it has ended, and one that waited was never sent')
    for seen, texts in zip(section['observed'], [14, 11]):
        kernel(seen, at + ' nothing else', texts, texts, providers={'providerCalls': texts - 1}, ADMITTED=1)

    section = report['answers']
    six = [str(number) for number in range(2, 8)]
    require(section['two short ones'] == {'asked': six, 'answered': [1, 2, 3], 'last': section['two short ones']['last']},
            at + ' short answers do not wait for each other, and their calls keep their places until they have left')
    require(section['a long one']['asked'] == [*six, '8', '9'] and section['a long one']['answered'] == [1, 2, 3, 4]
            and section['a long one']['last'] > 100_000 and section['it has left']['answered'] == [1, 2, 3, 4, 5],
            at + ' one long answer is on its way at a time, and what comes after it waits')
    require(section['the next document']['answered'] == [1, 2, 3, 4, 5, 1], at + ' but not the next document')


def queues(report, label):
    sections = [report[name] for name in ['page', 'documents', 'busy', 'values', 'timeout', 'engineClosed']]
    require(all(section['onRuntimeQueue'] is True for section in sections + report['vectors']['portals']),
            label + " IP04 each call comes on its runtime's own queue")


def verify(report, label):
    bridge.build(report, label, 'IP01')
    for check in [manifests, page, exchanges, failures, documents, values, partitions, order, timeout, limits, queues]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'providers-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    bridge.both_builds(first, repeat)
    print(f"{bridge.checks} T43 provider checks passed on iOS {first['device']['os']} ({first['device']['model']}).")


if __name__ == '__main__':
    main()
