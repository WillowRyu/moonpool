"""Verify retained T47 process reports against the README criteria IQ01-IQ09.

Usage: python3 native/ios/verify_t47.py [results-directory]
Reads processes-first.json and processes-repeat.json. Run `pnpm run build:native`
first: IQ01 compares both packaged bundles.
"""
from pathlib import Path
import json
import sys

import verify_t41 as bridge
from build_t41 import ROOT
from verify_t41 import PONG, origin, require
from verify_t45 import session

A, B = 'com.example.provider.a', 'com.example.provider.b'
LIVE = {'active': True, 'shown': 1, 'runtime': 'CONFIGURED'}
GONE = {'active': False, 'shown': 0, 'runtime': 'RETIRED'}
OPEN = LIVE | {'told': [], 'webView': True}
CLOSED = GONE | {'told': [], 'webView': False}
NOTHING = {'value': {'value': None}}


def ended(seen, label, calls=0):
    """Its host was told once, after the Portal had ended completely, and nothing keeps its WebView."""
    once = GONE | {'refusal': 'rendererGone', 'same': True, 'calls': calls}
    require(seen == CLOSED | {'told': [once]}, label + ': ended once, as rendererGone')


def alive(seen, app, label, document=1):
    """The Portal is open, its host heard nothing, and its page can use its host."""
    seen = dict(seen)
    bridge.page(seen.pop('page'), [document], label, origin(app) + '/index.html')
    require(seen == OPEN | {'session': {'value': session(app)}, 'ping': {'value': PONG}, 'documents': document},
            label + ': open, and its page has its host')


def lost(report, label):
    seen, at = report['lost'], label + ' IQ02'
    calls, later = seen['calls']
    require(seen['processes'] == 4, at + ' every page has a process of its own, also those of one app')
    require(seen['kept'] == {'value': {}} and later == calls >= 2, at + ' no provider starts after the end')
    require(seen['takenBack'] > 0, at + ' WebKit took unanswered requests back')
    ended(seen['first'], at + ' a Portal with work under way', calls)
    require(seen['context'] is None and seen['sentLater'] is False, at + ' its kernel is gone, and nothing is sent any more')
    require(seen['answer'] == NOTHING, at + ' the pending call of another Portal of the app is answered')
    alive(seen['second'], A, at + ' which goes on')
    alive(seen['other'], B, at + ' a Portal of another app')
    require(seen['host'] == 'Host', at + ' the page of the host itself goes on')
    require(seen['held'] == {'process': False, 'shown': False, 'url': 'none'},
            at + ' a WebView that something else holds is empty and gets no new process')

    seen, at = seen['next'], label + ' IQ03'
    require(seen['log'] == [] and seen['early'] == {'error': {'name': 'MoonpoolError', 'code': -32005}}
            and seen['newRuntime'] is True, at + ' the app opens again while the host is told, and starts from nothing')
    alive(seen['alive'], A, at + ' the new Portal')
    require(seen['kept'] == {'value': {'value': 1}} and seen['keptByPage'] == 'by the page', at + ' its stored data is there')


def moments(report, label):
    seen, at = report['moments'], label + ' IQ04'
    starting = dict(seen['starting'])
    require((starting.pop('ended'), starting.pop('documents'), starting.pop('requests')) == (True, 0, [1, 1]),
            at + ' WebKit took the request for the first document back')
    ended(starting, at + ' a Portal before its first document')
    require(seen['bare'] == {'told': ['rendererGone'], 'shown': 0}, at + ' a Portal without a bridge')
    alive(seen['next'], A, at + ' the app opens again')


def closing(report, label):
    seen, at = report['closing'], label + ' IQ05'
    require(seen['closed first'] == CLOSED, at + ' the host closed the Portal first and hears nothing')
    require(seen['released'] == {'told': False, 'hadProcess': True, 'process': False, 'runtime': 'RETIRED'},
            at + ' nor if it let go of the Portal before')
    first, second = seen['closes all']
    ended(first, at + ' a host that closes again while it is told')
    require(second == CLOSED, at + ' and closes another Portal there')
    told, silent = sorted(seen['both at once'], key=lambda portal: not portal['told'])
    ended(told, at + ' two processes at once: the Portal that WebKit reports first')
    require(silent == CLOSED, at + ' and the other, which its host closes meanwhile')
    rounds = seen['again and again']['rounds']
    require([seen['round'] for seen in rounds] == list(range(5)), at + ' five losses in a row')
    for number, current in enumerate(rounds):
        require(current['session'] == {'value': session(A)} and current['newRuntime'] is True, f'{at} loss {number}: a new session')
        ended(current['report'], f'{at} loss {number}')
    alive(seen['again and again']['last'], A, at + ' the last one')


def hung(report, label):
    seen, at = report['hung'], label + ' IQ06'
    require(seen['answers'] is False and seen['open'] == LIVE, at + ' the page hangs, and nobody says so')
    alive(seen['sibling'], A, at + ' another page of the app goes on')
    alive(seen['other'], B, at + ' and one of another app')
    require(seen['closed'] == CLOSED, at + ' its Portal closes')
    alive(seen['next'], A, at + ' the app opens again')
    require(seen['processEnded'] is True, at + ' on this version its process ends')


def hidden(report, label):
    seen, at = report['hidden'], label + ' IQ07'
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
    require(seen['onlyHidden'] == 'visible', at + ' a view that is only hidden in its window counts as seen')


def background(report, label):
    seen, at = report['background'], label + ' IQ08'
    require(seen['away'] == 'hidden' and seen['answer'] == NOTHING, at + ' a call is answered in the background')
    require(seen['seen'] == ['visible', 'hidden', 'visible'], at + ' WebKit itself tells the page')
    alive(seen['back'], A, at + ' the document goes on')
    ended(seen['lost'], at + ' a process that ends in the background')
    alive(seen['nextAway'], B, at + ' the app opens again there')
    alive(seen['next'], B, at + ' and is there when the user returns')
    require(seen['nextShown'] == 'visible', at + ' and shown')


def network(report, label):
    seen, at = report['network'], label + ' IQ09'
    require(seen['ended'] is True and seen['answer'] == NOTHING, at + ' a call is answered after the network process has ended')
    alive(seen['portal'], A, at + ' its Portal goes on')
    alive(seen['other'], B, at + ' and so does one of another app')
    alive(seen['reloaded'], A, at + ' the page loads again', 2)
    alive(seen['next'], A, at + ' the app opens again')
    require(seen['kept'] == 'before', at + ' what the page had stored a second before is there')


def verify(report, label):
    bridge.build(report, label, 'IQ01')
    for check in [lost, moments, closing, hung, hidden, background, network]:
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
    require(first['device'] == repeat['device'], 'both runs used the same device')
    print(f"{bridge.checks} T47 checks passed on iOS {first['device']['os']}.")


if __name__ == '__main__':
    main()
