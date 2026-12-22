"""Verify retained T39 loader reports against the README criteria IL01-IL21.

IL01-IL14 are part 1 (the loader); IL15-IL21 are part 2 (the store gate).

Usage: python3 native/ios/verify_t39.py [results-directory]
Reads loader-first.json and loader-repeat.json. Origins, store UUIDs, policies
and file digests are recomputed here from the sources, not taken from the
reports. What was sent comes from the fixture server's receipts.
"""
from collections import Counter
from pathlib import Path
import hashlib
import json
import re
import sys
import uuid

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / 'LoaderApp/Fixtures'
APPS = FIXTURES / 'moonpool-apps'
SHARED = ROOT.parent / 'android/loader-app/src/main/assets/t38-vectors.json'
VECTORS = json.loads((FIXTURES / 't39-vectors.json').read_text(encoding='utf-8'))
T38 = json.loads(SHARED.read_text(encoding='utf-8'))
ID = re.compile(r'[a-z0-9]+(\.[a-z0-9-]+)+')
EMPTY = hashlib.sha256(b'').hexdigest()
RULE = 'worker-src-none/1'
A, B = 'com.example.loader.a', 'com.example.loader.b'
HTML, TEXT, JSON_ = ('text/html; charset=utf-8', 'text/plain; charset=utf-8', 'application/json; charset=utf-8')
PATHS = {'main': f'moonpool://{A}/index.html', 'served': f'moonpool://{A}/child.html',
         'nested': f'moonpool://{A}/child.html', 'initialBlank': 'about:blank', 'initialSrcdoc': 'about:srcdoc',
         'replacedBlank': 'about:blank', 'replacedSrcdoc': 'about:srcdoc'}
CHANNELS = {'fetch': 'GET', 'xhr': 'GET', 'beacon': 'POST', 'events': 'GET', 'socket': 'GET', 'form': 'POST'}
ADMISSION = ['unrelated', 'own', 'c', 'd', 'k', 'effects', 'a', 'b', 'p', 'm', 'r', 'z',
             'ignored', 'changing', 'dying', 'other', 'silent']
EMBEDDED = ['frameData', 'frameBlob', 'objectData', 'objectBlob', 'embedData', 'embedBlob']
checks = 0


def require(condition, label):
    global checks
    if not condition:
        raise AssertionError(label)
    checks += 1


def origin(app_id):
    return f'moonpool://{app_id}'


def store_id(app_id):
    """The first 16 bytes of a namespaced SHA-256, marked as an RFC 9562 version 8 UUID."""
    data = bytearray(hashlib.sha256(f'moonpool-v1-{app_id}'.encode('ascii')).digest()[:16])
    data[6] = data[6] & 0x0f | 0x80
    data[8] = data[8] & 0x3f | 0x80
    return str(uuid.UUID(bytes=bytes(data))).upper()


def policy(app_id):
    o = origin(app_id)
    return f"frame-src {o}; worker-src 'none'; object-src 'none'; connect-src {o}; form-action {o}"


def headers(app_id, media_type):
    return {'Content-Type': media_type, 'Content-Security-Policy': policy(app_id), 'X-Content-Type-Options': 'nosniff'}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record(app_id, **changes):
    return {'id': app_id, 'origin': origin(app_id), 'store': store_id(app_id), 'rule': RULE} | changes


def build(report, label):
    """IL01: the reported build is the installed one, built clean from these sources."""
    meta = report['buildMetadata']
    for name, digest in meta['sources'].items():
        require(sha(ROOT / name) == digest, f'{label} IL01 source {name}')
    sources = {str(p.relative_to(ROOT)) for pattern in ['PortalWeb/Package.swift', 'PortalWeb/Sources/**/*.swift',
                                                        'LoaderApp/*.swift', 'LoaderApp/Fixtures/**/*', '*t39*.py']
               for p in ROOT.glob(pattern) if p.is_file()}
    require(sources <= set(meta['sources']), label + ' IL01 every T39 source is recorded')
    expected = {'moonpool-apps/' + str(p.relative_to(APPS)): sha(p) for p in APPS.rglob('*') if p.is_file()}
    expected |= {'t39-vectors.json': sha(FIXTURES / 't39-vectors.json'), 't38-vectors.json': sha(SHARED),
                 'admission.html': sha(FIXTURES / 'admission.html')}
    require(meta['packaged'] == expected, label + ' IL01 every fixture is packaged byte for byte')
    require(report['installed'] == {'executable': meta['executableSha256'], 'packaged': meta['packaged']},
            label + ' IL01 the installed app is the build')
    require(meta['warnings'] == {'library': [], 'app': []}, label + ' IL01 no warnings')
    require(meta['toolchain']['target'] == 'arm64-apple-ios17.0-simulator', label + ' IL01 deployment target')
    device = report['device']
    require(device['name'] == report['simulator'] == 'Moonpool C10 Retirement', label + ' IL01 owned simulator')
    require((device['os'], device['model']) == ('26.4.1', 'iPhone18,1'), label + ' IL01 the claimed iOS version and model')
    require('error' not in report and report['complete'] is True, label + ' IL01 every stage completed')
    text = json.dumps(report)
    require('/Users/' not in text and 'CoreSimulator' not in text, label + ' IL01 no path of the host computer')


