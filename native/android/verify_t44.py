"""Verify retained T44 navigation reports against the README criteria N01-N11.

Usage: python3 native/android/verify_t44.py [results-directory]
Reads navigation-first.json and navigation-repeat.json. Addresses, sessions and
the ways that were tried come from the sources, not from the reports. Run
`pnpm run build:native` first: N11 compares both packaged bundles.
"""
from pathlib import Path
import json
import sys

import verify_t40 as bridge
from verify_t40 import A, B, PONG, ROOT, bootstrap, document, origin, described, require, session

WAYS = json.loads((ROOT / 'bridge-app/src/main/assets/t44-ways.json').read_text(encoding='utf-8'))
PROVIDER = 'com.example.provider.a'
AWAY = 'https://other.example/away'
FORBIDDEN = 'NAVIGATION_FORBIDDEN'
OPEN = {'active': True, 'attached': True, 'destroyed': False, 'runtime': 'CONFIGURED', 'told': [], 'retiredBy': None,
        'elsewhere': []}
CLOSED = OPEN | {'active': False, 'attached': False, 'destroyed': True, 'runtime': 'RETIRED'}


def filled(text):
    return text.replace('{away}', AWAY).replace('{host}', bridge.host(A)).replace('{other}', bridge.host(B))


def ended(seen, label, elsewhere=(), told=None):
    """SPEC §9.2: inactive before its bridge and WebView go, its host told once, and nothing asked for elsewhere."""
    once = {'refusal': FORBIDDEN, 'same': True, 'active': False, 'attached': True, 'destroyed': False,
            'runtime': 'RETIRED', 'seen': told}
    require(state(seen) == CLOSED | {'told': [once], 'retiredBy': FORBIDDEN, 'elsewhere': list(elsewhere)},
            label + ': the Portal ended once, and nothing was asked for elsewhere')


def state(seen):
    return {name: seen[name] for name in OPEN}


def alive(seen, label, url, number=1, app=A, elsewhere=(), **channel):
    """The Portal is open and shows [url], its document number [number], which can use its host."""
    require(state(seen) == OPEN | {'elsewhere': list(elsewhere)}, label + ': the Portal is open and its host heard nothing')
    page = document(url) | {'origin': origin(app)}
    require(described(seen['page']) == page and seen['session'] == {'value': session(app)} and seen['ping'] == {'value': PONG},
            label + ': its document has its URL and its host')
    counts = {name: count for name, count in seen['channel'].items() if name not in ['DELIVERED', 'SENT']}
    require(counts == {'ADMITTED': number} | channel, f'{label}: {number} admitted')


def tried(report, group, label):
    """Every way of the group, and what the two other Portals saw of them: nothing."""
    section = report[group]
    require(list(section['ways']) == [way['name'] for way in WAYS[group]], f'{label} {group}: every way tried')
    for name, app in {'sameApp': A, 'otherApp': B}.items():
        alive(section['bystanders'][name], f'{label} {group}: the {name} Portal goes on', origin(app) + '/index.html', app=app)
    for way in WAYS[group]:
        seen = section['ways'][way['name']]
        require(seen.pop('bystanders') is True, f"{label} {group} {way['name']}: no other Portal ended")
        yield way, seen, f"{label} {way['name']}"


def moves(report, label):
    for way, seen, at in tried(report, 'moves', label + ' N01'):
        alive(seen, at, f"{origin(A)}/{way['to']}", 2)
        require(seen['log'] == [bootstrap(2)] and seen['early'] == {'error': {'name': 'MoonpoolError', 'code': -32005}},
                at + ': a new document that starts from nothing')


def leaves(report, label):
    for way, seen, at in tried(report, 'leaves', label + ' N02'):
        ahead = [{'url': AWAY, 'method': 'GET', 'main': True, 'status': 403}] if way['name'] == 'fetched ahead' else []
        ended(seen, at, ahead)
    for way, seen, at in tried(report, 'embeds', label + ' N03'):
        ended(seen, at)


