"""Contract for a managed store reopened by a new fixture process."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from test_child_network import group
from reopen_evidence import phase_failures, reopen_failures, seed_failures, worker_failures
from child_network import check_collection, check_group


def collection():
    cold = group("ios-managed", "guarded")
    cold.update(store="F7250CB2-AD41-47D4-A871-020400843E8C", registeredStorePresent=True, indexedDBListed=False, channel="fetch", storePhase="reopen", pid=103, guestLoads=1, recordMatched=True, verdict="allow")
    marker = "e" * 32
    def worker(doc):
        return {"origin": cold["guest"]["origin"], "url": cold["guest"]["origin"] + "/" + doc,
                "registrationAvailable": False}
    cold["workers"] = {"entry": worker("entry"), "child": worker("child")}
    cold["workers"]["child"].update(before=marker, marker=marker)
    def binding(report):
        return "\n".join(("owned-v1", report["store"], report["guest"]["origin"], report["documents"]["/entry"],
                           report["release"], "WebKit-custom-scheme"))
    cold["expectedRecord"] = cold["priorRecord"] = binding(cold)
    seed = deepcopy(cold)
    seed.update(pid=101, storePhase="seed", priorRecord="", recordMatched=False,
                recorded=True, receipts=[])
    seed["workers"]["child"]["before"] = None
    del seed["guest"]
    refused = deepcopy(cold)
    refused.update(pid=102, mode="control", recordMatched=False, verdict="refuse", guestLoads=0,
                   documents={}, receipts=[])
    refused["expectedRecord"] = cold["expectedRecord"].replace("connect-src 'none'", "connect-src " + cold["base"])
    del refused["guest"], refused["workers"]
    unknown = deepcopy(refused)
    unknown.update(pid=104, storePhase="missing-cookie-result", mode=cold["mode"], recordMatched=True,
                   expectedRecord=cold["expectedRecord"])
    unknown["admission"] = {"policyDisallowed": True, "empty": None, "sources": {"records": False}}
    cold["history"] = {"seed": seed, "refused": refused, "missingCookie": unknown}
    return cold


class ReopenedStoreTests(unittest.TestCase):
    def test_cold_match_and_prior_refusal_keep_the_seeded_marker(self):
        self.assertEqual(reopen_failures(collection()), [])

    def test_seed_validation_precedes_cold_check_and_webkit_checks_existing_data(self):
        r = collection()
        seed = r["history"]["seed"]
        self.assertEqual(seed_failures(seed), [])
        del seed["workers"]["entry"]
        self.assertTrue(seed_failures(seed))
        r = collection()
        r["registeredStorePresent"] = False
        self.assertTrue(reopen_failures(r))

    def test_matching_provenance_cannot_replace_an_unavailable_fresh_cookie_result(self):
        for field, bad in (("recordMatched", False), ("guestLoads", 1), ("receipts", [{"case": "direct"}]),
                           ("admission", {"empty": True, "policyDisallowed": True, "sources": {"records": False}})):
            r = collection()
            r["history"]["missingCookie"][field] = bad
            with self.subTest(field=field):
                self.assertTrue(reopen_failures(r))
        r = collection()
        del r["history"]["missingCookie"]
        self.assertTrue(reopen_failures(r))

    def test_a_cold_store_without_provenance_refuses_before_loading_or_network(self):
        cold = collection()
        refused = deepcopy(cold["history"]["refused"])
        refused.update(pid=105, storePhase="missing-record", mode=cold["mode"], priorRecord="",
                       expectedRecord=cold["expectedRecord"], withheldRecord=cold["expectedRecord"],
                       receiptWindow=[0, 0], parsedRequestWindow=[0, 0])
        refused["admission"]["presence"] = "empty"
        cold["history"]["missingRecord"] = refused
        self.assertEqual(reopen_failures(cold), [])

        for field, value in (("withheldRecord", "another store's record"), ("priorRecord", cold["expectedRecord"]),
                             ("guestLoads", 1), ("parsedRequestWindow", [0, 1]), ("pid", cold["pid"])):
            with self.subTest(field=field), patch.dict(refused, {field: value}):
                self.assertTrue(reopen_failures(cold))

    def test_partial_collection_requires_a_new_tag_before_starting_a_process(self):
        import tempfile
        from pathlib import Path
        from probe import run
        with tempfile.TemporaryDirectory() as folder, patch("probe.LOCAL", Path(folder)):
            (Path(folder) / "ios-abc-seed-guarded.json").touch()
            with self.assertRaisesRegex(ValueError, "fresh run tag"):
                run("ios", "abc", Path(folder) / "owner", "guarded", "served", reopen=True)

    def test_managed_profile_identity_cannot_alias_a_legacy_profile(self):
        seed = collection()["history"]["seed"]
        seed.update(platform="android", store="c09-follow-up-" + seed["run"], sdk=37, provider="test",
                    workerNetworkBlocked=True, workerRequests=[])
        issues = phase_failures(seed, "seed", prior="", admitted=True)
        self.assertIn("wrong managed Android profile", issues)

    def test_android_requires_two_registered_scope_refusals_and_empty_inventory(self):
        origin = "https://mp-child.invalid"
        report = {"platform": "android", "workers": {}}
        for name, path in (("entry", "/eligibility-worker.js"), ("child", "/child/eligibility-worker.js")):
            report["workers"][name] = {"url": origin + "/" + name, "origin": origin, "registrationAvailable": True,
                                       "registration": "SecurityError", "violation": {"target": origin + path,
                                       "directive": "worker-src", "disposition": "enforce", "trusted": True, "local": True}}
        report["workers"]["entry"].update(scopes=[], controller=None)
        self.assertEqual(worker_failures(report, origin), [])
        for name in ("entry", "child"):
            witness = report["workers"][name]
            for key, value in (("trusted", False), ("local", False), ("target", origin + "/other"),
                               ("disposition", "report")):
                with self.subTest(name=name, key=key), patch.dict(witness["violation"], {key: value}):
                    self.assertTrue(worker_failures(report, origin))
        with patch.dict(report["workers"]["entry"], {"controller": "active"}):
            self.assertTrue(worker_failures(report, origin))

    def test_worker_probe_event_cannot_hide_an_unexpected_connect_event_in_a_control(self):
        r = group("android-worker-control", "control", platform="android")
        r["provider"] = "test"
        origin = r["guest"]["origin"]
        event = {"directive": "worker-src", "disposition": "enforce", "trusted": True,
                 "document": origin + "/child", "localTarget": True, "blocked": origin + "/child/eligibility-worker.js"}
        with patch("child_network.reopen_failures", return_value=[]):
            r["guest"]["events"] = [event]
            self.assertEqual(check_group("android", r, reopened=True), [])
            r["guest"]["events"].append(dict(event, directive="connect-src"))
            self.assertTrue(check_group("android", r, reopened=True))

    def test_pair_rejects_reused_seed_marker_even_when_each_store_reads_it_back(self):
        reports = [group("ios-" + tag + "-" + mode, mode) for tag in ("one", "two") for mode in ("control", "guarded")]
        for report in reports:
            report["history"] = {"seed": {"workers": {"child": {"marker": "a" * 32}}}}
        with patch("child_network.reopen_failures", return_value=[]):
            self.assertIn("expected distinct seed markers in the four independent stores",
                          check_collection("ios", reports, reopened=True))

    def test_present_cookie_needs_a_cold_refusal_and_bound_read_only_witness(self):
        cold = collection()
        pair = "mp_managed=" + cold["run"]
        writer = deepcopy(cold["history"]["refused"])
        writer.update(mode=cold["mode"], storePhase="write-cookie", pid=105, recordMatched=True,
                      expectedRecord=cold["expectedRecord"], priorRecord=cold["expectedRecord"], verdict="host-write",
                      cookieWrite={"callback": True, "readback": pair, "policyDisallowed": True,
                                   "immediateReadback": pair, "sourcesAfterWrite": {"records": True, "cookies": True},
                                   "settledSeconds": 45.0})
        writer["receiptWindow"] = [24, 24]
        writer["parsedRequestWindow"] = [3, 3]
        cold["history"]["cookieWriter"] = writer
        present = deepcopy(cold["history"]["refused"])
        present.update(mode=cold["mode"], storePhase="present-cookie", pid=106, recordMatched=True,
                       expectedRecord=cold["expectedRecord"], priorRecord=cold["expectedRecord"])
        present["admission"] = {"empty": False, "presence": "present", "policyDisallowed": True,
                                "sources": {"records": True, "cookies": True}}
        nonce = "4b975df1-86df-41a0-a02a-821d9c6dbc80"
        origin = cold["guest"]["origin"]
        present["preservation"] = {"store": cold["store"], "challenge": nonce, "nonce": nonce,
                                   "url": origin + "/host-marker", "origin": origin,
                                   "marker": cold["workers"]["child"]["marker"], "hostLoads": 1,
                                   "unexpectedRequests": 0, "cookieBefore": pair, "cookieAfter": pair}
        present["receiptWindow"] = [24, 24]
        present["parsedRequestWindow"] = [3, 3]
        cold["history"]["presentCookie"] = present
        for phase in (cold, *cold["history"].values()):
            empty = phase["admission"]["empty"]
            phase["admission"]["presence"] = "unknown" if empty is None else "empty" if empty else "present"
        present["preservation"]["recordUnchanged"] = True
        self.assertEqual(reopen_failures(cold, present_cookie=True), [])
        self.assertTrue(reopen_failures(cold))
        for obj, key, bad in ((writer["cookieWrite"], "callback", False), (writer["cookieWrite"], "readback", None),
                              (writer["cookieWrite"], "settledSeconds", 0), (writer["cookieWrite"], "immediateReadback", None),
                              (writer["cookieWrite"], "sourcesAfterWrite", {"records": False, "cookies": True}),
                              (writer, "guestLoads", 1), (writer, "pid", cold["pid"]), (present, "receiptWindow", [24, 25]),
                              (writer, "parsedRequestWindow", [3, 4]), (present, "parsedRequestWindow", None),
                              (present, "parsedRequestWindow", [0, 0]),
                              (present, "pid", cold["pid"]), (present, "guestLoads", 1),
                              (present, "recordMatched", False), (present, "receipts", [{"path": "/entry"}]),
                              (present["admission"], "presence", "unknown"), (present["admission"]["sources"], "records", False),
                              (present["preservation"], "nonce", ""), (present["preservation"], "origin", "null"),
                              (present["preservation"], "store", "other"), (present["preservation"], "marker", "different"),
                              (present["preservation"], "recordUnchanged", False),
                              (cold["history"]["missingCookie"]["admission"], "presence", "present"),
                              (present["preservation"], "cookieAfter", ""), (present["preservation"], "unexpectedRequests", 1)):
            with self.subTest(key=key), patch.dict(obj, {key: bad}):
                self.assertTrue(reopen_failures(cold, present_cookie=True))

    def test_independent_inspections_need_new_challenges(self):
        reports = [group("ios-" + tag + "-" + mode, mode) for tag in ("one", "two") for mode in ("control", "guarded")]
        for n, report in enumerate(reports):
            report["history"] = {"seed": {"workers": {"child": {"marker": f"{n:032x}"}}},
                                 "presentCookie": {"preservation": {"challenge": "reused"}}}
        with patch("child_network.reopen_failures", return_value=[]):
            self.assertIn("expected independent host readback challenges",
                          check_collection("ios", reports, present_cookie=True))

    def test_refusal_cannot_load_and_cold_admission_needs_fresh_partition_evidence(self):
        for phase, field, bad in (("refused", "guestLoads", 1), ("refused", "recordMatched", True),
                                  ("refused", "receipts", [{"path": "/child-fetch"}]),
                                  ("seed", "recorded", False), ("seed", "pid", 103),
                                  ("cold", "store", "other"), ("cold", "priorRecord", ""),
                                  ("cold", "admission", {"empty": True, "policyDisallowed": True})):
            r = collection()
            target = r if phase == "cold" else r["history"][phase]
            target[field] = bad
            with self.subTest(phase=phase, field=field):
                self.assertTrue(reopen_failures(r))
        for phase in ("seed", "cold"):
            r = collection()
            target = r if phase == "cold" else r["history"]["seed"]
            target["workers"]["child"]["marker"] = ""
            self.assertTrue(reopen_failures(r))
            r = collection()
            target = r if phase == "cold" else r["history"]["seed"]
            target["workers"]["entry"]["registrationAvailable"] = True
            self.assertTrue(reopen_failures(r))
