"""Verify retained T38 loader reports against the README criteria L01-L11.

Usage: python3 native/android/verify_t38.py [results-directory]
Reads loader-first.json and loader-repeat.json. Keys, origins, policies and
file digests are recomputed here from the sources, not taken from the reports.
"""
from pathlib import Path
import base64
import hashlib
import json
import re
import sys

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / 'loader-app/src/main/assets'
VECTORS = json.loads((ASSETS / 't38-vectors.json').read_text(encoding='utf-8'))
ID = re.compile(r'[a-z0-9]+(\.[a-z0-9-]+)+')
REMOTE = 'https://moonpool-t38.example'
EMPTY = hashlib.sha256(b'').hexdigest()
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
    sources = {str(p.relative_to(ROOT)) for pattern in ['portal-web/src/main/kotlin/**/*.kt',
                                                        'loader-app/src/main/kotlin/**/*.kt',
                                                        'loader-app/src/main/assets/**/*']
               for p in ROOT.glob(pattern) if p.is_file()}
    require(sources <= set(meta['sources']), label + ' L01 every T38 source is recorded')
    expected = {'assets/' + str(p.relative_to(ASSETS)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in ASSETS.rglob('*') if p.is_file()}
    require(meta['packaged'] == expected, label + ' L01 every fixture is packaged byte for byte')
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

    def state(binding, owner, exists):
        return {'binding': binding, 'owner': owner, 'profile': exists}

    lost, owned = 'com.example.loader.lost', 'com.example.loader.owned'
    expected = {
        'orphanProfile': ('UNVERIFIED_STORE', state(None, None, True)),
        'missingProfile': ('STORE_MISSING', state(f'{origin(lost)}|{profile(lost)}', lost, False)),
        'conflictingBinding': ('BINDING_CONFLICT',
                               state('https://mp-wrong.invalid|moonpool-v1-wrong', None, False)),
        'ownedProfile': ('BINDING_CONFLICT', state(None, 'com.example.loader.squatter', False)),
        'foreignOwner': ('BINDING_CONFLICT',
                         state(f'{origin(owned)}|{profile(owned)}', 'com.example.loader.usurper', True)),
    }
    for name, (outcome, before) in expected.items():
        entry = report['registry'][name]
        require(entry['outcome'] == outcome, f'{label} L04 {name} refused as {outcome}')
        require(entry['before'] == before and entry['after'] == before,
                f'{label} L04 {name} preserved the record and the store')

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
    # Each page's cookie landed in its own Profile only, then was expired.
    cookies = report['portals']['cookies']
    require(cookies['origins'] == [oa, ob], label + ' L11 cookie origins')
    require(cookies['written'] == {'a': ['t38-owner=A', None], 'b': [None, 't38-owner=B'],
                                   'default': [None, None]}, label + ' L11 each cookie is only in its own Profile')
    require(cookies['expired'] == {name: [None, None] for name in ['a', 'b', 'default']},
            label + ' L11 test cookies expired')


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    for run in ['first', 'repeat']:
        report = json.loads((directory / f'loader-{run}.json').read_text(encoding='utf-8'))
        label = f'Android/{run}'
        require(report['run'] == run, label + ' report is the named run')
        build(report, label)
        identities(report, label)
        manifests(report, label)
        store_binding(report, label, run)
        loader(report, label)
        page(report, label, run)
    print(f'T38 part 1: {checks} checks passed')


if __name__ == '__main__':
    main()
