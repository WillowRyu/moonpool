"""Run the T42 service scenarios on the owned emulator and export the report.

The app, its build record, the device and the two runs are those of run_t40.py.
The service runs here, and its receipts become part of the report.
"""
from run_t40 import main
from t42_fixture import Fixture
from verify_t42_services import SERVICES

if __name__ == '__main__':
    main('t42-services', 'services', __doc__, Fixture(SERVICES['cases']))
