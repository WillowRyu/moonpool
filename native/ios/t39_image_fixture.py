"""The remote image fixture of T39 part 3: the servers of T38 and what only iOS needs.

`URLSession` reacts in its own way to some answers and servers. Those are added here,
with an HTTP proxy that asks for a password and two UDP ports: `quic`, to which an
image advertises HTTP/3, and `quic_control`, to which the host's own request does.

The HTTPS servers are `stranger`, whose certificate nobody issued, `misnamed`, whose
certificate is for another host, `incomplete` and, for the host, `incomplete_control`,
whose certificate names a URL for its missing issuer, `old`, which speaks only TLS
1.1, and `goodbye`, which speaks TLS 1.2 and ends each connection properly.
run_t39.py starts the fixture. The simulator reaches it on loopback.
"""
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit
import gzip
import socket
import socketserver
import ssl
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'android'))
import t38_fixture  # noqa: E402
from t38_fixture import GIF  # noqa: E402

t38_fixture.TLS = ROOT / 'local-results/t39-tls'
IDENTITY = t38_fixture.TLS / 'client.p12'
# Protects a throwaway key that the T38 fixture generates.
IDENTITY_PASSWORD = 't39-fixture'
# `URLSession` hands over a response only after 512 bytes of a GIF.
LATE = GIF + bytes(600)
BOMB = gzip.compress(bytes(64 << 20))
# More than one of Apple's two loaders survives.
FIELDS = 66_000
# The other one needs longer for a body in this many than an image may take.
CHUNKS = 200_000
LANE_SECONDS = 1
# A page opens 16 connections at once. Without this the system ends all but five that wait.
BACKLOG = 64


def head(status, *headers):
    return '\r\n'.join([f'HTTP/1.1 {status} Fixture', *headers, '', '']).encode('latin-1')


def image(*headers, body=GIF):
    return head(200, 'Content-Type: image/gif', f'Content-Length: {len(body)}', *headers) + body


def challenge(scheme):
    return head(401, f'WWW-Authenticate: {scheme}', 'Content-Type: image/gif', f'Content-Length: {len(GIF)}') + GIF


