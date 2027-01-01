"""HTTPS service for the native service cases of T42.

`main` and `second` are one service on two ports of localhost. It answers a
request with `case` and `step` in its query as that step of the case file says,
and any other request with 404. Every request is recorded as it was received,
before it is answered, so one that must not be sent is shown by the absence of
its receipt. `control` is not part of the service: the test waits there until a
request is held, and lets it go, which is recorded too. `wrong` answers like
the others, but nobody should ask, because its certificate is for another name.
The other certificates are those of t38_fixture.py.
"""
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import gzip
import socketserver
import ssl
import subprocess
import tempfile
import threading
import time

from t38_fixture import certificates

# A page gives up after 30 seconds, so it notices an answer that waits for a held request.
HELD_SECONDS = 45


class Held:
    """A request that waits: `arrived` is set by it, `released` by the test."""

    def __init__(self):
        self.arrived = threading.Event()
        self.released = threading.Event()


def places(ports):
    """What stands for the names in braces of the case file."""
    return {name: f'https://localhost:{port}' for name, port in ports.items()} | {
        'ip': f"https://127.0.0.1:{ports['main']}", 'ipv6': f"https://[::1]:{ports['main']}", 'port': str(ports['main'])}


def server_context(certificate, key):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    return context


def contexts(tls):
    """The TLS settings of each listener."""
    usual = server_context(tls / 'server.pem', tls / 'server.key')
    # A client that offers HTTP/2 gets it here, and then nothing works. The native client
    # must not offer it, because OkHttp sends some requests twice over HTTP/2.
    second = server_context(tls / 'server.pem', tls / 'server.key')
    second.set_alpn_protocols(['h2', 'http/1.1'])
    with tempfile.TemporaryDirectory() as folder:
        key, request, extensions, certificate = (str(Path(folder) / name) for name in ['key', 'request', 'extensions', 'certificate'])
        Path(extensions).write_text('subjectAltName=DNS:elsewhere.example\nextendedKeyUsage=serverAuth\n')
        for command in [
            ['req', '-newkey', 'rsa:2048', '-nodes', '-keyout', key, '-out', request, '-subj', '/CN=elsewhere.example'],
            ['x509', '-req', '-in', request, '-CA', str(tls / 'ca.pem'), '-CAkey', str(tls / 'ca.key'), '-set_serial', '42',
             '-days', '2', '-extfile', extensions, '-out', certificate],
        ]:
            subprocess.run(['openssl', *command], check=True, capture_output=True)
        wrong = server_context(certificate, key)
    return {'main': usual, 'second': second, 'wrong': wrong, 'control': usual}


def content(serve, step):
    """The body of an answer, without framing."""
    body = bytes.fromhex(serve['hex']) if 'hex' in serve else serve.get('body', step).encode()
    body *= serve.get('repeat', 1)
    # mtime keeps the bytes of one body the same in every run.
    return gzip.compress(body, mtime=0) if serve.get('gzip') else body