def stays(report, label):
    base = origin(A) + '/'
    urls = {'fragment': 'index.html#part', 'pushState': 'pushed.html'}
    # A remote image is left to the WebView (SPEC §8.6). One of another mini app is refused by the loader (§8.3).
    images = {'remote image': (AWAY + 'image.png', None), 'image of another mini app': (origin(B) + '/icon.png', 403)}
    frames = {'own frame': ['/child.html', '/second.html'], 'empty and srcdoc frames': ['/child.html'],
              'own frame, reloaded and back': ['/child.html', '/child.html', '/second.html', '/child.html'],
              'ticket for a fetched page': ['/index.html']}
    for way, seen, at in tried(report, 'stays', label + ' N04'):
        elsewhere = [{'url': url, 'method': 'GET', 'main': False, 'status': status}
                     for name, (url, status) in images.items() if name == way['name']]
        alive(seen, at, base + urls.get(way['name'], 'index.html'), elsewhere=elsewhere)
        require(seen['taken'] == 'done' and seen['pages'] == frames.get(way['name'], []), at + ': the page did it')
        require(seen['same'] is True and described(seen['before']) == document(base + 'index.html'), at + ': the same document')


def links(report, label):
    section = dict(report['links'])
    opened = {'link': AWAY, 'blank link': AWAY, 'window.open': 'http://other.example/plain?a=1#b', 'from a frame': AWAY,
              'form': AWAY + '?'}
    call = {'same': True, 'active': True, 'uiThread': True, 'asked': False}
    for name, url in opened.items():
        seen, at = section.pop(name), f'{label} N05 {name}'
        require(seen['calls'] == [call | {'url': url}], at + ': the host opens it once, after WebView has its answer')
        alive(seen, at, origin(A) + '/index.html')
        require(seen['same'] is True and seen['pinged'] == {'value': PONG}, at + ': the document and its pending call go on')
    for name in ['refused', 'failed']:
        seen, at = section.pop(name), f'{label} N05 {name}'
        require(seen['calls'] == [call | {'url': AWAY}], at + ': the host was asked once')
        ended(seen, at)
    seen, at = section.pop('twice'), label + ' N05 twice'
    require(seen['calls'] == [call | {'url': AWAY}], at + ': the host opens the first address only')
    ended(seen, at)
    seen = section.pop('closed meanwhile')
    require(seen['cancelled'] is True and seen['calls'] == [] and state(seen) == CLOSED,
            label + ' N05 a Portal that ended meanwhile hands nothing over')
    never = {'without a tap', 'other app', 'own host with http', 'trailing dot', 'user info', 'custom scheme', 'intent', 'mailto', 'blob',
             'frame', 'form with POST'}
    require(set(section) == never, label + ' N05 every other way tried')
    for name, seen in section.items():
        require(seen['calls'] == [], f'{label} N05 {name}: not for the host')
        ended(seen, f'{label} N05 {name}')


def afterwards(report, label):
    section = report['afterwards']
    at_end, later = section['calls']
    require(at_end == later, label + ' N06 no provider was called after the end')
    ended(section['ended'], label + ' N06', told=at_end)
    # Three of the delivered texts are the handshake and the two calls before, which reached the provider.
    require(section['counts'][0]['DELIVERED'] - 3 > at_end - 2, label + ' N06 calls were still waiting at the end')
    require(section['counts'][0] == section['counts'][1], label + ' N06 no late answer was sent')
    require(section['again'] == 'IllegalStateException', label + ' N06 an ended Portal opens nothing')
    require(section['tickets'] == [True, False, False], label + ' N06 a ticket is good once, and never after the end')
    after = section['next']
    require(after['log'] == [bootstrap(1)] and after['session'] == {'value': session(PROVIDER)}
            and after['kept'] == {'value': {'value': 1}} and after['newRuntime'] is True and state(after['state']) == OPEN,
            label + ' N06 a new Portal starts from its first document and finds what the app has stored')
    shared = section['sharedClient']
    require(shared['failure'] == 'IllegalStateException' and shared['url'] is None and shared['second'] == 'RETIRED',
            label + ' N06 a client of another Portal is refused before anything loads')
    alive(shared['first'], label + ' N06 its own Portal goes on', origin(A) + '/index.html')