def identities(report, label):
    """IL02: the mapping matches an independent computation and both platform parsers."""
    ids = [v['id'] for v in T38['identities']] + VECTORS['identities']
    require([e['id'] for e in report['identities']] == ids, label + ' IL02 every identity')
    valid = [i for i in ids if ID.fullmatch(i)]
    require(valid and len(valid) < len(ids), label + ' IL02 valid and invalid ids')
    for entry in report['identities']:
        name = f"{label} IL02 {entry['id'][:40]!r}"
        if entry['id'] not in valid:
            require(entry == {'id': entry['id'], 'valid': False}, name + ' refused')
            continue
        require(entry == {'id': entry['id'], 'valid': True, 'origin': origin(entry['id']), 'store': store_id(entry['id']),
                          'foundation': f"moonpool|{entry['id']}|nil|nil|/"}, name + ' mapping')
    stores = [e['store'] for e in report['identities'] if e['valid']]
    require(len(stores) == len(set(stores)), label + ' IL02 distinct ids have distinct stores')

    unusual = [i for i in valid if i not in (A, B)]
    require([e['id'] for e in report['origins']] == unusual, label + ' IL02 every unusual id opened')
    for entry in report['origins']:
        name = f"{label} IL02 {entry['id'][:40]!r}"
        require(entry['page'] == {'locationOrigin': origin(entry['id']), 'selfOrigin': origin(entry['id']),
                                  'fetch': 200}, name + ' page origin')
        require(entry['store'] == store_id(entry['id']), name + ' store')


def manifests(report, label):
    """IL03: native reading agrees with the vectors the TS parser and Android also pass."""
    vectors = T38['manifests'] + VECTORS['manifests']
    require(len(report['manifests']) == len(vectors), label + ' IL03 every manifest')
    unrepresentable = 0
    for vector, entry in zip(vectors, report['manifests']):
        if not vector['valid']:
            expected = {'valid': False, 'field': vector['field']}
        elif any(0xd800 <= ord(c) <= 0xdfff for c in vector['entry']):
            unrepresentable += 1
            expected = {'valid': False, 'field': 'unrepresentable'}
        else:
            expected = {'valid': True, 'id': vector['id'], 'entry': vector['entry']}
        require(entry == {'name': vector['name']} | expected, f"{label} IL03 {vector['name']}")
    require(unrepresentable == 1, label + ' IL03 one entry has an unpaired surrogate')


def store_binding(report, label, run):
    """IL04: binding order, refusals of unverifiable stores, and nothing changed by a refusal."""
    model = report['registryModel']
    app = 'com.example.loader.model'
    events = [f'record {store_id(app)}', f'create {store_id(app)}']
    require(model['createThenVerify'] == {'outcomes': ['created', 'verified'], 'events': events, 'records': 1},
            label + ' IL04 record before store, then verify')
    require(model['failedWrite'] == {'outcomes': ['notRecorded'], 'events': [], 'records': 0},
            label + ' IL04 a failed write creates no store')
    require(model['notListed'] == {'outcomes': ['storeUnavailable', 'storeMissing'], 'events': events, 'records': 1},
            label + ' IL04 a store that never appears is not used')
    require(model['simultaneous'] == {'outcomes': ['created', 'verified'], 'events': events, 'records': 1},
            label + ' IL04 two simultaneous first openings')

    def case(app_id):
        return f'com.example.loader.{app_id}'

    zero = '00000000-0000-0000-0000-000000000000'
    broken = {
        'orphanStore': ('unverifiedStore', [], case('orphan'), True),
        'missingStore': ('storeMissing', [record(case('lost'))], case('lost'), False),
        'otherStore': ('bindingConflict', [record(case('moved'), store=zero)], case('moved'), False),
        'otherOrigin': ('bindingConflict', [record(case('rekeyed'), origin='moonpool://com.example.old')],
                        case('rekeyed'), True),
        'duplicateRecord': ('bindingConflict', [record(case('twice')), record(case('twice'))], case('twice'), True),
        'foreignOwner': ('bindingConflict', [record(case('usurper'), store=store_id(case('owned')))],
                         case('owned'), True),
        'otherRule': ('storeIneligible', [record(case('ruleless'), rule='')], case('ruleless'), True),
        'corruptRecords': ('recordsUnreadable', None, case('corrupt'), False),
        'unwritableRecords': ('notRecorded', [], case('unwritable'), False),
        'unreadableFolder': ('notRecorded', [], case('unreadable'), False),
    }
    require(sorted(report['registry']) == sorted(broken), label + ' IL04 every broken binding')
    for name, (outcome, records, app_id, exists) in broken.items():
        entry = report['registry'][name]
        state = {'records': records, 'storeListed': exists}
        require(entry['outcome'] == outcome, f'{label} IL04 {name} refused as {outcome}')
        require(entry['id'] == app_id and entry['before'] == state and entry['after'] == state,
                f'{label} IL04 {name} set up as intended and left unchanged')
        require(entry['fileUnchanged'] is True and entry['otherStoresChanged'] is False,
                f'{label} IL04 {name} touched neither the record file nor any store')

    refusals = {'invalidId': 'invalidID', 'missingRoot': 'invalidPackageRoot', 'fileRoot': 'invalidPackageRoot',
                'remoteRoot': 'invalidPackageRoot', 'missingManifest': 'manifestUnreadable',
                'outsideManifest': 'manifestUnreadable', 'notUtf8Manifest': 'manifestUnreadable',
                'invalidManifest': 'manifestInvalid', 'foreignManifest': 'manifestMismatch',
                'unrepresentableEntry': 'entryUnrepresentable'}
    require(report['refusals'] == {name: {'outcome': outcome, 'recorded': False, 'storeListed': False}
                                   for name, outcome in refusals.items()}, label + ' IL04 refused before binding')

    created = run == 'first'
    portals = report['portals']
    for name, app_id, new in [('a', A, created), ('b', B, created), ('aAgain', A, False)]:
        portal = portals[name]
        require(portal['created'] is new, f'{label} IL04 {name} {"created" if new else "verified"} its binding')
        require(portal['store'] == store_id(app_id) and portal['persistent'] is True,
                f'{label} IL04 {name} runs on its own persistent store')
    require(portals['aAgain']['page']['stored'] == 'A', label + ' IL04 a second Portal shares A data')
    require(report['excludedFromBackup'] == {'records': False, 'storeFolder': False},
            label + ' IL04 neither the record file nor the store folder is excluded from backups')
    opened = [e['id'] for e in report['origins']] + [A, B, case('big'), case('during')]
    opened += [f'com.example.admission.{app}' for app in ADMISSION]
    require(report['records'] == [record(i) for i in opened], label + ' IL04 one durable record per opened app')


