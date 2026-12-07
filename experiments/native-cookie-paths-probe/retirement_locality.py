"""Check the live host and unrelated WebViews around a shared-store retirement."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import ssl
from threading import Thread
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
ROLES = ("H", "U")
LOCALITY_SCENARIOS = ("locality", "invalid-policy")
SCENARIOS = ("present", "unknown", *LOCALITY_SCENARIOS)
LOCALITY_SOURCES = [
    ROOT / "retirement_locality.py", ROOT / "retirement-locality.js", ROOT / "server.py",
    ROOT.parent / "native-cookie-admission-probe/fixture.py",
]


def cookie_pairs(header):
    if not isinstance(header, str):
        return None
    return sorted(part.strip() for part in header.split(";")) if header else []


def locality_failures(report, partitions):
    controls = report.get("controls", {})
    if not isinstance(controls, dict) or set(controls) != set(ROLES):
        return ["H and U control observations are required"]

    failures = []
    expected_receipts = []
    final_receipts = []
    for role in ROLES:
        first = [f"mp_c10_before=fixture-{role}"]
        both = sorted([*first, f"mp_c10_after=fixture-{role}"])
        samples = controls[role]
        before, after = samples.get("before", {}), samples.get("after", {})
        if not before.get("instance") or before.get("instance") != after.get("instance"):
            failures.append(f"{role}: original document did not continue")
        for phase, sample, ordinal, incoming, written in (
            ("before", before, 1, [], first), ("after", after, 2, first, both),
        ):
            if (
                sample.get("partition") != partitions[role]
                or sample.get("attached") is not True
                or sample.get("policyAllows") is not True
                or sample.get("status") != 204
                or type(sample.get("ordinal")) is not int
                or sample["ordinal"] != ordinal
                or cookie_pairs(sample.get("beforeCookies")) != incoming
                or cookie_pairs(sample.get("immediateCookies")) not in (incoming, written)
                or cookie_pairs(sample.get("afterCookies")) != written
            ):
                failures.append(f"{role} {phase}: live view or cookie observation differs")
        expected_receipts.extend([(role, "page", []), (role, "before", first)])
        final_receipts.append((role, "after", both))
    if controls["H"].get("before", {}).get("instance") == controls["U"].get("before", {}).get("instance"):
        failures.append("H and U document identities must differ")

    expected_receipts.extend(final_receipts)
    receipts = report.get("receipts", [])
    if len(receipts) != len(expected_receipts):
        failures.append("expected six independent HTTPS receipts")
    run = report["run"]
    for row, (role, phase, cookies) in zip(receipts, expected_receipts):
        endpoint = "page" if phase == "page" else "receipt"
        if (
            row.get("run") != run or row.get("role") != role or row.get("phase") != phase
            or row.get("path") != f"/c10/{run}/{endpoint}" or row.get("host") != "localhost"
            or row.get("method") != "GET" or row.get("tls") is not True
            or cookie_pairs(row.get("cookie")) != cookies
        ):
            failures.append(f"{role} {phase}: HTTPS receipt differs")
    return failures


@contextmanager
def locality_server(run, tls):
    receipts = []
    prefix = f"/c10/{run}/"
    script = (ROOT / "retirement-locality.js").read_bytes()
    page = b'<!doctype html><meta charset="utf-8"><link rel="icon" href="data:,"><script>' + script + b"</script>"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            role = query.get("role", [""])[0]
            phase = query.get("phase", [""])[0]
            if role not in ROLES:
                self.send_error(404)
                return
            if url.path == prefix + "page" and query == {"role": [role]}:
                phase, status, body = "page", 200, page
            elif (url.path == prefix + "receipt" and phase in ("before", "after")
                  and query == {"role": [role], "phase": [phase]}):
                status, body = 204, b""
            else:
                self.send_error(404)
                return
            receipts.append({
                "run": run, "role": role, "phase": phase, "path": url.path, "method": self.command,
                "cookie": self.headers.get("Cookie", ""), "host": self.headers.get("Host", "").split(":")[0],
                "tls": isinstance(self.connection, ssl.SSLSocket),
            })
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            if body:
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                                 "connect-src 'self'; img-src data:; base-uri 'none'; frame-ancestors 'none'")
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def log_message(self, *_):
            pass

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tls / "server.pem", tls / "server.key")
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port, receipts
        finally:
            server.shutdown()
            thread.join()
