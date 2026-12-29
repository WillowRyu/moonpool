"""Check the retained collections and print the numbers that docs/native-capacity-verification.md gives.

    python3 verify_results.py

It checks that both runs of a platform used one build and today's probe, that every case is complete and its controls held, and it gives
each number as one value, or as a range if the runs differ by more than a fifth.
"""
from pathlib import Path
import hashlib
import json
import statistics

ROOT = Path(__file__).resolve().parent
COUNTS = ['1', '2', '4', '8', '12']
NAMES = {'ios': ['ordinary', 'chosen for iOS 26', 'chosen for iOS 27'], 'android': ['ordinary', 'numbers']}
SIZES = [64, 256, 1024, 4096, 16384]


def of(first, repeat, digits=0):
    """One number of both runs, or a range."""
    low, high = sorted([first, repeat])
    if high - low <= max(low * 0.2, 10 ** -digits):
        return f'{statistics.mean([low, high]):.{digits}f}'
    return f'{low:.{digits}f}–{high:.{digits}f}'


def total(memory, *kinds):
    return sum(sum(memory.get(kind) or [0]) if isinstance(memory.get(kind), list) else memory.get(kind, 0) for kind in kinds)


def check(platform, runs):
    problems = []

    def expect(condition, issue):
        if not condition:
            problems.append(f'{platform}: {issue}')

    first, repeat = runs
    expect([run['run'] for run in runs] == ['first', 'repeat'], 'not a first and a repeated run')
    expect(first['build'] == repeat['build'] and first['build']['configuration'] == 'release', 'not one release build')
    expect(first['scripts'] == repeat['scripts'], 'the scripts differ')
    expect(first['device'] == repeat['device'], 'not one device')
    here = 'experiments/native-capacity-probe/'
    pinned = first['scripts'] | {name.removeprefix(here): digest for name, digest in first['build']['sources'].items() if name.startswith(here)}
    for name, digest in pinned.items():
        expect(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, f'{name} has changed since')
    for run in runs:
        name = run['run']
        expect(sorted(run['capacity'], key=int) == COUNTS, f'{name}: capacity is incomplete')
        for count, case in run['capacity'].items():
            expect(len(case['open']['pages']) == int(count) == case['processes'], f'{name}: {count} Portals did not have a process each')
            expect(case['pagesLeft'] == 0, f'{name}: a page of {count} outlived its Portal')
        expect(all(len(rows) == 5 for rows in run['opening'].values()) and len(run['opening']) == 5, f'{name}: opening is incomplete')
        for way, case in run['hidden'].items():
            visible, *others = case['worked']
            expect(visible['frames'] > 100 and visible['visibility'] == 'visible', f'{name}: the page in front did not draw ({way})')
            expect(all(page['frames'] == 0 and page['visibility'] == 'hidden' for page in others), f'{name}: a hidden page drew ({way})')
        expect(all(run['pressure']['pagesLeft']) and len(run['pressure']['answered']) == 4, f'{name}: a page was lost at the warning')
        for kind in ['plain', 'control']:
            sizes = [size for size in SIZES if f'{kind} {size} KiB' in run['texts']]
            expect(sizes == SIZES or 'stopped' in run['texts'][f'{kind} {sizes[-1]} KiB'], f'{name}: texts of {kind} are incomplete')
            for size in sizes:
                entry = run['texts'][f'{kind} {size} KiB']
                # The probe's storage takes no entry above 1 MiB, and the kernel says so after it has read the text.
                expect(entry['up']['value']['code'] == (None if size <= 1024 else -32602), f'{name}: {kind} {size} KiB up')
                expect(entry['down']['value']['length'] == size * 1024 // (1 if kind == 'plain' else 6) - 64, f'{name}: {kind} {size} KiB down')
        expect(len(run['waiting']) == 6, f'{name}: waiting is incomplete')
        for case, entry in run['waiting'].items():
            expect(entry['sent'] == int(case.split()[0]) or platform == 'android', f'{name}: {case} stopped early')
        expect(len(run['closing']) == 6, f'{name}: closing is incomplete')
        expect(sorted(run['members']) == sorted(NAMES[platform]), f'{name}: members is incomplete')
        for kind, counts in run['members'].items():
            expect(all(entry['code'] == -32602 and entry['count'] == int(count) for count, entry in counts.items()), f'{name}: names of {kind}')
    return problems


def show(platform, runs):
    first, repeat = runs
    both = lambda take, digits=0: of(take(first), take(repeat), digits)
    host = ['host', 'kernels'] if platform == 'android' else ['host']
    print(f"\n## {platform}: {first['device']['model']}, {first['device']['os']}")
    for count in COUNTS:
        case = lambda run: run['capacity'][count]
        print(f"{count} Portals: host {both(lambda r: total(case(r)['empty'], *host))} → {both(lambda r: total(case(r)['open'], *host))} MB, "
              f"pages {both(lambda r: statistics.mean(case(r)['open']['pages']), 1)} MB each, "
              f"everything {both(lambda r: total(case(r)['open'], *host, 'pages', 'GPU', 'Networking', 'service') - total(case(r)['empty'], *host, 'GPU', 'Networking', 'service'))} MB, "
              f"ten seconds after the end {both(lambda r: total(case(r)['afterTenSeconds'], *host))} MB")
    kernel = lambda run: (total(run['kernels']['12']['memory'], *host) - total(run['kernels']['4']['memory'], *host)) / 8
    print(f"a further kernel: {both(kernel, 1)} MB, all twelve ready after {both(lambda r: r['kernels']['12']['milliseconds'])} ms")
    middle = lambda run, way, mark: statistics.median(row[mark] for row in run['opening'][way])
    for way in first['opening']:
        print(f"opening {way}: opened {both(lambda r: middle(r, way, 'opened'))} ms, shown {both(lambda r: middle(r, way, 'shown'))} ms")
    for way in first['hidden']:
        case = lambda run: run['hidden'][way]
        load = lambda run, when: sum(case(run)[when][1:]) / 3
        print(f"{way}: in front {both(lambda r: case(r)['load'][0], 1)} %, a hidden page {both(lambda r: load(r, 'load'), 1)} % of a core, "
              f"half a minute later {both(lambda r: load(r, 'loadLater'), 1)} %, timer ran {both(lambda r: case(r)['worked'][1]['beats'])} times in 3 s"
              + (f", scores {case(first)['shown']['scores']} → {case(first)['scores']}" if 'scores' in case(first) else ''))
    pressure = lambda run, when: total(run['pressure'][when], *host, 'pages')
    print(f"warning: {both(lambda r: pressure(r, 'before'))} → {both(lambda r: pressure(r, 'after'))} MB, told {first['pressure']['warned']}")
    for case in first['texts']:
        if case not in repeat['texts']:
            print(f'texts {case}: only in one run')
            continue
        grown = lambda run, way: run['texts'][case][way]['host']['highest'] - run['texts'][case][way]['host']['before']
        page = lambda run: run['texts'][case]['down']['page'][1] - run['texts'][case]['up']['page'][0]
        entry = lambda run, way: run['texts'][case][way]
        print(f"texts {case}: up {both(lambda r: entry(r, 'up')['value']['milliseconds'])} ms, host +{both(lambda r: grown(r, 'up'))} MB, "
              f"main {both(lambda r: entry(r, 'up')['host']['mainLongest'], 1)} ms; down {both(lambda r: entry(r, 'down')['value']['milliseconds'])} ms, "
              f"host +{both(lambda r: grown(r, 'down'))} MB, main {both(lambda r: entry(r, 'down')['host']['mainLongest'], 1)} ms; page +{both(page)} MB"
              + (f"; kernels {both(lambda r: total(r['texts'][case]['memory'], 'kernels'))} MB" if platform == 'android' else ''))
    for case in first['waiting']:
        entry = lambda run: run['waiting'][case]
        print(f"waiting {case}: sent {entry(first)['sent']}/{entry(repeat)['sent']} in {both(lambda r: entry(r)['milliseconds'])} ms, "
              f"host {both(lambda r: entry(r)['before']['host'])} → {both(lambda r: entry(r)['memory']['host'])} → {both(lambda r: entry(r)['afterClosing']['host'])} MB"
              + (f", kernels {both(lambda r: total(entry(r)['before'], 'kernels'))} → {both(lambda r: total(entry(r)['memory'], 'kernels'))} MB, Java heap "
                 f"{both(lambda r: entry(r)['before']['javaHeap'])} → {both(lambda r: entry(r)['memory']['javaHeap'])} MB" if platform == 'android' else '')
              + f", another app's call {both(lambda r: entry(r)['otherAlone'], 1)} → {both(lambda r: entry(r)['otherMeanwhile'], 1)} ms")
    print('closing, host:', ', '.join(both(lambda r: total(r['closing'][index], *host)) for index in range(6)), 'MB')
    for kind in NAMES[platform]:
        print(f'names, {kind}:', ', '.join(f"{count}: {both(lambda r: r['members'][kind][count]['milliseconds'])} ms" for count in first['members'][kind]))


def afterwards(platform, runs, build):
    """The measurements that the review asked for. A series may stop earlier in one run than in the other."""
    problems = []
    for run in runs:
        held = run['build'] == build and run['scripts']['afterwards.py'] == hashlib.sha256((ROOT / 'afterwards.py').read_bytes()).hexdigest()
        # The kernel has read the text, and refuses an entry of more than 1 MiB. Each of these letters has three octets.
        fits = all(entry['value']['code'] == (None if int(units) < 1 << 20 else -32602) for units, entry in run['korean'].items())
        whole = all(entry['value']['whole'] == int(count) for series in run['answers'].values() for count, entry in series.items())
        if not (held and fits and whole):
            problems.append(f"{platform}: afterwards, {run['run']}")

    def line(name, series):
        for step in dict.fromkeys(step for one in series for step in one):
            entries = [one[step] for one in series if step in one]
            both = lambda values: of(values[0], values[-1])
            stopped = [entry['stopped'] for entry in entries if 'stopped' in entry]
            print(f"{name(int(step))}: {both([entry['value']['milliseconds'] for entry in entries])} ms, "
                  f"host +{both([entry['host']['highest'] - entry['host']['before'] for entry in entries])} MB"
                  + (f" in {len(entries)} of {len(series)} runs" if len(entries) < len(series) else '') + (f"; stopped, {stopped[0]}" if stopped else ''))

    line(lambda units: f'{units / (1 << 20):g} Mi Korean letters', [run['korean'] for run in runs])
    for units in runs[0]['answers']:
        line(lambda count: f'{count} of {int(units) >> 20} MiB back at once', [run['answers'][units] for run in runs])
    return problems


def main():
    problems = []
    for platform in ['ios', 'android']:
        runs = [json.loads((ROOT / f'results/{platform}-{run}.json').read_text()) for run in ['first', 'repeat']]
        problems += check(platform, runs)
        show(platform, runs)
        problems += afterwards(platform, [json.loads((ROOT / f'results/{platform}-afterwards-{run}.json').read_text()) for run in ['first', 'repeat']], runs[0]['build'])
    if problems:
        raise SystemExit('\n'.join(['', *problems]))
    print('\nboth platforms: complete, one build each, every control held')


if __name__ == '__main__':
    main()
