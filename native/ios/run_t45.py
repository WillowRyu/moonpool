"""Run the T45 navigation scenarios on the owned simulator and export the report.

They run in the bridge app of build_t41.py, and the two runs differ as in
run_t41.py: `first` starts without any data of the app, and `repeat` with what the
last run left. Never targets a simulator the record does not own.
"""
from build_t41 import APP, METADATA
from simulator import InstalledApp, requested_run


def main():
    app = InstalledApp(APP, METADATA, requested_run(__doc__))
    app.export(app.collect('t45-report.json', '--task', 't45'), 'navigation')


if __name__ == '__main__':
    main()
