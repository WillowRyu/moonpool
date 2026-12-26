"""Verify retained T46 process reports against the README criteria Q01-Q10.

Usage: python3 native/android/verify_t46.py [results-directory]
Reads processes-first.json and processes-repeat.json. Run `pnpm run build:native`
first: Q01 compares both packaged bundles.
"""
from pathlib import Path
import json
import sys

import verify_t40 as bridge
from verify_t40 import B, PONG, ROOT, bootstrap, origin, require, session

A = 'com.example.provider.a'
LOST, FAILED, GREEDY = 'RENDERER_GONE', 'HOST_RUNTIME_FAILED', 'HOST_MEMORY_EXCEEDED'
OPEN = {'active': True, 'attached': True, 'destroyed': False, 'runtime': 'CONFIGURED', 'told': [], 'retiredBy': None}
CLOSED = OPEN | {'active': False, 'attached': False, 'destroyed': True, 'runtime': 'RETIRED'}
NOTHING = {'value': {'value': None}}


def ended(seen, refusal, label, engine_closed=False, calls=0):
    """Inactive and without its runtime before its host is told, once, and its WebView destroyed after that."""
    once = {'active': False, 'attached': True, 'destroyed': False, 'runtime': 'RETIRED', 'refusal': refusal, 'same': True,
            'engineClosed': engine_closed, 'calls': calls}
    require(seen == CLOSED | {'told': [once], 'retiredBy': refusal}, f'{label}: ended once, as {refusal}')


def alive(seen, app, label, documents=1):
    """The Portal is open, its host heard nothing, and its page can use its host."""
    require(seen == OPEN | {'url': origin(app) + '/index.html', 'session': {'value': session(app)}, 'ping': {'value': PONG},
                            'documents': documents}, label + ': open, and its page has its host')


def renderer(report, label):
    seen, at = report['renderer'], label + ' Q02'
    calls = seen['calls'][0]
    require(seen['kept'] == {'value': {}} and seen['calls'][1] == calls >= 2, at + ' no call starts after the end')
    told = seen['first']['told'][0]['calls']
    require(told == calls, at + ' and none had started after the host was told')
    ended(seen['first'], LOST, at + ' the Portal with calls under way', calls=told)
    ended(seen['second'], LOST, at + ' the other Portal of the app', calls=1)
    alive(seen['other'], B, at + ' a Portal of another app')
    require(seen['host'] == 'Host', at + ' the page of the host itself goes on')

    seen, at = seen['next'], label + ' Q03'
    require(seen['log'] == [bootstrap(1)] and seen['early'] == {'error': {'name': 'MoonpoolError', 'code': -32005}}
            and seen['session'] == {'value': session(A)} and seen['newRuntime'] is True,
            at + ' the app opens again as a new Portal that starts from nothing')
    require(report['renderer']['atOnce'] == {'value': session(A)}, at + ' a prepared Portal opens while the host is told')
    require(seen['kept'] == {'value': {'value': 1}} and seen['keptByPage'] == 'by the page', at + ' its stored data is there')


def moments(report, label):
    seen, at = report['moments'], label + ' Q04'
    require(seen['starting'] == {'told': [LOST], 'destroyed': True, 'phase': 'RETIRED', 'documents': 0},
            at + ' a Portal before its first document')
    bare = {'live': True, 'ended': True, 'endedAgain': False, 'destroyed': False}
    require({name: seen['bridge'][name] for name in bare} == bare and seen['bridge']['refusal'] == 'BRIDGE_UNSUPPORTED',
            at + ' a view without a Portal, next to a live one')
    ended(seen['bridge']['portal'], LOST, at + ' the live one')
    require({name: seen['store'][name] for name in bare} == bare | {'live': False} and seen['store']['refusal'] == 'POLICY_LOST',
            at + ' a view that its store refused')
    ended(seen['store']['portal'], 'POLICY_LOST', at + ' the Portal of that store')
    alive(seen['next'], A, at + ' the app opens again')


def failing(report, label):
    gone = {'active': False, 'retiredBy': LOST, 'attached': False, 'destroyed': True, 'calls': ['admit 1', 'retire']}
    require(report['failing'] == {'told': [LOST, LOST], 'runtime': 'LISTENER_FAILED', 'portals': [gone, gone]},
            label + ' Q05 every step is attempted for every Portal, whatever throws')


