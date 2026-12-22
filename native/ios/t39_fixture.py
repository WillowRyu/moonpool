"""Loopback HTTP servers that record what the T39 pages actually send.

Android can intercept every request of a WebView. WKWebView hands only the
registered scheme to the app, so what a page sent to the network has to be
observed where it arrives. Two servers keep the guarded page apart from its
control: a connection carries no page name until it carries a request.
"""
import http.server
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IMAGE = (ROOT / 'LoaderApp/Fixtures/moonpool-apps/com.example.loader.a/control.png').read_bytes()


class _Handler(http.server.BaseHTTPRequestHandler):
    def _answer(self):
        self.rfile.read(int(self.headers.get('Content-Length') or 0))
        self.server.receipts.append({'method': self.command, 'path': self.path})
        image = self.path.startswith('/control.png')
        body = IMAGE if image else b'<!doctype html><title>received</title>'
        self.send_response(200)
        self.send_header('Content-Type', 'image/png' if image else 'text/html')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_HEAD = do_POST = do_OPTIONS = _answer

    def log_message(self, *_):
        pass


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(('127.0.0.1', 0), _Handler)
        self.receipts = []
        self.connections = 0
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def process_request(self, request, client_address):
        self.connections += 1
        super().process_request(request, client_address)

    def handle_error(self, request, client_address):
        """A page may drop a connection at any time; its receipts are already recorded."""

    @property
    def origin(self):
        return f'http://localhost:{self.server_port}'

    def report(self):
        return {'origin': self.origin, 'connections': self.connections, 'receipts': self.receipts}


class Fixture:
    def __init__(self):
        self.guarded, self.control = _Server(), _Server()

    def report(self):
        return {'guarded': self.guarded.report(), 'control': self.control.report()}

    def close(self):
        for server in (self.guarded, self.control):
            server.shutdown()
            server.server_close()
