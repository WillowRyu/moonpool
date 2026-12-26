"""Run the T44 navigation scenarios on the owned emulator and export the report.

The app, its build record, the device and the two runs are those of run_t40.py.
"""
from run_t40 import main

if __name__ == '__main__':
    main('t44', 'navigation', __doc__)
