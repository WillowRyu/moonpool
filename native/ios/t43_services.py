"""The service cases of T43 and the service that they reach.

iOS runs the cases of T42. `BridgeApp/t43-services.json` changes the steps that
`URLSession` answers in another way, or leaves them out, each with its reason, and
adds steps, cases and Portals that only iOS has.
"""
from pathlib import Path
import json
import socketserver
import subprocess
import sys
import tempfile
import threading
import time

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
    file['portals'] |= own['portals']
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


class Proxy(socketserver.StreamRequestHandler):
    """Asks everybody for a password, and offers a cookie with the question."""

    def handle(self):
        try:
            head = list(iter(lambda: self.rfile.readline().decode().strip(), ''))
        except OSError:
            head = []
        # `URLSession` opens another connection for the password, and hangs up because there is none.
        if head:
            fields = dict(line.lower().split(': ', 1) for line in head[1:])
            self.server.asked.append([head[0].split(' ')[1], fields.get('proxy-authorization')])
            self.wfile.write(b'HTTP/1.1 407 \r\nProxy-Authenticate: Basic realm="a"\r\n'
                             b'Set-Cookie: planted=1; Path=/; Secure\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')


class Fixture(t42_fixture.Fixture):
    """
    The service of T42, except that `second` speaks HTTP/2, as nearly every service does with `URLSession`. Python
    cannot, so t43_http2.mjs stands before that listener. `left` lists the requests of mini apps that were answered
    and whose connections were still open when all requests had ended. The proxy is for `service.proxy.invalid`, and
    `asked` lists each target that it was asked for and the password that came with it.
    """

    def __init__(self, cases):
        # The connections that could carry another request.
        self.open = set()
        self.left = None
        super().__init__(cases)
        self.serves = Answers(self.serves)
        self.http2 = subprocess.Popen(['node', str(ROOT / 't43_http2.mjs'), str(t38_fixture.TLS), str(self.ports['second'])],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.ports['second'] = int(self.http2.stdout.readline())
        self.proxy = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Proxy)
        self.proxy.daemon_threads = True
        self.proxy.asked = self.asked = []
        threading.Thread(target=self.proxy.serve_forever, daemon=True).start()
        self.ports['proxy'] = self.proxy.server_address[1]
        self.places = t42_fixture.places(self.ports)

    def _listen(self, listener, context):
        if listener == 'main':
            # A cookie for two hosts needs names with more than one part.
            tls = t38_fixture.TLS
            with tempfile.TemporaryDirectory() as folder:
                extensions, certificate = Path(folder) / 'extensions', Path(folder) / 'certificate'
                extensions.write_text('subjectAltName=DNS:localhost,DNS:a.localhost,DNS:b.a.localhost,IP:127.0.0.1\n'
                                      'extendedKeyUsage=serverAuth\n')
                subprocess.run(['openssl', 'x509', '-req', '-in', tls / 'server.csr', '-CA', tls / 'ca.pem', '-CAkey', tls / 'ca.key',
                                '-set_serial', '43', '-days', '2', '-extfile', extensions, '-out', certificate],
                               check=True, capture_output=True)
                context = t42_fixture.server_context(certificate, tls / 'server.key')
        return super()._listen(listener, context)

    def exchange(self, received, sent, listener, connection):
        goes_on = False
        try:
            goes_on = super().exchange(received, sent, listener, connection)
        finally:
            (self.open.add if goes_on else self.open.discard)(connection['connection'])
        return goes_on

    def answer(self, sent, method, case, step):
        if (case, step) == ('C10-host', 'after'):
            self.left = self.left_open()
        return super().answer(sent, method, case, step)

    def left_open(self):
        """Waits a moment for the last ones. One stays: `URLSession` never closes the connection of an answer 101."""
        deadline = time.monotonic() + 5
        while True:
            with self.lock:
                left = [[event['case'], event['step']] for event in self.receipts
                        if event.get('connection') in self.open and event['case'] != 'C10-host']
            if len(left) <= 1 or time.monotonic() > deadline:
                return left
            time.sleep(0.1)

    def close(self):
        self.http2.communicate()
        self.proxy.shutdown()
        self.proxy.server_close()
        super().close()