def unserved(report, label):
    section, index = report['unserved'], origin(A) + '/index.html'
    require(section['settings'] == {'appLinks': False, 'backForwardCache': False, 'windows': False},
            label + ' N10 WebView opens no other app or window by itself and restores no document from memory')
    seen = section['scripted']
    require(state(seen) == OPEN and described(seen['page']) == document(index) and seen['log'] == []
            and seen['channel']['UNPACKAGED_DOCUMENT'] == 1 and seen['channel']['ADMITTED'] == 1,
            label + ' N07 a javascript: document has no bridge, although it has the URL of the page')
    alive(section['afterScripted'], label + ' N07 the next page', origin(A) + '/second.html', 2, UNPACKAGED_DOCUMENT=1)
    require(section['afterScripted']['log'] == [bootstrap(2)], label + ' N07 the next page is the second document')
    for name, method, path, status in [('missing', 'GET', 'missing.html', 404), ('posted', 'POST', 'second.html', 405)]:
        seen, at = section[name], f'{label} N08 {name}'
        first = {'url': index, 'method': 'GET', 'main': True, 'status': 200}
        require(state(seen) == OPEN and seen['asked'] == [first, {'url': f'{origin(A)}/{path}', 'method': method, 'main': True,
                                                                  'status': status}]
                and seen['channel']['ADMITTED'] == 1, at + ': an error page without a bridge, and the Portal stays')
        alive(seen['after'], at + ', loaded again by the host', index, 2)
    ended(section['loadedByHost'], label + ' N10 a foreign page that the host loads',
          [{'url': AWAY, 'method': 'GET', 'main': True, 'status': 403}])


def closing(report, label):
    section, index = report['closing'], origin(A) + '/index.html'
    accepted = {'value': {}}

    def requests(reasons, sent):
        return [{'reason': reason, 'sent': count, 'uiThread': True} for reason, count in zip(reasons, sent, strict=True)]

    def closes(asked=0, stale=0, late=0, failed=0):
        return {'asked': asked, 'stale': stale, 'late': late, 'failed': failed}

    seen, at = section['kept'], label + ' N09'
    require(seen['early'] == {'value': {'code': -32005}} and seen['session'] == {'value': session(A)},
            at + ' refused before the document has initialized')
    reasons = [None, None, '', ' done ', '\ud800"\u2028한\x00', 'x' * 100000]
    require(seen['answers'] == {'value': [{'code': -32602}] * 4 + [accepted] * 6}, at + ' bad parameters are refused, the rest accepted')
    # The answers before each: one refusal, the session, four refusals, and then its own.
    require(seen['requests'] == requests(reasons, range(7, 13)) and seen['closing'] == closes(6),
            at + ' the host gets each accepted request once, with its exact reason, after its answer was sent')
    alive(seen['alive'], at + ' a host that keeps the Portal', index)

    require(section['without']['value'] == [{'code': -32602}, {'code': -32001}], at + ' without a handler it is unavailable')
    alive(section['without']['alive'], at + ' and nothing ends', index)

    seen = section['closed']
    require(seen['requests'] == requests(['first'], [2]), at + ' the host closes the Portal after the answer was sent')
    require(state(seen['state']) == CLOSED, at + ' the Portal is gone, and closing it is no refusal')
    rest = seen['closing']
    require(rest['asked'] + rest['stale'] <= 3 and rest['late'] == rest['asked'] - 1 and rest['failed'] == 0,
            at + ' its other requests close nothing')
    for name, app in {'sameApp': A, 'otherApp': B}.items():
        alive(seen['others'][name], f'{at} the {name} Portal goes on', origin(app) + '/index.html', app=app)

    seen = section['failed']
    require(seen['requests'] == requests(['x', None], [2, 3]) and seen['closing'] == closes(2, failed=2)
            and seen['answers'] == {'value': [accepted] * 2}, at + ' a handler that throws changes no answer')
    frames = [json.loads(text) for text in seen['log'][1:]]
    require([frame['id'] for frame in frames] == [1, 2, 3] and 'private' not in json.dumps(seen['log']),
            at + ' and the page hears nothing of it')
    alive(seen['alive'], at + ' and the Portal goes on', index)

    seen = section['replaced']
    require(seen['requests'][:1] == requests(['later'], [2]) and state(seen['state']) == CLOSED, at + ' the host takes its time')
    alive(seen['replacement'], at + ' and then closes no Portal but the one that asked', index)

    seen = section['late']
    require(seen['before'] == 1 and len(seen['requests']) == 1 and seen['closing'] == closes(late=2),
            at + ' a request whose document or Portal has ended is dropped')
    alive(seen['alive'], at + ' and the next document goes on', index, 2)


def verify(report, label):
    bridge.build(report, label, 'N11')
    for check in [moves, leaves, stays, links, afterwards, unserved, closing]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'navigation-{run}.json').read_text(encoding='utf-8'))
               for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    require(first['device'] == repeat['device'] and first['avd'] == repeat['avd'], 'both runs used the same device')
    print(f"{bridge.checks} T44 checks passed on Android {first['device']['release']} / "
          f"WebView {first['device']['webView']}.")


if __name__ == '__main__':
    main()
