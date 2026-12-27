"""Verify retained T39 loader reports against the README criteria IL01-IL29.

IL01-IL14 are part 1 (the loader), IL15-IL21 part 2 (the store gate) and
IL22-IL28 part 3 (the remote images), and IL29 the accounts and erasing of T50.

Usage: python3 native/ios/verify_t39.py [results-directory]
Reads loader-first.json and loader-repeat.json. Origins, store UUIDs, policies
and file digests are recomputed here from the sources, not taken from the
reports. What was sent comes from the receipts of the fixture servers.
"""
from collections import Counter
from pathlib import Path
import hashlib
import json
import re
import sys
import uuid

from build_t39 import ASSETS, FIXTURES, ROOT, packaged_files, source_files
from simulator import evidence

sys.path.insert(0, str(ROOT.parent / 'android'))
import t38_fixture  # noqa: E402

APPS = FIXTURES / 'moonpool-apps'
VECTORS = json.loads((FIXTURES / 't39-vectors.json').read_text(encoding='utf-8'))
T38 = json.loads((ASSETS / 't38-vectors.json').read_text(encoding='utf-8'))
IMAGES, T38_IMAGES = (json.loads(path.read_text(encoding='utf-8'))
                      for path in [FIXTURES / 't39-images.json', ASSETS / 't38-images.json'])
CASES = T38_IMAGES['cases'] + IMAGES['cases']
ID = re.compile(r'[a-z0-9]+(\.[a-z0-9-]+)+')
EMPTY = hashlib.sha256(b'').hexdigest()
RULE = 'worker-src-none/1'
A, B = 'com.example.loader.a', 'com.example.loader.b'
HTML, TEXT, JSON_ = ('text/html; charset=utf-8', 'text/plain; charset=utf-8', 'application/json; charset=utf-8')
PATHS = {'main': f'moonpool://{A}/index.html', 'served': f'moonpool://{A}/child.html',
         'nested': f'moonpool://{A}/child.html', 'initialBlank': 'about:blank', 'initialSrcdoc': 'about:srcdoc',
         'replacedBlank': 'about:blank', 'replacedSrcdoc': 'about:srcdoc'}
