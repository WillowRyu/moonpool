"""Verify retained T54 pool reports against the README criteria E01-E09.

Usage: python3 native/android/verify_t54.py [results-directory]
Reads pool-first.json and pool-repeat.json. Run `pnpm run build:native` first: E01 compares both packaged bundles.
"""
from pathlib import Path
import json
import sys

import verify_t40 as bridge
from verify_t40 import PONG, ROOT, require

OPEN = {'active': True, 'retiredBy': None, 'attached': True, 'destroyed': False, 'runtime': 'CONFIGURED', 'documents': 1,
        'ping': {'value': PONG}}
CLOSED = {'active': False, 'retiredBy': None, 'attached': False, 'destroyed': True, 'runtime': 'RETIRED', 'documents': 1}
EVICTED = CLOSED | {'retiredBy': 'EVICTED'}


def evicted(*names):
    """What the hosts have heard: one end for each Portal, and none while the host was opening or hiding one."""
    return [name + ' EVICTED' for name in names]


def order(report, label):
    seen, at = report['order'], label + ' E02'
    require(seen['limit'] == 3 and seen['three'] == [], at + ' three Portals stay open')
    require(seen['fourth'] == evicted('two') and seen['fifth'] == evicted('two', 'three'), at + ' one more ends the one that is hidden longest')
    require(seen['after one is closed'] == seen['fifth'], at + ' one that the host has closed makes room')
    require(seen['ended'] == [EVICTED, EVICTED, CLOSED] and seen['open'] == [OPEN] * 3, at + ' nothing is left of the ended, and the others go on')


def visible(report, label):
    seen, at = report['visible'], label + ' E03'
    require(seen['five'] == [] and seen['one hidden'] == evicted('two') and seen['two hidden'] == evicted('two', 'four')
            and seen['three hidden'] == seen['two hidden'], at + ' a visible one never ends, and a hidden one only for room')
    require(seen['ended'] == [EVICTED] * 2 and seen['open'] == [OPEN] * 3, at + ' the others go on')


def told(report, label):
    seen, at = report['told'], label + ' E04'
    hidden = evicted('hidden', 'late', 'silent', 'twice')
    require(seen['room for nine'] == [] and sorted(seen['room for one']) == hidden
            and seen['no room'] == seen['room for one'] + evicted('at once')
            and seen['before the document'] == seen['no room'] + evicted('early'), at + ' all of them end')
    require(seen['heard'] == {'hidden': 'paused ', 'late': 'paused ', 'twice': 'paused resumed paused ', 'at once': 'paused '},
            at + ' an initialized document has heard once that it is hidden')
    require(seen['ended'] == [EVICTED] * 5 + [EVICTED | {'documents': 0}] and seen['open'] == OPEN, at + ' and then it is gone')


def between(report, label):
    seen, at = report['between'], label + ' E05'
    require(seen['shown again'] == [] and seen['back'] == OPEN and seen['heard'] == {'back': 'paused resumed '},
            at + ' one that is shown again before its end stays')
    require(seen['busy'] == evicted('busy') and seen['ended'] == EVICTED and 1000 <= seen['milliseconds'] < 3000,
            at + ' a busy runtime delays the end for a second and no longer')


def number(report, label):
    seen, at = report['number'], label + ' E06'
    require(seen['zero'] == 'IllegalArgumentException' and seen['another thread'] == 'IllegalStateException' and seen['afterwards'] == 3,
            at + ' one at least, and only from the UI thread')
    require(seen['five hidden'] == [] and sorted(seen['room for two']) == sorted(evicted('one', 'two', 'three')) and seen['open'] == [OPEN] * 2,
            at + ' a larger number keeps more, and a smaller one holds at once')


def warnings(report, label):
    seen, at = report['warnings'], label + ' E07'
    low, critical = evicted('one', 'two'), evicted('three', 'four')
    require(seen['RUNNING_MODERATE'] == [] and sorted(seen['RUNNING_LOW']) == low
            and sorted(seen['RUNNING_CRITICAL'][2:]) == sorted(critical) and seen['RUNNING_CRITICAL'][:2] == seen['RUNNING_LOW']
            and seen['in front'] == OPEN, at + ' in front: every hidden one ends, and the visible one stays')
    before = seen['RUNNING_CRITICAL']
    require(seen['left'] == seen['BACKGROUND'] == before, at + ' nothing ends because the user leaves')
    require(seen['MODERATE'][:4] == before and sorted(seen['MODERATE'][4:]) == evicted('five', 'six')
            and seen['COMPLETE'] == seen['MODERATE'] + evicted('front') and seen['seven'] == OPEN,
            at + ' in the background: all but the one that was seen last')
    # Android itself says 20 when the app is hidden.
    require([level for level in seen['levels'] if level != 20] == [5, 10, 15, 40, 60, 80] and 20 in seen['levels']
            and seen['ended'] == [EVICTED] * 7, at + ' each warning came from the system')


def standing(report, label):
    asked, at = report['asked'], label + ' E08'
    for state in ['shown', 'again']:
        scores = asked['scores ' + state]['scores']
        require(scores and max(scores) <= 1 and report['standing']['open'] == OPEN,
                at + ' the process of a visible page ranks like the app in front')
    scores = asked['scores hidden']['scores']
    require(scores and min(scores) >= 900, at + ' and that of a hidden one goes first')


def warm_up(report, label):
    asked, seen = report['asked'], report['warmUp']
    # The system collects a view that nobody destroys only later. That took 29 seconds.
    require(asked['scores warm']['scores'] == [] and asked['scores warm']['seconds'] < 10, label + ' E09 no process is left of the empty view')
    require(seen == {'open': OPEN, 'ends': []}, label + ' E09 a Portal opens after it')


def verify(report, label):
    bridge.build(report, label, 'E01')
    for check in [order, visible, told, between, number, warnings, standing, warm_up]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'pool-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    require(first['device'] == repeat['device'] and first['avd'] == repeat['avd'], 'both runs used the same device')
    print(f"{bridge.checks} T54 checks passed on Android {first['device']['release']} / WebView {first['device']['webView']}.")


if __name__ == '__main__':
    main()
