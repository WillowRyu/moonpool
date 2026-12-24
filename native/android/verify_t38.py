"""Verify retained T38 loader reports against the README criteria L01-L25.

Usage: python3 native/android/verify_t38.py [results-directory]
Reads loader-first.json and loader-repeat.json. Keys, origins, policies and
file digests are recomputed here from the sources, not taken from the reports.
L01-L11 are part 1 (the loader); L12-L18 are part 2 (the store gate);
L19-L24 are part 3 (remote images) and L25 is a store gate case that needs its
HTTPS fixture. Image bodies are recomputed from the fixture.
"""
from pathlib import Path
import base64
import hashlib
import json
import re
import sys

import t38_fixture

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / 'loader-app/src/main/assets'
VECTORS = json.loads((ASSETS / 't38-vectors.json').read_text(encoding='utf-8'))
IMAGES = json.loads((ASSETS / 't38-images.json').read_text(encoding='utf-8'))
# T39 pins t38-images.json too, so the cases only Android runs have their own file.
IMAGES['registrations'] += json.loads((ASSETS / 't38-android-images.json').read_text(encoding='utf-8'))['registrations']
ID = re.compile(r'[a-z0-9]+(\.[a-z0-9-]+)+')
REMOTE = 'https://moonpool-t38.example'
EMPTY = hashlib.sha256(b'').hexdigest()
RULE = 'worker-src-none/1'
checks = 0


def require(condition, label):
    global checks
    if not condition:
        raise AssertionError(label)
    checks += 1


def key(app_id):
    digest = hashlib.sha256(app_id.encode('ascii')).digest()
    return base64.b32encode(digest).decode('ascii').rstrip('=').lower()


def origin(app_id):
    return f'https://mp-{key(app_id)}.invalid'


def profile(app_id):
    return f'moonpool-v1-{key(app_id)}'


def policy(app_id):
    o = origin(app_id)
    return f"frame-src {o}; worker-src 'none'; object-src 'none'; connect-src {o}; form-action {o}"


def file_sha(path):
    return hashlib.sha256((ASSETS / path).read_bytes()).hexdigest()


A, B = 'com.example.loader.a', 'com.example.loader.b'
ROOT_A = 'moonpool-apps/com.example.loader.a'


