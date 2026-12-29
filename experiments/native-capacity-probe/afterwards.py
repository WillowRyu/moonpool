"""What the review of the proposal asked for: texts of Korean letters, and many answers at once.

    python3 afterwards.py android --run first|repeat
    python3 afterwards.py <udid> --run first|repeat

The case `texts` of both collections has plain letters and control characters. Both are ASCII in JSON, and Android's engine gets every other letter as six
characters. Many answers at once is what a page can ask for with short calls.

It uses the builds of those collections and writes results/<platform>-afterwards-<run>.json. Every series stops before a step that could need too much.
"""
import argparse
import hashlib
import json
import time

import host as shared
from host import APPS, MIB, MOST


def climb(host, steps, code):
    """One step after the other in a new process, as long as the next one can be expected to stay below three quarters of what there is."""
    found = {}
    for index, step in enumerate(steps):
        host.begin()
        host.open(APPS[0])
        host.answers(APPS[0])
        time.sleep(1)
        seen = host.run(APPS[0], code(step), 120)
        host.answers(APPS[0])
        found[step] = seen
        before, highest, room = seen['host']['before'], seen['host']['highest'], seen['host'].get('most', MOST)
        if index + 1 < len(steps) and before + steps[index + 1] / step * (highest - before) > 0.75 * room:
            seen['stopped'] = f'{steps[index + 1]} could be too much'
            break
    return found


def korean(units):
    return f"""
        const client = await window.moonpool.connect();
        const value = '가'.repeat({units} - 256);
        const start = performance.now();
        const code = await client.call('storage.set', {{ key: 'text', value }}).then(() => null, (error) => error.code);
        return {{ milliseconds: performance.now() - start, code }};"""


def answers(units):
    return lambda count: f"""
        const client = await window.moonpool.connect();
        const start = performance.now();
        const found = await Promise.all(Array.from({{ length: {count} }}, () => client.call('storage.get', {{ key: 'plain:{units}' }}).then((result) => result.value.length)));
        return {{ milliseconds: performance.now() - start, whole: found.filter((length) => length === {units}).length }};"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('device')
    parser.add_argument('--run', choices=['first', 'repeat', 'trial'], required=True, help='a trial may use any build, and stays in local-results')
    options = parser.parse_args()
    if options.device == 'android':
        import run_android as runner
        platform, host = 'android', runner.Emulator()
    else:
        import run_ios as runner
        platform, host = 'ios', runner.Simulator(options.device)
    build = json.loads(runner.METADATA.read_text())
    if options.run != 'trial' and build != json.loads((runner.ROOT / f'results/{platform}-first.json').read_text())['build']:
        raise SystemExit('not the build of the retained collections')
    host.begin()
    report = {'run': options.run, 'device': host.ask('describe'), 'build': build,
              'scripts': {'afterwards.py': hashlib.sha256((runner.ROOT / 'afterwards.py').read_bytes()).hexdigest()},
              'korean': climb(host, [MIB // 4, MIB, 2 * MIB, 4 * MIB], korean),
              'answers': {units: climb(host, counts, answers(units)) for units, counts in [(MIB, [1, 6, 12, 24, 48]), (2 * MIB, [1, 3, 6]), (4 * MIB, [1, 3, 6])]}}
    out = runner.ROOT / ('local-results' if options.run == 'trial' else 'results') / f'{platform}-afterwards-{options.run}.json'
    if options.run == 'trial':
        out.write_text(json.dumps(shared.rounded(report)))
    else:
        shared.export(out, shared.rounded(report), runner.WORKSPACE)
    print(f'wrote {out.name}')


if __name__ == '__main__':
    main()
