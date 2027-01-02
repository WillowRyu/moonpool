"""Verify retained T54 load reports against the README criteria E10-E15.

Usage: python3 native/android/verify_t54_load.py [results-directory]
Reads load-first.json and load-repeat.json. Run `pnpm run build:native` first: E01 compares both packaged bundles. The
numbers here leave room for a busy computer under the emulator. docs/android-capacity-verification.md has what was measured.
"""
from hashlib import sha256
from pathlib import Path
from statistics import median
import json
import sys

from run_t54_load import ANSWERS, REQUESTS, STARTS
import verify_t40 as bridge
from verify_t40 import ROOT, require

KINDS = ['large 1', 'large 2', 'large 3', 'small 3', 'parts 3', 'cookies 3', 'objects 1', 'objects 2', 'objects 3']
# The most megabytes of the Java heap that so many hostile mini apps may have in use. The device gives an app 192. `live` is what
# a collection finds and leaves, without what is made while it runs. `highest` also has what was not collected yet. It differs
# much from run to run, and can be all of the heap for a moment. Nobody loses anything by that, but whoever needs memory waits.
LIVE = {1: 30, 2: 40, 3: 50}
# The most megabytes that one of the longest texts may make in the heap. So even if nothing of it were collected, there is room.
# A request is there as a guest text, as a call and as a body.
MADE = {'text': 30, 'request': 150, 'answer': 30}
# SPEC section 6.5: what stays of each page that fills its cookies, because its Portal is not the only one that has them.
COOKIES = 180 * 4_000 / (1 << 20)
# The most megabytes of the process that all kernels share. It has no limit of its own, and the device has 4,096 in all.
KERNELS = 1_100


def digest(text):
    """Like `__t40.digest`: the UTF-16 code units."""
    return sha256(text.encode('utf-16-le')).hexdigest()


def rise(seen):
    """With what was not collected yet."""
    return seen['highest'] - seen['before']['heap']


def goes_on(seen, at):
    """An ordinary mini app and the UI thread, while others do what they can."""
    pings = seen['value']['ordinary']
    require(pings['count'] > 50 and pings['median'] < 20 and pings['longest'] < 500, at + ' an ordinary mini app goes on')
    require(seen['delay'] < 250, at + ' the UI thread is free')


def nothing_left(seen, after, at, resident, cookies=0):
    require(seen[after]['heap'] - seen['before']['heap'] - cookies < 3 and seen[after]['resident'] - seen['before']['resident'] < resident,
            f'{at} nothing is left once the Portals are {after}')


def longest(report, label):
    seen, at = report['longest'], label + ' E10'
    # Neither is JSON, so the kernel has one more answer for each.
    require([seen['text of ' + name]['value'] for name in ['controls', 'halves']] == [1, 2], at + ' the kernel reads the longest texts and goes on')
    received = {event['step']: event['body'] for event in report['fixture']['events']}
    for name, body in REQUESTS.items():
        require(seen['request of ' + name]['value'] == 200 and received['request-' + name] == sha256(body.encode()).hexdigest(),
                f'{at} the longest request of {name} arrives whole')
    for name, body in ANSWERS.items():
        if name != 'mixed':
            require(seen['answer of ' + name]['value'] == digest(body), f'{at} the longest answer of {name} arrives whole')
    for name, step in seen.items():
        require(step['made'] < MADE[name.split()[0]] and step['delay'] < 250, f'{at} the {name} takes little of the heap')


def everything(report, label):
    require(list(report['everything']) == KINDS, label + ' E11 every kind was there')
    for name, seen in report['everything'].items():
        hostile, at = seen['value']['hostile'], f'{label} E11 {name}:'
        kind, count = name.split()
        require(len(hostile) == int(count), at + ' all of them were there')
        if kind == 'objects':
            require(all(page['answers'] > 0 for page in hostile), at + ' the kernels read all of it')
        else:
            require(all(page['failed'] == 0 and page['answers'] > 3 and page['values'] > 3 for page in hostile),
                    at + ' the hostile pages get all that they can')
        if kind == 'cookies':
            require(all(page['cookies'] == 180 and page['units'] > 2_880_000 for page in hostile), at + ' their cookies are as long as they can be')
        # One request of each page is under way, and the others wait for it.
        require(seen['value']['connections'] == (0 if kind in ['cookies', 'objects'] else int(count)), at + ' no service hears more than it may')
        require(seen['looked'] >= 10 and seen['live'] < LIVE[len(hostile)], at + ' the heap has room')
        goes_on(seen, at)
        cookies = COOKIES * len(hostile) if kind == 'cookies' else 0
        # The requests that still run keep what they send.
        nothing_left(seen, 'closed', f'{label} E14 {name}:', 45, cookies)
        nothing_left(seen, 'ended', f'{label} E14 {name}:', 15, cookies)
        require(report['asked']['kernels ' + name] < KERNELS, at + ' the process of all kernels has room')


def flood(report, label):
    for name, sent in {'tiny': 50_000, 'middle': 20_032, 'large': 200}.items():
        seen, at = report['flood'][name], f'{label} E12 {name}:'
        require(seen['value']['sent'] == sent > seen['value']['delivered'] > 0, at + ' the page is faster than its host')
        require(rise(seen) < 40, at + ' what nobody has read waits in the page')
        goes_on(seen, at)
    require(report['away']['value'] == 32 and rise(report['away']) < 40, label + ' E12 nothing piles up before a busy UI thread')


def files(report, label):
    seen = report['files']
    require(seen['value'] == 16 and seen['resident'] - seen['before']['resident'] < 60, label + ' E13 files that nobody reads take two megabytes each')
    nothing_left(seen, 'closed', label + ' E13', 15)


def starts(report, label):
    cold, warm = (report['starts'][kind] for kind in ['cold', 'warm'])
    require(len(cold) == len(warm) == STARTS and all(0 < start['opened'] < start['answered'] for start in cold + warm), label + ' E15 every app has started')
    require(all(median(start[moment] for start in warm) < median(start[moment] for start in cold) for moment in ['opened', 'answered']),
            label + ' E15 a host app that has got ready opens a mini app sooner')


def verify(report, label):
    bridge.build(report, label, 'E01')
    for check in [longest, everything, flood, files, starts]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'load-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    require(first['buildMetadata'] == repeat['buildMetadata'], 'both runs used the same build')
    require(first['device'] == repeat['device'] and first['avd'] == repeat['avd'], 'both runs used the same device')
    print(f"{bridge.checks} T54 load checks passed on Android {first['device']['release']} / WebView {first['device']['webView']}.")


if __name__ == '__main__':
    main()
