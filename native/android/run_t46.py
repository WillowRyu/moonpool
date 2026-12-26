"""Run the T46 process scenarios on the owned emulator and export the report.

The app, its build record, the device and the two runs are those of run_t40.py.
"""
from run_t40 import PACKAGE, main


def bring_back(adb):
    """The app went to the background and asks to be shown again, which Android does not let it do by itself."""
    if adb('shell', 'run-as', PACKAGE, 'rm', 'files/come-back', check=False).returncode == 0:
        adb('shell', 'am', 'start', '--activity-reorder-to-front', '-n', f'{PACKAGE}/.BridgeActivity')


if __name__ == '__main__':
    main('t46', 'processes', __doc__, meanwhile=bring_back)