def loader(report, label):
    """IL05: each direct loader vector."""
    require(len(report['loader']) == len(VECTORS['loader']), label + ' IL05 every loader case')
    for vector, entry in zip(VECTORS['loader'], report['loader']):
        name = f"{label} IL05 {vector['name']}"
        app_id = VECTORS['apps'][vector['loader']]['id']
        body = vector.get('body')
        require(entry == {'name': vector['name'], 'status': vector['status'],
                          'headers': headers(app_id, vector.get('type', TEXT)),
                          'bodySha256': sha(APPS / body) if body else EMPTY}, name)


def pages(report, label, run):
    """IL06-IL11: Portals A and B in real WebViews, and A's page without the policy header."""
    a, b, again, control = (report['portals'][name] for name in ['a', 'b', 'aAgain', 'control'])
    page, open_page = a['page'], control['page']
    oa, ob = origin(A), origin(B)
    guarded, unrestricted = (report['fixture'][name] for name in ['guarded', 'control'])
    remote = guarded['origin']

    # IL06: the normalized entry loads at the exact origin.
    for name, portal, o in [('A', a, oa), ('B', b, ob), ('second A', again, oa)]:
        require(portal['entryURL'] == portal['url'] == f'{o}/index.html', f'{label} IL06 {name} entry URL')
        require(portal['page']['origin'] == o, f'{label} IL06 {name} page origin')
        require([r for r in portal['responses'] if r['main']] == [{'url': f'{o}/index.html', 'main': True}],
                f'{label} IL06 {name} main response')
        require(portal['mainFailures'] == [], f'{label} IL06 {name} no main-frame failure')
    require(page['secure'] is open_page['secure'] is True, label + ' IL06 a secure context')
    require(open_page['origin'] == oa and [r for r in control['responses'] if r['main']] == [{'url': f'{oa}/index.html', 'main': True}],
            label + ' IL06 the control page is the same document')

    # IL07: requests made by the page reach the same loader.
    served = {'hello': ('data/hello.json', JSON_, 'data/hello.json'), 'head': ('index.html', HTML, None),
              'space': ('files/space%20name.txt', TEXT, 'files/space name.txt'),
              'unicode': ('files/%ED%95%9C%EA%B8%80.txt', TEXT, 'files/한글.txt'),
              'percent': ('files/100%25.txt', TEXT, 'files/100%.txt'),
              'decodedOnce': ('files/a%252Fb.txt', TEXT, 'files/a%2Fb.txt')}
    refused = {'post': ('/data/hello.json', 405), 'missing': ('/missing.html', 404), 'wrongCase': ('/INDEX.HTML', 404),
               'directory': ('/nested/', 404), 'origin': ('', 404), 'decodedSlash': ('/files/a%2Fb.txt', 400),
               'decodedBackslash': ('/files/a%5Cb.txt', 400), 'rawBackslash': ('/files/a\\b.txt', 400),
               'malformedEscape': ('/files/%zz.txt', 400), 'malformedPercent': ('/files/100%.txt', 400),
               'truncatedEscape': ('/files/%4', 400),
               # The URL parser removes dot segments before the request, so it stays inside the root.
               'dotSegments': ('/outside.txt', 404), 'unsupported': ('/files/noext', 415)}
    fetches = page['fetches']
    require(sorted(fetches) == sorted([*served, *refused]), label + ' IL07 every fetch')
    for name, (path, media_type, file) in served.items():
        require(fetches[name] == {'outcome': 'response', 'url': f'{oa}/{path}', 'status': 200, 'type': media_type,
                                  'policy': policy(A), 'sha256': sha(APPS / A / file) if file else EMPTY},
                f'{label} IL07 {name}')
    for name, (path, status) in refused.items():
        require(fetches[name] == {'outcome': 'response', 'url': oa + path, 'status': status, 'type': TEXT,
                                  'policy': policy(A), 'sha256': EMPTY}, f'{label} IL07 {name} answered {status}')
    require(open_page['fetches'] == {name: result | {'policy': None} for name, result in fetches.items()},
            label + ' IL07 the control differs only in the policy')
    require({path['charset'] for one in [page, open_page] for path in one['paths'].values()} == {'UTF-8'},
            label + ' IL07 a document without an encoding is UTF-8')

    # IL08: these are all the requests the loaders received, each with their answer.
    foreign = {'otherApp': f'{ob}/control.png', 'uppercaseHost': 'moonpool://COM.example.loader.a/control.png',
               'port': f'{oa}:80/control.png', 'userInformation': f'moonpool://user@{A}/control.png',
               'trailingDot': f'{oa}./control.png', 'escapedHost': 'moonpool://com.example.loader.%61/control.png',
               'longerHost': f'{oa}bc/control.png', 'noAuthority': 'moonpool:///control.png',
               'noSlashes': 'moonpool:control.png'}
    methods = {'head': 'HEAD', 'post': 'POST'}
    opening = Counter((method, f'{oa}/{path}', 200) for method, path in [
        ('GET', 'index.html'), ('GET', 'probe.js'), ('GET', 'nested/deep/style.css')])
    expected = opening + Counter(
        [(methods.get(name, 'GET'), f'{oa}/{path}', 200) for name, (path, *_) in served.items()]
        + [(methods.get(name, 'GET'), oa + path, status) for name, (path, status) in refused.items()]
        + [('GET', url, 403) for url in foreign.values()]
        + [('GET', f'{oa}/{path}', 200) for path in ['control.png', 'frame.html'] + 4 * ['child.html']])
    unguarded = expected + Counter([('GET', f'{oa}/worker.js', 200), ('GET', f'{oa}/shared.js', 200),
                                    ('GET', f'{ob}/index.html', 403)])
    for name, portal, requests in [('A', a, expected), ('B', b, Counter([('GET', f'{ob}/index.html', 200)])),
                                   ('second A', again, opening), ('control', control, unguarded)]:
        require(Counter((r['method'], r['url'], r['status']) for r in portal['requests']) == requests,
                f'{label} IL08 {name} exact requests and answers')
    images = {'own': 'load', 'remote': 'load', 'file': 'error'} | dict.fromkeys(foreign, 'error')
    require(page['images'] == open_page['images'] == images, label + ' IL08 only the own and the remote image loaded')
    require(page['fileFetch'] == open_page['fileFetch'] == {'outcome': 'error', 'name': 'TypeError'},
            label + ' IL08 file: fetch')

    # IL09: frames stay on the exact origin and no worker starts.
    own = [f'{oa}/index.html', f'{oa}/frame.html', *4 * [f'{oa}/child.html']]
    require(Counter(r['url'] for r in a['responses']) == Counter(own), label + ' IL09 only own documents loaded')
    documents = Counter(re.sub(r'^(data:|blob:moonpool://[^/]+/).*', r'\1', r['url']) for r in control['responses'])
    require(documents == Counter(own + 3 * ['data:'] + 3 * [f'blob:{oa}/'] + [
        f'{ob}/index.html', unrestricted['origin'] + '/frame.html?page=control',
        *(f"{unrestricted['origin']}/form?page=control&path={tag}" for tag in PATHS)]),
        label + ' IL09 the control loaded every other document but the file: one')
    worker = {'directive': 'worker-src', 'blocked': f'{oa}/worker.js'}
    for kind in ['frame', 'srcdoc']:
        frame = {'kind': kind, 'sender': oa, 'origin': oa}
        require(page['frames'][kind] == frame | {'worker': 'error', 'violations': [worker]},
                f'{label} IL09 {kind} runs at the exact origin without a worker')
        require(open_page['frames'][kind] == frame | {'worker': 'ran', 'violations': []},
                f'{label} IL09 {kind} worker runs without the policy')
    for kind in EMBEDDED:
        require(page['frames'][kind] is None, f'{label} IL09 {kind} never ran')
        # A blob: document would even have run at the app's own origin.
        require(open_page['frames'][kind] == {'kind': kind, 'sender': oa if 'Blob' in kind else 'null'},
                f'{label} IL09 {kind} runs without the policy')
    require(page['workers'] == {'dedicated': 'error', 'shared': 'error', 'service': 'undefined'},
            label + ' IL09 workers refused')
    require(open_page['workers'] == {'dedicated': 'ran', 'shared': 'ran', 'service': 'undefined'},
            label + ' IL09 workers run without the policy')

    # IL10: no refused channel reached the fixture, and all of them do without the policy.
    def refusals(tag):
        target = {channel: f'{remote}/{channel}?page=a&path={tag}' for channel in CHANNELS}
        target['socket'] = target['socket'].replace('http', 'ws', 1)
        return [('form-action' if channel == 'form' else 'connect-src', url) for channel, url in target.items()]

    def reported(violations):
        require(all(v['disposition'] == 'enforce' for v in violations), label + ' IL10 every refusal is enforced')
        return Counter((v['directive'], v['blocked']) for v in violations)

    own_socket = ('connect-src', f'ws://{A}/socket')
    require(reported(page['violations']) == Counter(
        [('frame-src', blocked) for blocked in ['data', 'blob', remote, ob]] + 2 * [('object-src', 'data')]
        + 2 * [('object-src', 'blob')] + [('worker-src', f'{oa}/worker.js'), ('worker-src', f'{oa}/shared.js')]
        + [('connect-src', 'file'), own_socket] + refusals('main')), label + ' IL09 IL10 exact refusals of the main document')
    require(open_page['violations'] == [] and open_page['ownWebSocket'] == 'created',
            label + ' IL10 the control has no policy')
    require(remote != unrestricted['origin'] and guarded['receipts'] == [{'method': 'GET', 'path': '/control.png?page=a'}],
            label + ' IL10 the fixture received only the image control from A')
    require(guarded['connections'] == 1, label + ' IL10 A made no other connection to it')
    require(Counter((r['method'], r['path']) for r in unrestricted['receipts']) == Counter(
        [('GET', '/control.png?page=control'), ('GET', '/frame.html?page=control'), ('GET', '/host')]
        + [(method, f'/{channel}?page=control&path={tag}') for tag in PATHS for channel, method in CHANNELS.items()]),
        label + ' IL10 every channel of every path is received without the policy')
    require(page['ownWebSocket'] == 'SecurityError', label + ' IL10 a WebSocket to the own id is refused')
    require(sorted(page['paths']) == sorted(open_page['paths']) == sorted(PATHS), label + ' IL10 all seven document paths ran')
    for tag, url in PATHS.items():
        path, open_path = page['paths'][tag], open_page['paths'][tag]
        for name, one in [('', path), (' control', open_path)]:
            require(one['url'] == url and one['origin'] == oa, f'{label} IL10 {tag}{name} document at the exact origin')
        # Only the receipts tell whether a request left. sendBeacon reports success although the beacon
        # was refused, and the control's requests fail in the page although the server received them.
        results = ['fetch', 'xhr', 'beacon', 'eventSource', 'webSocket']
        require([path[channel] for channel in results] == ['TypeError', 'error', True, 'SecurityError', 'SecurityError'],
                f'{label} IL10 {tag} outcomes')
        require([open_path[channel] for channel in results] == ['TypeError', 'error', True, 'error', 'error'],
                f'{label} IL10 {tag} control outcomes')
        require(reported(path['violations']) == Counter(refusals(tag) + [own_socket] * (tag == 'main')),
                f'{label} IL10 {tag} exact refusals')
        require(open_path['violations'] == [], f'{label} IL10 {tag} control has no policy')

    # IL11: each store keeps its own data across the restart.
    require(page['storage'] == {'previous': None if run == 'first' else 'A'}, label + ' IL11 A storage')
    require(b['page']['previous'] == (None if run == 'first' else 'B'), label + ' IL11 B storage')
    require(open_page['storage'] == {'previous': None}, label + ' IL11 the same origin in another store sees none of it')