class Fixture:
    """The running listeners. `ports` maps each listener to its port; `receipts` lists every request."""

    def __init__(self, cases):
        self.serves = {(case['id'], step['request']): step.get('serve', {})
                       for case in cases for step in case['steps'] if 'request' in step}
        self.receipts = []
        self.connections = 0
        self.held = {}
        self.lock = threading.Lock()
        self.servers = {name: self._listen(name, context) for name, context in contexts(certificates()).items()}
        self.ports = {name: server.server_address[1] for name, server in self.servers.items()}
        self.places = places(self.ports)

    def _listen(self, listener, context):
        fixture = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                with fixture.lock:
                    fixture.connections += 1
                    # A client that resumes the TLS session of an earlier connection can be known again by it.
                    connection = {'connection': fixture.connections, 'resumed': self.request.session_reused}
                try:
                    while fixture.exchange(self.rfile, self.wfile, listener, connection):
                        pass
                except (OSError, ValueError):
                    pass  # The client hung up.

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            # Six requests start at once. With the usual 5, macOS now and then resets one of their connections.
            request_queue_size = 64

            def finish_request(self, request, client_address):
                try:
                    super().finish_request(context.wrap_socket(request, server_side=True), client_address)
                except OSError:
                    pass  # No handshake.

        server = Server(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    def close(self):
        for server in self.servers.values():
            server.shutdown()
            server.server_close()

    def hold(self, case, step):
        with self.lock:
            return self.held.setdefault((case, step), Held())

    def exchange(self, received, sent, listener, connection):
        """Answers one request. Returns whether the connection may carry another."""
        head = []
        while (line := received.readline()) not in (b'\r\n', b''):
            head.append(line.decode('latin-1').removesuffix('\r\n'))
        if not head:
            return False
        method, target, _ = head[0].split(' ')
        headers = [line.split(':', 1) for line in head[1:]]
        lengths = [int(value) for name, value in headers if name.lower() == 'content-length']
        body = received.read(sum(lengths))
        # A report has no room for a long body, and none for all the cookies that an app can have.
        body = body.decode() if len(body) < 10_000 else sha256(body).hexdigest()
        headers = [[name, value if len(value) < 100_000 else sha256(value.encode()).hexdigest()] for name, value in headers]
        query = {name: values[0] for name, values in parse_qs(urlsplit(target).query).items()}
        case, step = query.get('case', ''), query.get('step', '')
        if listener == 'control':
            return self.control(sent, urlsplit(target).path, case, step)
        with self.lock:
            self.receipts.append({'case': case, 'step': step, 'listener': listener, **connection,
                                  'method': method, 'target': target, 'headers': headers, 'body': body})
        return self.answer(sent, method, case, step)

    def control(self, sent, path, case, step):
        """`/held` answers once the request waits, `/release` lets it go."""
        held = self.hold(case, step)
        if path == '/release':
            with self.lock:
                self.receipts.append({'case': case, 'step': step, 'released': True})
            held.released.set()
        status = 200 if held.arrived.wait(HELD_SECONDS) else 504
        sent.write(f'HTTP/1.1 {status} \r\nContent-Length: 0\r\n\r\n'.encode())
        return True

    def answer(self, sent, method, case, step):
        serve = self.serves.get((case, step), {'status': 404})
        held = self.hold(case, step)

        def wait_at(place):
            sent.flush()
            if serve.get('hold') == place:
                held.arrived.set()
                held.released.wait(HELD_SECONDS)
            return serve.get('cut') != place

        time.sleep(serve.get('delay', 0))
        if not wait_at('header'):
            return False
        body = content(serve, step)
        fields = [[name, value.format(**self.places)] for name, value in serve.get('headers', [])]
        fields += [['Set-Cookie', cookie] for cookie in serve.get('cookies', [])]
        fields += [['Set-Cookie', f'n{number}=1; Path=/full; Secure; HttpOnly'] for number in range(serve.get('protected', 0))]
        if serve.get('gzip'):
            fields.append(['Content-Encoding', 'gzip'])
        framing = serve.get('framing', 'length')
        if framing == 'length':
            fields.append(['Content-Length', str(len(body))])
        elif framing == 'chunked':
            fields.append(['Transfer-Encoding', 'chunked'])
            half = len(body) // 2
            body = b''.join(f'{len(part):x}\r\n'.encode() + part + b'\r\n' for part in [body[:half], body[half:], b''])
        lines = [f"HTTP/1.1 {serve.get('status', 200)} ", *(f'{name}: {value}' for name, value in fields), '', '']
        sent.write('\r\n'.join(lines).encode('latin-1'))
        if method == 'HEAD' or framing == 'none':
            return True
        sent.write(body[:len(body) // 2])
        if not wait_at('body'):
            return False
        sent.write(body[len(body) // 2:])
        return True
