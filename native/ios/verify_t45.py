"""Verify retained T45 navigation reports against the README criteria IN01-IN12.

Usage: python3 native/ios/verify_t45.py [results-directory]
Reads navigation-first.json and navigation-repeat.json. Addresses, sessions and
the ways that were tried come from the sources, not from the reports. Run
`pnpm run build:native` first: IN11 compares both packaged bundles.
"""
from pathlib import Path
import json
import re
import sys

import verify_t41 as bridge
import verify_t43 as providers
from build_t41 import FIXTURES, ROOT
from verify_t41 import A, B, PONG, REFUSED, origin, require

WAYS = json.loads(FIXTURES['t45-ways.json'].read_text(encoding='utf-8'))
PROVIDER = 'com.example.provider.a'
INDEX = origin(A) + '/index.html'
FORBIDDEN = 'navigationForbidden'
LIVE = {'active': True, 'shown': 1, 'runtime': 'CONFIGURED'}
GONE = {'active': False, 'shown': 0, 'runtime': 'RETIRED'}
OPEN = LIVE | {'told': [], 'webView': True, 'elsewhere': []}
CLOSED = GONE | {'told': [], 'webView': False, 'elsewhere': []}
AWAY = re.compile(r'http://127\.0\.0\.1:\d+/away/\d+')


def session(app):
    """SPEC section 5, under the host configuration of T43."""
    if app.startswith('com.example.bridge.'):
        return bridge.session(app) | {'host': {'name': 'Moonpool bridge', 'version': '0.4.0', 'platform': 'ios'}}
    return json.loads(providers.session(app))['result']


def state(seen):
    return {name: seen[name] for name in OPEN}


def ended(seen, label, told=None):
    """SPEC section 9.2: it ended once, its host was told last, and nobody was asked for anything elsewhere."""
    once = GONE | {'refusal': FORBIDDEN, 'same': True, 'seen': told}
    require(state(seen) == CLOSED | {'told': [once]}, label + ': the Portal ended once, and nothing was asked for elsewhere')


def alive(seen, label, url=INDEX, generations=(1,), app=A, elsewhere=(), persisted=False, refused=(), **channel):
    """The Portal is open and shows [url], which has had [generations] and can use its host."""
    require(state(seen) == OPEN | {'elsewhere': list(elsewhere)}, label + ': the Portal is open and its host heard nothing')
    bridge.page(seen['page'], generations, label, url, refused=refused, persisted=persisted)
    require(seen['session'] == {'value': session(app)} and seen['ping'] == {'value': PONG}, label + ': its document has its host')
    counts = {name: count for name, count in seen['channel'].items() if name not in ['ASKED', 'DELIVERED', 'SENT', 'STALE']}
    require(counts == {'ADMITTED': generations[-1]} | channel, f'{label}: {generations[-1]} admitted')


def tried(report, group, label):
    """Every way of the group, and what the two other Portals saw of them: nothing."""
    section = report[group]
    require(set(section['ways']) == {way['name'] for way in WAYS[group]}, f'{label} {group}: every way tried')
    for name, app in {'sameApp': A, 'otherApp': B}.items():
        alive(section['bystanders'][name], f'{label} {group}: the {name} Portal goes on', origin(app) + '/index.html', app=app)
    for way in WAYS[group]:
        seen, at = section['ways'][way['name']], f"{label} {way['name']}"
        require(seen['bystanders'] is True and AWAY.fullmatch(seen['away']), at + ': no other Portal ended')
        yield way['name'], way, seen, at


def moves(report, label):
    for name, way, seen, at in tried(report, 'moves', label + ' IN01'):
        alive(seen, at, f"{origin(A)}/{way['to']}", [2])
        require(seen['log'] == [] and seen['early'] == {'error': {'name': 'MoonpoolError', 'code': -32005}},
                at + ': a new document that starts from nothing')


def leaves(report, label):
    for group in ['leaves', 'addresses']:
        for _, _, seen, at in tried(report, group, label + ' IN02'):
            ended(seen, at)
    for _, _, seen, at in tried(report, 'embeds', label + ' IN03'):
        ended(seen, at)


