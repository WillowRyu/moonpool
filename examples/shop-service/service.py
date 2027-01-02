"""The shop's own service, for the example host apps. It needs Python 3.9 and the `openssl` command, and nothing else.

    python3 examples/shop-service/service.py

It answers on https://localhost:47443, to this machine only. The first start makes an authority of its own in `local/`,
next to this file. The example apps trust that one for `localhost` and for nothing else, so start the service once
before you build them. An Android device reaches it after `adb reverse tcp:47443 tcp:47443`.

Two kinds of callers ask it. The host app signs in and then sends its login with each request. The mini app has no login
and knows nothing about one: all that the service gets from it is the cookie that the service has set itself.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import hashlib
import hmac
import json
import secrets
import ssl
import subprocess

HERE = Path(__file__).resolve().parent
LOCAL = HERE / 'local'
PORT = 47443

USERS = {
    'mina': {'id': 'u-1001', 'name': 'Mina', 'email': 'mina@corner.example', 'points': 120},
    'ben': {'id': 'u-1002', 'name': 'Ben', 'email': 'ben@corner.example', 'points': 35},
}
OFFERS = [{'name': 'Tomatoes', 'cents': 149}, {'name': 'Courgettes', 'cents': 99}, {'name': 'Peppers', 'cents': 229}]


def prepare(local=LOCAL):
    """Makes what must not be in the repository: the keys, and the secret behind the logins. Keeps what is there."""
    if (local / 'secret').exists():
        return local
    (local / 'res/raw').mkdir(parents=True, exist_ok=True)
    (local / 'server.ext').write_text('subjectAltName=DNS:localhost\nextendedKeyUsage=serverAuth\n')

    def openssl(*arguments):
        subprocess.run(['openssl', *arguments], check=True, capture_output=True, cwd=local)
    openssl('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', 'ca.key', '-out', 'res/raw/shop_ca.pem',
            '-days', '365', '-subj', '/CN=Corner example', '-addext', 'basicConstraints=critical,CA:TRUE')
    openssl('req', '-newkey', 'rsa:2048', '-nodes', '-keyout', 'server.key', '-out', 'server.csr', '-subj', '/CN=localhost')
    openssl('x509', '-req', '-in', 'server.csr', '-CA', 'res/raw/shop_ca.pem', '-CAkey', 'ca.key', '-set_serial', '1',
            '-days', '365', '-extfile', 'server.ext', '-out', 'server.pem')
    (local / 'secret').write_text(secrets.token_hex(32))
    return local


class Shop(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port=PORT, local=LOCAL):
        self.secret = (prepare(local) / 'secret').read_bytes()
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(local / 'server.pem', local / 'server.key')
        # Every request as it came, for whoever wants to know what the service learns.
        self.requests = []
        super().__init__(('127.0.0.1', port), Request)

    def login(self, user):
        return hmac.new(self.secret, user.encode(), hashlib.sha256).hexdigest()

    def finish_request(self, request, client_address):
        """Here and not in `accept`, so that nobody has to wait for a slow handshake of somebody else."""
        with self.tls.wrap_socket(request, server_side=True) as secure:
            super().finish_request(secure, client_address)

    def handle_error(self, request, client_address):
        """A phone closes connections as it likes."""


class Request(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    timeout = 30

    def do_GET(self):
        self.record()
        if self.path == '/me':
            user = next((name for name in USERS if self.headers['Authorization'] == f'Bearer {self.server.login(name)}'), None)
            self.answer(200, {'points': USERS[user]['points']}) if user else self.answer(401, {})
        elif self.path == '/offers':
            known = 'visitor=' in self.headers.get('Cookie', '')
            year = f'visitor={secrets.token_hex(8)}; Max-Age=31536000; Path=/; Secure; HttpOnly'
            self.answer(200, {'offers': OFFERS}, {} if known else {'Set-Cookie': year})
        elif self.path == '/images/today.png':
            self.answer(200, (HERE / 'today.png').read_bytes())
        else:
            self.answer(404, {})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        self.record()
        # No password: this is an example, and nobody else can reach the service.
        user = USERS.get(body.decode()) if self.path == '/login' else None
        if user is None:
            self.answer(404, {})
        else:
            shown = {key: user[key] for key in ['id', 'name', 'email']}
            self.answer(200, shown | {'token': self.server.login(body.decode())})

    def record(self):
        self.server.requests.append({'path': self.path, 'headers': {name.lower(): value for name, value in self.headers.items()}})

    def answer(self, status, body, headers={}):
        kind = 'image/png' if isinstance(body, bytes) else 'application/json'
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for name, value in {'Content-Type': kind, 'Content-Length': str(len(body)), 'Cache-Control': 'no-store', **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, form, *values):
        """Says nothing: a log of a service must not hold the logins of its users."""


if __name__ == '__main__':
    print(f'The shop answers on https://localhost:{PORT}. Ctrl+C ends it.')
    try:
        Shop().serve_forever()
    except KeyboardInterrupt:
        pass
