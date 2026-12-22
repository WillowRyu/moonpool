"""Remote image fixture for T38 part 3: three loopback listeners with receipts, and a proxy.

`main` and `port` speak HTTPS with a certificate for `localhost` and
`127.0.0.1`, issued by a local CA that only the loader app trusts; `plain`
speaks HTTP. `port` also asks each client for a certificate and prefers HTTP/2,
which it cannot speak, to a client that offers it. Every request is recorded
before it is answered, whatever its path, so a refused target is shown by the
absence of a receipt. `socks` is a SOCKS5 proxy that only records the password
it is given. run_t38.py starts the fixture and reaches it from the owned
emulator with `adb reverse`.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import base64
import select
import socketserver
import ssl
import struct
import subprocess
import threading
import time
import zlib

ROOT = Path(__file__).resolve().parent
TLS = ROOT / 'local-results/t38-tls'
CERTIFICATE_DAYS = 30
LIMIT = 10 * 1024 * 1024
SLOW_SECONDS = 3
HELD_SECONDS = 20
CRAWL_SECONDS = 8
DRIP_SECONDS = 45
# An idle connection is closed sooner than common servers do, which is part of a case.
IDLE_SECONDS = 3
CLIENT_NAME = 'Moonpool T38 Host Client'
# The request headers whose values are recorded too.
VALUES = ['accept', 'accept-encoding', 'user-agent']

GIF = base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7')


def png(width, height):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    rows = b''.join(b'\0' + b'\x20\x60\xa0' * width for _ in range(height))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


PNG = png(2, 3)
# Valid both as a document, whose script element runs, and as a classic script.
PAYLOAD = (ROOT / 'loader-app/src/main/assets/moonpool-apps/com.example.images.a/payload.js').read_bytes()

COOKIE = {'Set-Cookie': 't38-image=1; Secure; Path=/; Max-Age=600'}
BODIES = {
    '/static/direct': ('image/gif', GIF, COOKIE),
    '/static/typed': ('Image/PNG; charset=binary', PNG, {}),
    '/static/final': ('image/gif', GIF, COOKIE),
    '/static/final-alias': ('image/gif', GIF, {}),
    '/static/b': ('image/png', PNG, {}),
    '/static/certificate': ('image/gif', GIF, {}),
    '/type/html': ('text/html', PAYLOAD, {}),
    '/type/svg': ('image/svg+xml', b'<svg xmlns="http://www.w3.org/2000/svg"/>', {}),
    '/type/other-image': ('image/png', PNG, {}),
    '/body/disguised': ('image/png', PAYLOAD, {}),
    '/body/limit': ('image/gif', GIF + bytes(LIMIT - len(GIF)), {}),
    '/body/over-limit': ('image/gif', GIF + bytes(LIMIT + 1 - len(GIF)), {}),
    '/slow': ('image/gif', GIF, {}),
}
# Location templates: {main}, {alias}, {port} and {plain} are origins, {q} the request's query.
REDIRECTS = {
    '/hop/301': (301, '/static/final?{q}'),
    '/hop/302': (302, '/static/final?{q}'),
    '/hop/303': (303, '{main}/static/final?{q}'),
    '/hop/307': (307, '/static/final?{q}'),
    '/hop/308': (308, '/static/final?{q}'),
    '/hop/alias': (302, '{alias}/static/final-alias?{q}'),
    '/hop/dots': (302, '/static/x/../final?{q}'),
    '/hop/query': (302, '/static/final?{q}&signature=1#part'),
    '/hop/two': (302, '/hop/two-b?{q}'),
    '/hop/two-b': (302, '/denied?{q}'),
    '/hop/path': (302, '/denied?{q}'),
    '/hop/host': (302, '{alias}/static/final?{q}'),
    '/hop/port': (302, '{port}/static/final?{q}'),
    '/hop/scheme': (302, '{plain}/static/final?{q}'),
    '/hop/downgrade': (302, 'http://localhost:{main_port}/static/final?{q}'),
    '/hop/encoded': (302, '/static/%66inal?{q}'),
    '/hop/user': (302, 'https://user:secret@localhost:{main_port}/static/final?{q}'),
    '/hop/data': (302, 'data:image/gif;base64,R0lGODlhAQABAAAAACw='),
    '/hop/invalid': (302, 'https://[invalid/static/final'),
    '/hop/long': (302, '/static/final?{q}&pad=' + 'x' * 9000),
    '/hop/none': (302, None),
    '/hop/loop': (302, '/hop/loop?{q}'),
    '/hop/crawl': (302, '/hop/crawl?{q}'),
}


def certificates():
    """Creates the CA, server and client certificates unless ones valid for another day exist."""
    current = (TLS / 'server.pem').exists() and (TLS / 'client.der').exists() and subprocess.run(
        ['openssl', 'x509', '-checkend', '86400', '-noout', '-in', str(TLS / 'server.pem')],
        capture_output=True, check=False).returncode == 0
    if current:
        return TLS
    TLS.mkdir(parents=True, exist_ok=True)

    def openssl(*args):
        subprocess.run(['openssl', *args], cwd=TLS, check=True, capture_output=True)

    days = str(CERTIFICATE_DAYS)
    openssl('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', 'ca.key', '-out', 'ca.pem', '-days', days,
            '-subj', '/CN=Moonpool T38 Fixture CA', '-addext', 'basicConstraints=critical,CA:TRUE',
            '-addext', 'keyUsage=critical,keyCertSign,cRLSign')
    for name, subject, extensions in [
        ('server', 'localhost', 'subjectAltName=DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\n'),
        ('client', CLIENT_NAME, 'extendedKeyUsage=clientAuth\n'),
    ]:
        openssl('req', '-newkey', 'rsa:2048', '-nodes', '-keyout', f'{name}.key', '-out', f'{name}.csr',
                '-subj', f'/CN={subject}')
        (TLS / f'{name}.ext').write_text('basicConstraints=critical,CA:FALSE\n'
                                         'keyUsage=critical,digitalSignature,keyEncipherment\n' + extensions)
        openssl('x509', '-req', '-in', f'{name}.csr', '-CA', 'ca.pem', '-CAkey', 'ca.key', '-CAcreateserial',
                '-out', f'{name}.pem', '-days', days, '-extfile', f'{name}.ext')
    # The key in the form Android's KeyFactory reads.
    openssl('pkcs8', '-topk8', '-nocrypt', '-in', 'client.key', '-outform', 'DER', '-out', 'client.der')
    for name in ['ca.key', 'server.key', 'client.key', 'client.der']:
        (TLS / name).chmod(0o600)
    return TLS


class Fixture:
    """The running listeners. `ports` maps each listener to its port; `receipts` lists every request.

    `socks` lists the credentials each connection to the proxy gave, or None.
    """

    def __init__(self):
        self.receipts = []
        self.socks = []
        self.connections = {'main': 0, 'port': 0, 'plain': 0}
        self.lock = threading.Lock()
        tls = certificates()
        self.servers = {name: self._listen(name, None if name == 'plain' else tls) for name in self.connections}
        self.servers['socks'] = self._proxy()
        self.ports = {name: server.server_address[1] for name, server in self.servers.items()}

    def _listen(self, listener, tls):
        fixture = self

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def process_request(self, request, client_address):
                with fixture.lock:
                    fixture.connections[listener] += 1
                super().process_request(request, client_address)

            def handle_error(self, request, client_address):
                pass  # A client that hangs up mid-answer is part of several cases.

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *_):
                pass

            def handle_one_request(self):
                self.connection.settimeout(IDLE_SECONDS)
                super().handle_one_request()

            def do_GET(self):
                fixture.answer(self, listener)

            do_HEAD = do_POST = do_PUT = do_DELETE = do_OPTIONS = do_GET

        server = Server(('127.0.0.1', 0), Handler)
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(tls / 'server.pem', tls / 'server.key')
            if listener == 'port':
                context.load_verify_locations(tls / 'ca.pem')
                context.verify_mode = ssl.CERT_OPTIONAL
                context.set_alpn_protocols(['h2', 'http/1.1'])
            server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    def _proxy(self):
        """A SOCKS5 proxy that asks every client for a password and then turns it away."""
        fixture = self

        class Handler(socketserver.StreamRequestHandler):
            timeout = IDLE_SECONDS

            def handle(self):
                credentials = None
                try:
                    _, methods = self.rfile.read(2)
                    self.rfile.read(methods)
                    self.wfile.write(b'\x05\x02')
                    _, size = self.rfile.read(2)
                    name = self.rfile.read(size)
                    credentials = (name + b':' + self.rfile.read(self.rfile.read(1)[0])).decode()
                    self.wfile.write(b'\x01\x01')
                except (OSError, ValueError, IndexError):
                    pass  # The client hung up.
                with fixture.lock:
                    fixture.socks.append(credentials)

        server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    def close(self):
        for server in self.servers.values():
            server.shutdown()
            server.server_close()

    def answer(self, request, listener):
        request.connection.settimeout(None)
        url = urlsplit(request.path)
        query = parse_qs(url.query)
        certificate = request.connection.getpeercert() if listener == 'port' else None
        receipt = {
            'listener': listener, 'host': request.headers.get('Host', '').split(':')[0], 'method': request.command,
            'path': url.path, 'query': url.query,
            'stage': query.get('stage', [''])[0], 'case': query.get('case', [''])[0],
            'headers': sorted({name.lower() for name in request.headers}),
            'values': {name: request.headers.get(name) for name in VALUES},
            'clientCertificate': dict(pair for name in certificate['subject'] for pair in name).get('commonName')
            if certificate else None,
            'protocol': request.connection.selected_alpn_protocol() if listener == 'port' else None,
            'cookie': request.headers.get('Cookie'), 'authorization': request.headers.get('Authorization'),
        }
        with self.lock:
            self.receipts.append(receipt)
        path = url.path
        if path in REDIRECTS:
            if path == '/hop/crawl':
                time.sleep(CRAWL_SECONDS)
            status, location = REDIRECTS[path]
            headers = {'Set-Cookie': 't38-hop=1; Secure; Path=/; Max-Age=600'}
            if location is not None:
                headers['Location'] = location.format(
                    q=url.query, main=f"https://localhost:{self.ports['main']}",
                    alias=f"https://127.0.0.1:{self.ports['main']}", port=f"https://localhost:{self.ports['port']}",
                    plain=f"http://localhost:{self.ports['plain']}", main_port=self.ports['main'])
            self.send(request, status, 'text/plain', b'', headers)
        elif path in ('/held', '/held/body', '/drip'):
            self.hold(request, receipt)
        elif path in BODIES:
            if path == '/slow':
                time.sleep(SLOW_SECONDS)
            kind, body, headers = BODIES[path]
            self.send(request, 200, kind, body, headers)
        elif path == '/body/over-limit-chunked':
            request.send_response(200)
            request.send_header('Content-Type', 'image/gif')
            request.send_header('Transfer-Encoding', 'chunked')
            request.end_headers()
            block = bytes(64 * 1024)
            for data in [GIF] + [block] * (LIMIT // len(block) + 1):
                request.wfile.write(f'{len(data):x}\r\n'.encode() + data + b'\r\n')
            request.wfile.write(b'0\r\n\r\n')
        elif path == '/body/cut':
            request.send_response(200)
            request.send_header('Content-Type', 'image/gif')
            request.send_header('Content-Length', str(len(GIF)))
            request.end_headers()
            request.wfile.write(GIF[:20])
            request.close_connection = True
        elif path == '/type/none':
            self.send(request, 200, None, GIF, {})
        elif path == '/status/401':
            self.send(request, 401, 'image/gif', GIF, {'WWW-Authenticate': 'Basic realm="t38"'})
        elif path in ('/status/204', '/status/404', '/status/408', '/status/500', '/status/503'):
            self.send(request, int(path[-3:]), 'image/gif', b'' if path.endswith('204') else GIF, {'Retry-After': '0'})
        elif path == '/control':
            # Challenges once, so a client with ambient credentials shows them on the second request.
            if receipt['authorization'] is None:
                self.send(request, 401, 'text/plain', b'', {'WWW-Authenticate': 'Basic realm="t38"'})
            else:
                self.send(request, 200, 'text/plain', b'control', {})
        elif path == '/cookie/partitioned':
            # The empty icon keeps WebView from asking for /favicon.ico.
            page = (b"<!doctype html><link rel=icon href=data:,><script>"
                    b"fetch('/cookie/echo?stage=partitioned&case=echo').then((r) => r.text()).then((echo) => {"
                    b"window.__t38 = { done: true, result: { echo, script: document.cookie } }; });</script>")
            self.send(request, 200, 'text/html', page, {
                'Set-Cookie': 't38-partitioned=1; Secure; HttpOnly; SameSite=None; Partitioned; Path=/; Max-Age=86400'})
        elif path == '/cookie/echo':
            self.send(request, 200, 'text/plain', (receipt['cookie'] or '').encode(), {})
        else:
            self.send(request, 200, 'image/gif', GIF, {})  # A refused target would load if it were requested.

    def hold(self, request, receipt):
        """Keeps the client waiting: for headers, for the rest of a body, or for a byte each second."""
        started = time.monotonic()
        if receipt['path'] != '/held':
            request.send_response(200)
            request.send_header('Content-Type', 'image/gif')
            request.send_header('Content-Length', '1000')
            request.end_headers()
            request.wfile.write(GIF[:10])
        if receipt['path'] == '/drip':
            closed = False
            while not closed and time.monotonic() - started < DRIP_SECONDS:
                closed = self.wait_closed(request.connection, 1)
                if not closed:
                    request.wfile.write(b'\0')
        else:
            closed = self.wait_closed(request.connection, HELD_SECONDS)
        receipt['closedEarly'] = closed
        receipt['heldMs'] = round((time.monotonic() - started) * 1000)
        request.close_connection = True
        if not closed and receipt['path'] == '/held':
            self.send(request, 200, 'image/gif', GIF, {})

    @staticmethod
    def send(request, status, kind, body, headers):
        request.send_response(status)
        if kind is not None:
            request.send_header('Content-Type', kind)
        if status != 204:
            request.send_header('Content-Length', str(len(body)))
        request.send_header('X-Upstream', 'fixture')
        request.send_header('Cache-Control', 'public, max-age=3600')
        for name, value in headers.items():
            request.send_header(name, value)
        request.end_headers()
        if request.command != 'HEAD':
            request.wfile.write(body)

    @staticmethod
    def wait_closed(connection, seconds):
        """Whether the client closed its connection within [seconds]."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            readable, _, _ = select.select([connection], [], [], 0.1)
            if readable:
                try:
                    if connection.recv(1) == b'':
                        return True
                except OSError:
                    return True
        return False