def files(report, label):
    """IL12: what is read is always a file of the package itself."""
    inside, secret = (hashlib.sha256(t).hexdigest() for t in [b'inside the package', b'outside the package'])
    served = ['real', 'decomposedName', 'rootThroughLink', 'replacedRoot']
    missing = ['linkInside', 'linkedDirectoryInside', 'linkThroughExistingDirectory', 'linkThroughMissingDirectory',
               'linkOutside', 'absoluteLinkOutside', 'linkedDirectoryOutside', 'linkToSiblingPrefix', 'chainOutside',
               'danglingLink', 'loop', 'fifo', 'directoryNamedLikeAFile', 'unreadable']
    require(report['files']['outsideReadable'] == secret, label + ' IL12 the outside file is readable by the app')
    require(sorted(report['files']['cases']) == sorted(served + missing), label + ' IL12 every case')
    for name, outcome in report['files']['cases'].items():
        expected = (200, inside) if name in served else (404, EMPTY)
        require((outcome['status'], outcome['bodySha256']) == expected, f'{label} IL12 {name} answered {expected[0]}')
    race = report['files']['race']
    require(race['leaked'] == 0 and race['other'] == 0, label + ' IL12 no outside bytes while names are exchanged')
    require(race['served'] >= 20 and race['refused'] >= 20, label + ' IL12 the race met both the files and the links')
    require(report['files']['hardLink'] == {'requests': 5000, 'served': 5000},
            label + ' IL12 a second name outside does not hide a package file')
    require(report['files']['noDescriptorLeft'] == {'existing': 503, 'missing': 503},
            label + ' IL12 a lack of descriptors is not a missing file')


