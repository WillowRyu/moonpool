"""Verify retained T55 pool reports against the README criteria IE01-IE09.

Usage: python3 native/ios/verify_t55.py [results-directory]
Reads pool-first.json and pool-repeat.json. Run `pnpm run build:native` first: IE01 compares both packaged bundles.
"""
from pathlib import Path
import json
import sys

import verify_t41 as bridge
from verify_t41 import PONG, ROOT, require

OPEN = {'active': True, 'views': 1, 'runtime': 'CONFIGURED', 'documents': 1, 'ping': {'value': PONG}}
# Its page is gone as well: the app has waited for that.
ENDED = {'active': False, 'views': 0, 'runtime': 'RETIRED', 'documents': 1}


def without_compiler(report, label):
    """The loop takes some 40 milliseconds with it, and more than 500 without."""
    require(report['compiler']['milliseconds'] > 250, label + ' IE01 the kernels have no compiler, as in an app on a device')


def evicted(*names):
    """What the hosts have heard: one end for each Portal, and none while the host was opening or hiding one."""
    return [name + ' evicted' for name in names]


def order(report, label):
    seen, at = report['order'], label + ' IE02'
    require(seen['limit'] == 3 and seen['three'] == [], at + ' three Portals stay open')
    require(seen['fourth'] == evicted('two') and seen['fifth'] == evicted('two', 'three'), at + ' one more ends the one that is hidden longest')
    require(seen['after one is closed'] == seen['fifth'], at + ' one that the host has closed makes room')
    require(seen['ended'] == [ENDED] * 3 and seen['open'] == [OPEN] * 3, at + ' nothing is left of the ended, and the others go on')


def visible(report, label):
    seen, at = report['visible'], label + ' IE03'
    require(seen['five'] == [] and seen['one hidden'] == evicted('two') and seen['two hidden'] == evicted('two', 'four')
            and seen['three hidden'] == seen['two hidden'], at + ' a visible one never ends, and a hidden one only for room')
    require(seen['ended'] == [ENDED] * 2 and seen['open'] == [OPEN] * 3, at + ' the others go on')


def told(report, label):
    seen, at = report['told'], label + ' IE04'
    hidden = evicted('hidden', 'late', 'silent', 'twice')
    require(seen['room for nine'] == [] and sorted(seen['room for one']) == hidden
            and seen['no room'] == seen['room for one'] + evicted('at once')
            and seen['before the document'] == seen['no room'] + evicted('early'), at + ' all of them end')
    require(seen['heard'] == {'hidden': 'paused ', 'late': 'paused ', 'twice': 'paused resumed paused ', 'at once': 'paused '},
            at + ' an initialized document has heard once that it is hidden')
    require(seen['ended'] == [ENDED] * 5 + [ENDED | {'documents': 0}] and seen['open'] == OPEN, at + ' and then it is gone')


def between(report, label):
    seen, at = report['between'], label + ' IE05'
    require(seen['shown again'] == [] and seen['back'] == OPEN and seen['heard'] == {'back': 'paused resumed '},
            at + ' one that is shown again before its end stays')
    require(seen['ends'] == sorted(evicted('kernel', 'page')), at + ' busy ones end as well')
    for name in ['kernel', 'page']:
        require(seen[name]['ended'] == ENDED and 1000 <= seen[name]['milliseconds'] < 2000,
                f'{at} a busy {name} delays the end for a second and no longer')


def number(report, label):
    seen, at = report['number'], label + ' IE06'
    require(seen['five hidden'] == [] and sorted(seen['room for two']) == sorted(evicted('one', 'two', 'three')) and seen['open'] == [OPEN] * 2,
            at + ' a larger number keeps more, and a smaller one holds at once')


def warnings(report, label):
    seen, at = report['warnings'], label + ' IE07'
    require(seen['nothing hidden'] == [] and sorted(seen['two hidden']) == evicted('one', 'two') and seen['in front'] == OPEN,
            at + ' every hidden one ends, and the visible one stays')
    require(seen['left'] == seen['two hidden'], at + ' nothing ends because the user leaves')
    require(sorted(seen['all hidden'][2:]) == sorted(evicted('three', 'four')) and seen['one hidden'] == seen['all hidden']
            and seen['front'] == OPEN, at + ' if all are hidden, the one that was seen last stays')
    require(seen['warnings'] == 4 and seen['ended'] == [ENDED] * 4, at + ' each warning came through UIKit')


def let_go(report, label):
    require(report['letGo'] == {'ends': [], 'open': [OPEN] * 2}, label + ' IE08 a Portal that its host has let go of is gone and takes up no place')


def warm_up(report, label):
    require(report['warmUp'] == {'ends': [], 'open': OPEN}, label + ' IE09 a Portal opens after the empty view')


def verify(report, label):
    bridge.build(report, label, 'IE01')
    for check in [without_compiler, warm_up, order, visible, told, between, number, warnings, let_go]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'pool-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    bridge.both_builds(first, repeat)
    print(f"{bridge.checks} T55 pool checks passed on iOS {first['device']['os']} ({first['device']['model']}).")


if __name__ == '__main__':
    main()
