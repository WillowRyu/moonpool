"""Run the T55 pool scenarios on the owned simulator and export the report.

They run in the bridge app of build_t41.py, and the two runs differ as in
run_t41.py. The kernels run without the compiler of JavaScriptCore, as in an app
on a device. Never targets a simulator the record does not own.
"""
import os

from build_t41 import BUILDS
from simulator import InstalledApp, requested_run


def main():
    os.environ['SIMCTL_CHILD_JSC_useJIT'] = '0'
    app = InstalledApp(BUILDS, requested_run(__doc__))
    app.export(app.collect('t55-report.json', '--task', 't55'), 'pool')


if __name__ == '__main__':
    main()