CHANNELS = {'fetch': 'GET', 'xhr': 'GET', 'beacon': 'POST', 'events': 'GET', 'socket': 'GET', 'form': 'POST'}
IMAGE_A, IMAGE_B = 'com.example.images.a', 'com.example.images.b'
ADMISSION = ['unrelated', 'own', 'partitioned', 'c', 'd', 'k', 'effects', 'a', 'b', 'p', 'm', 'r', 'z',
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
    return (f"frame-src {o}; object-src {o}; form-action {o}; report-uri {o}/.moonpool/navigation, "
            f"worker-src 'none'; object-src 'none'; connect-src {o}")


def headers(app_id, media_type):
    return {'Content-Type': media_type, 'Content-Security-Policy': policy(app_id), 'X-Content-Type-Options': 'nosniff'}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record(app_id, **changes):
    return {'id': app_id, 'origin': origin(app_id), 'store': store_id(app_id), 'rule': RULE, 'stage': 'ready', 'account': 'none'} | changes


def build(report, label):
    """IL01: the reported build is the installed one, built clean from these sources."""
    for name, passed in evidence(report, packaged_files(), source_files()).items():
        require(passed, f'{label} IL01 {name}')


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
    noted, made = f'record {store_id(app)}', f'create {store_id(app)}'
    # The second record says that the store was found empty.
    events = [noted, made, noted]
    require(model['createThenVerify'] == {'outcomes': ['created', 'verified'], 'events': events, 'records': 1},
            label + ' IL04 record before store, then record again, then verify')
    require(model['failedWrite'] == {'outcomes': ['notRecorded'], 'events': [], 'records': 0},
            label + ' IL04 a failed write creates no store')
    require(model['notListed'] == {'outcomes': ['storeUnavailable'] * 2, 'events': [noted, made] * 2, 'records': 1},
            label + ' IL04 a store that never appears is not used, and each opening tries again')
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
    opened = [e['id'] for e in report['origins']] + [A, B, case('big'), case('during'), IMAGE_A, IMAGE_B]
    opened += [f'com.example.admission.{app}' for app in ADMISSION]
    require(report['records'] == [record(i) for i in opened], label + ' IL04 one durable record per opened app')


MODEL_APPS = {name: f'com.example.model.{name}' for name in ['a', 'b', 'other', 'new']}


def account_model(report, label):
    """IL29: accounts and erasing, with a process that ends after every step and with every step failing once."""
    model, at = dict(report['accountModel']), label + ' IL29'
    nothing = {'browser': None, 'session': None, 'values': None}

    def own(account):
        return dict.fromkeys(nothing, account)

    def visits(**by):
        """`a_anna=…`: what a guest of app a finds for Anna."""
        return {f"{MODEL_APPS[app]} {account}": seen for who, seen in by.items() for app, account in [who.split('_')]}

    def with_values(*names, stored=('a_anna', 'a_ben', 'b_anna')):
        """Nothing of the pages and the session, and the values that each account has stored."""
        return visits(**{who: nothing | {'values': who.split('_')[1] if who in stored else None} for who in names})

    a, ab, new = ['a_anna', 'a_ben'], ['a_anna', 'a_ben', 'b_anna', 'b_ben'], ['new_anna', 'new_ben']
    untouched = with_values(*ab) | visits(a_anna=own('anna'), b_anna=own('anna'))
    unavailable, unfinished = {'refused': 'storeUnavailable'}, {'refused': 'erasingUnfinished'}

    def scenario(name, log, start, after, failures, unread, blocked, freely=()):
        """
        [start] is found if the process ends before the first step and [after] after any step. [failures] has the answer
        for each step that can fail; the first of them changes nothing. [unread] has it for each question about the records
        and the stores that fails. [freely] are the steps whose order is open.
        """
        seen = model.pop(name)
        first, last = (min(map(log.index, freely)), max(map(log.index, freely)) + 1) if freely else (0, 0)
        order = seen['log'][:first] + sorted(seen['log'][first:last], key=log.index) + seen['log'][last:]
        require(order == log and seen['result'] is None, f'{at} {name}: these steps in this order')
        require(seen['afterwards'] == [(after if step != 'start' else start) | {'after': step} for step in ['start', *seen['log']]],
                f'{at} {name}: what each account finds if the process ends after each step')
        told = [(one['step'], one['result']) for one in seen['failures']]
        require(sorted(told, key=lambda one: log.index(one[0])) == list(failures.items()), f'{at} {name}: each failure is told')
        for index, one in enumerate(seen['failures']):
            require(one == (after if index else start) | {'step': one['step'], 'result': one['result']},
                    f"{at} {name}: what each account finds after '{one['step']}' has failed")
        # Whatever cannot be read, a change that is said to be done is done. One that is refused has not begun,
        # or it goes on with the next opening.
        require([one['result'] for one in seen['unread']] == list(unread), f'{at} {name}: each question without an answer is told')
        for index, one in enumerate(seen['unread'], 1):
            require(one == (after if one['log'] else start) | {'log': one['log'], 'result': one['result']},
                    f'{at} {name}: what each account finds after question {index} had no answer')
        result, still = blocked
        require(seen['blocked'] == {'result': result, 'still': after | still, 'later': after},
                f'{at} {name}: closed while the cookies cannot be deleted, and empty once they can')

    def preparing(app, before, now):
        steps = [f'new {app} {before}', f'remove {app}', f'create {app}', f'ready {app} {now}']
        return steps, {step: 'storeUnavailable' if 'create' in step else 'notRecorded' for step in steps if 'remove' not in step}

    def erasing(what, records, never_opened=()):
        steps = [f'begin {what}', 'values', *(step for app in records for step in [f'remove {app}', f'new {app} nobody']),
                 *(f'remove {app}' for app in never_opened), f'end {what}']
        return steps, {step: 'notRecorded' if step == steps[0] else 'erasingUnfinished' for step in steps if 'remove' not in step}

    empty = with_values(*new)
    # The records, the erasings, the stores and the records again. Nothing has begun then.
    before_opening = ['recordsUnreadable', 'recordsUnreadable', 'storeUnavailable', 'recordsUnreadable']
    log, failures = preparing('new', 'nobody', 'anna')
    scenario('first', log, empty, empty, failures, before_opening, ('storeUnavailable', visits(**dict.fromkeys(new, unavailable))))
    log, failures = preparing('a', 'anna', 'ben')
    scenario('change', log, with_values(*a) | visits(a_anna=own('anna')), with_values(*a), failures, before_opening,
             ('storeUnavailable', visits(**dict.fromkeys(a, unavailable))))
    log, failures = erasing('a', ['a'])
    scenario('app', log, untouched, with_values(*ab, stored=['b_anna']) | visits(b_anna=own('anna')), failures, ['erasingUnfinished'],
             ('erasingUnfinished', visits(**dict.fromkeys(a, unfinished))))
    log, failures = erasing('anna', ['a', 'b'])
    scenario('account', log, untouched, with_values(*ab, stored=['a_ben']), failures,
             # Whose Portals end at once, what there is to erase, and for each app whether that is still so and what to record.
             [None, *5 * ['erasingUnfinished']],
             # The other app has ended its part, so Ben can open it.
             ('erasingUnfinished', visits(**dict.fromkeys([*a, 'b_anna'], unfinished))), freely=log[2:6])
    log, failures = erasing('new', [], never_opened=['new'])
    scenario('unregistered', log, empty, empty, failures, ['erasingUnfinished'], ('erasingUnfinished', visits(**dict.fromkeys(new, unfinished))))

    together = model.pop('together')
    # Both callers wait for the same end, and either can hear of it first.
    twice = together['two at once']
    twice[7:9] = sorted(twice[7:9])
    begun, ended = ['begin a', 'values'], ['remove a', 'new a nobody', 'end a']
    opened = ['new a nobody', 'remove a', 'create a', 'ready a anna']
    for_ben = ['new a anna', 'remove a', 'create a', 'ready a ben']
    require(together == {
        'opened while erased': [*begun, 'other app: done', *ended, 'erase: done', *opened, 'open: done'],
        # What was to be removed for Ben is removed, and then the erasing makes sure of it.
        'erased while opened': ['new a anna', *begun, 'open: dataErased', 'remove a', *ended, 'erase: done'],
        # They share the removal for the first app.
        'two at once': [*begun, 'begin anna', 'values', *ended, 'app again: done', 'app: done',
                        'remove b', 'new b nobody', 'end anna', 'account: done'],
        # Ben needs one app only, and does not wait for the other one. Anna does, because the erasing is hers.
        'one app takes long': ['begin anna', 'values', 'remove b', 'new b nobody', 'new b nobody', 'remove b', 'create b', 'ready b ben',
                               'open: done', 'for anna: erasingUnfinished', 'remove a', 'new a nobody', 'end anna', 'account: done'],
        # The first removal was for Ben, so Anna needs another one.
        'another account': ['new a anna', 'given up: storeUnavailable', 'remove a', 'new a anna', 'remove a', 'create a', 'ready a anna',
                            'open: done'],
        'late': [*begun, 'erase: erasingUnfinished', 'open: erasingUnfinished', *ended, *opened, 'open again: done'],
        # Whoever is first has the app until that opening has ended.
        'two accounts': ['ben: otherAccountOpen', 'anna: done', *for_ben, 'ben later: done'],
    }, at + ' whoever comes meanwhile waits, and the work is done once and in order')
    closed = dict.fromkeys([*ab, 'other_anna', 'new_anna'], 'erasingUnfinished')
    require(model.pop('concerned') == visits(**closed, other_ben=None, new_ben=None),
            at + ' an unfinished erasing of an account closes every app for it, and the apps that may hold its data for all')
    require(model == {}, at + ' every case')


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
    # WebKit reports the four frames, the four embedded pages and the form of every path (IL09, IL10).
    # What a Portal does with a report is T45's: this page has to go on.
    reports = Counter({('POST', f'{oa}/.moonpool/navigation', None): 4 + 4 + len(PATHS)})
    for name, portal, requests in [('A', a, expected + reports), ('B', b, Counter([('GET', f'{ob}/index.html', 200)])),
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
        [('frame-src', blocked) for blocked in ['data', 'blob', remote, ob]] + 4 * [('object-src', 'data')]
        + 4 * [('object-src', 'blob')] + [('worker-src', f'{oa}/worker.js'), ('worker-src', f'{oa}/shared.js')]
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


FAILED = 'fail NSURLErrorDomain -1008'
CANCELLED = 'fail NSURLErrorDomain -999'
WHOLE = ['response 200', 'data', 'finish']
BODIES = {
    'gif': (t38_fixture.GIF, 1, 1),
    'png': (t38_fixture.PNG, 2, 3),
    'limit': (t38_fixture.BODIES['/body/limit'][1], 1, 1),
    'payload': (t38_fixture.PAYLOAD, 0, 0),
    'late': (t38_fixture.GIF + bytes(600), 0, 0),
}
# These fail only while the body is read; every other failure is known before the response.
BREAKS_OFF = {'over-limit-chunked', 'bomb', 'cut-late', 'cut-chunk', 'endless'}
# The app waits for half a second before it ends its requests. They end at the server within this time.
ENDS_WITHIN_MS = 1_200


def sent(report, stage, case=None):
    """The requests the image fixture received for one stage, and one case of it if given, in order."""
    return [f"{r['listener']} {r['host']} {r['path']}" for r in report['imageFixture']['receipts']
            if r['stage'] == stage and case in (None, r['case'])]


def swift(name):
    """The name that the shared vectors give a reason, as a case of the Swift enumeration."""
    first, *others = name.lower().split('_')
    return first + ''.join(map(str.capitalize, others))


def image_answer(result, media_type='image/gif', breaks_off=False):
    """What reading one image from A's loader gives, apart from how long it takes."""
    if result in BODIES:
        body = BODIES[result][0]
        return {'status': 200, 'headers': headers(IMAGE_A, media_type), 'failure': None, 'length': len(body),
                'sha256': hashlib.sha256(body).hexdigest()}
    if breaks_off:
        return {'status': 200, 'headers': headers(IMAGE_A, media_type), 'failure': None, 'broken': swift(result)}
    return {'status': 502, 'headers': headers(IMAGE_A, TEXT), 'failure': swift(result), 'length': 0, 'sha256': EMPTY}


def image_registrations(report, label, run):
    """IL22: which registrations are refused, and that they are before anything is bound."""
    section = dict(report['images']['registrations'])
    require(section.pop('accepted') == {'outcome': 'opened'}, label + ' IL22 every allowed form')
    refused = {case['name']: swift(case['outcome']) for case in T38_IMAGES['registrations'] + IMAGES['registrations']}
    refused |= dict.fromkeys(['package link', 'below a package link', 'entry that the package lacks'], 'imageRouteConflict')
    require(sorted(section) == sorted(refused), label + ' IL22 every registration')
    # The repeat finds the record and the store of the first run, and leaves them alone too.
    state = [run == 'repeat'] * 2
    for name, outcome in refused.items():
        require(section[name] == {'outcome': outcome, 'madeHandler': False, 'before': state, 'after': state},
                f'{label} IL22 {name} refused as {outcome}')


def image_loading(report, label):
    """IL23: each case read straight from the loader, with what the servers received for it."""
    section = report['images']
    require([answer['name'] for answer in section['direct']] == [case['name'] for case in CASES], label + ' IL23 every case')
    for case, answer in zip(CASES, section['direct']):
        name = f"{label} IL23 {case['name']}"
        expected = image_answer(case['result'], case['type'], case['name'] in BREAKS_OFF)
        require(answer == {'name': case['name']} | expected, f"{name}: {case['result']}, got {answer}")
        require(sent(report, 'direct', case['name']) == case['receipts'], name + ' receipts')
    receipts = report['imageFixture']['receipts']
    query = next(r['query'] for r in receipts if (r['stage'], r['case'], r['path']) == ('direct', 'redirect-query', '/static/final'))
    require(query == 'stage=direct&case=redirect-query&signature=1', label + ' IL23 the query of a redirect is passed on')
    connections = report['imageFixture']['connections']
    for listener, paths in [('port', ['/control', '/static/certificate']), ('plain', ['/static/b']),
                            ('stranger', ['/static/b']), ('misnamed', ['/static/b']), ('incomplete', []),
                            ('incomplete_control', ['/static/b']), ('old', ['/static/b'])]:
        require(sorted({r['path'] for r in receipts if r['listener'] == listener}) == paths,
                f'{label} IL23 no refused request reached the {listener} listener')
    require(connections['plain'] == 1, label + ' IL23 no refused redirect opened a connection')
    # The host's, if it made any, and at least one for each reading of the image.
    for listener, least in [('stranger', 3), ('misnamed', 3), ('incomplete', 2), ('old', 4)]:
        require(connections[listener] >= least, f'{label} IL23 the {listener} server was asked')
    issuers = report['imageFixture']['issuers']
    require(issuers and set(issuers) == {'/incomplete_control'},
            label + ' IL23 only for the host did the system request what a certificate names')
    require(section['variants'] == {'elsewhere': [403] * 5, 'methods': [405] * 6, 'withoutQuery': [image_answer('gif')] * 2},
            label + ' IL23 the path at other origins and with other methods')
    require([(r['path'], r['query']) for r in receipts if r['stage'] == '']
            == [('/static/plain', ''), ('/hop/bare', 'signature=1'), ('/static/plain', '')],
            label + " IL23 no query of the guest is passed on, and none of the first target after a redirect")
    [alone] = IMAGES['alone']
    require(section['alone'] == image_answer(alone['result']) | {'ms': section['alone']['ms']}
            and sent(report, 'alone') == alone['receipts'], f"{label} IL23 {alone['name']}")
    require(section['again'] == [image_answer('gif')] * 4 and sent(report, 'again') == [
        'main localhost /static/direct', 'main localhost /static/direct', *['main localhost /hop/301', 'main localhost /static/final'] * 2],
        label + ' IL23 the same image twice is asked for twice')

    for name, breaks_off, least, most, requests in [
        ('held', False, 9_900, 12_500, ['main localhost /held']),
        ('held-late', True, 9_900, 12_500, ['main localhost /held/late']),
        ('held-redirect', False, 9_900, 12_500, ['main localhost /held/redirect']),
        ('drip', False, 29_900, 35_000, ['main localhost /drip']),
        ('drip-late', True, 29_900, 35_000, ['main localhost /drip/late']),
        ('crawl', False, 29_900, 35_000, ['main localhost /hop/crawl'] * 4),
        ('chunks', True, 29_900, 35_000, ['main localhost /body/chunks']),
    ]:
        answer = dict(section['limits'][name])
        elapsed = answer.pop('ms')
        require(least <= elapsed <= most, f'{label} IL23 {name} gives up in time ({elapsed} ms)')
        require(answer == image_answer('NETWORK', breaks_off=breaks_off), f'{label} IL23 {name} fails')
        require(sent(report, 'limits', name) == requests, f'{label} IL23 {name} receipts')
        if name in ('crawl', 'chunks'):
            continue  # Nothing is held, or the connection stays open until URLSession has read everything.
        [held] = [r for r in receipts if (r['stage'], r['case']) == ('limits', name) and 'heldMs' in r]
        require(held['closedEarly'] is True and least - 500 <= held['heldMs'] <= most, f'{label} IL23 {name} ended at the server too')
    queued = sent(report, 'queued')
    require(section['queued'] == ['response 502', 'finish'] and queued == ['main localhost /held'] * 16 + ['main localhost /drip'],
            label + ' IL23 an image waited for its place')
    held = [(r['closedEarly'], r['heldMs']) for r in receipts if r['stage'] == 'queued']
    require(all(closed is True and 2_000 <= ms <= 4_500 for closed, ms in held[:16]), label + ' IL23 the others left after about three seconds')
    require(held[16][0] is True and 29_400 <= held[16][1] <= 35_000,
            f'{label} IL23 its 30 seconds started when it got the place ({held[16][1]} ms)')


def image_requests(report, label):
    """IL24: the host's credentials were live, and no image request carried any."""
    section, fixture = report['images'], report['imageFixture']
    receipts, password = fixture['receipts'], 'Basic aG9zdDpzZWNyZXQ='
    answered = ['main', 'port', 'plain', 'stranger', 'misnamed', 'incomplete', 'old', 'stored', 'storedCertificate', 'watched']
    require(section['control'] == dict.fromkeys(answered, 200) | {'proxy': 0, 'storedPassword': 0, 'cached': [200, 200],
                                                                 'cookies': ['t38-image']}, label + ' IL24 the control requests')
    # URLSession takes the stored password for a server by itself, but not the stored certificate.
    for case, certificate in [('main', None), ('port', t38_fixture.CLIENT_NAME), ('stored-certificate', None)]:
        last = [r for r in receipts if (r['stage'], r['case']) == ('control', case)][-1]
        require((last['cookie'], last['authorization'], last['clientCertificate'])
                == ('t39-host-session=shared', password, certificate), f'{label} IL24 control: what the host sends to {case}')
    require(len(sent(report, 'control', 'cached')) == 1, label + ' IL24 control: the second answer came from the cache')
    require(all(section['kept']['control'].values()), label + " IL24 control: the host's own answer is in its cache and in files")
    require(section['kept']['image'] == {'cached': False, 'address': [], 'body': []},
            label + " IL24 no image in the host's cache or in a file")
    require(section['watched'] == [f"https://localhost:{fixture['ports']['main']}/static/b?stage=control&case=watched"],
            label + ' IL24 a protocol that the host app adds to every session sees only the request of the host')
    none = {'quic': 0, 'quic_control': 0}
    advertised = fixture['advertised'][:4]
    require(sent(report, 'advertised') == ['main localhost /alt-svc'] * 2, label + ' IL24 the images asked of such a server')
    require(section['advertised'] == [200] * 4 and [path for path, _ in advertised]
            == ['/alt-svc/control', '/alt-svc', '/alt-svc', '/alt-svc/control'], label + ' IL24 two servers advertise HTTP/3')
    require([packets for _, packets in advertised[:3]] == [none] * 3,
            label + ' IL24 no image follows what was advertised to it or to the host')
    require(fixture['packets']['quic_control'] > 0, label + ' IL24 control: the host follows an advertised HTTP/3 port')
    proxied = {name: [given for target, given in fixture['proxy'] if target == f'{name}:443']
               for name in ['control.proxy.invalid', 'stored.proxy.invalid', 'proxy.invalid']}
    require(sum(map(len, proxied.values())) == len(fixture['proxy']) and password.lower() in proxied['control.proxy.invalid'],
            label + ' IL24 control: the host gives the proxy its password')
    require(set(proxied['stored.proxy.invalid']) == {None}, label + ' IL24 control: URLSession does not take a stored one by itself')

    requested = [r for r in receipts if r['stage'] not in ('control', 'partitioned')]
    require({r['stage'] for r in requested} == {'advertised', 'alone', 'direct', '', 'again', 'abandoned', 'limits', 'queued', 'calls',
                                                'page', 'page-b', 'lanes', 'aborted', 'closed', 'released', 'retired'},
            label + ' IL24 every image receipt belongs to a stage')
    require(fixture['kept'] and all(re.search('[?&]stage=(control|partitioned)&', path) for paths in fixture['kept'] for path in paths),
            label + ' IL24 only the host and a page of its own use a connection twice or leave it open')
    types = {case['path'].rsplit('/', 1)[-1]: case['type'] for case in CASES + IMAGES['alone'] + IMAGES['timed'] + IMAGES['b']}
    for r in requested:
        name = f"{label} IL24 {r['stage']} {r['case']} {r['path']}"
        if r['stage'] == '':  # IL23 has checked their queries.
            r = r | {'case': 'direct', 'query': 'stage=&case=direct'}
        accept = T38_IMAGES['b'][0]['type'] if (r['stage'], r['case']) == ('page-b', 'direct') else types[r['case']]
        require(r['headers'] == ['accept', 'accept-encoding', 'accept-language', 'connection', 'host', 'user-agent']
                and r['method'] == 'GET', name + ": only the client's own headers")
        query = f"stage={r['stage']}&case={r['case']}"
        if r['path'] == '/static/final':  # Two redirects add something, one of them until the address is 8 KiB long.
            query += {'redirect-query': '&signature=1', 'redirect-8k': '&pad='}.get(r['case'], '')
            query += 'x' * (8192 - len(f"{r['path']}?{query}")) * (r['case'] == 'redirect-8k')
        require(r['query'] == query, name + ': the query of the target or the redirect')
        values = r['values']
        require((values['accept'], values['accept-encoding']) == (accept, 'identity')
                and re.fullmatch(r'Moonpool%20T39/\S+ CFNetwork/\S+ Darwin/\S+', values['user-agent']), name + ': their values')
        require(r['cookie'] is None and r['authorization'] is None and r['clientCertificate'] is None, name + ': no credential')
    guest = {'Accept-Language': 'guest', 'Authorization': 'guest', 'Range': 'bytes=0-9', 'X-Guest': '1'}
    require(guest.items() <= section['pageA']['guestHeaders'].items() and fixture['guestLanguages'] == 0,
            label + " IL24 the guest's headers reached the handler and no server")
    asked = {name: 1 + sum(r['url'].split('?')[0] == f'{origin(IMAGE_A)}/images/{name}' for r in section['pageA']['requests'])
             for name in ['proxy', 'socks']}
    require(proxied['proxy.invalid'] == [None] * asked['proxy'], label + ' IL24 the proxy gets no password with an image')
    require(fixture['socks'] == ['host:secret'] * asked['socks'], label + ' IL24 the host gave the other proxy its password itself')
    require(fixture['packets']['quic'] == 0, label + ' IL24 no image follows an advertised HTTP/3 port')
    stores = section['stores']
    require(sorted(stores) == ['a', 'b', 'default', 'shared'] and 't39-host-session' in stores['shared'],
            label + ' IL24 every store was read')
    # The host page of IL16 leaves a cookie in the default store for ten minutes, also across an installation.
    require({name for names in stores.values() for name in names} <= {'t39-host-session', 't39-host'} and stores['a'] == stores['b'] == [],
            label + ' IL24 no response cookie stored anywhere')


def image_pages(report, label):
    """IL25, IL26: the same cases in A's page, attempts to run an image, and B's page."""
    page, o = report['images']['pageA'], origin(IMAGE_A)
    require(page['images']['origin'] == o and page['images']['cookie'] == '', label + ' IL25 page A at its origin')
    require(len(page['images']['images']) == len(CASES), label + ' IL25 every case')
    for case in CASES:
        name = f"{label} IL25 {case['name']}"
        _, width, height = BODIES.get(case['result'], (None, 0, 0))
        require(page['images']['images'][case['path']]
                == {'event': 'load' if width else 'error', 'width': width, 'height': height,
                    'src': f"{o}/{case['path']}?guest=secret"}, name + ' in the page')
        answers = [r['status'] for r in page['requests']
                   if (r['method'], r['url'].split('?')[0]) == ('GET', f"{o}/{case['path']}")]
        status = 200 if case['result'] in BODIES or case['name'] in BREAKS_OFF else 502
        require(answers and set(answers) == {status}, f'{name} answered {status}')
        require(sent(report, 'page', case['name']) == case['receipts'] * len(answers), name + ' page receipts')

    def answer(status, body=b'', media_type=TEXT, app=IMAGE_A):
        return {'status': status, 'type': media_type, 'policy': policy(app), 'sha256': hashlib.sha256(body).hexdigest(),
                'headers': ['content-security-policy', 'content-type', 'x-content-type-options']}

    # The fetched answers show the loader's headers and nothing from upstream.
    require(page['reads'] == [
        answer(200, t38_fixture.GIF, 'image/gif'),  # with guest headers, which IL24 shows were not forwarded
        answer(405), answer(405),                   # HEAD and POST
        answer(502),                                # a refused redirect
        {'error': 'TypeError'},                     # a body cut short
        *[answer(404)] * 5,                         # an unregistered path and other spellings
        answer(200, t38_fixture.GIF, 'image/gif'),  # WebKit resolved the dot segments
    ], label + ' IL25 IL26 page A reads')
    require(page['execute'] == {'image': 'error', 'route': [], 'control': ['document', 'script']},
            label + ' IL26 the image route runs nothing, and the same bytes run as package files')

    require(page['redirected'] == {'url': f'{o}/images/redirect-alias', 'redirected': False},
            label + ' IL25 the page does not learn of a redirect')

    # B's identical path has its own target, and A's paths and redirect targets do not exist in B.
    b, o = report['images']['pageB'], origin(IMAGE_B)
    require(b['images'] == {'origin': o, 'cookie': '', 'images': {
        'images/direct': {'event': 'load', 'width': 2, 'height': 3, 'src': f'{o}/images/direct?guest=secret'},
        'images/typed': {'event': 'error', 'width': 0, 'height': 0, 'src': f'{o}/images/typed?guest=secret'},
        'images/foreign': {'event': 'error', 'width': 0, 'height': 0, 'src': f'{o}/images/foreign?guest=secret'}}},
        label + " IL25 B loads its own target and not A's image")
    require(b['reads'] == [answer(404, app=IMAGE_B)]
            and {(r['url'].split('?')[0], r['status']) for r in b['requests'] if '/images/' in r['url']}
            == {(f'{o}/images/direct', 200), (f'{o}/images/typed', 404), (f'{o}/images/foreign', 502)},
            label + " IL25 A's path is a package 404 in B, and A's redirect target is refused")
    require(Counter(sent(report, 'page-b')) == Counter(['main localhost /static/b', 'main localhost /hop/302']), label + ' IL25 B receipts')


def image_lifetime(report, label):
    """IL27: how many images load at once, the calls their tasks get, and how they end."""
    section = report['images']

    def ended(stage, paths, within=ENDS_WITHIN_MS):
        """These requests were at the server when they ended, and no other of the stage was held."""
        held = [r for r in report['imageFixture']['receipts'] if r['stage'] == stage and 'heldMs' in r]
        require(Counter((r['listener'], r['host'], r['path']) for r in held) == Counter(('main', 'localhost', path) for path in paths),
                f'{label} IL27 {stage} requests at the server')
        for r in held:
            require(r['closedEarly'] is True and r['heldMs'] < within, f"{label} IL27 {stage} {r['path']} ended at once")

    lanes = section['lanes']
    require([image['event'] for image in lanes['images']] == ['load'] * 40, label + ' IL27 all 40 images load')
    require(sent(report, 'lanes') == ['main localhost /lane'] * 40, label + ' IL27 each was requested once')
    require(report['imageFixture']['mostAtOnce'] == 16, label + ' IL27 16 images at a time')
    require(lanes['file'] == 200 and lanes['fileMs'] < 1_000, label + ' IL27 a package file is answered meanwhile')

    calls = section['calls']
    require(calls['image'] == WHOLE, label + ' IL27 the calls for an image')
    require(calls['refused'] == ['response 502', 'finish'], label + ' IL27 the calls for a failure before the response')
    # URLSession does not always hand over what it had received before the connection broke.
    require([call for call in calls['broken'] if call != 'data'] == ['response 200', FAILED],
            label + ' IL27 the calls for a body that breaks off')
    require(calls['post'] == ['response 405', 'finish'], label + ' IL27 the calls for another method')
    require(calls['stopped'] == [WHOLE[:1], WHOLE[:2]], label + ' IL27 no call after a stop')
    require(calls['besideFiles'] == WHOLE and calls['stillReading'] == 16, label + ' IL27 an image beside 16 files')
    require(calls['besideImages'] == WHOLE, label + ' IL27 a file beside 16 images')
    require(calls['otherPortal'] == WHOLE, label + ' IL27 an image of another Portal beside 16 images')
    require(calls['waiting'] == [[]] * 3 and calls['order'] == [0, 1, 2], label + ' IL27 waiting images in their order')
    require(calls['crowded'] == [[FAILED], []], label + ' IL27 1,000 images may wait, and another fails at once')
    require(calls['stoppedWhileWaiting'] == [], label + ' IL27 stopped while they waited')
    # Of the 16 every second was held within its body, and the first was stopped. Two more and one after the end follow.
    require([[call for call in task if call != 'data'] for task in calls['closed']]
            == [[CANCELLED] if number % 2 == 0 else ['response 200', CANCELLED] for number in range(1, 16)] + [[CANCELLED]] * 3,
            label + ' IL27 closing fails every image once')
    ended('calls', ['/held'] * 9 + ['/held/late'] * 8, within=2_500)
    require(Counter(sent(report, 'calls')) == Counter({
        'main localhost /held': 9, 'main localhost /held/late': 8, 'main localhost /static/direct': 8, 'main localhost /hop/path': 1,
        'main localhost /body/cut-late': 1}), label + ' IL27 no request for an image that was stopped, or after the end')

    # Answers that are refused before their end.
    for stage in ['direct', 'page']:
        ended(stage, ['/body/endless', '/held/status', '/held/type'])
    require(section['abandoned'] == {'dropped': 200, 'cancelled': {'held': image_answer('NETWORK'), 'held-late': image_answer('late')}},
            label + ' IL27 an answer dropped and two calls cancelled')
    ended('abandoned', ['/held', '/held/late', '/held/late'])
    require(sorted(section['endings']) == ['aborted', 'closed', 'released', 'retired'], label + ' IL27 every ending')
    for how, tasks in section['endings'].items():
        ending = 'stop' if how == 'aborted' else CANCELLED
        require(tasks == [{'ending': ending, 'callsAfterEnd': 0}] * 2, f'{label} IL27 {how}: {ending}, and no later call')
        ended(how, ['/held', '/held/late'])
        require(len(sent(report, how)) == 2, f'{label} IL27 {how} no further request')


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
    """IL15-IL21, IL28: the store gate in real WebViews, read from each stage's journal."""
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

    # IL17, IL28: a cookie that is already there, in this process and in the first check of the next one.
    for case, app, found, holds in [
        ('IL17', 'unrelated', 'records', {'cookies': ['t39-breach'], 'httpOnly': [], 'records': 1}),
        ('IL17', 'own', 'cookies', {'cookies': ['t39-own'], 'httpOnly': ['t39-own'], 'records': 0}),
        ('IL28', 'partitioned', 'records', {'cookies': ['t38-partitioned'], 'httpOnly': ['t38-partitioned'], 'records': 1}),
    ]:
        journal(app, opened('X1', True) + refused('X2', found) if new else refused('X1', found), case)
        contents = dict(gate[app]['contents'])
        stored = contents.pop('marker')
        require(contents == holds, f'{label} {case} the {app} cookie survived, and WebKit lists it where expected')
        if new:
            marker(gate[app]['page'], True, f'{case} {app}')
        require(stored and (not new or stored == gate[app]['page']['marker']), f'{label} {case} the {app} page data survived')
    require(gate['partitioned']['server'] == ({'echo': 't38-partitioned=1', 'script': ''} if new else None),
            label + ' IL28 the server got its cookie back, and the page did not see it')
    require(sent(report, 'partitioned') == ['main localhost /cookie/partitioned', 'main localhost /cookie/echo'] * new,
            label + ' IL28 only the first run set the cookie')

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
    writers = {(name, call) for name, text in sources.items() for call in re.findall(
        r'setCookies?\(|storeCookies|HTTPCookieStorage|deleteCookie|deleteAllCookies|removeData|removeItem|'
        r'remove\(forIdentifier|HTTPCookie\(|evaluateJavaScript|callAsyncJavaScript', text)}
    require('StoreGate.swift' in sources and writers == {('WebKitStores.swift', 'remove(forIdentifier')},
            label + ' IL16 the library writes and deletes nothing in a store. It only removes whole ones')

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
        account_model(report, label)
        loader(report, label)
        pages(report, label, run)
        files(report, label)
        scheme_tasks(report, label)
        shared_resources(report, label, run)
        image_registrations(report, label, run)
        image_loading(report, label)
        image_requests(report, label)
        image_pages(report, label)
        image_lifetime(report, label)
        store_gate(report, label, run)
    require(reports['first']['buildMetadata'] == reports['repeat']['buildMetadata'], 'IL01 both runs used one build')
    markers = [[report['admission'][app]['contents']['marker'] for app in ['unrelated', 'own', 'partitioned', 'shared']]
               for report in reports.values()]
    require(markers[0] == markers[1], 'IL17 IL19 IL28 the same page data in both runs')
    print(f'T39 parts 1 to 3: {checks} checks passed.')


if __name__ == '__main__':
    main()
