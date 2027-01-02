"""Verify retained T37 reports against the README criteria and shared vectors.

Usage: python3 native/ios/verify_t37.py [results-directory]
Run `pnpm run build:native` first: I01 compares the packaged bundle with it.
"""
from pathlib import Path
import json
import sys

from build import HOST_SCRIPTS, ROOT, VECTORS as VECTOR_FILES, source_files
from simulator import evidence

ANDROID = ROOT.parent / 'android'
VECTORS = {key: value for path in VECTOR_FILES.values() for key, value in json.loads(path.read_text()).items()}
PRIMITIVES = ['queueMicrotask', 'setTimeout', 'clearTimeout', 'console', 'TextEncoder',
              'structuredClone', 'window', 'document', 'android']
CYCLES = 5
RELEASED = {'context': True, 'virtualMachine': True}
checks = 0


def require(condition, label):
    global checks
    if not condition:
        raise AssertionError(label)
    checks += 1


def outputs(key):
    return [text for vector in VECTORS[key] for text in vector['outputs']]


def not_initialized(number, generation):
    return (f'{{"jsonrpc":"2.0","id":{number},"error":{{"code":-32005,"message":"portal.initialize must be the first '
            f'request on the connection"}},"documentGeneration":"{generation}"}}')


def configured(document):
    """What the context itself says of a configured runtime that serves this document."""
    return {'phase': 'configured', 'document': document, 'sink': True, 'diagnostics': 1}


def texts_with_generation(entry, label):
    require(entry['textGenerations'] == [json.loads(text)['documentGeneration'] for text in entry['texts']],
            label + ' every host text came with its own generation')


def callbacks_on_own_queue(entry, label):
    callbacks = entry['callbacks']
    require(entry['queueLabel'] == f"org.moonpool.host.portal.{entry['runtimeId']}",
            label + ' runtime queue label')
    require(callbacks['queues'] == [entry['queueLabel']], label + ' callbacks ran only on the runtime queue')
    require(callbacks['mainThreadCallbacks'] == 0 and callbacks['foreignQueueCallbacks'] == 0,
            label + ' no main-thread or foreign-queue callbacks')


def closed_quietly(entry, label):
    require(entry['phase'] == 'RETIRED' and entry['terminated'] is True,
            label + ' terminal phase and finished work')
    require(entry['release'] == RELEASED, label + ' context and virtual machine released')
    require(entry['released'] is True, label + ' runtime object released')


def retired_cleanly(entry, label):
    require(entry['retireCause'] == 'REQUESTED' and entry['failure'] is None, label + ' retired on request')
    require(entry['counters']['lateTextsDropped'] == 0, label + ' no host text was cut off')
    closed_quietly(entry, label)