def scheme_tasks(report, label):
    """IL13: nothing reaches a task after it stopped, and reading ends with the Portal."""
    direct = report['tasks']['direct']
    require(direct['finished'] == ['response 200', 'data', 'finish'], label + ' IL13 a complete task')
    require(direct['head'] == ['response 200', 'finish'], label + ' IL13 a complete task without a body')
    require(direct['stoppedBeforeResponse'] == [], label + ' IL13 stopped before the response')
    require(direct['stoppedInResponse'] == ['response 200'], label + ' IL13 stopped by its response')
    require(direct['stoppedInData'] == ['response 200', 'data'], label + ' IL13 stopped by its first chunk')
    cancelled = 'fail NSURLErrorDomain -999'
    require(direct['waiting'] == [[]] * 3, label + ' IL13 requests after 16 unfinished ones wait')
    require(direct['waited'] == [direct['finished']] * 3, label + ' IL13 waiting requests are answered later')
    require(direct['stillReading'] == 15 and direct['finishedInOrder'] == [0, 1, 2],
            label + ' IL13 the longest waiting request is next')
    require(direct['stoppedWhileWaiting'] == [], label + ' IL13 stopped while it waited')
    require(direct['keptAfterStop'] is False, label + ' IL13 a request stopped while it waited is released at once')
    require(direct['closed'] == ['response 200', 'data', cancelled], label + ' IL13 closing fails a running task once')
    require(direct['closedWhileWaiting'] == [cancelled], label + ' IL13 closing fails a waiting task once')
    require(direct['startedAfterClose'] == [cancelled], label + ' IL13 a closed Portal reads nothing')

    for name, page in [('aborted', 'AbortError'), ('closed', None), ('released', None)]:
        entry = report['tasks'][name]
        require(entry['page'] == page, f'{label} IL13 {name} page outcome')
        require(entry['chunksInFile'] == 2048 and 1 <= entry['chunks'] < 2048, f'{label} IL13 {name} ended while reading')
        require(entry['callsAfterEnd'] == 0, f'{label} IL13 {name} no later call')
        require(entry['openDescriptors'] == 0, f'{label} IL13 {name} file closed')
    require(report['tasks']['aborted']['ending'] == 'stop', label + ' IL13 WebKit stopped the aborted task')
    for name in ['closed', 'released']:
        require(report['tasks'][name]['ending'] == cancelled, f'{label} IL13 the end of a {name} Portal failed the task')
        require(report['tasks'][name]['deallocated'] == {'handler': True, 'webView': True, 'portal': True},
                f'{label} IL13 {name} released everything')
    require(report['tasks']['released']['unfinished'] == 0, label + ' IL13 all 20 tasks of the released Portal ended')


