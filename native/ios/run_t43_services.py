"""Run the T43 service scenarios on the owned simulator and export the report.

They run in the bridge app of build_t41.py, and the two runs differ as in
run_t41.py. The service runs here, and its receipts become part of the report. The
owned simulator learns to trust the certificate authority of the service. Never
targets a simulator the record does not own.
"""
import json

from build_t41 import APP, METADATA
from simulator import InstalledApp, requested_run
from t43_services import Fixture, given, service_cases, t38_fixture


def main():
    app = InstalledApp(APP, METADATA, requested_run(__doc__))
    fixture = Fixture(service_cases()['cases'])
    app.simctl('keychain', 'add-root-cert', str(t38_fixture.TLS / 'ca.pem'))
    (app.documents / 't43-services.json').write_text(json.dumps(given(fixture.places)))
    report = app.collect('t43-services-report.json', '--task', 't43-services')
    fixture.close()
    app.export(report | {'fixture': {name: getattr(fixture, name) for name in ['ports', 'receipts', 'left', 'asked']}}, 'services')


if __name__ == '__main__':
    main()