def stays(report, label):
    base = origin(A) + '/'
    urls = {'fragment': 'index.html#part', 'pushState': 'pushed.html'}
    frames = {'own frame': ['child.html', 'second.html'], 'empty and srcdoc frames': ['child.html'],
              'own frame, reloaded and back': ['child.html', 'child.html', 'second.html']}
    for name, _, seen, at in tried(report, 'stays', label + ' IN04'):
        # A remote image is left to WebKit (SPEC section 8.6). One of another mini app is refused by the loader (section 8.3).
        elsewhere = {'remote image': [[f"GET /{seen['away'].split('/', 3)[3]} HTTP/1.1"]],
                     'image of another mini app': [['GET', origin(B) + '/icon.png', 'other']]}.get(name, [])
        alive(seen, at, base + urls.get(name, 'index.html'), elsewhere=elsewhere)
        require(seen['taken'] == 'done' and seen['pages'] == [base + page for page in frames.get(name, [])], at + ': the page did it')
        require(seen['same'] is True and seen['before']['url'] == INDEX, at + ': the same document')


def links(report, label):
    section = report['links'] | report['taps']

    def call(seen, url=None):
        return [{'url': url or seen['away'], 'same': True, 'active': True, 'asked': False}]

    opened = ['link', 'location', 'blank link', 'download link', 'window.open', 'from a frame', 'after a request', 'tap in a frame']
    for name in opened:
        seen, at = section.pop(name), f'{label} IN05 {name}'
        url = 'https://other.example/plain?a=1#b' if name == 'window.open' else None
        require(seen['calls'] == call(seen, url), at + ': the host opens it once, after WebKit has its answer')
        alive(seen, at)
        if name != 'tap in a frame':
            require(seen['same'] is True and seen['pinged'] == {'value': PONG}, at + ': the document and its pending call go on')
    seen, at = section.pop('rewritten'), label + ' IN05 rewritten'
    require(seen['calls'] == call(seen) and state(seen) == LIVE | {'told': [], 'webView': True, 'elsewhere': []},
            at + ': a tap still counts after `document.open`')
    seen, at = section.pop('two taps'), label + ' IN05 two taps'
    require(seen['calls'] == call(seen) + call(seen, seen['away'] + '?again'), at + ': each is good for one address')
    alive(seen, at)
    for name in ['refused', 'refused later', 'twice', 'made up after a tap']:
        seen, at = section.pop(name), f'{label} IN05 {name}'
        require(seen['calls'] == call(seen), at + ': the host was asked once')
        ended(seen, at)
    seen = section.pop('closed meanwhile')
    require(seen['calls'] == [] and state(seen) == CLOSED, label + ' IN05 a Portal that ended meanwhile hands nothing over')
    seen = section.pop('closed by the host')
    require(seen['calls'] == call(seen) and state(seen) == CLOSED, label + ' IN05 a host that closes it and refuses hears nothing more')
    seen, at = section.pop('long press'), label + ' IN05 long press'
    # What is left is what any text has: a selection, and a piece to drag.
    opened = [view for view in seen['views'] if re.search('Safari|ContextMenu|Alert', view)]
    require(seen['off'] is True and opened == [] and seen['calls'] == [], at + ': WebKit opens nothing')
    alive(seen, at)
    require('SFSafariView' in section.pop('long press with a preview')['views'], at + ': with link previews it would')
    never = {'too late', 'without a tap', 'clicked by a script', 'made up', 'made up by a label', 'other app', 'user info', 'app store', 'mailto', 'blob',
             'empty window.open', 'frame', 'form', 'tap in an earlier document'}
    require(set(section) == never, label + ' IN05 every other way tried')
    for name, seen in section.items():
        require(seen['calls'] == [], f'{label} IN05 {name}: not for the host')
        ended(seen, f'{label} IN05 {name}')


def afterwards(report, label):
    section = report['afterwards']
    at_end, later = section['calls']
    require(at_end == later, label + ' IN06 no provider was called after the end')
    ended(section['ended'], label + ' IN06', told=at_end)
    # Three of the delivered texts are the handshake and the two calls before, which reached the provider.
    require(section['counts'][0]['DELIVERED'] - 3 > at_end - 2, label + ' IN06 calls were still waiting at the end')
    require(section['counts'][0] == section['counts'][1] and section['context'] is None, label + ' IN06 no late answer, and no kernel')
    after = section['next']
    bridge.page(after['page'], [1], label + ' IN06 a new Portal', origin(PROVIDER) + '/index.html')
    require(after['session'] == {'value': session(PROVIDER)} and after['kept'] == {'value': {'value': 1}}
            and after['newRuntime'] is True and state(after['state']) == OPEN,
            label + ' IN06 a new Portal starts from its first document and finds what the app has stored')
    held = section['held']
    require(held['url'] in ['about:blank', INDEX], label + ' IN06 a WebView that something still holds goes nowhere')
    require(state(held['state']) == CLOSED | {'webView': True}, label + ' IN06 and asks nobody for anything')


