"""Run the T52 security scenarios on the owned simulator and export the report.

They run in the bridge app of build_t41.py, and the two runs differ as in
run_t41.py. Afterwards this script looks for the private texts of the failing
host in the log of the simulator. Never targets a simulator the record does not
own.
"""
from build_t41 import BUILDS
from simulator import InstalledApp, requested_run

PRIVATE = 't51-private-text'


def main():
    app = InstalledApp(BUILDS, requested_run(__doc__))
    report = app.collect('t52-report.json', '--task', 't52')
    lines = app.simctl('spawn', 'log', 'show', '--last', '5m', '--info', '--debug', '--style', 'compact',
                       '--predicate', f'eventMessage CONTAINS "{PRIVATE}"').splitlines()
    report['logged'] = [line for line in lines if PRIVATE in line and 'predicate' not in line]
    app.export(report, 'security')


if __name__ == '__main__':
    main()