def shared_resources(report, label, run):
    """IL14: neither a page nor a package takes from the host what other apps need."""
    flood = report['shared']['flood']
    require(flood['unfinishedAtOpening'] > 100, label + ' IL14 the page has many requests at once')
    require(2 <= flood['mostOpenFiles'] <= 16, label + ' IL14 at most 16 files are open at once')
    require(flood['answers'] == {f'200 {300 << 10}': 1000}, label + ' IL14 every request got the whole file')
    require(flood['otherApp'] == ('created' if run == 'first' else 'verified') and flood['unfinishedAfterOpening'] > 0,
            label + ' IL14 another app opened meanwhile')
    manifest = report['shared']['largeManifest']
    require(manifest['outcome'] == 'manifestMismatch' and manifest['milliseconds'] >= 100,
            label + ' IL14 a manifest that takes long to read')
    require(manifest['longestPause'] < manifest['milliseconds'] / 2, label + ' IL14 the main actor ran meanwhile')


def checked(label, live=False, found=None):
    """What the gate of one opening asks and hears. A cookie that a source names ends the check."""
    events = ['denied true'] if live else []
    events += ['mark', 'deny', 'denied true', 'records false', 'cookies false', 'denied true', 'same true']
    if found:
        events = [*events[:events.index(f'{found} false')], f'{found} true']
    return [f'{label} {event}' for event in events]


def opened(label, new, live=False):
    """A whole admitted opening. The page's only request comes last."""
    return checked(label, live) + [f'{label} {"created" if new else "verified"}', f'{label} request /index.html']


def refused(label, found, retired=(), host='one', live=False):
    """An opening refused for a cookie: no request, and every live Portal of the store ends."""
    return checked(label, live, found) + retirement(label, 'cookiesPresent', retired, host)


def retirement(label, refusal, retired=(), host='one'):
    return [f'{name} reported to {host} as {refusal}, still shown: []' for name in retired] + [f'{label} {refusal}']


