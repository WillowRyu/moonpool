"""Verify retained T43 provider reports against the README criteria IP01-IP11.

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
             for answer in section.pop('texts')] == [(1, generation, True) for generation in ['1', '3', '4']],
            at + ' three of the four documents asked, and each was answered as a new one')
    require(section == {'asked': ['first'], 'otherWaited': True, 'receiveEvaluations': 5, 'providerCalls': 1,
                        'staleProviderCalls': 1, 'staleProviderAnswers': 1},
            at + ' a document is replaced after its provider has begun or before that, and then it never begins')

    section = report['busy']
    heard = [call[2] for call in section['calls']]
    require(section['calls'] == [['storage.set', A, key, text(key)] for key in heard] and section['stored'] == heard
            and len(set(heard)) == len(heard), at + ' what was started is exactly what is stored, once each')
    visits = 5
    serves(section['observed'], at + ' after five documents', str(visits + 1))
    runtime, channel = section['observed']['runtime'], section['observed']['channel']
    require(runtime['providerCalls'] == len(heard) and runtime['failedProviderCalls'] == 0
            and channel['ADMITTED'] == visits + 1, at + ' five documents left')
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
    calls = range(500)
    require(section['heard'] == [str(call) for call in calls], label + ' IP10 the provider hears the calls in their order')
    require(section['meanwhile'] == {'same Portal': {'value': {'value': PONG}}, 'other Portal': value(None)},
            label + ' IP10 nobody waits for them')
    require(section['settled'] == {'value': [[call, call] for call in reversed(calls)]},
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


def queues(report, label):
    sections = [report[name] for name in ['page', 'documents', 'busy', 'values', 'timeout', 'engineClosed']]
    require(all(section['onRuntimeQueue'] is True for section in sections + report['vectors']['portals']),
            label + " IP04 each call comes on its runtime's own queue")


def verify(report, label):
    bridge.build(report, label, 'IP01')
    for check in [manifests, page, exchanges, failures, documents, values, partitions, order, timeout, queues]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'providers-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    print(f"{bridge.checks} T43 provider checks passed on iOS {first['device']['os']} ({first['device']['model']}).")


if __name__ == '__main__':
    main()
