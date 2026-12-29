"""Run the T37 scenarios on the owned simulator and export the report.

`--run first` installs the build first and `--run repeat` starts the same
installation again. Requires local-results/ios-ownership.json (see
simulator.py) and the build metadata from build.py. Never targets a simulator
the record does not own.
"""
from build import APP, METADATA
from simulator import InstalledApp, requested_run


def main():
    app = InstalledApp(dict.fromkeys(['first', 'repeat'], (APP, METADATA)), requested_run(__doc__))
    app.export(app.collect('t37-report.json'), 'ios')


if __name__ == '__main__':
    main()
