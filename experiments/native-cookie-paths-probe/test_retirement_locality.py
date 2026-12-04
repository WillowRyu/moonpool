from copy import deepcopy
from http.client import HTTPSConnection
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory
import unittest

from retirement_locality import locality_failures, locality_server
from server import certificates


class LocalityEvidenceTests(unittest.TestCase):
    def test_receipt_must_contain_each_controls_own_cookies_after_retirement(self):
        run = "android-locality-test"
        partitions = {"H": "Default", "U": f"profile-retirement-{run}-u"}
        report = {"run": run, "controls": {}, "receipts": []}
        final_receipts = []
        for role, partition in partitions.items():
            first = f"mp_c10_before=fixture-{role}"
            both = f"{first}; mp_c10_after=fixture-{role}"
            state = {
                "partition": partition, "attached": True, "policyAllows": True,
                "instance": f"{role}-document", "status": 204,
            }
            report["controls"][role] = {
                "before": dict(state, ordinal=1, beforeCookies="", immediateCookies=first, afterCookies=first),
                "after": dict(state, ordinal=2, beforeCookies=first, immediateCookies=first, afterCookies=both),
            }
            common = dict(run=run, role=role, host="localhost", tls=True, method="GET")
            report["receipts"].extend([
                dict(common, path=f"/c10/{run}/page", phase="page", cookie=""),
                dict(common, path=f"/c10/{run}/receipt", phase="before", cookie=first),
            ])
            final_receipts.append(dict(common, path=f"/c10/{run}/receipt", phase="after", cookie=both))
        report["receipts"].extend(final_receipts)

        self.assertEqual(locality_failures(report, partitions), [])
        swapped = deepcopy(report)
        swapped["receipts"][-1]["cookie"] = final_receipts[0]["cookie"]
        self.assertIn("U after: HTTPS receipt differs", locality_failures(swapped, partitions))
        reloaded = deepcopy(report)
        reloaded["controls"]["H"]["after"]["instance"] = "replacement-document"
        self.assertIn("H: original document did not continue", locality_failures(reloaded, partitions))
        unreadable = deepcopy(report)
        unreadable["controls"]["H"]["after"]["afterCookies"] = "mp_c10_before=fixture-H"
        self.assertIn("H after: live view or cookie observation differs", locality_failures(unreadable, partitions))

    def test_server_records_the_received_cookie_for_the_owned_run(self):
        run = "android-locality-server"
        with TemporaryDirectory() as directory:
            tls = Path(directory)
            certificates(tls)
            context = ssl.create_default_context(cafile=str(tls / "ca.pem"))
            with locality_server(run, tls) as (port, receipts):
                https = HTTPSConnection("localhost", port, context=context, timeout=5)
                self.addCleanup(https.close)
                https.request("GET", f"/c10/{run}/page?role=H")
                response = https.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn(b"c10Control", response.read())
                marker = "mp_c10_before=fixture-H"
                https.request("GET", f"/c10/{run}/receipt?role=H&phase=before", headers={"Cookie": marker})
                response = https.getresponse()
                self.assertEqual((response.status, response.read()), (204, b""))
                https.request("GET", "/c10/other-run/receipt?role=H&phase=before", headers={"Cookie": marker})
                response = https.getresponse()
                self.assertEqual(response.status, 404)
                response.read()
                self.assertEqual([(row["phase"], row["cookie"], row["tls"]) for row in receipts],
                                 [("page", "", True), ("before", marker, True)])
