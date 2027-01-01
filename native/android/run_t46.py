"""Run the T46 process scenarios on the owned emulator and export the report.

The app, its build record, the device and the two runs are those of run_t40.py.
"""
from run_t40 import PACKAGE, main


def show(adb, _):
    """The app went to the background, and Android does not let it come back by itself."""
    adb('shell', 'am', 'start', '--activity-reorder-to-front', '-n', f'{PACKAGE}/.BridgeActivity')


if __name__ == '__main__':
    main('t46', 'processes', __doc__, helpers={'show': show})
