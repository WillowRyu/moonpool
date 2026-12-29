"""Run the T41 bridge scenarios on the owned simulator and export the report.

`--run first` removes the bridge app with its data and installs the debug build,
so its Portals create their stores. `--run repeat` installs the release build over
it, as an update of the app would come, and verifies them. Requires
local-results/ios-ownership.json (see simulator.py) and the build metadata from
build_t41.py. Never targets a simulator the record does not own.
"""
from build_t41 import BUILDS
from simulator import InstalledApp, requested_run


def main():
    app = InstalledApp(BUILDS, requested_run(__doc__))
    app.export(app.collect('t41-report.json', '--task', 't41'), 'bridge')


if __name__ == '__main__':
    main()