def verify(report, context):
    require(report.get('run') == context, context + ' report is from the named run')
    # I01: among other things, the packaged bundle is the shared T35 artifact, byte for byte.
    for name, passed in evidence(report, HOST_SCRIPTS | VECTOR_FILES, source_files()).items():
        require(passed, f'{context} I01 {name}')

    # I02/I03: one engine per process; no feature negotiation on iOS.
    require(report['connection'] == {'result': 'connected'}, context + ' I02 connected')
    require(report['secondConnection'] == {'result': 'refused', 'reason': 'ALREADY_CONNECTED'},
            context + ' I03 second connection refused')

    a, b = report['a'], report['b']
    check = a['loadCheck']
    # I04/I05: recorded primitives, bundle identity, well-formed check and microtasks.
    # The app's report writer sorts keys, so compare the names, not their order.
    require(sorted(check['primitivesBeforeAdapter']) == sorted(PRIMITIVES), context + ' I04 primitives recorded')
    require(check['protocolVersion'] == '0.2' and check['endpointFactory'] == 'function'
            and check['wellFormedText'] is True, context + ' I02/I05 host bundle and required features')
    require(check['microtask'] == {'order': [1, 2, 3], 'capturedDiagnostics': 1},
            context + ' I05 microtask order and host-only diagnostic, settled within the call')
    require(a['stateBeforeConfiguration'] ==
            {'phase': 'loaded', 'document': None, 'sink': False, 'diagnostics': 1},
            context + ' I05 no document after loading')

    # I06: no guest authority before configuration.
    require(a['admissionBeforeConfiguration'] is None, context + ' I06 no document admitted')
    require(a['beforeConfiguration'] == 'REFUSED_NOT_CONFIGURED', context + ' I06 refused')
    require(a['receiveEvaluationsBeforeConfiguration'] == 0 and a['textsBeforeConfiguration'] == 0,
            context + ' I06 nothing evaluated or emitted')
    require(a['counters']['refusedBeforeConfiguration'] == 1, context + ' I06 refusal counted')

    # I07: a configuration the kernel cannot use retires the runtime.
    bad = report['unusableConfiguration']
    require(bad['retireCause'] == 'CONFIGURE_FAILED' and bad['configured'] is False
            and bad['failure'] == 'TypeError', context + ' I07 configuration failed')
    require(bad['afterFailure'] == 'DROPPED_RETIRED' and bad['texts'] == [], context + ' I07 terminal')
    closed_quietly(bad, context + ' I07')

    # I14: the environment changes only after configuration, and only as the kernel knows it.
    change = report['unusableChange']
    require(change['beforeConfiguration'] == 'notConfigured' and change['configured'] is True,
            context + ' I14 no change before configuration')
    require(change['retireCause'] == 'NOTIFICATION_FAILED' and change['failure'] == 'TypeError'
            and change['texts'] == [], context + ' I14 a change the kernel refuses is terminal')
    closed_quietly(change, context + ' I14')

    # I08: exact outputs, including the silent wrong-generation frame.
    require(a['admitted'] == VECTORS['documentGeneration'], context + ' I08 first document')
    require(a['deliveries'] == ['QUEUED'] * len(VECTORS['a']), context + ' I08 deliveries queued')
    require(a['texts'] == outputs('a'), context + ' I08 exact vector outputs')
    require(a['stateAfterVectors'] == configured('1'), context + ' I08 configured state')
    require(a['counters']['receiveEvaluations'] == len(VECTORS['a'])
            and a['counters']['hostTexts'] == len(outputs('a')), context + ' I08 counts')

    # I09: separate runtimes; B answers after A retires.
    require(b['texts'] == outputs('b') + outputs('bAfterARetired'), context + ' I09 B outputs')
    require(b['deliveriesAfterARetired'] == ['QUEUED'], context + ' I09 B still live')
    require(a['runtimeId'] != b['runtimeId'] and a['queueLabel'] != b['queueLabel'],
            context + ' I09 distinct runtimes and queues')
    require('\U0001F319\\ud800' in b['texts'][0],
            context + ' I09 astral character and escaped lone surrogate crossed both directions')

    # I05: A's virtual machine was freed when A retired while B was still live,
    # so the two runtimes did not share one.
    require(a['release']['virtualMachine'] is True and b['deliveriesAfterARetired'] == ['QUEUED'],
            context + ' I05 A had its own virtual machine')

    # I10: retirement is terminal and frees the realm.
    retired_cleanly(a, context + ' I10 A')
    retired_cleanly(b, context + ' I10 B')
    require(a['afterRetirement'] == 'DROPPED_RETIRED' and a['stateAfterRetirement'] is None,
            context + ' I10 delivery dropped and state unavailable')
    require(a['admissionAfterRetirement'] is None, context + ' I10 no document admitted')
    require(a['counters']['droppedAfterRetirement'] >= 1, context + ' I10 drop counted')
    busy = report['retireWhileBusy']
    counters = busy['counters']
    require(busy['retireCause'] == 'REQUESTED' and busy['failure'] is None, context + ' I10 busy retired on request')
    closed_quietly(busy, context + ' I10 busy')
    require(busy['deliveries'] == ['QUEUED'] * len(VECTORS['a']), context + ' I10 busy deliveries queued')
    require(busy['texts'] == outputs('a')[:1] and counters['hostTexts'] == 1,
            context + ' I10 no host text after retiring')
    # JavaScriptCore answers within the evaluating call, so the first output
    # reached the listener before the second delivery was evaluated. Every
    # delivery queued behind the callback is dropped without evaluation.
    require(counters['receiveEvaluations'] == 1
            and counters['droppedAfterRetirement'] == len(VECTORS['a']) - 1
            and counters['lateTextsDropped'] == 0, context + ' I10 queued deliveries dropped unevaluated')

    # I11: fresh state on every cycle, and each retired runtime is freed.
    cycles = report['cycles']
    require(len(cycles) == CYCLES, context + ' I11 cycle count')
    ids = [cycle['runtimeId'] for cycle in cycles]
    require(ids == sorted(set(ids)) and ids[0] > change['runtimeId'] > bad['runtimeId'],
            context + ' I11 new runtime each time')
    for index, cycle in enumerate(cycles):
        label = f'{context} I11 cycle {index + 1}'
        require(cycle['deliveries'] == ['QUEUED'] * len(VECTORS['cycle']), label + ' deliveries queued')
        require(cycle['texts'] == outputs('cycle'), label + ' request id 1 accepted again')
        retired_cleanly(cycle, label)

    # I13: one document after another in the same runtime.
    replaced = report['replacement']
    counters = replaced['counters']
    require(replaced['first'] == '1' and replaced['deliveries'] == ['QUEUED'] * len(VECTORS['a']),
            context + ' I13 the first document sent its texts in time')
    require(replaced['replacing'] == {'queuedBefore': 'QUEUED', 'second': '2', 'sentAfter': 'DROPPED_STALE'},
            context + ' I13 the runtime numbers its documents and at once drops text for the first')
    require(replaced['texts'] == outputs('a')[:1] + outputs('secondDocument'),
            context + ' I13 exact outputs; none of the first document after its replacement')
    require(replaced['stateOfSecond'] == configured('2')
            and replaced['secondDeliveries'] == ['QUEUED'] * len(VECTORS['secondDocument']),
            context + ' I13 the second document is current')
    require(replaced['whileEvaluating'] == {'sent': 'QUEUED', 'third': '3', 'state': configured('3')}
            and counters['staleHostTexts'] == 1, context + ' I13 the answer to a document that was replaced meanwhile is dropped')
    require(replaced['sentToEnded'] == 'DROPPED_STALE' and replaced['stateAfterEnd'] == configured(None),
            context + ' I13 a document can end without a successor')
    # As in the busy case, only the first text was evaluated before the replacement. The others, one more
    # queued before it, one sent after it, and one sent to the ended third document were dropped.
    require(counters['receiveEvaluations'] == 1 + len(VECTORS['secondDocument']) + 1
            and counters['staleGuestTexts'] == len(VECTORS['a']) - 1 + 3, context + ' I13 dropped text was not evaluated')
    retired_cleanly(replaced, context + ' I13')

    # I15: SPEC section 4.8.1.
    limits = report['limits']
    require(limits['texts sent'] == ['QUEUED'] * 1100 + ['DROPPED_NO_ROOM'] and limits['none has gone'] == 'DROPPED_NO_ROOM',
            context + ' I15 1,100 texts have room, and an answer that has not left takes the room of its text')
    require(limits['one has gone'] == ['QUEUED', 'DROPPED_NO_ROOM'], context + ' I15 an answer that has left makes room for one')
    # 4,194,305 units; twice 4,194,304 and 1,048,576, which are 9,437,184; and one short text.
    require(limits['units sent'] == ['DROPPED_TOO_LONG'] + ['QUEUED'] * 3 + ['DROPPED_NO_ROOM'],
            context + ' I15 9,437,184 units have room, and nothing of the document before still counts')
    require([limits[name] for name in ['first', 'second', 'third']] == ['1', '2', '3'] and limits['longest'] == 'QUEUED'
            and limits['texts'] == 1102 and limits['textGenerations'] == ['1', '3'] and limits['lastText'] == not_initialized(1, 3),
            context + ' I15 a text of 4,194,304 units is answered')
    counted = limits['counters']
    require([counted[name] for name in ['tooLongGuestTexts', 'guestTextsWithoutRoom', 'receiveEvaluations', 'hostTexts',
                                        'staleGuestTexts', 'staleHostTexts']]
            == [1, 4, 1102, 1102, 3, 0], context + ' I15 nothing else was dropped, and the texts of the second document went unread')
    retired_cleanly(limits, context + ' I15')

    # I16: one request to close after the other.
    closes = report['closeRequests']
    heard = ['1: one', '1: two', '2: four', '2: five']
    require([closes[name] for name in ['first', 'second']] == ['1', '2'] and closes['sent'] == ['QUEUED'] * 7
            and closes['heard'] == [heard[:count] for count in [1, 2, 3, 3, 4]],
            context + ' I16 a request to close waits for the one before, unless the document of that one has ended')
    counted = closes['counters']
    require([counted[name] for name in ['receiveEvaluations', 'hostTexts', 'staleGuestTexts']] == [6, 6, 1]
            and closes['textGenerations'] == ['1'] * 3 + ['2'] * 3, context + ' I16 the kernel has read nothing meanwhile')
    retired_cleanly(closes, context + ' I16')

    # I17: six calls have a place, and the seventh has its answer before it gets one.
    early = report['answeredEarly']
    require([early[name] for name in ['first', 'second']] == ['1', '2'] and early['sent'] == ['QUEUED'] * 9
            and early['calls'] == {'asked': 7, 'begun': 6, 'stale': 7}, context + ' I17 an answer that nobody hears counts once')
    retired_cleanly(early, context + ' I17')

    # I12: callback queues, engine close and reconnection.
    closing = report['engineClose']
    live = closing['live']
    callbacks_on_own_queue(limits, context + ' I12 limits')
    callbacks_on_own_queue(closes, context + ' I12 requests to close')
    callbacks_on_own_queue(early, context + ' I12 answers before their calls')
    for label, entry in [('A', a), ('B', b), ('unusable', bad), ('change', change), ('replaced', replaced),
                         ('busy', busy), ('live', live)] + [(f'cycle {i + 1}', c) for i, c in enumerate(cycles)]:
        callbacks_on_own_queue(entry, f'{context} I12 {label}')
        texts_with_generation(entry, f'{context} I08 {label}')
    require(live['retireCause'] == 'ENGINE_CLOSED' and live['texts'] == outputs('a')[:1],
            context + ' I12 engine close retired the live runtime')
    closed_quietly(live, context + ' I12 live runtime')
    require(closing['closedOn'] == live['queueLabel'],
            context + ' I12 the engine finished closing after the last runtime closed')
    require(closing['createAfterClose'] == 'closed' and closing['reconnect'] == {'result': 'connected'},
            context + ' I12 closed engine refuses runtimes; reconnection works')


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    first, repeat = (json.loads((directory / f'ios-{run}.json').read_text()) for run in ['first', 'repeat'])
    verify(first, 'first')
    verify(repeat, 'repeat')
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    require(first['device'] == repeat['device'], 'same device configuration')
    # The same inputs give the same host text on both platforms.
    android = json.loads((ANDROID / 'results/android-first.json').read_text())
    require(first['a']['texts'] == android['a']['texts'] and first['b']['texts'] == android['b']['texts'],
            'iOS and Android emitted identical host text')
    print(f"{checks} T37 checks passed on iOS {first['device']['os']} ({first['device']['model']}).")
    print('Primitives before the adapter: ' + json.dumps(first['a']['loadCheck']['primitivesBeforeAdapter']))
    print('Toolchain: ' + json.dumps(first['buildMetadata']['toolchain']))


if __name__ == '__main__':
    main()