# The whole answer to each path that only iOS needs. The connection is closed after it.
ANSWERS = {
    '/drop': b'',
    '/goodbye': b'',
    '/auth/negotiate': challenge('Negotiate'),
    '/auth/ntlm': challenge('NTLM'),
    '/auth/bearer': challenge('Bearer realm="t39"'),
    '/type/twice': head(200, 'Content-Type: image/gif', 'Content-Type: text/html', f'Content-Length: {len(GIF)}') + GIF,
    '/type/twice-parameter': head(200, 'Content-Type: image/gif; x=1', 'Content-Type: text/html', f'Content-Length: {len(GIF)}') + GIF,
    '/type/other-space': head(200, 'Content-Type: image/gif\xa0', f'Content-Length: {len(GIF)}') + GIF,
    '/status/206': head(206, 'Content-Type: image/gif', 'Content-Range: bytes 0-41/42', f'Content-Length: {len(GIF)}') + GIF,
    '/body/cut-late': head(200, 'Content-Type: image/gif', 'Content-Length: 1000') + LATE,
    '/body/cut-chunk': head(200, 'Content-Type: image/gif', 'Transfer-Encoding: chunked') + b'1000\r\n' + LATE,
    '/body/gzip': image('Content-Encoding: gzip', body=gzip.compress(GIF)),
    '/body/bomb': image('Content-Encoding: gzip', body=BOMB),
    '/headers': head(200, 'Content-Type: image/gif', f'Content-Length: {len(GIF)}', *['X:1'] * FIELDS) + GIF,
}
# The start of each answer after which the server only waits.
HELD = {
    '/held/status': head(404, 'Content-Type: text/plain', 'Content-Length: 1000') + LATE,
    '/held/type': head(200, 'Content-Type: text/plain', 'Content-Length: 1000') + LATE,
    '/held/redirect': head(302, 'Location: /static/final?{q}', 'Content-Type: text/plain', 'Content-Length: 1000') + LATE,
    '/held/late': head(200, 'Content-Type: image/gif', 'Content-Length: 1000') + LATE,
    '/drip/late': head(200, 'Content-Type: image/gif', 'Content-Length: 1000') + LATE,
    '/body/endless': head(200, 'Content-Type: image/gif', 'Connection: close') + LATE + bytes(t38_fixture.LIMIT),
    '/body/chunks': head(200, 'Content-Type: image/gif', 'Transfer-Encoding: chunked') + b'%x\r\n%b\r\n' % (len(LATE), LATE)
                    + b'1\r\n\0\r\n' * CHUNKS,
}
# What follows each second after the start of two of them.
DRIPS = {'/drip/late': b'\0', '/body/chunks': b'1\r\n\0\r\n'}
# As in T38, with {limit} for a query that makes the whole address 8 KiB long.
REDIRECTS = {
    '/hop/absolute-dots': (302, '{main}/static/x/../final?{q}'),
    '/hop/upper': (302, 'HTTPS://LOCALHOST:{main_port}/static/final?{q}'),
    '/hop/8k': (302, '/static/final?{q}&pad={limit}'),
    '/hop/8k-and-1': (302, '/static/final?{q}&pad={limit}x'),
    '/hop/empty': (302, ''),
    '/hop/empty-user': (302, 'https://@localhost:{main_port}/static/final?{q}'),
    '/hop/300': (300, '/static/final?{q}'),
    '/hop/to-alias': (302, '{alias}/hop/relative?{q}'),
    '/hop/relative': (302, '../static/final-alias?{q}'),
    '/hop/no-path': (302, '{main}?{q}'),
    '/hop/case': (302, '/static/FINAL?{q}'),
    '/hop/slash': (302, '/static/final/?{q}'),
    '/hop/double-slash': (302, '/static//final?{q}'),
    '/hop/host-suffix': (302, 'https://images.localhost:{main_port}/static/final?{q}'),
    '/hop/host-prefix': (302, 'https://localhost.invalid:{main_port}/static/final?{q}'),
    '/hop/no-port': (302, 'https://localhost/static/final?{q}'),
    '/hop/bare': (302, '/static/plain'),
    '/hop/far-1': (302, '/hop/far-2?{q}'),
    '/hop/far-2': (302, '/hop/far-3?{q}'),
    '/hop/far-3': (302, '/hop/far-4?{q}'),
    '/hop/far-4': (302, '/denied?{q}'),
}


def certificates():
    """The certificates of T38 in a folder of their own, and the client's as the file iOS imports."""
    tls = t38_fixture.certificates()
    if not IDENTITY.exists() or IDENTITY.stat().st_mtime < (tls / 'client.pem').stat().st_mtime:
        subprocess.run(['openssl', 'pkcs12', '-export', '-inkey', 'client.key', '-in', 'client.pem', '-out', IDENTITY.name,
                        '-passout', f'pass:{IDENTITY_PASSWORD}'], cwd=tls, check=True, capture_output=True)
        IDENTITY.chmod(0o600)
    return tls


def issue(folder, name, subject, extensions, issuer=None):
    """`folder` with a new key and its certificate, signed by the key of `issuer` or by itself."""
    def openssl(*args):
        subprocess.run(['openssl', *args], cwd=folder, check=True, capture_output=True)

    folder.mkdir(exist_ok=True)
    (folder / f'{name}.ext').write_text(extensions)
    openssl('req', '-newkey', 'rsa:2048', '-nodes', '-keyout', f'{name}.key', '-out', f'{name}.csr', '-subj', f'/CN={subject}')
    signer = ['-CA', f'{issuer}.pem', '-CAkey', f'{issuer}.key'] if issuer else ['-signkey', f'{name}.key']
    openssl('x509', '-req', '-in', f'{name}.csr', *signer, '-set_serial', str(time.time_ns()), '-days', '2',
            '-extfile', f'{name}.ext', '-out', f'{name}.pem')
    return folder


def server_certificate(folder, issuer=None, host='localhost', more=''):
    return issue(folder, 'server', host, f'subjectAltName=DNS:{host}\nextendedKeyUsage=serverAuth\n{more}', issuer)


