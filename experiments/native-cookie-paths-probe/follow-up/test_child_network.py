"""Evidence needed to attribute a refused child request to the enforcing policy."""

import unittest
from unittest.mock import patch

from child_network import check_collection, check_group


def group(run, mode, kind="served", *, platform="ios", base="https://localhost:4567"):
    origin = "moonpool://com.example.paths.child" if platform == "ios" else "https://mp-child.invalid"
    child_url = origin + "/child" if kind == "served" else "about:" + kind
    target = f"{base}/child-fetch?run={run}&case=fetch"
    connect = base if mode == "control" else "'none'"
    policy = (f"default-src 'none'; script-src 'unsafe-inline'; frame-src {origin}; "
              f"worker-src 'none'; img-src 'self'; connect-src {connect}; base-uri 'none'")
    row = {"case": "direct", "path": "/static/direct.gif", "run": run, "host": "localhost",
           "tls": True, "method": "GET", "authorization": None, "cookie": ""}
    return {
        "documentKind": kind, "platform": platform, "release": "test", "mode": mode, "base": base, "run": run,
        "store": "store-" + run, "complete": True, "errors": [],
        "installedArtifactSha256": "a" * 64, "build": {"artifactSha256": "a" * 64},
        "admission": {"policyDisallowed": True, "empty": True, "afterEmpty": True,
                      "sources": {"records": False, "cookies": False},
                      "afterSources": {"records": False, "cookies": False}},
        "documents": {"/entry": policy, "/child": policy} if kind == "served" else {"/entry": policy},
        "guest": {"parentUrl": origin + "/entry", "url": child_url, "framed": True,
                  "origin": origin, "baseURI": child_url if kind == "served" else origin + "/entry",
                  "imageDecoded": True,
                  "target": target, "cookie": "", "imageUrl": origin + "/image/direct",
                  "imageWidth": 1, "imageHeight": 1,
                  "fetch": "child response" if mode == "control" else "rejected",
                  "events": [] if mode == "control" else [
                      {"directive": "connect-src", "disposition": "enforce", "trusted": True,
                       "document": "about" if kind == "srcdoc" else child_url, "localTarget": True, "blocked": target}]},
        "receipts": [row, {**row, "case": "fetch", "path": "/child-fetch"}] if mode == "control" else [row],
    }


def add_redirect_evidence(report):
    guest = report["guest"]
    guest["redirectImages"] = {}
    report["redirectChecks"] = []
    for name, path, allowed in (("approved", "/static/final.gif", True), ("path", "/denied", False)):
        local_url = guest["origin"] + "/image/" + name
        guest["redirectImages"][name] = {
            "requestedUrl": local_url, "currentUrl": local_url,
            "decoded": allowed, "width": int(allowed), "height": int(allowed),
        }
        report["redirectChecks"].append({
            "image": name, "target": f'{report["base"]}{path}?run={report["run"]}&case={name}', "allowed": allowed,
        })
    report["receipts"][1:1] = [
        {**report["receipts"][0], "case": name, "path": path} for name, path in (
            ("approved", "/static/redirect-approved"), ("approved", "/static/final.gif"),
            ("path", "/static/redirect-path"),
        )
    ]


def add_grandchild_evidence(report):
    guest = report["guest"]
    urls = [guest["origin"] + path for path in ("/entry", "/child", "/grandchild")]
    report["documents"]["/grandchild"] = report["documents"]["/child"]
    guest.update(parentUrl=urls[1], url=urls[2], baseURI=urls[2],
                 chain={"urls": urls, "linkedAtStart": True, "linkedAtEnd": True})
    if guest["events"]:
        guest["events"][0]["document"] = urls[2]


