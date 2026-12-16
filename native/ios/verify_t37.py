"""Verify retained T37 reports against the README criteria and shared vectors.

Usage: python3 native/ios/verify_t37.py [results-directory]
Run `pnpm run build:native` first: I01 compares the packaged bundle with it.
"""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
ANDROID = ROOT.parent / 'android'
VECTORS_PATH = ANDROID / 'reference-app/src/main/assets/t36-vectors.json'
VECTORS = json.loads(VECTORS_PATH.read_text())
PRIMITIVES = ['queueMicrotask', 'setTimeout', 'clearTimeout', 'console', 'TextEncoder',
              'structuredClone', 'window', 'document', 'android']
CYCLES = 5
RESOURCE_BUNDLE = 'MoonpoolHostRuntime_MoonpoolHostRuntime.bundle'
RELEASED = {'context': True, 'virtualMachine': True}
checks = 0


def require(condition, label):
    global checks
    if not condition:
        raise AssertionError(label)
    checks += 1


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def outputs(key):
    return [text for vector in VECTORS[key] for text in vector['outputs']]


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
    require(report.get('complete') is True and 'error' not in report, context + ' completed')
    require(report.get('run') == context, context + ' report is from the named run')
    meta = report['buildMetadata']

    # I01: the packaged bundle is the shared T35 artifact, byte for byte.
    packaged = meta['packaged']
    require(packaged[f'{RESOURCE_BUNDLE}/moonpool/host.js'] ==
            sha256(WORKSPACE / 'native-runtime/dist/host/host.js'), context + ' I01 host bundle')
    require(packaged[f'{RESOURCE_BUNDLE}/moonpool/host-adapter.js'] ==
            sha256(ROOT / 'Sources/MoonpoolHostRuntime/Resources/moonpool/host-adapter.js'),
            context + ' I01 adapter')
    require(packaged['t36-vectors.json'] == sha256(VECTORS_PATH), context + ' I01 shared vectors')
    for name, digest in meta['sources'].items():
        require(sha256(ROOT / name) == digest, context + ' I01 source ' + name)
    require(meta['warnings'] == {'library': [], 'app': []}, context + ' I01 Swift 6 build without warnings')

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
            {'phase': 'loaded', 'endpoint': False, 'sink': False, 'diagnostics': 1},
            context + ' I05 no endpoint after loading')

    # I06: no guest authority before configuration.
    require(a['beforeConfiguration'] == 'REFUSED_NOT_CONFIGURED', context + ' I06 refused')
    require(a['receiveEvaluationsBeforeConfiguration'] == 0 and a['textsBeforeConfiguration'] == 0,
            context + ' I06 nothing evaluated or emitted')
    require(a['counters']['refusedBeforeConfiguration'] == 1, context + ' I06 refusal counted')

    # I07: an invalid generation retires the runtime.
    bad = report['invalidGeneration']
    require(bad['retireCause'] == 'CONFIGURE_FAILED' and bad['configured'] is False
            and bad['failure'] == 'TypeError', context + ' I07 configuration failed')
    require(bad['afterFailure'] == 'DROPPED_RETIRED' and bad['texts'] == [], context + ' I07 terminal')
    closed_quietly(bad, context + ' I07')

    # I08: exact outputs, including the silent wrong-generation frame.
    require(a['deliveries'] == ['QUEUED'] * len(VECTORS['a']), context + ' I08 deliveries queued')
    require(a['texts'] == outputs('a'), context + ' I08 exact vector outputs')
    require(a['stateAfterVectors'] ==
            {'phase': 'configured', 'endpoint': True, 'sink': True, 'diagnostics': 1},
            context + ' I08 configured state')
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
    require(a['counters']['droppedAfterRetirement'] >= 1, context + ' I10 drop counted')
    busy = report['retireWhileBusy']
    counters = busy['counters']
    require(busy['retireCause'] == 'REQUESTED' and busy['failure'] is None, context + ' I10 busy retired on request')
    closed_quietly(busy, context + ' I10 busy')
    require(busy['deliveries'] == ['QUEUED'] * len(VECTORS['a']), context + ' I10 busy deliveries queued')
    require(busy['texts'] == outputs('a')[:1] and busy['textsAfterRetiring'] == 0
            and counters['hostTexts'] == 1, context + ' I10 no host text after retiring')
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
    require(ids == sorted(set(ids)) and ids[0] > bad['runtimeId'], context + ' I11 new runtime each time')
    for index, cycle in enumerate(cycles):
        label = f'{context} I11 cycle {index + 1}'
        require(cycle['deliveries'] == ['QUEUED'] * len(VECTORS['cycle']), label + ' deliveries queued')
        require(cycle['texts'] == outputs('cycle'), label + ' request id 1 accepted again')
        retired_cleanly(cycle, label)

    # I12: callback queues, engine close and reconnection.
    closing = report['engineClose']
    live = closing['live']
    for label, entry in [('A', a), ('B', b), ('invalid', bad), ('busy', busy), ('live', live)] + [
            (f'cycle {i + 1}', c) for i, c in enumerate(cycles)]:
        callbacks_on_own_queue(entry, f'{context} I12 {label}')
    require(live['retireCause'] == 'ENGINE_CLOSED' and live['texts'] == outputs('a')[:1],
            context + ' I12 engine close retired the live runtime')
    closed_quietly(live, context + ' I12 live runtime')
    require(closing['closedOn'] == live['queueLabel'],
            context + ' I12 the engine finished closing after the last runtime closed')
    require(closing['createAfterClose'] == 'closed' and closing['reconnect'] == {'result': 'connected'},
            context + ' I12 closed engine refuses runtimes; reconnection works')
    return meta, report


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    first_meta, first = verify(json.loads((directory / 'ios-first.json').read_text()), 'first')
    repeat_meta, repeat = verify(json.loads((directory / 'ios-repeat.json').read_text()), 'repeat')
    require(first_meta == repeat_meta, 'both runs used the same build')
    require(first['os'] == repeat['os'] and first['model'] == repeat['model'], 'same device configuration')
    # The same inputs give the same host text on both platforms.
    android = json.loads((ANDROID / 'results/android-first.json').read_text())
    require(first['a']['texts'] == android['a']['texts'] and first['b']['texts'] == android['b']['texts'],
            'iOS and Android emitted identical host text')
    print(f"{checks} T37 checks passed on iOS {first['os']} ({first['model']}).")
    print('Primitives before the adapter: ' + json.dumps(first['a']['loadCheck']['primitivesBeforeAdapter']))
    print('Toolchain: ' + json.dumps(first_meta['toolchain']))


if __name__ == '__main__':
    main()
