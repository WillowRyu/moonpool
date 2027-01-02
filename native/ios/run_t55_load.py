"""Run the T55 scenarios of hostile mini apps and of the first start on the owned simulator and export the report.

They run in the bridge app of build_t41.py, and the two runs differ as in run_t41.py. Each kind of load and each start has
a process of its own. The kernels run without the compiler of JavaScriptCore, as in an app on a device. The service and its
answers are those of T54 and run here. The owned simulator learns to trust their certificate authority. Never targets a
simulator the record does not own.
"""
import os
import time

from build_t41 import BUILDS
from simulator import InstalledApp, requested_run
import t43_services  # It knows the place of the certificates and the Android folder.
from run_t54_load import STARTS, service
from t42_fixture import Fixture

# What needs a process of its own: what the hostile mini apps do and how many of them, and the idle kernel (LoadScenarios.swift).
KINDS = ['large 1', 'large 2', 'large 3', 'small 3', 'parts 3', 'cookies 3', 'objects 1', 'objects 2', 'objects 3', 'idle']
# The longest that an image may be (ADR 0042). Nobody looks at it.
IMAGE = {'request': 'image', 'serve': {'headers': [['Content-Type', 'image/png']], 'hex': bytes(range(256)).hex() * 4, 'repeat': 10 << 10}}


class Service(Fixture):
    """Sends an image no faster than a good network would. This computer needs a few milliseconds, and much of an image has
    arrived then before it can pause."""
    def answer(self, sent, method, case, step):
        return super().answer(Paced(sent) if step == IMAGE['request'] else sent, method, case, step)


class Paced:
    def __init__(self, sent):
        self.sent, self.flush = sent, sent.flush

    def write(self, data):
        for start in range(0, len(data), 1 << 16):
            self.sent.write(data[start:start + (1 << 16)])
            time.sleep(.005)


def main():
    os.environ['SIMCTL_CHILD_JSC_useJIT'] = '0'
    app = InstalledApp(BUILDS, requested_run(__doc__))
    fixture = Service([{'id': 'load', 'steps': [*service(), IMAGE]}])
    app.simctl('keychain', 'add-root-cert', str(t43_services.t38_fixture.TLS / 'ca.pem'))
    arguments = ['t55-load-report.json', '--task', 't55-load', '--service', fixture.places['main']]
    report = app.collect(*arguments)
    report['kinds'] = {}
    for kind in KINDS:
        load = app.collect(*arguments, '--kind', kind)
        if 'error' in load:
            raise SystemExit(f"{kind} failed: {load['error']}")
        report['kinds'][kind] = load[kind]
    fixture.close()
    report['fixture'] = {'events': [{name: event[name] for name in ['step', 'body']} for event in fixture.receipts if event['step'].startswith('request-')]}
    report['starts'] = {'cold': [], 'warm': []}
    for _ in range(STARTS):
        for kind, starts in report['starts'].items():
            start = app.collect(f't55-{kind}-report.json', '--task', f't55-{kind}')
            if 'error' in start:
                raise SystemExit(f"the {kind} start failed: {start['error']}")
            starts.append(start['start'])
    app.export(report, 'load')


if __name__ == '__main__':
    main()