def hung(report, label):
    seen, at = report['hung'], label + ' Q06'
    require(seen['alone']['answers'] is False and seen['with another']['answers'] is False
            and seen['with another']['sibling'] is False, at + ' the page hangs, and with it every page of its app')
    for name in ['alone', 'with another']:
        require(seen[name]['closed'] == CLOSED, f'{at} {name}: its Portal closes')
        alive(seen[name]['next'], A, f'{at} {name}: the app opens again')
    alive(seen['other'], B, at + ' another app goes on')


def hidden(report, label):
    seen, at = report['hidden'], label + ' Q07'
    require(seen['pending'] is None and seen['answer'] == NOTHING, at + ' a pending call gets its answer while hidden')
    require(sorted(seen['told']) == ['hidden', 'portal.lifecycle paused', 'visible'], at + ' the page hears that it is hidden')
    require(0 < seen['beats'] <= 5, at + ' its timers run once a second')
    alive(seen['hidden'], A, at + ' the document goes on while hidden')
    require(seen['reloaded'] == 'hidden', at + ' the next document starts hidden')
    require(sorted(seen['seen']) == ['hidden', 'portal.lifecycle resumed', 'visible'], at + ' and hears when it is shown')
    alive(seen['shown'], A, at + ' shown again', 2)
    neighbour = dict(seen['neighbour'])
    require(neighbour.pop('seen') == ['visible'], at + ' the other Portal of the app is not told')
    alive(neighbour, A, at + ' and goes on')


def background(report, label):
    seen, at = report['background'], label + ' Q08'
    require(seen['away'] == 'hidden' and seen['answer'] == NOTHING, at + ' a call is answered in the background')
    require(seen['seen'] == ['visible', 'hidden', 'visible'], at + ' WebView itself tells the page')
    alive(seen['back'], A, at + ' the document goes on')
    ended(seen['lost'], LOST, at + ' a process that ends in the background')
    alive(seen['nextAway'], B, at + ' the app opens again there')
    alive(seen['next'], B, at + ' and is there when the user returns')
    require(seen['nextShown'] == 'visible', at + ' and shown')


def isolate(report, label):
    seen, at = report['isolate'], label + ' Q09'
    ended(seen['lost'], FAILED, at + ' an idle Portal whose runtime ends')
    alive(seen['other'], B, at + ' another Portal')
    alive(seen['next'], A, at + ' the app opens again')
    require(seen['engineClosed'] is False, at + ' with the same engine')


def sandbox(report, label):
    section = report['sandbox']
    ways = ['process', 'memory', 'evaluation', 'closing', 'unused']
    require(list(section) == ways, label + ' Q10 every way')
    there = {'record': True, 'owner': True, 'profile': True}
    for name, seen in section.items():
        at = f'{label} Q10 {name}'
        if name in ['process', 'memory', 'evaluation']:
            ended(seen['busy'], FAILED if name == 'process' else GREEDY, at + ' a Portal with a call under way', True, 1)
        if name in ['process', 'evaluation']:
            ended(seen['other'], FAILED, at + ' the Portal of another app', True, 1 if name == 'process' else 0)
        if name == 'process':
            require(seen['prepared'] == FAILED, at + ' a prepared Portal does not open')
        if name == 'closing':
            require(seen['closing'] == CLOSED, at + ' the host closed the Portal and hears nothing')
        if name == 'unused':
            require(seen['noticed'] is False, at + ' nobody hears of it')
        require(seen['engineClosed'] is True and seen['closed'] is True
                and seen['oldEngine'] == {'outcomes': [FAILED], 'asPromised': [True], 'before': there, 'after': there},
                at + ' the old engine prepares nothing more, says that it is closed, and answers its close')
        kept = 'closing' if name == 'unused' else name
        require(seen['nextClosed'] is False and seen['keptByPage'] == kept, at + ' a new engine, and the same store')
        for app, opened in zip([A, B], seen['next'], strict=True):
            alive(opened, app, f'{at} {app} opens again')


def verify(report, label):
    bridge.build(report, label, 'Q01')
    for check in [renderer, moments, failing, hung, hidden, background, isolate, sandbox]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'processes-{run}.json').read_text(encoding='utf-8'))
               for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    require(first['device'] == repeat['device'] and first['avd'] == repeat['avd'], 'both runs used the same device')
    print(f"{bridge.checks} T46 checks passed on Android {first['device']['release']} / "
          f"WebView {first['device']['webView']}.")


if __name__ == '__main__':
    main()
