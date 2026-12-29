"""Run the T52 security scenarios on the owned simulator and export the report.

They run in the bridge app of build_t41.py, and the two runs differ as in
run_t41.py. Afterwards this script looks into the log of the simulator for the
private texts of the failing host, and for a text that the app has put there as a
proof of the search. Never targets a simulator the record does not own.
"""
from datetime import datetime

from build_t41 import BUILDS
from simulator import InstalledApp, requested_run

PRIVATE, CONTROL = 't51-private-text', 't52-control'


def main():
    app = InstalledApp(BUILDS, requested_run(__doc__))
    start = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    report = app.collect('t52-report.json', '--task', 't52')
    lines = app.simctl('spawn', 'log', 'show', '--start', start, '--info', '--debug', '--style', 'compact',
                       '--predicate', f'eventMessage CONTAINS "{PRIVATE}" OR eventMessage CONTAINS "{CONTROL}"').splitlines()
    report['logged'] = {text: sum(text in line and 'predicate' not in line for line in lines) for text in [PRIVATE, CONTROL]}
    app.export(report, 'security')


if __name__ == '__main__':
    main()