def store_gate(report, label, run):
    """IL15-IL21: the store gate in real WebViews, read from each stage's journal."""
    gate = report['admission']
    new = run == 'first'

    def journal(stage, expected, case):
        actual = gate[stage]['journal']
        for number, (one, other) in enumerate(zip(actual, expected)):
            require(one == other, f'{label} {case} {stage} event {number}: {one!r}, expected {other!r}')
        require(len(actual) == len(expected), f'{label} {case} {stage} has {len(actual)} events, expected {len(expected)}')

    def marker(page, first, case):
        """The page of a new store starts its marker; every later page of the store finds it."""
        require(page['previous'] == (None if first else page['marker']) and page['marker'],
                f'{label} {case} marker in storage')
        require((page['marker'] == page['token']) is first, f'{label} {case} the page is a new document')

    # IL17: a cookie that is already there, in this process and in the first check of the next one.
    for app, found, holds in [
        ('unrelated', 'records', {'cookies': ['t39-breach'], 'httpOnly': [], 'records': 1}),
        ('own', 'cookies', {'cookies': ['t39-own'], 'httpOnly': ['t39-own'], 'records': 0}),
    ]:
        journal(app, opened('X1', True) + refused('X2', found) if new else refused('X1', found), 'IL17')
        contents = dict(gate[app]['contents'])
        stored = contents.pop('marker')
        require(contents == holds, f'{label} IL17 the {app} cookie survived, and WebKit lists it where expected')
        if new:
            marker(gate[app]['page'], True, f'IL17 {app}')
        require(stored and (not new or stored == gate[app]['page']['marker']), f'{label} IL17 the {app} page data survived')

    # IL15: one opening of an app after the other, and apps independent of each other.
    order = gate['order']['journal']
    by = {name: [event for event in order if event.startswith(name + ' ')] for name in ['C1', 'C2', 'D1']}
    require(sum(map(len, by.values())) == len(order), label + ' IL15 every event')
    for name, expected in [('C1', opened('C1', new)), ('C2', opened('C2', False, live=True)), ('D1', opened('D1', new))]:
        require(by[name] == expected, f'{label} IL15 {name} ran the whole check: {by[name]}')
    require(order.index(by['C1'][-2]) < order.index(by['C2'][0]), label + ' IL15 C2 waited for C1')
    require(order.index('C1 cookies false') < order.index('D1 request /index.html') < order.index('C1 same true'),
            label + ' IL15 D1 opened during the check of C1')
    marker(gate['order']['page'], new, 'IL15 D1')
    journal('cancelling', [
        *opened('K1', new), *checked('K2', live=True), 'K2 cancelled', 'K3 cancelled', *opened('K4', False, live=True),
        *refused('K5', 'records', ['K1'], 'its own', live=True)], 'IL15')
    require(gate['cancelling']['k1IsActive'] is True, label + ' IL15 a cancelled opening retires nothing')
    marker(gate['cancelling']['page'], new, 'IL15 K1')

    # IL16: what the deny does to a page, and that it stays in the store.
    effects = gate['effects']
    journal('effects', [*opened('E1', new), *opened('E2', False, live=True)], 'IL16')
    require(effects['live'] == {'gated': [], 'ungated': ['live-api']}, label + ' IL16 only the page without a gate stores a cookie')
    require(effects['networkProcessKilled'] is True, label + ' IL16 the network process was killed')
    require(effects['later'] == {'gated': [], 'ungated': ['later-api']}, label + ' IL16 the same in the next network process')
    require(effects['allowed'] == {'gated': ['allowed-api'], 'ungated': ['allowed-api', 'later-api']},
            label + ' IL16 without the deny the page of the app stores a cookie too')
    require(effects['hostPage'] == f't39-host={run}', label + ' IL16 a host page stores and reads a cookie')
    require(gate['defaultDenies'] is False, label + ' IL16 the default store accepts cookies after every opening')
    sources = {path.name: path.read_text(encoding='utf-8') for path in (ROOT / 'PortalWeb/Sources').rglob('*.swift')}
    writers = [name for name, text in sources.items()
               if re.search(r'setCookies?\(|storeCookies|HTTPCookieStorage|deleteCookie|deleteAllCookies|removeData|removeItem|'
                            r'remove\(forIdentifier|HTTPCookie\(|evaluateJavaScript|callAsyncJavaScript', text)]
    require('StoreGate.swift' in sources and writers == [], label + ' IL16 the library writes and deletes nothing in a store')

    # IL19: every Portal of the store is retired, and no other.
    shared = gate['shared']
    a3 = checked('A3', live=True, found='records')
    a3.insert(-1, 'A4 asked for')
    journal('shared', [
        *opened('A1', new), *opened('A2', False, live=True), *opened('B1', new), 'A1 request /huge.txt', 'A2 request /huge.txt', *a3,
        'A1 cleaned up, still active: []', 'A2 cleaned up, still active: []',
        'A1 reported to one as cookiesPresent, still shown: []', 'A2 reported to two as cookiesPresent, still shown: []',
        'A3 cookiesPresent', *refused('A4', 'records'), *opened('B2', False, live=True),
    ], 'IL19')
    require(shared['released'] == [True, True], label + ' IL19 both WebViews are released')
    before, after = shared['b1']
    require(before['token'] == after['token'] and after['messages'] >= before['messages'] + 5, label + ' IL19 B1 keeps running')
    a1, a2 = shared['pages']
    marker(a1, new, 'IL19 A1')
    marker(a2, False, 'IL19 A2')
    require(shared['contents'] == {'marker': a1['marker'], 'cookies': ['t39-breach'], 'httpOnly': [], 'records': 1},
            label + ' IL19 the marker and the cookie survived')

    # IL20: a lost policy, a binding that is no longer valid, and a package that is not the app's.
    blank = {'laterMessages': 0, 'isShown': False, 'canGoBack': False}
    policy = gate['policy']
    journal('policy', [
        *opened('P1', new), 'P2 denied false', *retirement('P2', 'policyLost', ['P1']),
        *opened('P3', False), *opened('M1', new), 'M2 manifestMismatch'], 'IL20')
    require(policy['kept'] == blank, label + ' IL20 a retired page whose WebView something holds is blank')
    require(policy['m1IsActive'] is True, label + ' IL20 a refused package retires nothing')
    journal('binding', [
        event for number, refusal in enumerate(['unverifiedStore', 'storeMissing', 'bindingConflict', 'recordsUnreadable', 'storeIneligible'])
        for event in [*opened(f'R{number}', new and number == 0), *retirement(f'Q{number}', refusal, [f'R{number}'])]], 'IL20')

    # IL21: how a Portal ends.
    closing = gate['closing']
    journal('closing', [
        *opened('Z1', new), *opened('Z2', False), *opened('Z3', False), *opened('Z4', False), *opened('Z5', False, live=True),
        *refused('Z6', 'records'), *opened('Z7', False)], 'IL21')
    for name in ['closed', 'stuck', 'released']:
        require(closing[name]['webViewReleased'] is True and closing[name]['handlerReleased'] is True, f'{label} IL21 {name} releases the page')
    for name in ['closed', 'released']:
        require(0 <= closing[name]['laterMessages'] <= 5, f'{label} IL21 {name} ends the page at once')
    require([closing['closed'][key] for key in ['isFilled', 'isActive', 'isShown']] == [True, False, True],
            label + ' IL21 the page filled its Portal, which stays on the screen without it')
    require(closing['stuck']['isStuck'] is True and closing['stuck']['processEnded'] is True, label + ' IL21 close ends a script that never returns')
    require(closing['kept'] == [blank, blank], label + ' IL21 a WebView that something holds is blank after a close and a release')

    # IL18: a policy that is not there, another process and no answer.
    journal('unknown', [
        'V1 mark', 'V1 deny', 'V1 denied false', 'V1 policyUnverified',
        *opened('W1', new), *checked('W2', live=True)[:-2], 'W2 denied false',
        *retirement('W2', 'policyUnverified', ['W1'], 'its own')], 'IL18')
    journal('dying', [
        *opened('N1', new), 'N2 mark', 'N2 deny', 'N2 denied true', 'N2 network process killed true', 'N2 records false',
        'N2 cookies false', 'N2 denied true', *opened('O1', new), 'N2 same false', 'N2 cookieCheckFailed',
        *opened('N3', False), 'N4 network process killed true', 'N4 denied false',
        *retirement('N4', 'policyLost', ['N3'], 'its own'), *opened('N5', False)], 'IL18')
    require(gate['dying']['cookies'] == ['t39-breach'] and gate['dying']['records'] == 1,
            label + ' IL18 both sources missed a cookie that was there')
    late = checked('S2', live=True)
    journal('silent', [
        *opened('S1', new), *late[:-1], *retirement('S2', 'cookieCheckFailed', ['S1'], 'its own'), late[-1],
        *opened('S3', False)], 'IL18')
    require(10 <= gate['silent']['seconds'] <= 13, label + ' IL18 the time limit')


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'loader-{run}.json').read_text(encoding='utf-8'))
               for run in ['first', 'repeat']}
    for run, report in reports.items():
        label = f'loader/{run}'
        require(report['run'] == run, label + ' run')
        build(report, label)
        identities(report, label)
        manifests(report, label)
        store_binding(report, label, run)
        loader(report, label)
        pages(report, label, run)
        files(report, label)
        scheme_tasks(report, label)
        shared_resources(report, label, run)
        store_gate(report, label, run)
    require(reports['first']['buildMetadata'] == reports['repeat']['buildMetadata'], 'IL01 both runs used one build')
    markers = [[report['admission'][app]['contents']['marker'] for app in ['unrelated', 'own', 'shared']] for report in reports.values()]
    require(markers[0] == markers[1], 'IL17 IL19 the same page data in both runs')
    print(f'T39 loader and store gate: {checks} checks passed.')


if __name__ == '__main__':
    main()
