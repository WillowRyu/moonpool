"""Verify retained T36 reports against the README criteria and shared vectors.

Usage: python3 native/android/verify_t36.py [results-directory]
Run `pnpm run build:native` first: A01 compares the packaged bundle with it.
"""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[1]
ASSETS = ROOT / 'reference-app/src/main/assets'
# T37 pins t36-vectors.json too, so the cases for a second document have their own file.
VECTORS = {key: value for name in ['t36-documents.json', 't36-vectors.json']
           for key, value in json.loads((ASSETS / name).read_text(encoding='utf-8')).items()}
PRIMITIVES = ['queueMicrotask', 'setTimeout', 'clearTimeout', 'console', 'TextEncoder',
              'structuredClone', 'window', 'document', 'android']
CYCLES = 5
CLOSED_ISOLATE = 'IllegalStateException'
# JavaScriptEngine 1.1.1 does not throw when posting to a closed port, so the
# absent host text after retirement is the port evidence; see retireWhileBusy.
CLOSED_PORT = 'accepted'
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


def not_initialized(number, generation):
    return (f'{{"jsonrpc":"2.0","id":{number},"error":{{"code":-32005,"message":"portal.initialize must be the first '
            f'request on the connection"}},"documentGeneration":"{generation}"}}')


def texts_with_generation(entry, label):
    require(entry['textGenerations'] == [json.loads(text)['documentGeneration'] for text in entry['texts']],
            label + ' every host text came with its own generation')


def callbacks_on_own_worker(entry, label):
    callbacks = entry['callbacks']
    require(callbacks['threads'] == [f"MoonpoolPortalHost-{entry['runtimeId']}"],
            label + ' callbacks ran only on the runtime worker')
    require(callbacks['mainThreadCallbacks'] == 0 and callbacks['foreignThreadCallbacks'] == 0,
            label + ' no main-thread or foreign-thread callbacks')


def closed_quietly(entry, label):
    counters = entry['counters']
    require(entry['phase'] == 'RETIRED' and entry['terminated'] is True,
            label + ' terminal phase and terminated executor')
    require(counters['closeFailures'] == 0 and counters['listenerFailures'] == 0,
            label + ' quiet close and no listener failure')
    # The closed isolate must refuse new work; the port result is recorded as observed.
    require(entry['closeCheck']['isolateAfterClose'] == CLOSED_ISOLATE,
            label + ' closed isolate refuses evaluation')
    require(entry['closeCheck']['portAfterClose'] == CLOSED_PORT, label + ' closed port outcome')


def retired_cleanly(entry, label):
    require(entry['retireCause'] == 'REQUESTED', label + ' retired on request')
    closed_quietly(entry, label)