def scripted(report, label):
    section = report['scripted']
    at = label + ' IN07 '

    def without(name, number, starts, **page):
        seen = section[name]
        require(state(seen) == OPEN and seen['channel']['ADMITTED'] == number and seen['channel']['UNEXPECTED_START'] == starts,
                f'{at}{name}: the Portal stays, and nobody was admitted')
        return seen

    seen = without('made', 1, 1)
    bridge.page(seen['page'], [], at + 'a javascript: document has no host, although it has the URL of the page', refused=['start'])
    require(seen['title'] == 'Made by script' and seen['log'] is None, at + 'it is the made one')
    alive(section['next'], at + 'the next page has', origin(A) + '/second.html', [2], UNEXPECTED_START=1)
    seen = without('back', 2, 2)
    bridge.page(seen['page'], [], at + 'nor when the page cache gives it back', refused=['start', 'start'], persisted=True)
    require(seen['title'] == 'Made by script', at + 'it is the made one again')
    seen = without('forward', 2, 3)
    # An answer may have taken its open request before it left.
    require(seen['page']['refused'] in (['start'], ['start', 'request'], ['request', 'start']), at + 'nor any other from the cache')
    bridge.page(seen['page'], [2], at + 'the served page', origin(A) + '/second.html', refused=seen['page']['refused'], persisted=True)
    alive(section['served'], at + 'a page that the loader serves has', origin(A) + '/form.html', [3], UNEXPECTED_START=3)
    # The second page had no host itself, or left its start to the made one.
    for name, starts in {'mistaken': 2, 'named': 1}.items():
        seen = section[name]
        for when, admitted, refused in [('made', 1, starts), ('back', 2, starts + 1)]:
            require(seen[when]['ADMITTED'] == admitted and seen[when]['UNEXPECTED_START'] == refused, f'{at}{name}, {when}: nor then')
        require(seen['state'] == LIVE, f'{at}{name}: the Portal stays')
    seen = section['rewritten']
    require(seen['channel']['ADMITTED'] == 2 and seen['channel']['UNEXPECTED_START'] == 1 and seen['refused'] == ['start']
            and seen['state'] == LIVE, at + 'nor if the page cache gives back a page that makes one')
    seen = section['said again']
    alive(seen['frame'], at + 'a frame that says it is new changes nothing')
    alive(seen['page'], at + 'so does a page that says so, because it cannot reach the script that would be heard')
    require(set(section['leaving']) == {'location', 'frame', 'form'}, at + 'a made document tries to leave')
    for name, seen in section['leaving'].items():
        ended(seen, f'{at}a made document, {name}')
    seen = section['control']
    require(seen['page']['refused'] in ([], ['request']), at + 'the control')
    alive(seen, at + 'without such a document the page cache gives a page its host again', generations=[1, 3], persisted=True,
          refused=seen['page']['refused'])


def unserved(report, label):
    for name, method, path in [('missing', 'GET', 'missing.html'), ('posted', 'POST', 'second.html')]:
        seen, at, url = report['unserved'][name], f'{label} IN08 {name}', f'{origin(A)}/{path}'
        require(state(seen) == OPEN and seen['asked'] == [['GET', INDEX, 'main'], [method, url, 'main']]
                and seen['channel']['ADMITTED'] == 1 and seen['text'] == '', at + ': an empty page, and the Portal stays')
        bridge.page(seen['page'], [], at + ': without a host', url, refused=['start'])
        alive(seen['after'], at + ', loaded again by the host', generations=[2], UNEXPECTED_START=1)


def by_host(report, label):
    section = dict(report['byHost'])
    require(section.pop('withoutBridge') == {'told': [FORBIDDEN], 'shown': 0, 'windows': False},
            label + ' IN10 a Portal without a bridge is guarded too, and scripts open no windows')
    require(set(section) == {'loaded', 'text', 'data', 'passed'}, label + ' IN10 every way tried')
    for name, seen in section.items():
        ended(seen, f'{label} IN10 {name}')


