import json
import unittest

from check import ROOT, classify, cleanup_failures, continuity_failures


class WebViewRetirementTests(unittest.TestCase):
    def test_locality_requires_live_host_and_unrelated_controls(self):
        report = json.loads((ROOT / "results/android-unknown-dec04.json").read_text())
        report["scenario"] = "locality"
        self.assertIn("H and U control observations are required", classify(report))

    def test_invalid_policy_retires_a_with_the_real_deny_and_empty_cookie_observations(self):
        report = json.loads((ROOT / "results/android-host-locality.json").read_text())
        report["scenario"] = "invalid-policy"
        report["inspections"].update(a3Native={"accept": False, "present": False},
                                     a3={"accept": True, "present": False})
        self.assertEqual(classify(report), [])

        report["inspections"]["a3Native"]["accept"] = True
        self.assertIn("initial and subsequent native inspection results differ", classify(report))

    def test_unavailable_cookie_presence_retires_only_its_profile(self):
        report = json.loads((ROOT / "results/android-profile-retirement.json").read_text())
        report["scenario"] = "unknown"
        del report["writer"]
        report["inspections"]["a3"] = {"accept": False}
        report["events"].remove("a:write-complete")
        report["events"][report["events"].index("a3:present")] = "a3:unknown"
        report["preservedA"].update(cookie=None, state={"accept": False, "present": False})

        self.assertEqual(classify(report), [])
        report["inspections"]["a3"]["present"] = False
        self.assertIn("initial and subsequent native inspection results differ", classify(report))

    def test_logical_invalidation_does_not_substitute_for_destroying_both_views(self):
        destroyed = {
            "live": False, "loads": 1, "retireCalls": 1, "destroyed": True,
            "attached": False, "groupInactiveAtDestroy": True,
        }
        refused = {
            "live": False, "loads": 0, "retireCalls": 1, "destroyed": False,
            "attached": False, "groupInactiveAtDestroy": False,
        }
        states = {
            "a1": dict(destroyed),
            "a2": dict(destroyed, destroyed=False, attached=True),
            "a3": dict(refused),
            "a4": dict(refused),
        }

        self.assertEqual(cleanup_failures(states), ["a2: admitted WebView teardown differs"])
        states["a2"] = dict(destroyed)
        self.assertEqual(cleanup_failures(states), [])

    def test_a_replacement_document_is_not_continuity_for_b(self):
        before = {
            "name": "b1", "origin": "https://mp-example-b.invalid", "marker": "example-b",
            "instance": "first-document", "cookie": "", "pulse": 1,
        }
        after = dict(before, instance="replacement-document", pulse=2)
        self.assertEqual(continuity_failures(before, after), ["b1: original document did not continue"])
        self.assertEqual(continuity_failures(before, dict(before, pulse=2)), [])
