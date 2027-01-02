"""Verify retained T55 load reports against the README criteria IE10-IE15.

Usage: python3 native/ios/verify_t55_load.py [results-directory]
Reads load-first.json and load-repeat.json. Run `pnpm run build:native` first: IE01 compares both packaged bundles. The
numbers here leave room for a busy computer under the simulator. docs/ios-capacity-verification.md has what was measured.
"""
from hashlib import sha256
from pathlib import Path
from statistics import median
import json
import sys

import verify_t41 as bridge
from verify_t41 import ROOT, require

from build_t41 import FIXTURES
from run_t54_load import ANSWERS, REQUESTS, STARTS  # build_t41.py knows the Android folder.
from run_t55_load import IMAGE
from verify_t55 import without_compiler

LARGE, SMALL = (f'Packages/com.example.kept.a/{name}.json' for name in ['large', 'small'])
# The most megabytes that the host app may have more than before, kernels included. They run in the host app.
EVERYTHING = {'large 1': 100, 'large 2': 170, 'large 3': 230, 'small 3': 190, 'parts 3': 210, 'cookies 3': 130,
              'objects 1': 300, 'objects 2': 560, 'objects 3': 800}


def digest(text):
    """Like `__t41.digest`: the UTF-16 code units."""
    return sha256(text.encode('utf-16-le')).hexdigest()


def rise(seen):
    return seen['highest'] - seen['before']


def goes_on(seen, at):
    """An ordinary mini app and the main thread, while others do what they can."""
    pings = seen['value']['ordinary']
    require(pings['count'] > 50 and pings['median'] < 20 and pings['longest'] < 500, at + ' an ordinary mini app goes on')
    require(seen['delay'] < 250, at + ' the main thread is free')


def longest(report, label):
    seen, at = report['longest'], label + ' IE10'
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
        require(rise(step) < 40 and step['delay'] < 250, f'{at} the {name} takes little memory')


def everything(report, label):
    for name, most in EVERYTHING.items():
        seen = report['kinds'][name]
        hostile, at = seen['value']['hostile'], f'{label} IE11 {name}:'
        kind, count = name.split()
        require(len(hostile) == int(count), at + ' all of them were there')
        if kind == 'objects':
            require(all(page['answers'] > 0 for page in hostile), at + ' the kernels read all of it')
        else:
            # The library takes no coding but gzip (ADR 0047).
            refused = {'http.request many-codings network'} if kind == 'cookies' else set()
            require(all(set(page['refused']) == refused and page['failed'] == sum(page['refused'].values()) and page['answers'] > 3
                        and page['values'] > 3 for page in hostile), at + ' the hostile pages get all that they can')
        if kind == 'cookies':
            require(all(page['cookies'] == 180 and page['units'] > 2_880_000 for page in hostile), at + ' their cookies are as long as they can be')
        # One request of each page is under way, and the others wait for it.
        require(seen['value']['connections'] == (0 if kind in ['cookies', 'objects'] else int(count)), at + ' no service hears more than it may')
        require(rise(seen) < most, at + ' the host app has room')
        goes_on(seen, at)
        require(seen['left'] - seen['before'] < 80 and seen['left again'] - seen['left'] < 20,
                f'{label} IE14 {name}: nothing piles up once the Portals are closed')


def idle(report, label):
    seen, at = report['kinds']['idle'], label + ' IE14'
    require(seen['value'] == {'answers': 1} and rise(seen) > 50 > seen['left'] - seen['before'], at + ' an idle kernel gives back what a text took')


def flood(report, label):
    for name, sent in {'tiny': 50_000, 'middle': 20_032, 'large': 200}.items():
        seen, at = report['flood'][name], f'{label} IE12 {name}:'
        delivered = seen['value']['delivered']
        require(seen['value']['sent'] == sent, at + ' the page sends without a pause')
        # The kernel reads the tiny ones about as fast as a page can send them, and not the others.
        require(delivered > sent / 2 if name == 'tiny' else 0 < delivered < sent, at + ' a text leaves when an earlier one has been read')
        require(rise(seen) < 20 and seen['value']['dropped'] == 0, at + ' what nobody has read waits in the page')
        goes_on(seen, at)
    # All relays of a window have one limit together, and one in a window without an admission sends only its start. So the
    # host takes only the texts of the first window there.
    for name, count in {'large': 32, 'rewritten': 40 * 128, 'made': 128}.items():
        seen = report['away'][name]
        require(seen['value'] == count and rise(seen) < 15, f'{label} IE12 {name}: nothing piles up before a busy main thread')