def closing(report, label):
    section = report['closing']
    accepted = {'value': {}}

    def requests(reasons, sent):
        return [{'reason': reason, 'sent': count, 'same': True} for reason, count in zip(reasons, sent, strict=True)]

    def closes(asked=0, stale=0, late=0):
        return {'asked': asked, 'stale': stale, 'late': late}

    seen, at = section['kept'], label + ' IN09'
    require(seen['early'] == {'value': {'code': -32005}} and seen['session'] == {'value': session(A)},
            at + ' refused before the document has initialized')
    # A Swift string cannot hold half of a surrogate pair.
    reasons = [None, None, '', ' done ', '"\u2028한\x00', '\ufffd', '100000 letters']
    require(seen['answers'] == {'value': [{'code': -32602}] * 4 + [accepted] * 7}, at + ' bad parameters are refused, the rest accepted')
    # The answers before each: one refusal, the session, four refusals, and then its own.
    require(seen['requests'] == requests(reasons, range(7, 14)) and seen['closing'] == closes(7),
            at + ' the host gets each accepted request once, with its reason, after its answer was sent')
    alive(seen['alive'], at + ' a host that keeps the Portal')

    require(section['without']['answers'] == {'value': [{'code': -32602}, {'code': -32001}]}, at + ' without a handler it is unavailable')
    alive(section['without']['alive'], at + ' and nothing ends')

    seen = section['closed']
    require(seen['requests'] == requests(['first'], [2]) and seen['answer'] == {'value': '{"value":{}}'},
            at + ' the host closes the Portal after the page has its answer')
    require(state(seen['state']) == CLOSED, at + ' the Portal is gone, and closing it is no refusal')
    rest = seen['closing']
    require(rest['asked'] + rest['stale'] <= 3 and rest['late'] == rest['asked'] - 1, at + ' its other requests close nothing')
    for name, app in {'sameApp': A, 'otherApp': B}.items():
        alive(seen['others'][name], f'{at} the {name} Portal goes on', origin(app) + '/index.html', app=app)

    seen = section['busy']
    require(seen['requests'] == requests(['busy', 'still busy'], [2, 2]) and seen['closing'] == closes(2) and seen['sentAtRequest'] == 2,
            at + ' a page that is too busy to take the answers is not waited for')
    require(len(seen['waited']) == 2 and all(0.9 < seconds < 1.6 for seconds in seen['waited']),
            f"{at} each request waits for a second: {seen['waited']}")
    alive(seen['alive'], at + ' and goes on')
    seen = section['busy twice']
    require(seen['requests'] == requests(['first', 'second'], [3, 5]) and seen['closing'] == closes(2),
            at + ' each request waits for its own answer')
    alive(seen['alive'], at + ' and that page goes on, too')

    seen = section['replaced']
    require(seen['requests'][:1] == requests(['later'], [2]) and state(seen['state']) == CLOSED, at + ' the host takes its time')
    alive(seen['replacement'], at + ' and then closes no Portal but the one that asked')

    seen = section['late']
    require(seen['before'] == 1 and len(seen['requests']) == 1 and seen['closing'] == closes(late=2),
            at + ' a request whose document or Portal has ended is dropped')
    alive(seen['alive'], at + ' and the next document goes on', generations=[2])


def stores(report, label):
    empty, full = [dict.fromkeys(['localStorage', 'indexedDB', 'files'], count) for count in [0, 1]]
    require(report['stores'] == {
        'first': {'created': True, 'found': empty, 'cookies': 0}, 'second': {'created': False, 'found': full, 'cookies': 0},
        'withCookie': 'cookiesPresent', 'afterRemoval': {'created': True, 'found': empty, 'cookies': 0},
    }, label + ' IN12 a store that is made again after its removal holds nothing of the earlier one')


def verify(report, label):
    bridge.build(report, label, 'IN11')
    for check in [moves, leaves, stays, links, afterwards, scripted, unserved, by_host, closing, stores]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'navigation-{run}.json').read_text(encoding='utf-8'))
               for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    bridge.both_builds(first, repeat)
    require(first['device'] == repeat['device'], 'both runs used the same device')
    print(f"{bridge.checks} T45 checks passed on iOS {first['device']['os']}.")


if __name__ == '__main__':
    main()