def verify(report, context):
    require(report.get('complete') is True and 'error' not in report, context + ' completed')
    meta = report['buildMetadata']

    # A01: the packaged bundle is the shared T35 artifact, byte for byte.
    require(meta['packaged']['assets/moonpool/host.js'] ==
            sha256(WORKSPACE / 'native-runtime/dist/host/host.js'), context + ' A01 host bundle')
    require(meta['packaged']['assets/moonpool/host-adapter.js'] ==
            sha256(ROOT / 'host-runtime/src/main/assets/moonpool/host-adapter.js'), context + ' A01 adapter')
    for name, digest in meta['sources'].items():
        require(sha256(ROOT / name) == digest, context + ' A01 source ' + name)

    # A02/A03: required features and one engine per process.
    require(report['supported'] is True and report['connection'] == {'result': 'connected'},
            context + ' A02 supported and connected')
    features = report['features']
    require(all(features['JS_FEATURE_' + name] for name in
                ['PROMISE_RETURN', 'MESSAGE_PORTS', 'EVALUATE_WITHOUT_TRANSACTION_LIMIT', 'EVALUATE_FROM_FD']),
            context + ' A02 required features')
    require(report['secondConnection'] == {'result': 'refused', 'reason': 'ALREADY_CONNECTED'},
            context + ' A03 second connection refused')

    a, b = report['a'], report['b']
    check = a['loadCheck']
    # A04/A05: recorded primitives, bundle identity and the microtask adapter.
    require(list(check['primitivesBeforeAdapter']) == PRIMITIVES, context + ' A04 primitives recorded')
    require(check['protocolVersion'] == '0.2' and check['endpointFactory'] == 'function'
            and check['namedPorts'] is True, context + ' A05 host bundle loaded')
    require(check['microtask'] == {'order': [1, 2, 3], 'capturedDiagnostics': 1},
            context + ' A05 microtask order and host-only diagnostic')
    require(a['stateBeforeConfiguration'] ==
            {'phase': 'loaded', 'document': None, 'port': False, 'diagnostics': 1},
            context + ' A05 no document after loading')

    # A06: no guest authority before configuration.
    require(a['admissionBeforeConfiguration'] is None, context + ' A06 no document admitted')
    require(a['beforeConfiguration'] == 'REFUSED_NOT_CONFIGURED', context + ' A06 refused')
    require(a['receiveEvaluationsBeforeConfiguration'] == 0 and a['textsBeforeConfiguration'] == 0,
            context + ' A06 nothing evaluated or emitted')
    require(a['counters']['refusedBeforeConfiguration'] == 1, context + ' A06 refusal counted')

    # A07: a configuration the kernel cannot use retires the runtime.
    bad = report['unusableConfiguration']
    require(bad['retireCause'] == 'CONFIGURE_FAILED' and bad['configured'] is False,
            context + ' A07 configuration failed')
    require(bad['afterFailure'] == 'DROPPED_RETIRED' and bad['texts'] == []
            and bad['terminated'] is True and bad['phase'] == 'RETIRED', context + ' A07 terminal')

    # A14: the environment changes only after configuration, and only as the kernel knows it.
    change = report['unusableChange']
    require(change['beforeConfiguration'] == 'IllegalStateException', context + ' A14 no change before configuration')
    require(change['retireCause'] == 'NOTIFICATION_FAILED' and change['texts'] == []
            and change['terminated'] is True and change['phase'] == 'RETIRED',
            context + ' A14 a change the kernel refuses is terminal')

    # A08: exact outputs, including the silent wrong-generation frame.
    require(a['admitted'] == VECTORS['documentGeneration'], context + ' A08 first document')
    require(a['deliveries'] == ['QUEUED'] * len(VECTORS['a']), context + ' A08 deliveries queued')
    require(a['texts'] == outputs('a'), context + ' A08 exact vector outputs')
    require(a['stateAfterVectors'] ==
            {'phase': 'configured', 'document': '1', 'port': True, 'diagnostics': 1},
            context + ' A08 configured state')
    require(a['counters']['receiveEvaluations'] == len(VECTORS['a'])
            and a['counters']['hostTexts'] == len(outputs('a')), context + ' A08 counts')

    # A09: separate runtimes; B answers after A retires.
    require(b['texts'] == outputs('b') + outputs('bAfterARetired'), context + ' A09 B outputs')
    require(b['deliveriesAfterARetired'] == ['QUEUED'], context + ' A09 B still live')
    require(a['runtimeId'] != b['runtimeId'], context + ' A09 distinct runtimes')
    require('\U0001F319\\ud800' in b['texts'][0],
            context + ' A09 astral character and escaped lone surrogate crossed both directions')

    # A10: retirement is terminal.
    retired_cleanly(a, context + ' A10 A')
    retired_cleanly(b, context + ' A10 B')
    require(a['afterRetirement'] == 'DROPPED_RETIRED' and a['stateAfterRetirement'] is None,
            context + ' A10 delivery dropped and state unavailable')
    require(a['admissionAfterRetirement'] is None, context + ' A10 no document admitted')
    require(a['counters']['droppedAfterRetirement'] >= 1, context + ' A10 drop counted')
    busy = report['retireWhileBusy']
    busy_counters = busy['counters']
    retired_cleanly(busy, context + ' A10 busy')
    require(busy['deliveries'] == ['QUEUED'] * len(VECTORS['a']), context + ' A10 busy deliveries queued')
    require(busy['texts'] == outputs('a')[:1] and busy_counters['hostTexts'] == 1,
            context + ' A10 no host text after retiring')
    require(busy_counters['receiveEvaluations'] == 1 and busy_counters['staleGuestTexts'] == len(VECTORS['a']) - 1,
            context + ' A10 no text that waited was read')
    # The driver holds the executor before retiring. By then the isolate has also
    # said that it has read the first text.
    require(busy_counters['lateMessagesDropped'] == 1, context + ' A10 what the isolate sent before was dropped')

    # A11: fresh state on every cycle.
    cycles = report['cycles']
    require(len(cycles) == CYCLES, context + ' A11 cycle count')
    ids = [cycle['runtimeId'] for cycle in cycles]
    require(ids == sorted(set(ids)) and ids[0] > change['runtimeId'] > bad['runtimeId'],
            context + ' A11 new runtime each time')
    for index, cycle in enumerate(cycles):
        label = f'{context} A11 cycle {index + 1}'
        require(cycle['texts'] == outputs('cycle'), label + ' request id 1 accepted again')
        retired_cleanly(cycle, label)

    # A13: one document after another in the same runtime.
    replaced = report['replacement']
    replaced_counters = replaced['counters']
    require(replaced['first'] == '1' and replaced['deliveries'] == ['QUEUED'] * len(VECTORS['a']),
            context + ' A13 the first document sent its texts in time')
    require(replaced['replacing'] == {'queuedBefore': 'QUEUED', 'second': '2', 'sentAfter': 'DROPPED_STALE'},
            context + ' A13 the runtime numbers its documents and at once drops text for the first')
    require(replaced['texts'] == outputs('a')[:1] + outputs('secondDocument'),
            context + ' A13 exact outputs; none of the first document after its replacement')
    require(replaced['stateOfSecond'] == {'phase': 'configured', 'document': '2', 'port': True, 'diagnostics': 1},
            context + ' A13 the second document is current')
    require(replaced['secondDeliveries'] == ['QUEUED'] * len(VECTORS['secondDocument']),
            context + ' A13 second deliveries queued')
    require(replaced['sentToEnded'] == 'DROPPED_STALE' and replaced['stateAfterEnd']
            == {'phase': 'configured', 'document': None, 'port': True, 'diagnostics': 1},
            context + ' A13 a document can end without a successor')
    # All that waited behind the first, one sent after the replacement, and one sent to the ended second document.
    require(replaced_counters['staleGuestTexts'] == len(VECTORS['a']) + 2 and replaced_counters['receiveEvaluations']
            == 1 + len(VECTORS['secondDocument']), context + ' A13 dropped text was not evaluated')
    retired_cleanly(replaced, context + ' A13')

    # A15: SPEC section 4.8.1.
    limits = report['limits']
    require(limits['texts sent'] == ['QUEUED'] * 1100 + ['DROPPED_NO_ROOM'] and limits['none has gone'] == 'DROPPED_NO_ROOM',
            context + ' A15 1,100 texts have room, and an answer that has not left takes the room of its text')
    require(limits['one has gone'] == ['QUEUED', 'DROPPED_NO_ROOM'], context + ' A15 an answer that has left makes room for one')
    # 4,194,305 units; twice 4,194,304 and 1,048,576, which are 9,437,184; and one short text.
    require(limits['units sent'] == ['DROPPED_TOO_LONG'] + ['QUEUED'] * 3 + ['DROPPED_NO_ROOM'],
            context + ' A15 9,437,184 units have room, and nothing of the document before still counts')
    require([limits[name] for name in ['first', 'second', 'third']] == ['1', '2', '3'] and limits['longest'] == 'QUEUED'
            and limits['texts'] == 1102 and limits['textGenerations'] == ['1', '3'] and limits['lastText'] == not_initialized(1, 3),
            context + ' A15 a text of 4,194,304 units is answered')
    counted = limits['counters']
    require([counted[name] for name in ['tooLongGuestTexts', 'guestTextsWithoutRoom', 'receiveEvaluations', 'hostTexts']]
            == [1, 4, 1103, 1102], context + ' A15 nothing else was dropped')
    require(counted['staleHostTexts'] == 1 and counted['staleGuestTexts'] == 2,
            context + ' A13 the answer to the text that the isolate was reading was dropped, and those that waited')
    retired_cleanly(limits, context + ' A15')

    # A12: callback threads, engine close and reconnection.
    closing = report['engineClose']
    live = closing['live']
    for label, entry in [('A', a), ('B', b), ('unusable', bad), ('change', change), ('replaced', replaced),
                         ('busy', busy), ('live', live)] + [(f'cycle {i + 1}', c) for i, c in enumerate(cycles)]:
        callbacks_on_own_worker(entry, f'{context} A12 {label}')
        texts_with_generation(entry, f'{context} A08 {label}')
    callbacks_on_own_worker(limits, context + ' A12 limits')
    require(live['retireCause'] == 'ENGINE_CLOSED' and live['texts'] == outputs('a')[:1],
            context + ' A12 engine close retired the live runtime')
    closed_quietly(live, context + ' A12 live runtime')
    require(closing['closedOn'] == f"MoonpoolPortalHost-{live['runtimeId']}",
            context + ' A12 sandbox closed after the last runtime closed')
    require(closing['createAfterClose'] == 'IllegalStateException'
            and closing['reconnect'] == {'result': 'connected'},
            context + ' A12 closed engine refuses runtimes; reconnection works')
    for module, counts in meta['lint'].items():
        require(counts.get('Error', 0) == 0 and counts.get('Fatal', 0) == 0, f'{context} A01 lint {module}')
    return meta, report


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    first_meta, first = verify(json.loads((directory / 'android-first.json').read_text()), 'first')
    repeat_meta, repeat = verify(json.loads((directory / 'android-repeat.json').read_text()), 'repeat')
    require(first_meta == repeat_meta, 'both runs used the same build')
    require(first['webView'] == repeat['webView'] and first['os'] == repeat['os'], 'same device configuration')
    print(f"{checks} T36 checks passed on Android {first['os']} / WebView {first['webView']}.")
    print('Primitives before the adapter: ' + json.dumps(first['a']['loadCheck']['primitivesBeforeAdapter']))
    print('Features: ' + json.dumps(first['features']))


if __name__ == '__main__':
    main()