def incomplete_certificate(folder, url):
    """The issuer is new each time, because the system keeps one that it has found. It is served at `url`."""
    issue(folder, 'issuer', f'{folder.name} {time.time_ns()}', 'basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign\n', '../ca')
    return server_certificate(folder, 'issuer', more=f'authorityInfoAccess=caIssuers;URI:{url}\n')


class ImageFixture(t38_fixture.Fixture):
    """`proxy` lists the target and the password of each request to the HTTP proxy, `packets` counts those to
    each UDP port, `advertised` lists each answer that names one with the counts until then, and `most_at_once`
    is how many `/lane` images were held at the same time. `kept` lists the requests of each connection that the
    client used again or left open for a second after an answer, `longest_open` is how long it left any other one
    open, and `issuers` lists the missing certificates that were asked for. `guest_languages` counts the requests
    with the language that a page asks for."""

    def __init__(self):
        tls = certificates()
        self.open, self.kept, self.longest_open, self.issuers = {}, [], 0, []
        super().__init__()
        self.servers['issuers'] = self._issuers(tls)
        issuers = f"http://localhost:{self.servers['issuers'].server_address[1]}"
        for name, folder in [
            ('stranger', server_certificate(tls / 'stranger')),
            ('misnamed', server_certificate(tls / 'misnamed', '../ca', host='elsewhere.invalid')),
            *((name, incomplete_certificate(tls / name, f'{issuers}/{name}')) for name in ['incomplete', 'incomplete_control']),
            ('old', tls), ('goodbye', tls),
        ]:
            self.connections[name] = 0
            self.servers[name] = self._listen(name, folder)
            self.ports[name] = self.servers[name].server_address[1]
        old = self.servers['old'].socket.context
        old.set_ciphers('ALL:@SECLEVEL=0')
        old.minimum_version = old.maximum_version = ssl.TLSVersion.TLSv1_1
        self.servers['goodbye'].socket.context.maximum_version = ssl.TLSVersion.TLSv1_2
        # URLSession would take up the HTTP/2 that this listener offers and cannot speak.
        self.servers['port'].socket.context.set_alpn_protocols(['http/1.1'])
        self.proxy = []
        self.servers['proxy'] = self._http_proxy()
        self.ports['proxy'] = self.servers['proxy'].server_address[1]
        for server in self.servers.values():
            server.socket.listen(BACKLOG)
        self.packets = {'quic': 0, 'quic_control': 0}
        self.advertised = []
        self.sockets = [udp for name in self.packets for udp in self._count_packets(name)]
        self.at_once = self.most_at_once = self.guest_languages = 0

    def _listen(self, listener, tls):
        server = super()._listen(listener, tls)
        serve = server.finish_request

        def finish_request(connection, address):
            try:
                serve(connection, address)
                if listener == 'goodbye':
                    connection.unwrap()
            finally:
                with self.lock:
                    now = time.monotonic()
                    paths, answered = self.open.pop(address, ([], now))
                    if len(paths) > 1 or now - answered > 1:
                        self.kept.append(paths)
                    else:
                        self.longest_open = max(self.longest_open, now - answered)

        server.finish_request = finish_request
        return server

    def answer(self, request, listener):
        try:
            super().answer(request, listener)
        finally:
            with self.lock:
                self.guest_languages += request.headers.get('accept-language') == 'guest'
                paths, _ = self.open.get(request.client_address, ([], 0))
                self.open[request.client_address] = [*paths, request.path], time.monotonic()

    def _http_proxy(self):
        fixture = self

        class Handler(socketserver.StreamRequestHandler):
            timeout = t38_fixture.IDLE_SECONDS

            def handle(self):
                try:
                    lines = iter(lambda: self.rfile.readline().decode().strip(), '')
                    target = next(lines).split(' ')[1]
                    given = dict(line.lower().split(': ', 1) for line in lines).get('proxy-authorization')
                except (OSError, StopIteration, IndexError):
                    return  # The client hung up.
                with fixture.lock:
                    fixture.proxy.append([target, given])
                self.wfile.write(head(407, 'Proxy-Authenticate: Basic realm="t39"', 'Content-Length: 0', 'Connection: close'))

        return self._serve(Handler)

    def _issuers(self, tls):
        """Serves the certificates that are missing in the chains of two servers."""
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                with fixture.lock:
                    fixture.issuers.append(self.path)
                certificate = ssl.PEM_cert_to_DER_cert((tls / self.path[1:] / 'issuer.pem').read_text())
                self.wfile.write(head(200, f'Content-Length: {len(certificate)}', 'Connection: close') + certificate)

            def log_message(self, *args):
                pass

        return self._serve(Handler)

    @staticmethod
    def _serve(handler):
        server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    def _count_packets(self, name):
        """Listens at one port of both loopback addresses. `localhost` means either, and HTTP/3 tries `::1` first."""
        four, six = (socket.socket(family, socket.SOCK_DGRAM) for family in [socket.AF_INET, socket.AF_INET6])
        four.bind(('127.0.0.1', 0))
        self.ports[name] = four.getsockname()[1]
        six.bind(('::1', self.ports[name]))

        def count(udp):
            while True:
                try:
                    udp.recvfrom(65536)
                except OSError:
                    return  # The fixture was closed.
                with self.lock:
                    self.packets[name] += 1

        for udp in [four, six]:
            threading.Thread(target=count, args=[udp], daemon=True).start()
        return four, six

    def close(self):
        super().close()
        for udp in self.sockets:
            udp.close()

    def send(self, request, status, kind, body, headers):
        """Called by T38's fixture, which has recorded the request and knows no answer of its own to it."""
        url = urlsplit(request.path)
        answer = ANSWERS.get(url.path)
        if url.path in ('/alt-svc', '/alt-svc/control'):
            with self.lock:
                self.advertised.append([url.path, dict(self.packets)])
            port = self.ports['quic_control' if url.path.endswith('control') else 'quic']
            answer = image(f'Alt-Svc: h3=":{port}"; ma=3600')
        elif url.path == '/lane':
            answer = self.hold_lane()
        elif url.path in HELD:
            return self.hold_late(request, url)
        elif url.path in REDIRECTS:
            status, location = REDIRECTS[url.path]
            pad = 8192 - len(f'/static/final?{url.query}&pad=')
            location = location.format(q=url.query, limit='x' * pad, main_port=self.ports['main'],
                                       main=f"https://localhost:{self.ports['main']}",
                                       alias=f"https://127.0.0.1:{self.ports['main']}")
            return super().send(request, status, 'text/plain', b'', {'Location': location})
        if answer is None:
            return super().send(request, status, kind, body, headers)
        request.close_connection = True
        request.wfile.write(answer)
        if url.path == '/drop':
            request.connection.shutdown(socket.SHUT_RDWR)
        return None

    def hold_lane(self):
        with self.lock:
            self.at_once += 1
            self.most_at_once = max(self.most_at_once, self.at_once)
        time.sleep(LANE_SECONDS)
        with self.lock:
            self.at_once -= 1
        return image()

    def hold_late(self, request, url):
        """As T38's `/held/body` and `/drip`, but enough of the body arrives for a response, or too much."""
        started = time.monotonic()
        request.close_connection = True
        closed = False
        try:
            request.wfile.write(HELD[url.path].replace(b'{q}', url.query.encode()))
            if url.path in DRIPS:
                while not closed and time.monotonic() - started < t38_fixture.DRIP_SECONDS:
                    closed = self.wait_closed(request.connection, 1)
                    if not closed:
                        request.wfile.write(DRIPS[url.path])
            else:
                closed = self.wait_closed(request.connection, t38_fixture.HELD_SECONDS)
        except OSError:
            closed = True  # The client hung up while the server sent.
        with self.lock:
            receipt = next(r for r in self.receipts if (r['path'], r['query']) == (url.path, url.query) and 'heldMs' not in r)
            receipt |= {'closedEarly': closed, 'heldMs': round((time.monotonic() - started) * 1000)}

    def report(self):
        with self.lock:
            return {'ports': self.ports, 'connections': self.connections, 'receipts': self.receipts, 'socks': self.socks,
                    'proxy': self.proxy, 'packets': self.packets, 'advertised': self.advertised, 'kept': self.kept,
                    'longestOpenMs': round(self.longest_open * 1000), 'issuers': self.issuers,
                    'guestLanguages': self.guest_languages, 'mostAtOnce': self.most_at_once}