def build(report, label):
    """L01: the reported build is the installed one, built clean from these sources."""
    meta = report['buildMetadata']
    require(report['installedApkSha256'] == meta['apkSha256'], label + ' L01 installed APK is the build')
    for name, digest in meta['sources'].items():
        require(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, f'{label} L01 source {name}')
    sources = {str(p.relative_to(ROOT)) for pattern in ['native-http/src/main/kotlin/**/*.kt',
                                                        'portal-web/src/main/kotlin/**/*.kt',
                                                        'loader-app/src/main/kotlin/**/*.kt',
                                                        'loader-app/src/main/res/**/*',
                                                        'loader-app/src/main/assets/**/*']
               for p in ROOT.glob(pattern) if p.is_file()}
    require(sources <= set(meta['sources']), label + ' L01 every T38 source is recorded')
    expected = {'assets/' + str(p.relative_to(ASSETS)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in ASSETS.rglob('*') if p.is_file()}
    require(meta['packaged'] == expected, label + ' L01 every fixture is packaged byte for byte')
    require(set(meta['libraryAssets']) == {'assets/PublicSuffixDatabase.list', 'assets/moonpool/public_suffix_list.dat'},
            label + ' L01 the only other assets are the public suffix lists of OkHttp and of native-http')
    for module, counts in meta['lint'].items():
        require(counts.get('Error', 0) == 0 and counts.get('Fatal', 0) == 0, f'{label} L01 lint {module}')
    device = report['device']
    require(report['avd'] == 'Moonpool_C10_Retirement_API37' and device['sdk'] >= 31,
            label + ' L01 owned emulator')
    require(device['multiProfile'] is True, label + ' L01 MULTI_PROFILE is available')
    require(device['webView'].startswith('145.'), label + ' L01 WebView 145, as the README claims')
    require('error' not in report and report['complete'] is True, label + ' L01 every stage completed')


def identities(report, label):
    """L02: the mapping matches an independent computation and the platform URL parser."""
    require(len(report['identities']) == len(VECTORS['identities']), label + ' L02 every identity')
    for vector, entry in zip(VECTORS['identities'], report['identities']):
        name = f"{label} L02 {vector['id']!r}"
        valid = ID.fullmatch(vector['id']) is not None
        require(vector['valid'] == valid and entry['valid'] == valid, name + ' validity')
        if not valid:
            continue
        k = key(vector['id'])
        require(vector['key'] == k and entry['key'] == k and len(k) == 52, name + ' key')
        require(entry['origin'] == origin(vector['id']) == vector['origin'], name + ' origin')
        require(entry['profile'] == profile(vector['id']) == vector['profile'], name + ' profile')
        require(entry['roundTrip'] == f'https|mp-{k}.invalid|-1|/', name + ' URL round trip')
    keys = [e['key'] for e in report['identities'] if e['valid']]
    require(len(keys) == len(set(keys)), label + ' L02 distinct ids have distinct keys')


def manifests(report, label):
    """L03: native reading agrees with the spec-derived vectors (and the TS parser, in vitest)."""
    require(len(report['manifests']) == len(VECTORS['manifests']), label + ' L03 every manifest')
    for vector, entry in zip(VECTORS['manifests'], report['manifests']):
        expected = {'name': vector['name'], 'valid': vector['valid']}
        if vector['valid']:
            expected |= {'id': vector['id'], 'entry': vector['entry']}
        else:
            expected |= {'field': vector['field']}
        require(entry == expected, f"{label} L03 {vector['name']}")


def store_binding(report, label, run):
    """L04: binding order, refusals of unverifiable stores, and nothing changed by a refusal."""
    model = report['registryModel']
    model_profile = profile('com.example.loader.model')
    require(model['unsupported'] == {'outcomes': ['UNSUPPORTED'], 'bindings': 0, 'created': [],
                                     'recordedBeforeCreate': True}, label + ' L04 no MULTI_PROFILE')
    require(model['unrecorded'] == {'outcomes': ['NOT_RECORDED'], 'bindings': 0, 'created': [],
                                    'recordedBeforeCreate': True}, label + ' L04 failed write')
    require(model['createThenVerify'] == {'outcomes': ['CREATED', 'VERIFIED'], 'bindings': 1,
                                          'created': [model_profile], 'recordedBeforeCreate': True},
            label + ' L04 record before store, then verify')
    require(model['otherRule'] == {'outcomes': ['STORE_INELIGIBLE'], 'bindings': 1, 'created': [model_profile],
                                   'recordedBeforeCreate': True}, label + ' L12 a record under another rule')
    require(model['currentRule'] == {'outcomes': ['VERIFIED'], 'bindings': 1, 'created': [model_profile],
                                     'recordedBeforeCreate': True}, label + ' L12 a record under the current rule')

    def state(binding, owner, exists):
        return {'binding': binding, 'owner': owner, 'profile': exists}

    lost, owned, ruleless = 'com.example.loader.lost', 'com.example.loader.owned', 'com.example.loader.ruleless'
    expected = {
        'orphanProfile': ('UNVERIFIED_STORE', state(None, None, True)),
        'missingProfile': ('STORE_MISSING', state(f'{origin(lost)}|{profile(lost)}|{RULE}', lost, False)),
        'conflictingBinding': ('BINDING_CONFLICT',
                               state(f'https://mp-wrong.invalid|moonpool-v1-wrong|{RULE}', None, False)),
        'ownedProfile': ('BINDING_CONFLICT', state(None, 'com.example.loader.squatter', False)),
        'foreignOwner': ('BINDING_CONFLICT',
                         state(f'{origin(owned)}|{profile(owned)}|{RULE}', 'com.example.loader.usurper', True)),
        'ineligibleRecord': ('STORE_INELIGIBLE', state(f'{origin(ruleless)}|{profile(ruleless)}|', ruleless, True)),
    }
    for name, (outcome, before) in expected.items():
        entry = report['registry'][name]
        case = 'L12' if name == 'ineligibleRecord' else 'L04'
        require(entry['outcome'] == outcome, f'{label} {case} {name} refused as {outcome}')
        require(entry['before'] == before and entry['after'] == before,
                f'{label} {case} {name} preserved the record and the store')

    refusals = report['refusals']
    absent = state(None, None, False)
    require(refusals['invalidId'] == {'outcome': 'INVALID_ID', 'url': None, 'after': None},
            label + ' L04 invalid id')
    require(refusals['invalidRoot'] == {'outcome': 'INVALID_PACKAGE_ROOT', 'url': None, 'after': absent},
            label + ' L04 invalid package root refused before binding')
    for name, outcome in [('missingManifest', 'MANIFEST_UNREADABLE'), ('manifestMismatch', 'MANIFEST_MISMATCH'),
                          ('invalidManifest', 'MANIFEST_INVALID')]:
        require(refusals[name] == {'outcome': outcome, 'url': None, 'after': absent},
                f'{label} L04 {name} refused before binding and loading')

    created = run == 'first'
    for name, app_id in [('a', A), ('b', B)]:
        portal = report['portals'][name]
        require(portal['outcome'] == ('CREATED' if created else 'VERIFIED'),
                f'{label} L04 {name} {"created" if created else "verified"} its binding')
        require(portal['profile'] == profile(app_id), f'{label} L04 {name} uses its own Profile')
        require(portal['events'] == gate_events(first=True, present=False),
                f'{label} L13 {name} admitted after the full gate sequence')


def loader(report, label):
    """L05: each direct loader vector."""
    require(len(report['loader']) == len(VECTORS['loader']), label + ' L05 every loader case')
    apps = VECTORS['apps']
    for vector, entry in zip(VECTORS['loader'], report['loader']):
        name = f"{label} L05 {vector['name']}"
        app_id = apps[vector['loader']]['id']
        require(entry['name'] == vector['name'], name + ' order')
        if vector['status'] is None:
            require(entry == {'name': vector['name'], 'handled': False}, name + ' left to the request policy')
            continue
        require(entry['handled'] is True and entry['status'] == vector['status'], name + ' status')
        require(entry['mime'] == vector.get('mime', 'text/plain'), name + ' media type')
        require(entry['policy'] == policy(app_id) and entry['nosniff'] is True, name + ' policy headers')
        body = vector.get('body')
        require(entry['bodySha256'] == (file_sha(body) if body else EMPTY), name + ' body')


def page(report, label, run):
    """L06-L11: Portals A and B in real WebViews."""
    a, b = report['portals']['a'], report['portals']['b']
    oa, ob = origin(A), origin(B)
    entry_a = f'{oa}/index.html'

    # L06: the normalized entry loads at the exact origin under the policy header.
    require(a['entryUrl'] == entry_a and a['url'] == entry_a, label + ' L06 A entry URL')
    require(b['entryUrl'] == f'{ob}/index.html' and b['url'] == f'{ob}/index.html', label + ' L06 B entry URL')
    require([r for r in b['requests'] if r['mainFrame']] == [
        {'url': f'{ob}/index.html', 'method': 'GET', 'mainFrame': True, 'handled': True, 'status': 200}],
        label + ' L06 B main-frame request answered by its loader')
    result = a['page']
    require(isinstance(result, dict) and 'failure' not in result, label + ' L06 A probe finished')
    require(result['origin'] == oa and b['page']['origin'] == ob, label + ' L06 page origins')
    main = [r for r in a['requests'] if r['mainFrame']]
    require(main == [{'url': entry_a, 'method': 'GET', 'mainFrame': True, 'handled': True, 'status': 200}],
            label + ' L06 one main-frame request, answered by the loader')
    require(a['errors'] == [] or all(not e['mainFrame'] for e in a['errors']), label + ' L06 no main-frame error')

    # L07: requests made by the page reach the same loader.
    f = result['fetches']

    def ok(name, path, mime, asset):
        r = f[name]
        require(r['outcome'] == 'response' and r['status'] == 200 and r['url'] == f'{oa}/{path}',
                f'{label} L07 {name} status')
        require(r['type'] == mime and r['policy'] == policy(A), f'{label} L07 {name} headers')
        require(r['sha256'] == (file_sha(f'{ROOT_A}/{asset}') if asset else EMPTY), f'{label} L07 {name} body')

    ok('hello', 'data/hello.json', 'application/json', 'data/hello.json')
    ok('head', 'index.html', 'text/html', None)
    ok('space', 'files/space%20name.txt', 'text/plain', 'files/space name.txt')
    ok('unicode', 'files/%ED%95%9C%EA%B8%80.txt', 'text/plain', 'files/한글.txt')
    ok('percent', 'files/100%25.txt', 'text/plain', 'files/100%.txt')
    ok('decodedOnce', 'files/a%252Fb.txt', 'text/plain', 'files/a%2Fb.txt')
    for name, status in [('post', 405), ('missing', 404), ('directory', 404), ('decodedSlash', 400),
                         ('decodedBackslash', 400), ('dotSegments', 404), ('backslashSegments', 404),
                         ('unsupported', 415)]:
        r = f[name]
        require(r['outcome'] == 'response' and r['status'] == status and r['sha256'] == EMPTY,
                f'{label} L07 {name} answered {status} with no body')
        require(r['policy'] == policy(A), f'{label} L07 {name} policy header')
    # The URL parser removes dot segments before the request, so it stays in the root.
    for name in ['dotSegments', 'backslashSegments']:
        require(f[name]['url'] == f'{oa}/outside.txt', f'{label} L07 {name} canonicalized inside the origin')

    # L08: every Moonpool-origin request was answered locally; only the remote
    # image control reached the (test) network sink.
    for name, portal in [('a', a), ('b', b)]:
        for r in portal['requests']:
            host = r['url'].split('/')[2]
            if host.endswith('.invalid'):
                require(r['handled'] is True, f"{label} L08 {name} {r['url']} answered locally")
    unhandled = [r['url'] for p in (a, b) for r in p['requests'] if not r['handled']]
    require(unhandled == [f'{REMOTE}/control.png'], label + ' L08 only the image control was left unhandled')
    other = [r for r in a['requests'] if r['url'] == f'{ob}/index.html']
    require([r['status'] for r in other] == [403], label + ' L08 B origin refused by A loader')
    c = result['connections']
    require(c['remoteImage'] == 'error' and c['otherAppImage'] == 'error', label + ' L08 image controls')

    violations = result['violations']

    def violated(directive, blocked):
        return any(v['directive'] == directive and v['blocked'] == blocked and v['disposition'] == 'enforce'
                   for v in violations)

    # L09: frames stay on the exact origin and no worker starts.
    blocked_loads = {e['url'] for e in a['errors'] if e['description'] == 'net::ERR_BLOCKED_BY_CSP'}
    frames = result['frames']
    for kind in ['frame', 'srcdoc']:
        frame = frames[kind]
        require(frame is not None and frame['sender'] == oa and frame['origin'] == oa,
                f'{label} L09 {kind} runs at the exact origin')
        require(frame['worker'] != 'ran' and any(v['directive'] == 'worker-src' for v in frame['violations']),
                f'{label} L09 {kind} worker refused by its inherited policy')
    require(frames['data'] is None and frames['blob'] is None, label + ' L09 data: and blob: frames never ran')
    for kind in ['objectData', 'objectBlob', 'embedData', 'embedBlob']:
        require(frames[kind] is None, f'{label} L09 {kind} document never ran')
    objects = sorted(v['blocked'] for v in violations if v['directive'] == 'object-src' and v['disposition'] == 'enforce')
    require(objects == ['blob', 'blob', 'data', 'data'], label + ' L09 object-src refused all four embedded documents')
    require(any(u.startswith('data:text/html,') for u in blocked_loads)
            and any(u.startswith(f'blob:{oa}/') for u in blocked_loads), label + ' L09 data: and blob: blocked')
    for url in [f'{REMOTE}/frame.html', f'{ob}/index.html']:
        require(url in blocked_loads, f'{label} L09 frame {url} blocked by the policy')
    require(sum(v['directive'] == 'frame-src' for v in violations) >= 4, label + ' L09 frame-src reports')
    workers = result['workers']
    require(workers['dedicated'] != 'ran' and violated('worker-src', f'{oa}/worker.js'),
            label + ' L09 dedicated worker refused')
    require(workers['service'] != 'registered' and violated('worker-src', f'{oa}/sw.js'),
            label + ' L09 service worker refused by worker-src')
    paths = {r['url'] for r in a['requests']}
    require(not {f'{oa}/worker.js', f'{oa}/sw.js'} & paths, label + ' L09 no worker script was requested')

    # L10: direct connections and the off-origin form are refused before a request.
    for blocked in [f'{REMOTE}/fetch', f'{REMOTE}/xhr', f'{REMOTE}/beacon', f'{REMOTE}/events',
                    'wss://moonpool-t38.example/socket']:
        require(violated('connect-src', blocked), f'{label} L10 connect-src refused {blocked}')
        require(blocked not in paths, f'{label} L10 {blocked} never reached interception')
    require(c['fetch'] == {'outcome': 'error', 'name': 'TypeError'} and c['xhr'] == 'error'
            and c['eventSource'] == 'error' and c['webSocket'] != 'open', label + ' L10 connection outcomes')
    require(violated('form-action', f'{REMOTE}/form') and f'{REMOTE}/form' not in paths
            and f'{REMOTE}/form' in blocked_loads, label + ' L10 off-origin form refused')
    own_socket = f"wss://{oa.split('//')[1]}/socket"
    require(c['ownWebSocket'] != 'open' and violated('connect-src', own_socket),
            label + ' L10 a WebSocket to the own host is refused too')

    # L10: the same refusals in every admitted document path (SPEC §8.4, §8.6).
    expected_urls = {'main': f'{oa}/index.html', 'served': f'{oa}/child.html', 'nested': f'{oa}/child.html',
                     'initialBlank': 'about:blank', 'initialSrcdoc': 'about:srcdoc',
                     'replacedBlank': 'about:blank', 'replacedSrcdoc': 'about:srcdoc'}
    require(sorted(result['paths']) == sorted(expected_urls), label + ' L10 all seven document paths ran')
    for tag, url in expected_urls.items():
        path = result['paths'][tag]
        name = f'{label} L10 {tag}'
        require(path['url'] == url and path['origin'] == oa, name + ' document at the exact origin')
        require(path['fetch'] == 'TypeError' and path['xhr'] == 'error' and path['eventSource'] == 'error'
                and path['webSocket'] != 'open', name + ' connection outcomes')
        seen = {(v['directive'], v['blocked']) for v in path['violations'] if v['disposition'] == 'enforce'}
        for channel in ['fetch', 'xhr', 'beacon', 'events']:
            require(('connect-src', f'{REMOTE}/{channel}?path={tag}') in seen, f'{name} {channel} refused')
        require(('connect-src', f'wss://moonpool-t38.example/socket?path={tag}') in seen, name + ' WebSocket refused')
        require(('form-action', f'{REMOTE}/form?path={tag}') in seen
                and f'{REMOTE}/form?path={tag}' in blocked_loads, name + ' form refused')
    remote = [r['url'] for r in a['requests'] if r['url'].startswith(REMOTE)]
    require(remote == [f'{REMOTE}/control.png'], label + ' L10 no refused channel reached interception')

    # L11: each Profile keeps its own data across the restart.
    previous = None if run == 'first' else 'A'
    require(result['storage'] == {'previous': previous, 'cookie': ''}, label + ' L11 A storage')
    require(b['page']['previous'] == (None if run == 'first' else 'B') and b['page']['cookie'] == '',
            label + ' L11 B storage')
    # L11, L13: under the gate's deny neither page's cookie write reached any store.
    cookies = report['portals']['cookies']
    require(cookies['origins'] == [oa, ob], label + ' L11 cookie origins')
    require(cookies['stored'] == {name: [None, None] for name in ['a', 'b', 'default']},
            label + ' L13 no store holds a cookie for A or B')
    require(cookies['present'] == {'a': False, 'b': False, 'default': False},
            label + ' L13 no store holds any cookie')


def gate_events(first, present):
    """L13: the recorded cookie calls of one admission that reached the gate.

    The first admission of a store in a process installs deny; a later one
    reads the policy first, because this process installed it before.
    """
    events = ['deny', 'accepts=false', 'denyThirdParty', 'acceptsThirdParty=false', f'hasCookies={str(present).lower()}']
    return events if first else ['accepts=false'] + events


def admission_id(app):
    return f'com.example.admission.{app}'


def admitted(entry, app, outcome, events, name):
    """An admitted attempt: the gate sequence, then one main-frame load at the exact origin."""
    o = origin(admission_id(app))
    require(entry['outcome'] == outcome, f'{name} admitted as {outcome}')
    require(entry['events'] == events, f'{name} gate sequence before the load')
    main = [r for r in entry['requests'] if r['mainFrame']]
    require(main == [{'url': f'{o}/index.html', 'method': 'GET', 'mainFrame': True, 'handled': True, 'status': 200}],
            f'{name} one main-frame request, answered by the loader')
    page = entry['page']
    require(isinstance(page, dict) and page['origin'] == o, f'{name} page at the exact origin')
    require(page['cookie'] == '', f'{name} the page reads back no cookie')
    return page


def refused(entry, outcome, events, name):
    """A refused attempt: the gate stopped it and the WebView made no request."""
    require(entry['outcome'] == outcome, f'{name} refused as {outcome}')
    require(entry['events'] == events, f'{name} gate sequence')
    require(entry['url'] is None and entry['requests'] == [], f'{name} no document and no request')


def handle(state, active, retired_by, attached, name):
    # Ended Portals are detached and destroyed; a live one is neither.
    require(state == {'active': active, 'retiredBy': retired_by, 'attached': attached, 'destroyed': not active}, name)


def admission(report, label, run, first):
    """L12-L18: the store gate in real WebViews."""
    section = report['admission']
    created = 'CREATED' if run == 'first' else 'VERIFIED'
    fresh = run == 'first'

    def markers_kept(page, key, name):
        # The store, and the marker in it, survives the process restart and every refusal.
        require(page['fresh'] is fresh, f'{name} marker {"written" if fresh else "found"}')
        if not fresh:
            require(page['marker'] == key, f'{name} marker kept from the first run')

    # L13: Android does not keep deny across a process restart; the gate installs it again.
    require(section['restart'] == ({'a': None, 'p': None} if fresh else {'a': True, 'p': True}),
            f'{label} L13 a new process finds the guest Profiles accepting cookies again')

    # L16, L18: shared retirement on one store, B untouched.
    s = section['shared']
    n = f'{label} L16 shared'
    a1 = admitted(s['A1'], 'a', created, gate_events(True, False), n + ' A1')
    markers_kept(a1, first and first['admission']['shared']['A1']['page']['marker'], n + ' A1')
    a2 = admitted(s['A2'], 'a', 'VERIFIED', gate_events(False, False), n + ' A2')
    require(a2['marker'] == a1['marker'] and a2['fresh'] is False, n + ' A2 shares A1 store')
    b1 = admitted(s['B1'], 'b', created, gate_events(True, False), n + ' B1')
    markers_kept(b1, first and first['admission']['shared']['B1']['page']['marker'], n + ' B1')
    require(s['breach'] == {'stored': True, 'present': True, 'readback': 't38-breach=1'},
            n + ' native write into A stored a cookie')
    refused(s['A3'], 'COOKIES_PRESENT', gate_events(False, True), n + ' A3')
    handle(s['afterA3']['A1'], False, 'COOKIES_PRESENT', False, n + ' A1 retired and cleaned up')
    handle(s['afterA3']['A2'], False, 'COOKIES_PRESENT', False, n + ' A2 retired and cleaned up')
    handle(s['afterA3']['B1'], True, None, True, n + ' B1 still live')
    refused(s['A4'], 'COOKIES_PRESENT', gate_events(False, True), n + ' A4 refused by its own check')
    # A1's listener (which throws) and A2's belong to different PortalWeb instances;
    # A3 was refused through a third, which retired nothing of its own.
    retirements = s['retirements'] + s['otherRetirements']
    require([(r['portal'], r['refusal']) for r in s['retirements']] == [('A1', 'COOKIES_PRESENT')]
            and [(r['portal'], r['refusal']) for r in s['otherRetirements']] == [('A2', 'COOKIES_PRESENT')]
            and s['thirdRetirements'] == [], n + ' each retired Portal reported to the instance that admitted it')
    require(all(r['active'] == {'A1': False, 'A2': False} for r in retirements),
            n + ' every A handle inactive before any cleanup')
    require(retirements[0]['attached'] == {'A1': True, 'A2': True}
            and retirements[0]['destroyed'] == {'A1': False, 'A2': False}, n + ' no cleanup before the first report')
    require(retirements[1]['attached'] == {'A1': False, 'A2': True}
            and retirements[1]['destroyed'] == {'A1': True, 'A2': False},
            n + ' A1 cleaned up despite its listener throwing, A2 after its report')
    before, after = s['continuity']['before'], s['continuity']['after']
    require(before['token'] == after['token'] == b1['token'] and after['count'] > before['count'],
            n + ' B1 keeps its document and its counter advances')
    require(s['read']['marker'] == a1['marker'], n + ' A marker survives refusal')
    require(s['cookie'] == 't38-breach=1', n + ' the written cookie survives refusal')
    require(s['cleanup'] == {'stored': True, 'present': False}, n + ' fixture cleanup emptied A again')
    handle(s['B1closed'], False, None, False, f'{label} L18 close ends B1 alone')
    b2 = admitted(s['B2'], 'b', 'VERIFIED', gate_events(False, False), f'{label} L18 B2')
    require(b2['marker'] == b1['marker'], f'{label} L18 close kept B store')

    # L17: a policy change under a live Portal.
    pp = section['policy']
    n = f'{label} L17 policy'
    p1 = admitted(pp['P1'], 'p', created, gate_events(True, False), n + ' P1')
    markers_kept(p1, first and first['admission']['policy']['P1']['page']['marker'], n + ' P1')
    require(pp['flip'] is True, n + ' the Profile accepts cookies after the change')
    refused(pp['P2'], 'POLICY_LOST', ['accepts=true'], n + ' P2')
    handle(pp['afterP2'], False, 'POLICY_LOST', False, n + ' P1 retired')
    require(pp['retirements'] == [{'portal': 'P1', 'refusal': 'POLICY_LOST', 'active': {'P1': False},
                                   'attached': {'P1': True}, 'destroyed': {'P1': False}}],
            n + ' P1 invalidated before its cleanup')
    p3 = admitted(pp['P3'], 'p', 'VERIFIED', gate_events(True, False), n + ' P3 reinstalls deny and checks again')
    require(p3['marker'] == p1['marker'], n + ' P store kept')
    handle(pp['P3closed'], False, None, False, f'{label} L18 close ends P3')

    # L14, L18: cookies the guest cannot see still refuse admission, in this process and the next.
    for app, cookie in [('httponly', 't38-hidden=1'), ('foreign', 't38-foreign=1')]:
        x = section['present'][app]
        n = f'{label} L14 {app}'
        if fresh:
            x1 = admitted(x['X1'], app, 'CREATED', gate_events(True, False), n + ' X1')
            require(x1['fresh'] is True, n + ' X1 wrote its marker')
            handle(x['X1closed'], False, None, False, f'{label} L18 close ends {app} X1')
            require(x['write'] == {'stored': True, 'present': True, 'readback': cookie}, n + ' native write stored')
            refused(x['X2'], 'COOKIES_PRESENT', gate_events(False, True), n + ' X2')
            marker = x1['marker']
        else:
            require('X1closed' not in x and 'write' not in x, n + ' nothing written in the repeat')
            refused(x['X1'], 'COOKIES_PRESENT', gate_events(True, True), n + ' X1 refused in a new process')
            refused(x['X2'], 'COOKIES_PRESENT', gate_events(False, True), n + ' X2')
            marker = first['admission']['present'][app]['X1']['page']['marker']
        if fresh:
            # Only the first run admits X1, so only it can show that a closed Portal stays closed.
            require(x['retirements'] == [], f'{label} L18 a closed Portal is not retired again')
        require(x['read']['marker'] == marker, n + ' marker survives refusal')
        require(x['cookie'] == cookie, n + ' cookie survives refusal')

    # L25: a partitioned cookie from an HTTPS page, with deny back before the next admission.
    x = section['partitioned']
    n = f'{label} L25 partitioned'
    if fresh:
        x1 = admitted(x['X1'], 'partitioned', 'CREATED', gate_events(True, False), n + ' X1')
        marker = x1['marker']
        require(x['write'] == {'echo': 't38-partitioned=1', 'script': ''},
                n + ' the page got an HttpOnly cookie and sent it back')
    else:
        require('write' not in x, n + ' nothing written in the repeat')
        refused(x['X1'], 'COOKIES_PRESENT', gate_events(True, True), n + ' X1 refused in a new process')
        marker = first['admission']['partitioned']['X1']['page']['marker']
    refused(x['X2'], 'COOKIES_PRESENT', gate_events(False, True), n + ' X2 refused')
    require(x['present'] is True and x['read']['marker'] == marker, n + ' cookie and marker survive refusal')
    stored = [[part.strip().lower() for part in cookie.split(';')] for cookie in x['info']]
    require([cookie[0] for cookie in stored] == ['t38-partitioned=1']
            and {'partitioned', 'httponly'} <= set(stored[0]),
            n + ' WebView stored it as a partitioned HttpOnly cookie')
    writes = [r for r in report['fixture']['receipts'] if r['stage'] == 'partitioned']
    require([(r['path'], r['cookie']) for r in writes]
            == ([('/cookie/partitioned', None), ('/cookie/echo', 't38-partitioned=1')] if fresh else []),
            n + ' fixture receipts')

    # L15: failures the device cannot produce on demand, simulated in the recorder.
    sim = section['simulated']
    refused(sim['unknown'], 'COOKIE_CHECK_FAILED',
            ['deny', 'accepts=false', 'denyThirdParty', 'acceptsThirdParty=false', 'hasCookies!'],
            f'{label} L15 failed presence check')
    refused(sim['unverified'], 'POLICY_UNVERIFIED', ['deny-ignored', 'accepts=true'], f'{label} L15 deny not taken')

    # L12: a store from before the rule, with a service worker that would answer.
    legacy = section['legacy']
    n = f'{label} L12 legacy'
    lid = admission_id('legacy')
    if fresh:
        require(legacy['seed'] == {'active': True, 'cached': True}, n + ' worker seeded without the policy')
    else:
        require(legacy['seed'] == 'existing', n + ' seeded store reopened')
    expected = {'binding': f'{origin(lid)}|{profile(lid)}|', 'owner': lid, 'profile': True}
    require(legacy['before'] == expected and legacy['after'] == expected, n + ' record and Profile unchanged')
    refused(legacy['L1'], 'STORE_INELIGIBLE', [], n + ' refused before the cookie gate')
    control = legacy['control']
    require(control['page'] == {'source': 'worker-cache', 'origin': origin(lid), 'controlled': True},
            n + ' control: the retained worker serves its cached page')
    # The worker made no request of its own. In a cold process the navigation may
    # also reach the native client once, whose 404 the worker's answer replaces.
    require(control['workerRequests'] == []
            and control['requests'] in ([], [{'url': f'{origin(lid)}/index.html', 'mainFrame': True}]),
            n + ' control: no request but at most the one navigation')

    # L13: the deny is local to the guest Profiles.
    loc = section['locality']
    n = f'{label} L13 locality'
    require(loc['defaultAccepts'] is True, n + ' the default Profile still accepts cookies after every admission')
    require(loc['hostPage'] == {'cookie': 't38-host=1'} and loc['hostStore'] == 't38-host=1',
            n + ' a host page in the default Profile stores and reads its cookie')
    require(loc['guestsAfterDefaultAccept'] == {'a': False, 'b': False, 'p': False},
            n + ' setting the default policy leaves the guests refusing')
    require(loc['hostCleanup'] is False, n + ' host cookie expired afterwards')

    # L12: every store the gate created records the rule.
    for app in ['a', 'b', 'p', 'httponly', 'foreign', 'partitioned', 'unknown', 'unverified']:
        aid = admission_id(app)
        require(section['bindings'][app] == {'binding': f'{origin(aid)}|{profile(aid)}|{RULE}', 'owner': aid,
                                             'profile': True}, f'{label} L12 {app} binding records the rule')
    require(section['bindings']['legacy'] == expected, f'{label} L12 legacy binding has no rule')


def image_id(app):
    return f'com.example.images.{app}'


BODIES = {
    'gif': (t38_fixture.GIF, 1, 1),
    'png': (t38_fixture.PNG, 2, 3),
    'limit': (t38_fixture.BODIES['/body/limit'][1], 1, 1),
    'payload': (t38_fixture.PAYLOAD, 0, 0),
}
# These fail only while the body is read; every other failure is known from the headers.
BREAKS_OFF = {'over-limit-chunked', 'cut'}
IMAGE_HEADERS = ['accept', 'accept-encoding', 'connection', 'host', 'user-agent']
PAGE_HEADERS = ['client-via', 'content-length', 'content-security-policy', 'content-type', 'x-content-type-options']
MANY = 12


def sent(report, stage, case=None):
    """The requests the fixture received for one stage, and one case of it if given, in order."""
    return [f"{r['listener']} {r['host']} {r['path']}" for r in report['fixture']['receipts']
            if r['stage'] == stage and case in (None, r['case'])]


def image_answer(result, type_, breaks_off=False):
    """What reading one image from A's loader must give, apart from its name and duration."""
    a = image_id('a')
    answer = {'headers': {'Content-Security-Policy': policy(a), 'X-Content-Type-Options': 'nosniff'}}
    if result in BODIES:
        body = BODIES[result][0]
        return answer | {'status': 200, 'mime': type_, 'failure': None, 'length': len(body),
                         'sha256': hashlib.sha256(body).hexdigest()}
    if breaks_off:
        return answer | {'status': 200, 'mime': type_, 'failure': None, 'broken': result, 'breaksAgain': True}
    return answer | {'status': 502, 'mime': 'text/plain', 'failure': result, 'length': 0, 'sha256': EMPTY}


def image_registrations(report, label):
    """L19: refused registrations."""
    section = report['images']['registrations']
    require(set(section) == {c['name'] for c in IMAGES['registrations']}, f'{label} L19 every registration tried')
    for case in IMAGES['registrations']:
        # The repeat finds app A bound by the first run, and leaves that alone too.
        bound = report['run'] == 'repeat' and case.get('app', 'a') == 'a'
        require(section[case['name']]
                == {'outcome': case['outcome'], 'url': None, 'bound': bound, 'unchanged': True},
                f"{label} L19 {case['name']}: {case['outcome']}, no document and no change to the record or Profile")


def image_requests(report, label):
    """L21: the host's credentials were live, and no image request carried any."""
    section = report['images']
    receipts = report['fixture']['receipts']
    control = section['control']
    require({k: control[k] for k in ['main', 'port', 'plain']}
            == {'main': 200, 'port': 200, 'plain': 'HTTP/1.1 200 OK'}, f'{label} L21 control: every listener reachable')
    require(control['calls']['cookies'] > 0 and control['calls']['authenticator'] > 0,
            f'{label} L21 control: the host cookie handler and authenticator were used')
    for case, certificate in [('main', None), ('port', t38_fixture.CLIENT_NAME)]:
        last = [r for r in receipts if r['stage'] == 'control' and r['case'] == case][-1]
        require(last['cookie'] == 't38-host-session=handler' and last['authorization'] == 'Basic aG9zdDpzZWNyZXQ=',
                f'{label} L21 control: the host credentials reached {case}')
        require(last['clientCertificate'] == certificate, f'{label} L21 control: client certificate at {case}')
    require(control['socks'] == 'SOCKS : authentication failed' and report['fixture']['socks'][:1] == ['host:secret'],
            f'{label} L21 control: Java gave the host credentials to a SOCKS proxy')
    require(section['calls'] == control['calls'], f'{label} L21 no image request asked the host for credentials')
    require(section['proxied'] == ['127.0.0.1', 'socks.invalid'] and len(report['fixture']['socks']) == 1,
            f'{label} L21 the image client was offered the SOCKS proxy and did not contact it')

    requested = [r for r in receipts if r['stage'] not in ('control', 'partitioned')]
    require({r['stage'] for r in requested} == {'direct', 'idle', 'limits', 'page', 'page-b', 'race', 'race-deferred',
                                                'race-across', 'closed', 'retired'},
            f'{label} L21 every image receipt belongs to a stage')
    types = {c['path'].rsplit('/', 1)[-1]: c['type'] for c in IMAGES['cases'] + IMAGES['timed']}
    for r in requested:
        n = f"{label} L21 {r['stage']} {r['case']} {r['path']}"
        accept = IMAGES['b'][0]['type'] if r['stage'] == 'page-b' else types[r['case']]
        require(r['headers'] == IMAGE_HEADERS and r['method'] == 'GET' and 'guest' not in r['query']
                and r['values'] == {'accept': accept, 'accept-encoding': 'identity', 'user-agent': 'okhttp/5.5.1'},
                n + ": only the client's own headers")
        require(r['cookie'] is None and r['authorization'] is None and r['clientCertificate'] is None,
                n + ': no credential')
        require(r['protocol'] == ('http/1.1' if r['listener'] == 'port' else None),
                n + ': HTTP/1.1 where the server prefers HTTP/2')
    require(section['stores'] == {'default': 't38-host-session=webview', 'a': False, 'b': False},
            f'{label} L21 no response cookie stored anywhere')


def image_loading(report, label):
    """L20: each case read straight from the loader."""
    section = report['images']
    cases = IMAGES['cases']
    require([d['name'] for d in section['direct']] == [c['name'] for c in cases], f'{label} L20 every case read')
    for case, got in zip(cases, section['direct']):
        n = f"{label} L20 {case['name']}"
        require(got == image_answer(case['result'], case['type'], case['name'] in BREAKS_OFF) | {'name': case['name']},
                f"{n}: {case['result']}")
        require(sent(report, 'direct', case['name']) == case['receipts'], n + ' receipts')
    for listener, paths in [('port', ['/control', '/static/certificate']), ('plain', ['/static/direct'])]:
        require(sorted({r['path'] for r in report['fixture']['receipts'] if r['listener'] == listener}) == paths,
                f'{label} L20 no refused request reached the {listener} listener')
    require(report['fixture']['connections']['plain'] == 1, f'{label} L20 no refused redirect opened a connection')

    require(section['idle'] == [image_answer('gif', 'image/gif')] * 2,
            f'{label} L20 an image loads after the server closed its idle connection')
    require(sent(report, 'idle') == ['main localhost /static/direct'] * 2, f'{label} L20 idle receipts')

    for name, answer, least, most, requests in [
        ('held', image_answer('NETWORK', 'image/gif'), 9_500, 14_000, ['main localhost /held']),
        ('drip', image_answer('NETWORK', 'image/gif', True), 29_000, 34_000, ['main localhost /drip']),
        ('crawl', image_answer('NETWORK', 'image/gif'), 29_000, 34_000, ['main localhost /hop/crawl'] * 4),
    ]:
        got = dict(section['limits'][name])
        elapsed = got.pop('ms')
        require(got == answer and least <= elapsed <= most, f'{label} L20 {name} gives up in time ({elapsed} ms)')
        require(sent(report, 'limits', name) == requests, f'{label} L20 {name} receipts')


def image_pages(report, label):
    """L22, L23: the same cases in A's page, attempts to run an image, and B's page."""
    page = report['images']['pageA']
    a, o = image_id('a'), origin(image_id('a'))
    require(page['images']['origin'] == o and page['images']['cookie'] == '', f'{label} L22 page A at its origin')
    # Requests besides the image itself: a read, or an image and two attempts to run it.
    extra = {'direct': 1, 'refused-path': 1, 'cut': 1, 'disguised': 3}
    for case in IMAGES['cases']:
        n = f"{label} L22 {case['name']}"
        _, width, height = BODIES.get(case['result'], (None, 0, 0))
        require(page['images']['images'][case['path']]
                == {'event': 'load' if width else 'error', 'width': width, 'height': height,
                    'src': f"{o}/{case['path']}?guest=secret"}, n + ' in the page')
        require(sent(report, 'page', case['name']) == case['receipts'] * (1 + extra.get(case['name'], 0)),
                n + ' page receipts')

    def answer(status, body=b'', mime='text/plain', app=a):
        return {'status': status, 'type': mime, 'policy': policy(app), 'headers': PAGE_HEADERS,
                'sha256': hashlib.sha256(body).hexdigest()}

    # The fetched answers show the loader's headers and nothing from upstream.
    require(page['reads'] == [
        answer(200, t38_fixture.GIF, 'image/gif'),  # with guest headers, which L21 shows were not forwarded
        answer(405), answer(405),                   # HEAD and POST
        answer(502),                                # a refused redirect
        {'error': 'TypeError'},                     # a cut-off body
        answer(404), answer(404), answer(404), answer(404),  # unregistered path and other spellings
    ], f'{label} L22 L23 page A reads')
    require(page['execute'] == {'image': 'error', 'route': [], 'control': ['document', 'script']},
            f'{label} L23 the image route runs nothing, and the same bytes run as package files')

    # B's identical path has its own target, and A's paths do not exist in B.
    b, bo = report['images']['pageB'], origin(image_id('b'))
    require(b['images'] == {'origin': bo, 'cookie': '', 'images': {
        'images/direct': {'event': 'load', 'width': 2, 'height': 3, 'src': f'{bo}/images/direct?guest=secret'},
        'images/typed': {'event': 'error', 'width': 0, 'height': 0, 'src': f'{bo}/images/typed?guest=secret'}}},
        f"{label} L22 B loads its own target and not A's image")
    require(b['reads'] == [answer(404, app=image_id('b'))], f"{label} L22 A's path is a package 404 in B")
    require(sent(report, 'page-b') == ['main localhost /static/b'], f'{label} L22 B receipts')


def image_lifetime(report, label):
    """L24: a held image and the page's other files, and the end of a Portal."""
    section = report['images']

    def loaded(race, count, name):
        require(race['file'] == 200 and [i['event'] for i in race['images']] == ['load'] * count,
                f'{label} L24 {name}: the file and {count} images load')

    for name, stage in [('race', 'race'), ('deferredRace', 'race-deferred')]:
        loaded(section[name]['1'], 1, name)
        loaded(section[name][str(MANY)], MANY, name)
        require(sent(report, stage) == ['main localhost /slow'] * (MANY + 1), f'{label} L24 {name} receipts')
    loaded(section['raceAcross']['a'], MANY, 'race across A')
    loaded(section['raceAcross']['b'], 0, 'race across B')
    require(sent(report, 'race-across') == ['main localhost /slow'] * MANY, f'{label} L24 race across receipts')
    one = section['race']['1']
    require(one['images'][0]['ms'] >= t38_fixture.SLOW_SECONDS * 1000 and one['fileMs'] < 1000,
            f'{label} L24 a package file loads while the server holds one image')

    closing = section['closing']
    require(closing['refusal'] == 'POLICY_LOST', f'{label} L24 the store refusal')
    for how, reason in [('closed', None), ('retired', 'POLICY_LOST')]:
        require(closing[how] == {'active': False, 'retiredBy': reason, 'after': image_answer('ENDED', 'image/gif')},
                f'{label} L24 {how} Portal ended')
        require(sorted(sent(report, how)) == ['main localhost /held', 'main localhost /held/body'],
                f'{label} L24 {how} no request after the end')
        for r in report['fixture']['receipts']:
            if r['stage'] == how:
                # Well before the client's own limit of 10 seconds.
                require(r['closedEarly'] is True and r['heldMs'] < 5_000, f"{label} L24 {how} {r['path']} cancelled")


def images(report, label):
    """L19-L24: registered remote images against the HTTPS fixture."""
    image_registrations(report, label)
    image_requests(report, label)
    image_loading(report, label)
    image_pages(report, label)
    image_lifetime(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'loader-{run}.json').read_text(encoding='utf-8'))
               for run in ['first', 'repeat']}
    for run, report in reports.items():
        label = f'Android/{run}'
        require(report['run'] == run, label + ' report is the named run')
        build(report, label)
        identities(report, label)
        manifests(report, label)
        store_binding(report, label, run)
        loader(report, label)
        page(report, label, run)
        admission(report, label, run, None if run == 'first' else reports['first'])
        images(report, label)
    print(f'T38 parts 1 to 3: {checks} checks passed')


if __name__ == '__main__':
    main()
