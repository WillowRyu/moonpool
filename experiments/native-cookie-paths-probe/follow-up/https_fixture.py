"""Owned HTTPS receipts for the C09 static-resource and retained-worker checks."""

import base64
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import ssl
import sys
import threading
from urllib.parse import parse_qs, urlencode, urlsplit

ROOT = Path(__file__).resolve().parent
TLS_DIR = ROOT / "local-results/tls"
sys.path.insert(0, str(ROOT.parent))
from server import PIXEL, certificates


def make_server(folder, *, tls=True):
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def parse_request(self):
            if not super().parse_request():
                return False
            # Count parsed headers before method dispatch or body reads, including 501 responses.
            with lock, (folder / "parsed-requests.count").open("ab") as counter:
                counter.write(b".")
            return True

        def log_message(self, *_):
            pass

        def respond(self, status, mime, body=b"", **headers):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            for key, value in headers.items():
                self.send_header(key.replace("_", "-"), value)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def websocket_accept(self):
            key = self.headers.get("Sec-WebSocket-Key", "")
            tokens = [token.strip().lower() for token in self.headers.get("Connection", "").split(",")]
            if (self.headers.get("Upgrade", "").lower() != "websocket" or "upgrade" not in tokens
                    or self.headers.get("Sec-WebSocket-Version") != "13"):
                return None
            try:
                if len(base64.b64decode(key, validate=True)) != 16:
                    return None
            except ValueError:
                return None
            guid = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
            return base64.b64encode(hashlib.sha1((key + guid).encode("ascii")).digest()).decode("ascii")

        def send_socket_marker(self, accept, run):
            self.close_connection = True
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept)
            self.end_headers()
            message = ("socket " + run).encode("ascii")
            # One short, unmasked text frame followed by a normal close (1000).
            self.wfile.write(bytes([0x81, len(message)]) + message + bytes([0x88, 2, 3, 232]))
            self.wfile.flush()
            self.connection.settimeout(2)
            try:
                self.rfile.read1(131)
            except (TimeoutError, ConnectionError):
                pass

        def record(self, receipt):
            with lock, (folder / "receipts.jsonl").open("a") as file:
                file.write(json.dumps(receipt) + "\n")

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            run = query.get("run", [""])[0]
            case = query.get("case", [""])[0]
            tagged = bool(re.fullmatch("[a-z0-9-]+", run) and re.fullmatch("[a-z0-9-]+", case))
            if not tagged:
                self.record({"run": "", "case": "", "path": "/denied" if url.path == "/denied" else "(untagged)",
                             "method": self.command, "tls": isinstance(self.connection, ssl.SSLSocket)})
                self.close_connection = True
                self.respond(400, "text/plain")
                return
            receipt = {
                "run": run, "case": case,
                "path": url.path, "method": self.command,
                "host": self.headers.get("Host", "").split(":")[0],
                "cookie": self.headers.get("Cookie", ""), "authorization": self.headers.get("Authorization"),
                "tls": isinstance(self.connection, ssl.SSLSocket),
            }
            beacon = url.path == "/child-beacon" and case == "beacon" and self.command == "POST"
            socket = url.path == "/child-socket" and case == "socket" and self.command == "GET"
            if beacon:
                expected = ("beacon " + run).encode("ascii")
                self.close_connection = True
                receipt["bodyMatches"] = (self.headers.get("Content-Length") == str(len(expected))
                                          and self.rfile.read(len(expected)) == expected)
            if socket:
                accept = self.websocket_accept()
                receipt["upgradeAccepted"] = accept is not None and len(run) <= 48
            self.record(receipt)
            if beacon:
                self.respond(204 if receipt["bodyMatches"] else 400, "text/plain", Connection="close")
                return
            if socket:
                if receipt["upgradeAccepted"]:
                    self.send_socket_marker(accept, run)
                else:
                    self.respond(400, "text/plain")
                return
            if self.command != "GET":
                self.close_connection = True
                self.respond(405, "text/plain")
                return
            tags = urlencode({"run": run, "case": case})
            redirects = {
                "/static/redirect-approved": "/static/final.gif",
                "/static/redirect-path": "/denied",
                "/static/redirect-other": f"https://127.0.0.1:{self.server.server_port}/static/final.gif",
                "/static/redirect-encoded": "/static/%66inal.gif",
            }
            if target := redirects.get(url.path):
                self.respond(302, "text/plain", Location=f"{target}?{tags}",
                             Set_Cookie="c09_hop=public; Secure; Path=/")
            elif url.path in ("/static/direct.gif", "/static/final.gif"):
                self.respond(200, "image/gif", PIXEL, Set_Cookie="c09_remote=public; Secure; Path=/")
            elif url.path == "/child-fetch" and case == "fetch":
                self.respond(200, "text/plain", b"child response")
            elif url.path == "/child-xhr" and case == "xhr":
                self.respond(200, "text/plain", f"xhr response for {run}".encode("ascii"))
            elif url.path == "/child-eventsource" and case == "eventsource":
                self.respond(200, "text/event-stream", f"id: {run}\ndata: eventsource {run}\n\n".encode("ascii"))
            elif url.path == "/worker-network":
                self.respond(200, "text/plain", b"Public worker witness")
            else:
                self.respond(403, "text/plain")

        do_OPTIONS = do_POST = do_GET

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    if tls:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(folder / "server.pem", folder / "server.key")
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    return server


def main():
    certificates(TLS_DIR)
    with make_server(TLS_DIR) as server:
        (ROOT / "local-results/server.json").write_text(json.dumps({"port": server.server_port}) + "\n")
        print(f"Owned C09 follow-up fixture listening on {server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
