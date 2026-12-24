"""The service cases of T43 and the service that they reach.

iOS runs the cases of T42. `BridgeApp/t43-services.json` changes the steps that
`URLSession` answers in another way, or leaves them out, each with its reason, and
adds steps and cases that only iOS has.
"""
from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'android'))
import check_cookies  # noqa: E402
import t38_fixture  # noqa: E402
import t42_fixture  # noqa: E402

t38_fixture.TLS = ROOT / 'local-results/t43-tls'
SHARED_CASES = ROOT.parent / 'android/bridge-app/src/main/assets/t42-services.json'
OWN_CASES = ROOT / 'BridgeApp/t43-services.json'


def service_cases():
    """The case file of T42 with the changes and the cases of iOS."""
    file, own = (json.loads(path.read_text(encoding='utf-8')) for path in [SHARED_CASES, OWN_CASES])
    for change in own['changes']:
        case = next(case for case in file['cases'] if case['id'] == change['case'])
        if 'request' not in change:
            file['cases'].remove(case)
            continue
        index = next(index for index, step in enumerate(case['steps']) if step.get('request') == change['request'])
        changed = [case['steps'][index] | change['with']] if 'with' in change else []
        case['steps'][index:index + 1] = changed + change.get('then', [])
    # The last two stay where they are: C11-left leaves cookies for the next process, and the host app comes after it.
    file['cases'][-2:-2] = own['cases']
    return file


def given(places):
    """What the app reads: the cases with the places of a run, and those of the cookie profile."""
    return service_cases() | {'places': places, 'cookies': check_cookies.inputs(*check_cookies.corpus())}


class Answers(dict):
    """What the service does with each request. `next` in an answer is the answer to the same request the next time."""

    def get(self, request, otherwise=None):
        serve = super().get(request, otherwise)
        self[request] = serve.get('next', serve)
        return serve


class Fixture(t42_fixture.Fixture):
    """
    The service of T42, except that `second` speaks HTTP/2, as nearly every service does with `URLSession`. Python
    cannot, so t43_http2.mjs stands before that listener.
    """

    def __init__(self, cases):
        super().__init__(cases)
        self.serves = Answers(self.serves)
        self.http2 = subprocess.Popen(['node', str(ROOT / 't43_http2.mjs'), str(t38_fixture.TLS), str(self.ports['second'])],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.ports['second'] = int(self.http2.stdout.readline())
        self.places = t42_fixture.places(self.ports)

    def close(self):
        self.http2.communicate()
        super().close()
