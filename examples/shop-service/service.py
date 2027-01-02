"""The shop's own service, for the example host apps. It needs Python 3.9 and the `openssl` command, and nothing else.

    python3 examples/shop-service/service.py

It answers to this machine only, and has two origins:

    https://localhost:47443    for the shop's own app, which signs in there and then sends its login with each request
    https://localhost:47444    for everybody: what is cheap today, and a picture

They are apart because of the mini app. A host app registers an origin and not a path, so the page may ask it for anything.
At the first one the page would only have to ask for `/login`. The second one has nothing that needs a login, and all that it
ever gets from a mini app is the cookie that it has set itself.

The first start makes an authority of its own in `local/`, next to this file. The example apps trust that one for `localhost`
and for nothing else, so start the service once before you build them. An Android device reaches the service after
`adb reverse tcp:47443 tcp:47443` and `adb reverse tcp:47444 tcp:47444`.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
import hashlib
import hmac
import json
import secrets
import ssl
import subprocess

HERE = Path(__file__).resolve().parent
LOCAL = HERE / 'local'
APP_PORT, PUBLIC_PORT = 47443, 47444

USERS = {
    'mina': {'id': 'u-1001', 'name': 'Mina', 'email': 'mina@corner.example', 'points': 120},
    'ben': {'id': 'u-1002', 'name': 'Ben', 'email': 'ben@corner.example', 'points': 35},
}
OFFERS = [{'name': 'Tomatoes', 'cents': 149}, {'name': 'Courgettes', 'cents': 99}, {'name': 'Peppers', 'cents': 229}]


def prepare(local=LOCAL):
    """Makes what must not be in the repository: the keys, and the secret behind the logins. Keeps what is there."""
    if (local / 'secret').exists():
        return local
    # For nobody else on this computer.
    local.mkdir(0o700, exist_ok=True)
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


class Shop:
    """Both origins, and what they answer."""

    def __init__(self, local=LOCAL):
        self.secret = (prepare(local) / 'secret').read_bytes()
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(local / 'server.pem', local / 'server.key')
        # Every request as it came, for whoever wants to know what the service learns.
        self.requests = []
        self.origins = []

    def begin(self):
        self.origins = [Origin(self, port) for port in (APP_PORT, PUBLIC_PORT)]
        for origin in self.origins:
            Thread(target=origin.serve_forever, daemon=True).start()

    def end(self):
        for origin in self.origins:
            origin.shutdown()
            origin.server_close()

    def login(self, user):
        return hmac.new(self.secret, user.encode(), hashlib.sha256).hexdigest()

    def reply(self, port, asked, headers, body):
        """The status, what to say, and more headers if there are any, for [asked], such as `GET /me`."""
        return self.for_the_app(asked, headers, body) if port == APP_PORT else self.for_everybody(asked, headers)

    def for_the_app(self, asked, headers, body):
        if asked == 'GET /me':
            user = next((name for name in USERS if headers.get('authorization') == f'Bearer {self.login(name)}'), None)
            return (200, {'points': USERS[user]['points']}) if user else (401, {}, {'WWW-Authenticate': 'Bearer'})
        # No password: this is an example, and nobody else can reach the service.
        if asked == 'POST /login' and body in USERS:
            return 200, {key: USERS[body][key] for key in ['id', 'name', 'email']} | {'token': self.login(body)}
        return 404, {}

    def for_everybody(self, asked, headers):
        if asked == 'GET /offers':
            known = 'visitor=' in headers.get('cookie', '')
            year = f'visitor={secrets.token_hex(8)}; Max-Age=31536000; Path=/; Secure; HttpOnly'
            return 200, {'offers': OFFERS}, {} if known else {'Set-Cookie': year}
        if asked == 'GET /images/today.png':
            return 200, (HERE / 'today.png').read_bytes()
        return 404, {}


class Origin(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, shop, port):
        self.shop = shop
        super().__init__(('127.0.0.1', port), Request)

    def finish_request(self, request, client_address):
        """Here and not in `accept`, so that nobody has to wait for a slow handshake of somebody else."""
        with self.shop.tls.wrap_socket(request, server_side=True) as secure:
            super().finish_request(secure, client_address)

    def handle_error(self, request, client_address):
        """A phone closes connections as it likes."""


class Request(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    timeout = 30

    def do_GET(self):
        self.take()

    def do_POST(self):
        self.take()

    def take(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0))).decode(errors='replace')
        headers = {name.lower(): value for name, value in self.headers.items()}
        shop, port = self.server.shop, self.server.server_port
        shop.requests.append({'port': port, 'path': self.path, 'headers': headers})
        self.answer(*shop.reply(port, f'{self.command} {self.path}', headers, body))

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
    Shop().begin()
    print(f'The shop answers its app on https://localhost:{APP_PORT} and everybody on https://localhost:{PUBLIC_PORT}. Ctrl+C ends it.')
    try:
        Event().wait()
    except KeyboardInterrupt:
        pass