def requests(report, label):
    for name, count in {'address': 100, 'header': 100, 'body': 100, 'given up': 20_000, 'short': 20_000}.items():
        seen, at = report['requests'][name], f'{label} IE13 {name}:'
        files, refused, others = (seen['answers'].get(answer, 0) for answer in ['200', 'TypeError', {'body': '405', 'given up': 'AbortError'}.get(name, '')])
        require(files + refused + others == count + 16 and seen['held'] < 60, at + ' a page cannot fill its host app with requests')
        # A request that could have a body never waits. Those that the page gives up make room for the next ones.
        require((files, refused, others) == (16, 0, count) if name in ['body', 'given up'] else refused > count * .7 and files > 16,
                at + ' those that find room have their answers')


def read(body, count):
    """What the page says of so many files that it has read."""
    total = 0
    for word in memoryview(body[:len(body) // 4 * 4]).cast('I'):
        total = (total * 31 + word) % (1 << 32)
    return {f'{len(body)} {total}': count}


def answers(report, label):
    seen = report['answers']
    require(seen['value'] == 12 and rise(seen) < 45, label + ' IE12 long answers wait until a busy page has taken the one before')


def unread(report, label):
    seen, at = report['unread'], label + ' IE13'
    require(seen['files']['value'] == 100 and rise(seen['files']) < 45, at + ' at most 32 MiB of files that nobody reads are on their way')
    # Each takes as much as 16 KiB. The page asks for more than may wait.
    require(seen['small']['value'] > 4_000 and rise(seen['small']) < 60, at + ' also of files that are smaller than what they take')
    # An image pauses at 1 MiB, and `URLSession` has received more of it by then.
    require(seen['images']['value'] == 16 and rise(seen['images']) < 100, at + ' and a few more of each image')
    image = bytes.fromhex(IMAGE['serve']['hex']) * IMAGE['serve']['repeat']
    bodies = {'files': FIXTURES[LARGE], 'images': image, 'small': FIXTURES[SMALL]}
    require(seen['read'] == {name: read(body, seen[name]['value']) for name, body in bodies.items()}, at + ' all of them are whole once the page reads them')
    require(seen['left'] - seen['files']['before'] < 30, at + ' nothing of them stays')
    require(report['documents'] == dict.fromkeys(['written', 'reloaded', 'next', 'given back'], [len(FIXTURES[LARGE])] * 12) | {'persisted': True},
            at + ' what was on its way to one document holds up no file of the next')
    length = len(FIXTURES[LARGE])
    require(report['stopping']['value'] == {'read': [length] * 12, 'asked': [length] * 24} and rise(report['stopping']) < 60,
            at + ' a page that stops for a file gets it at once')


def starts(report, label):
    cold, warm = (report['starts'][kind] for kind in ['cold', 'warm'])
    require(len(cold) == len(warm) == STARTS and all(0 < start['opened'] < start['answered'] for start in cold + warm), label + ' IE15 every app has started')
    require(all(median(start[moment] for start in warm) < median(start[moment] for start in cold) for moment in ['opened', 'answered']),
            label + ' IE15 a host app that has got ready opens a mini app sooner')


def verify(report, label):
    bridge.build(report, label, 'IE01')
    for check in [without_compiler, longest, everything, idle, flood, answers, unread, requests, starts]:
        check(report, label)


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    reports = {run: json.loads((directory / f'load-{run}.json').read_text(encoding='utf-8')) for run in ['first', 'repeat']}
    for run, report in reports.items():
        require(report['run'] == run, run + ' is its own run')
        verify(report, run)
    first, repeat = reports.values()
    bridge.both_builds(first, repeat)
    print(f"{bridge.checks} T55 load checks passed on iOS {first['device']['os']} ({first['device']['model']}).")


if __name__ == '__main__':
    main()
