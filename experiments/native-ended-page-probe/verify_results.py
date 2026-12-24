"""Check the retained runs and print what they show.

What stays of a page is a finding and does not fail verification. A missing
control does, because then nothing can be claimed.
"""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parent
OWN = ['build_probe.py', 'run_probe.py', 'page.html', 'ios/Probe.swift']
HUNG = ['stuck', 'holding', 'cleared', 'removed', 'background']
PAGES = ['returning', 'slow', 'leaving', 'stuck', 'holding']


def stays(case):
    return case['ended'] is None


def still_writes(reading):
    """The ended page's counter grew while the next page watched."""
    count = [int(reading[when].get('beats of A', 0)) for when in ['before', 'after']]
    return count[1] > count[0]


def beats_after_the_end(case):
    """A page asks for one image with each beat. Up to two beats can fall between the count and the end."""
    return int(case['next']['before']['beats of A']) - case['images']


def verify(report):
    """Returns how many controls held in both runs."""
    count = 0

    def require(value, message):
        nonlocal count
        assert value, message
        count += 1

    for name in OWN:
        digest = report['build']['sources'][f'experiments/{ROOT.name}/{name}']
        require(digest == hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), f'{name} changed after the collection')
    require(report['build']['warnings'] == [], 'the build had warnings')
    require(len(report['runs']) == 2, 'two runs are needed')
    for run in report['runs']:
        for name in ['returning', 'slow', 'leaving', *HUNG]:
            cores = run[name]['running']['cores']
            require(cores >= 0.9 if name in ['slow', *HUNG] else cores <= 0.1, f'{name}: the page did not run as meant')
            require(run[name]['images'] >= 10, f'{name}: the server did not hear the page before its end')
            require(run[name]['released'], f'{name}: the library kept the WebView')
        control = run['returning']
        require(control['ended'] is not None and control['ended'] < 1, 'the returning page did not end at once')
        require(int(control['next']['before']['beats of A']) >= 10, 'the next page does not see the store of the last')
        require(control['next']['after']['last writer'] == 'B', 'the next page could not write')
        require(not still_writes(control['next']) and control['next']['heard'] == 0, 'the returning page was still heard')
        require(control['next']['lockIsFree'] and control['next']['noteIsWritten'], 'the next page lacks its lock or note')
        require(control['removal'] == {'isListed': False}, 'the store of the returning page could not be removed')
        require(run['stuck']['endedWithHost'] is not None, 'a page outlived the host app')
        require(run['background']['openAway'] is not None and run['background']['sameHost'], 'the host app started again')
        require(len(run['several']['later']) == 5, 'five Portals are needed')
        private = run['ways']['private call']
        require(private['leftPage'] and private['ended'] is not None, 'WebKit could not end a hung page')
    return count


def findings(run):
    """One line for each question."""
    stuck, reached, several = run['stuck'], run['stuck']['reached'], [page for page in run['several']['later'] if page]
    return {
        'stays': [name for name in ['returning', 'slow', 'leaving', *HUNG] if stays(run[name])],
        'ended after': {name: run[name]['ended'] for name in PAGES},
        'beats after the end': {name: beats_after_the_end(run[name]) for name in PAGES},
        'stuck page after 35 s': stuck['later'],
        'still writes': [name for name in ['leaving', 'stuck', 'holding', 'cleared'] if still_writes(run[name]['next'])],
        'heard by the next page, and reached the host and a server': [stuck['next']['heard'], reached['messages'], reached['images']],
        'lock and note for the page after "holding"': [run['holding']['next'][name] for name in ['lockIsFree', 'noteIsWritten']],
        'left of five': [len(several), round(sum(page['cores'] for page in several), 2), sum(page['megabytes'] for page in several)],
        'opening time before and after': [run['several']['openingBefore'], run['several']['openingAfter']],
        'data that came back after clearing': 'beats of A' in run['cleared']['next']['before'],
        'removal of the store, now and by the next host': [
            'refused' if 'error' in found or found['isListed'] else 'removed'
            for found in [run['removed']['removal'], run['removed']['removalByNextHost']]],
        'in the background, ended and open page': [run['background']['away'], run['background']['openAway']],
        'ended after, by what the host did first': {way: found['ended'] for way, found in run['ways'].items()},
    }


def main():
    for path in sorted((ROOT / 'results').glob('ios-*.json')):
        report = json.loads(path.read_text())
        print(f'iOS {report["device"]["os"]}: {verify(report)} controls held')
        for name, first, second in zip(findings(report['runs'][0]), *(findings(run).values() for run in report['runs'])):
            print(f'  {name}: {first}' + ('' if first == second else f'  |  {second}'))


if __name__ == '__main__':
    main()
