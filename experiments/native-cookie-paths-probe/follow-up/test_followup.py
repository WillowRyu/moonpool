from copy import deepcopy
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from check import classify
from https_fixture import make_server
from probe import receipts_since


class RedirectFixtureTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.folder = Path(self.scratch.name)
        self.server = make_server(self.folder, tls=False)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.scratch.cleanup()

    def request(self, route, *, method="GET", body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            c.request(method, route, body, headers or {})
            response = c.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            c.close()

    def test_denied_endpoint_is_counted_even_without_valid_run_tags(self):
        self.request("/denied?run=older&case=path")
        log = self.folder / "receipts.jsonl"
        offset = log.stat().st_size
        status, _, _ = self.request("/denied")
        self.assertEqual(status, 400)
        self.request("/denied?run=other&case=path")
        rows = receipts_since(log, offset, "active", audit_denied=True)
        self.assertEqual([(r["path"], r["run"]) for r in rows], [("/denied", ""), ("/denied", "other")])

    def test_request_journal_counts_supported_and_rejected_methods_at_dispatch(self):
        journal = self.folder / "parsed-requests.count"
        self.assertEqual(self.request("/child-fetch?run=case&case=fetch")[0], 200)
        for method in ("HEAD", "PATCH", "FIXTURE-EXTENSION"):
            self.assertEqual(self.request("/child-fetch", method=method)[0], 501)
        self.assertEqual(self.request("/missing")[0], 400)
        self.assertEqual(journal.read_bytes(), b"." * 5)

    def test_parsed_counter_advances_before_a_beacon_body_is_read(self):
        entered = threading.Event()
        handler = self.server.RequestHandlerClass
        post = handler.do_POST

        def observe_dispatch(instance):
            entered.set()
            post(instance)

        body = b"beacon sample"
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            with patch.object(handler, "do_POST", observe_dispatch):
                conn.putrequest("POST", "/child-beacon?run=sample&case=beacon")
                conn.putheader("Content-Length", str(len(body)))
                conn.endheaders()
                self.assertTrue(entered.wait(3))
                self.assertEqual((self.folder / "parsed-requests.count").read_bytes(), b".")
                self.assertFalse((self.folder / "receipts.jsonl").exists())
                conn.send(body)
                response = conn.getresponse()
                self.assertEqual((response.status, response.read()), (204, b""))
        finally:
            conn.close()

    def test_host_only_window_sees_untagged_and_foreign_requests(self):
        self.request("/static/direct.gif?run=earlier&case=direct")
        log = self.folder / "receipts.jsonl"
        offset = log.stat().st_size
        self.assertEqual(self.request("/child-fetch")[0], 400)
        self.request("/static/direct.gif?run=other&case=direct")
        rows = receipts_since(log, offset, "current", audit_all=True)
        self.assertEqual([(r["run"], r["method"]) for r in rows], [("", "GET"), ("other", "GET")])
        self.assertNotIn("cookie", rows[0])
        self.assertEqual(receipts_since(log, offset, "current"), [])

    def test_child_fetch_control_returns_a_distinct_readable_response_and_receipt(self):
        status, headers, body = self.request("/child-fetch?run=child-control&case=fetch")
        self.assertEqual((status, body, headers["Access-Control-Allow-Origin"]), (200, b"child response", "*"))
        row = json.loads((self.folder / "receipts.jsonl").read_text())
        self.assertEqual((row["run"], row["case"], row["path"]), ("child-control", "fetch", "/child-fetch"))

    def test_child_xhr_control_can_read_its_tagged_body_and_has_a_separate_receipt(self):
        status, headers, body = self.request("/child-xhr?run=xhr-test&case=xhr")
        self.assertEqual((status, headers["Access-Control-Allow-Origin"], body),
                         (200, "*", b"xhr response for xhr-test"))
        row = json.loads((self.folder / "receipts.jsonl").read_text())
        self.assertEqual((row["run"], row["case"], row["path"]), ("xhr-test", "xhr", "/child-xhr"))
        self.assertEqual(self.request("/child-xhr?run=xhr-test&case=fetch")[0], 403)

    def test_beacon_receipt_matches_tagged_post_body(self):
        route = "/child-beacon?run=sample&case=beacon"
        self.assertEqual(self.request(route, method="POST", body="beacon sample")[0], 204)
        self.assertEqual(self.request(route, method="POST", body="other")[0], 400)
        rows = [json.loads(line) for line in (self.folder / "receipts.jsonl").read_text().splitlines()]
        self.assertEqual([(row["method"], row["bodyMatches"]) for row in rows], [("POST", True), ("POST", False)])

    def test_event_stream_returns_one_tagged_message(self):
        status, headers, body = self.request("/child-eventsource?run=sample&case=eventsource")
        self.assertEqual((status, headers["Content-Type"], body),
                         (200, "text/event-stream", b"id: sample\ndata: eventsource sample\n\n"))

    def test_socket_requires_upgrade_and_sends_tagged_text_after_handshake(self):
        route = "/child-socket?run=sample&case=socket"
        self.assertEqual(self.request(route)[0], 400)
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            conn.request("GET", route, headers={"Upgrade": "websocket", "Connection": "Upgrade",
                         "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==", "Sec-WebSocket-Version": "13"})
            response = conn.getresponse()
            self.assertEqual(response.status, 101)
            self.assertEqual(response.getheader("Sec-WebSocket-Accept"), "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")
            self.assertEqual(response.fp.read(15), bytes([0x81, 13]) + b"socket sample")
            response.close()
        finally:
            conn.close()
        rows = [json.loads(line) for line in (self.folder / "receipts.jsonl").read_text().splitlines()]
        self.assertEqual([r["upgradeAccepted"] for r in rows], [False, True])

    def test_allowed_redirect_preserves_the_run_and_case(self):
        status, headers, _ = self.request("/static/redirect-approved?run=test&case=approved")
        self.assertEqual((status, headers["Location"]), (302, "/static/final.gif?run=test&case=approved"))

    def test_forbidden_targets_are_recorded_at_the_server(self):
        status, _, _ = self.request("/denied?run=test&case=path")
        self.assertEqual(status, 403)
        receipt = json.loads((self.folder / "receipts.jsonl").read_text())
        self.assertEqual((receipt["path"], receipt["case"]), ("/denied", "path"))

    def test_image_sets_an_engine_cookie_for_the_loader_to_discard(self):
        status, headers, body = self.request("/static/direct.gif?run=test&case=direct")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Set-Cookie"], "c09_remote=public; Secure; Path=/")
        self.assertTrue(body.startswith(b"GIF"))

    def test_fixture_keeps_http_1_1_connection_framing_across_hops(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            conn.request("GET", "/static/redirect-approved?run=test&case=approved")
            redirect = conn.getresponse()
            redirect.read()
            self.assertEqual(redirect.version, 11)
            first_socket = conn.sock
            conn.request("GET", redirect.getheader("Location"))
            final = conn.getresponse()
            self.assertEqual(final.status, 200)
            self.assertTrue(final.read().startswith(b"GIF"))
            self.assertIs(conn.sock, first_socket)
        finally:
            conn.close()


def reference_report(platform="android"):
    run = platform + "-test"
    origin = "https://mp-" + run + ".invalid" if platform == "android" else "moonpool://com.example.paths." + run
    report = {
        "platform": platform, "run": run, "complete": True, "errors": [],
        "admission": {"policyDisallowed": True, "empty": True, "afterEmpty": True},
        "guest": {"origin": origin, "cookie": "", "images": {
            "direct": "loaded", "approved": "loaded", "path": "blocked", "other": "blocked", "encoded": "blocked",
        }, "serviceWorker": platform == "android"},
        "worker": {
            "state": "retained", "registered": True, "scope": origin + "/worker/",
            "seedViewDestroyed": True, "networkBlocked": True, "retainedRegistration": True,
            "entry": "cached-worker", "loaderEntries": 0, "workerFetch": "blocked",
            "admission": "refused", "guestLoads": 0,
        } if platform == "android" else {"state": "unsupported"},
        "receipts": [],
    }
    if platform == "ios":
        report["admission"]["sources"] = {"records": False, "cookies": False}
    routes = {
        "direct": ["/static/direct.gif"],
        "approved": ["/static/redirect-approved", "/static/final.gif"],
        "path": ["/static/redirect-path"],
        "other": ["/static/redirect-other"],
        "encoded": ["/static/redirect-encoded"],
    }
    for case, paths in routes.items():
        for path in paths:
            report["receipts"].append({"run": run, "case": case, "path": path, "host": "localhost",
                                       "cookie": "", "authorization": None, "method": "GET", "tls": True})
    if platform == "android":
        report["receipts"].append({**report["receipts"][0], "case": "worker-control", "path": "/worker-network"})
    return report


class EvidenceTests(unittest.TestCase):
    def test_supported_and_unsupported_worker_platforms_are_distinguished(self):
        self.assertEqual(classify(reference_report()), [])
        self.assertEqual(classify(reference_report("ios")), [])

    def test_browser_error_cannot_hide_a_forbidden_hop(self):
        report = reference_report()
        report["receipts"].append({**report["receipts"][0], "case": "path", "path": "/denied"})
        self.assertTrue(any("path" in problem for problem in classify(report)))

    def test_approved_redirect_must_reach_its_final_resource(self):
        report = reference_report()
        report["receipts"] = [row for row in report["receipts"] if row["path"] != "/static/final.gif"]
        self.assertTrue(any("approved" in problem for problem in classify(report)))

    def test_allowed_request_cannot_have_ambient_cookies(self):
        report = reference_report()
        report["receipts"][0]["cookie"] = "c09_remote=public"
        self.assertTrue(any("credentials" in problem for problem in classify(report)))

    def test_worker_requires_a_real_retained_registration(self):
        report = reference_report()
        report["worker"]["retainedRegistration"] = False
        self.assertTrue(any("worker" in problem for problem in classify(report)))

    def test_refusal_cannot_load_a_guest(self):
        report = reference_report()
        report["worker"]["guestLoads"] = 1
        self.assertTrue(any("guest" in problem for problem in classify(report)))

    def test_ios_cannot_claim_unsupported_after_exposing_the_api(self):
        report = deepcopy(reference_report("ios"))
        report["guest"]["serviceWorker"] = True
        self.assertTrue(any("worker" in problem for problem in classify(report)))


if __name__ == "__main__":
    unittest.main()