class ChildNetworkTests(unittest.TestCase):
    def setUp(self):
        self.runs = [group("ios-" + tag + "-" + mode, mode)
                     for tag in ("first", "repeat") for mode in ("control", "guarded")]

    def test_two_independent_control_and_guarded_pairs(self):
        self.assertEqual(check_collection("ios", self.runs), [])

    def test_served_redirects_require_child_decodes_native_decisions_and_ordered_server_hops(self):
        for r in self.runs:
            r["documentKind"] = "served-redirects"
            add_redirect_evidence(r)
        self.assertEqual(check_collection("ios", self.runs, "served-redirects"), [])
        r = self.runs[1]
        rows = r["receipts"]
        for key, bad in (("receipts", rows + [{**rows[-1], "path": "/denied"}]),
                         ("receipts", rows[:-1]), ("receipts", [rows[0], rows[2], rows[1], rows[3]]),
                         ("redirectChecks", r["redirectChecks"][:1]), ("redirectChecks", ["missing", "decision"])):
            with self.subTest(key=key), patch.dict(r, {key: bad}):
                self.assertTrue(check_collection("ios", self.runs, "served-redirects"))
        for obj, key, bad in ((r["guest"], "redirectImages", ["approved", "path"]),
                              (r["guest"]["redirectImages"], "approved", "loaded"),
                              (r["redirectChecks"][1], "allowed", True),
                              (r["redirectChecks"][0], "target", r["base"] + "/static/final.gif"),
                              (r["guest"]["redirectImages"]["path"], "decoded", True),
                              (r["guest"]["redirectImages"]["approved"], "width", 0),
                              (r["receipts"][2], "cookie", "public=1")):
            with self.subTest(key=key), patch.dict(obj, {key: bad}):
                self.assertTrue(check_collection("ios", self.runs, "served-redirects"))

    def test_replacement_redirects_require_the_new_document_and_the_loader_decisions(self):
        for document in ("blank", "srcdoc"):
            kind = f"{document}-navigation-redirects"
            report = group("ios-replacement-redirects", "guarded", document)
            guest = report["guest"]
            previous = guest["origin"] + "/child"
            report["documentKind"] = kind
            report["documents"]["/child"] = report["documents"]["/entry"]
            report["navigation"] = {"previousUrl": previous, "previousMarker": f"before-{document}",
                                    "replacementUrl": guest["url"], "documentReplaced": True}
            if document == "blank":
                report["navigation"]["requestedUrl"] = guest["url"]
            else:
                report["navigation"].update(srcAtReplacement=previous, srcdocMatches=True,
                                            replacementMarker="srcdoc-replacement")
            guest["sameReplacement"] = True
            add_redirect_evidence(report)
            with self.subTest(document=document):
                self.assertEqual(check_group("ios", report, kind), [])
                with patch.dict(guest, {"sameReplacement": False}):
                    self.assertTrue(check_group("ios", report, kind))
                with patch.dict(report["redirectChecks"][1], {"allowed": True}):
                    self.assertTrue(check_group("ios", report, kind))

    def test_initial_and_nested_redirects_require_the_observed_frame(self):
        for document in ("blank", "srcdoc", "nested"):
            kind = f"{document}-redirects"
            report = group("ios-frame-redirects", "guarded", "served" if document == "nested" else document)
            report["documentKind"] = kind
            guest = report["guest"]
            if document == "blank":
                guest["initialBlank"] = {"urlAtAttach": "about:blank", "sameDocument": True,
                                         "srcAbsent": True, "srcdocAbsent": True}
                witness, field, value = guest["initialBlank"], "sameDocument", False
            elif document == "nested":
                add_grandchild_evidence(report)
                witness, field, value = guest["chain"], "linkedAtEnd", False
            else:
                witness, field, value = guest, "baseURI", "about:srcdoc"
            add_redirect_evidence(report)
            with self.subTest(document=document):
                self.assertEqual(check_group("ios", report, kind), [])
                with patch.dict(witness, {field: value}):
                    self.assertTrue(check_group("ios", report, kind))

    def test_xhr_needs_its_own_response_error_event_and_receipts(self):
        for report in self.runs:
            run = report["run"]
            report["channel"] = "xhr"
            guest = report["guest"]
            del guest["fetch"]
            target = f'{report["base"]}/child-xhr?run={run}&case=xhr'
            guest["target"] = target
            if report["mode"] == "control":
                guest["xhr"] = {"event": "load", "status": 200, "body": "xhr response for " + run,
                                "responseUrl": target}
                report["receipts"][1].update(case="xhr", path="/child-xhr")
            else:
                guest["xhr"] = {"event": "error", "status": 0, "body": "", "responseUrl": ""}
                guest["events"][0]["blocked"] = target
        self.assertEqual(check_collection("ios", self.runs, channel="xhr"), [])
        self.assertTrue(check_collection("ios", self.runs))
        control, guarded = self.runs[:2]
        for target, key, value in ((control["guest"]["xhr"], "status", 404),
                                   (control["guest"]["xhr"], "body", "xhr response for another run"),
                                   (control["guest"]["xhr"], "responseUrl", guarded["guest"]["target"]),
                                   (control["receipts"][1], "path", "/child-fetch"),
                                   (guarded["guest"], "xhr", "rejected"),
                                   (guarded["guest"]["xhr"], "event", "timeout"),
                                   (guarded["guest"]["xhr"], "status", 200),
                                   (guarded["guest"], "events", []),
                                   (guarded["guest"]["events"][0], "blocked", control["guest"]["target"]),
                                   (guarded, "receipts", [*guarded["receipts"], control["receipts"][1]])):
            with self.subTest(key=key), patch.dict(target, {key: value}):
                self.assertTrue(check_collection("ios", self.runs, channel="xhr"))

    def channel_pair(self, channel):
        reports = [group(r["run"], r["mode"]) for r in self.runs]
        for report in reports:
            run, guest, base = report["run"], report["guest"], report["base"]
            report["channel"] = channel
            endpoint = base.replace("https:", "wss:") if channel == "socket" else base
            route = "/child-" + channel
            guest["target"] = f"{endpoint}{route}?run={run}&case={channel}"
            del guest["fetch"]
            if report["mode"] == "control":
                if channel == "socket":
                    report["documents"] = {p: v.replace("connect-src " + base, "connect-src " + endpoint)
                                           for p, v in report["documents"].items()}
                row = report["receipts"][1]
                row.update(path=route, case=channel)
                if channel == "beacon":
                    row.update(method="POST", bodyMatches=True)
                    guest[channel] = {"queued": True}
                else:
                    guest[channel] = {"event": "message", "opened": True, "data": channel + " " + run}
                    if channel == "socket":
                        row["upgradeAccepted"] = True
                    else:
                        guest[channel]["id"] = run
            else:
                guest["events"][0]["blocked"] = guest["target"]
                guest[channel] = {"queued": True} if channel == "beacon" else {"event": "error", "opened": False}
        return reports

    def test_beacon_queue_value_needs_independent_post_and_csp_evidence(self):
        reports = self.channel_pair("beacon")
        self.assertEqual(check_collection("ios", reports, channel="beacon"), [])
        control, guarded = reports[:2]
        for target, key, value in ((control["receipts"][1], "bodyMatches", False),
                                   (control["receipts"][1], "method", "GET"),
                                   (control["guest"]["beacon"], "queued", False),
                                   (guarded["guest"]["beacon"], "queued", "true"),
                                   (guarded["guest"], "events", []),
                                   (guarded, "receipts", control["receipts"])):
            with self.subTest(key=key), patch.dict(target, {key: value}):
                self.assertTrue(check_collection("ios", reports, channel="beacon"))
        with patch.dict(guarded["guest"]["beacon"], {"queued": False}):
            self.assertEqual(check_collection("ios", reports, channel="beacon"), [])

    def test_beacon_replay_requires_the_same_tagged_posts_in_both_records(self):
        reports = self.channel_pair("beacon")
        server_receipts = [row for report in reports for row in report["receipts"]]
        self.assertEqual(check_collection("ios", reports, channel="beacon", server_receipts=server_receipts), [])

        control, guarded = reports[:2]
        control_post = control["receipts"][1]
        late_post = {**control_post, "run": guarded["run"]}
        for raw, run in (([*server_receipts, late_post], guarded["run"]),
                         ([row for row in server_receipts if row != control_post], control["run"])):
            with self.subTest(run=run):
                problems = check_collection("ios", reports, channel="beacon", server_receipts=raw)
                self.assertEqual(problems, [f"{run}: captured receipts differ from the server log"])

    def test_stream_controls_require_the_tagged_message_and_guarded_errors_require_csp(self):
        for channel in ("socket", "eventsource"):
            reports = self.channel_pair(channel)
            self.assertEqual(check_collection("ios", reports, channel=channel), [])
            control, guarded = reports[:2]
            marker, key, bad = ((control["receipts"][1], "upgradeAccepted", False) if channel == "socket"
                                else (control["guest"][channel], "id", "other"))
            for target, field, value in ((marker, key, bad), (control["guest"][channel], "data", "other"),
                                         (control["guest"][channel], "opened", False),
                                         (guarded["guest"][channel], "event", "timeout"),
                                         (guarded["guest"], "events", [])):
                with self.subTest(channel=channel, field=field), patch.dict(target, {field: value}):
                    self.assertTrue(check_collection("ios", reports, channel=channel))

    def test_stream_constructor_securityerror_requires_independent_enforcement(self):
        for channel in ("socket", "eventsource"):
            reports = self.channel_pair(channel)
            for guarded in reports[1::2]:
                guarded["guest"][channel] = {"event": "exception", "name": "SecurityError", "opened": False}
            self.assertEqual(check_collection("ios", reports, channel=channel), [])
            guarded = reports[1]["guest"]
            for target, key, value in ((guarded[channel], "name", "TypeError"),
                                       (guarded[channel], "opened", True),
                                       (guarded, "events", []),
                                       (guarded["events"][0], "localTarget", False)):
                with self.subTest(channel=channel, key=key), patch.dict(target, {key: value}):
                    self.assertTrue(check_collection("ios", reports, channel=channel))

    def test_initial_srcdoc_inherits_origin_and_policy_from_the_only_served_document(self):
        reports = [group(r["run"], r["mode"], "srcdoc") for r in self.runs]
        self.assertEqual(check_collection("ios", reports, "srcdoc"), [])
        self.assertTrue(check_collection("ios", reports, "served"))
        guarded = reports[1]
        event = guarded["guest"]["events"][0]
        with patch.dict(event, {"document": "about:srcdoc"}):
            self.assertEqual(check_collection("ios", reports, "srcdoc"), [])
        for target, key, value in ((guarded["documents"], "/child", guarded["documents"]["/entry"]),
                                   (guarded["guest"], "url", "about:blank"),
                                   (guarded["guest"], "baseURI", "about:srcdoc"),
                                   (guarded["guest"], "origin", "null"),
                                   (guarded["guest"], "imageDecoded", False),
                                   (event, "document", "about:blank"),
                                   (event, "localTarget", False)):
            with self.subTest(key=key):
                with patch.dict(target, {key: value}):
                    self.assertTrue(check_collection("ios", reports, "srcdoc"))

    def test_blank_requires_the_attached_document_to_survive_both_network_observations(self):
        reports = [group(r["run"], r["mode"], "blank") for r in self.runs]
        for report in reports:
            report["guest"]["initialBlank"] = {"urlAtAttach": "about:blank", "sameDocument": True,
                                               "srcAbsent": True, "srcdocAbsent": True}
        self.assertEqual(check_collection("ios", reports, "blank"), [])
        guarded = reports[1]
        event = guarded["guest"]["events"][0]
        with patch.dict(event, {"document": "about"}):
            self.assertEqual(check_collection("ios", reports, "blank"), [])
        proof = guarded["guest"]["initialBlank"]
        for target, key, value in ((proof, "sameDocument", False), (proof, "urlAtAttach", "about:srcdoc"),
                                   (proof, "srcAbsent", False), (proof, "srcdocAbsent", False),
                                   (guarded["guest"], "initialBlank", {}), (event, "document", "about:srcdoc"),
                                   (guarded["documents"], "/child", guarded["documents"]["/entry"])):
            with self.subTest(key=key), patch.dict(target, {key: value}):
                self.assertTrue(check_collection("ios", reports, "blank"))

    def test_navigation_requires_a_served_predecessor_and_the_measured_replacement(self):
        reports = [group(r["run"], r["mode"], "blank") for r in self.runs]
        for report in reports:
            report["documentKind"] = "blank-navigation"
            report["documents"]["/child"] = report["documents"]["/entry"]
            report["navigation"] = {"previousUrl": report["guest"]["origin"] + "/child",
                                    "previousMarker": "before-blank", "requestedUrl": "about:blank",
                                    "replacementUrl": "about:blank", "documentReplaced": True}
            report["guest"]["sameReplacement"] = True
        self.assertEqual(check_collection("ios", reports, "blank-navigation"), [])
        guarded = reports[1]
        navigation = guarded["navigation"]
        for target, key, value in ((navigation, "previousUrl", "about:blank"),
                                   (navigation, "previousMarker", None),
                                   (navigation, "documentReplaced", False),
                                   (navigation, "requestedUrl", None),
                                   (navigation, "replacementUrl", "about:srcdoc"),
                                   (guarded["guest"], "sameReplacement", False),
                                   (guarded, "documents", {"/entry": guarded["documents"]["/entry"]})):
            with self.subTest(key=key), patch.dict(target, {key: value}):
                self.assertTrue(check_collection("ios", reports, "blank-navigation"))

    def test_srcdoc_assignment_requires_its_markup_and_both_marked_documents(self):
        reports = [group(r["run"], r["mode"], "srcdoc") for r in self.runs]
        for report in reports:
            previous = report["guest"]["origin"] + "/child"
            report["documentKind"] = "srcdoc-navigation"
            report["documents"]["/child"] = report["documents"]["/entry"]
            report["navigation"] = {"previousUrl": previous, "previousMarker": "before-srcdoc",
                                    "srcAtReplacement": previous, "srcdocMatches": True,
                                    "replacementUrl": "about:srcdoc", "replacementMarker": "srcdoc-replacement",
                                    "documentReplaced": True}
            report["guest"]["sameReplacement"] = True
        self.assertEqual(check_collection("ios", reports, "srcdoc-navigation"), [])
        guarded = reports[1]
        proof = guarded["navigation"]
        for target, key, value in ((proof, "srcdocMatches", False), (proof, "replacementMarker", None),
                                   (proof, "srcAtReplacement", "about:srcdoc"), (proof, "previousMarker", "before-blank"),
                                   (proof, "previousUrl", "about:blank"), (proof, "replacementUrl", "about:blank"),
                                   (proof, "documentReplaced", False), (guarded["guest"], "sameReplacement", False),
                                   (guarded, "documents", {"/entry": guarded["documents"]["/entry"]})):
            with self.subTest(key=key), patch.dict(target, {key: value}):
                self.assertTrue(check_collection("ios", reports, "srcdoc-navigation"))

    def test_nested_requires_all_three_documents_and_the_grandchilds_own_event(self):
        reports = [group(r["run"], r["mode"]) for r in self.runs]
        for report in reports:
            report["documentKind"] = "nested"
            add_grandchild_evidence(report)
        self.assertEqual(check_collection("ios", reports, "nested"), [])
        guarded = reports[1]
        guest = guarded["guest"]
        chain = guest["chain"]
        entry, middle, leaf = chain["urls"]
        for target, key, value in ((chain, "urls", [entry, leaf]), (chain, "urls", [middle, entry, leaf]),
                                   (chain, "linkedAtStart", False), (chain, "linkedAtEnd", False),
                                   (guest, "parentUrl", entry), (guest, "baseURI", middle),
                                   (guest["events"][0], "document", middle)):
            with self.subTest(key=key), patch.dict(target, {key: value}):
                self.assertTrue(check_collection("ios", reports, "nested"))
        for path in ("/entry", "/child", "/grandchild"):
            docs = dict(guarded["documents"])
            del docs[path]
            with self.subTest(path=path), patch.dict(guarded, {"documents": docs}):
                self.assertTrue(check_collection("ios", reports, "nested"))

    def test_android_srcdoc_event_uses_redacted_document_with_independent_child_identity(self):
        report = group("android-srcdoc-guarded", "guarded", "srcdoc", platform="android")
        report["provider"] = "test"
        event = report["guest"]["events"][0]
        event["document"] = "about"
        self.assertEqual(check_group("android", report, "srcdoc"), [])
        event["localTarget"] = False
        self.assertTrue(check_group("android", report, "srcdoc"))
        event["localTarget"] = True
        report["guest"]["url"] = "about:blank"
        self.assertTrue(check_group("android", report, "srcdoc"))

    def test_missing_positive_control_or_extra_guarded_receipt_invalidates_claim(self):
        fetch = self.runs[0]["receipts"].pop()
        self.assertTrue(check_collection("ios", self.runs))
        self.runs[0]["receipts"].append(fetch)
        self.runs[1]["receipts"].append({**fetch, "run": self.runs[1]["run"]})
        self.assertTrue(check_collection("ios", self.runs))

    def test_wrong_child_or_untrusted_or_report_only_event_is_insufficient(self):
        for key, value in (("trusted", 1), ("directive", "frame-src"), ("disposition", "report"),
                           ("blocked", self.runs[1]["base"]), ("document", "about:blank"), ("blocked", "https://unrelated.invalid")):
            with self.subTest(key=key):
                event = self.runs[1]["guest"]["events"][0]
                original, event[key] = event[key], value
                self.assertTrue(check_collection("ios", self.runs))
                event[key] = original

    def test_control_and_guarded_must_exercise_the_same_fixture_endpoint(self):
        report = self.runs[1]
        self.runs[1] = group(report["run"], report["mode"], base="https://localhost:4568")
        self.assertTrue(check_collection("ios", self.runs))

    def test_cookie_evidence_and_child_image_are_independent_of_fetch(self):
        for target, key, value in ((self.runs[1]["guest"], "imageWidth", 0),
                                   (self.runs[1]["guest"], "imageHeight", True),
                                   (self.runs[1]["receipts"][0], "cookie", "fixture=1"),
                                   (self.runs[1]["admission"], "afterSources", {"cookies": False}),
                                   (self.runs[1]["documents"], "/child", "")):
            with self.subTest(key=key):
                original, target[key] = target[key], value
                self.assertTrue(check_collection("ios", self.runs))
                target[key] = original

    def test_repeat_requires_distinct_runs_and_stores_on_one_build_and_runtime(self):
        for key in ("run", "store", "release", "installedArtifactSha256"):
            report = self.runs[2]
            original = report[key]
            report[key] = self.runs[0][key] if key in ("run", "store") else "different"
            self.assertTrue(check_collection("ios", self.runs))
            report[key] = original


if __name__ == "__main__":
    unittest.main()
