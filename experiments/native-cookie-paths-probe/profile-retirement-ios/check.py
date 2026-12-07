"""Verify shared-store retirement and independent WKWebView continuity."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT.parent))
from probe_support.source_archive import archived_source_fingerprints
from retirement_locality import LOCALITY_SCENARIOS, LOCALITY_SOURCES, ROLES, SCENARIOS, locality_failures

IOS_LOCALITY_SCENARIOS = (*LOCALITY_SCENARIOS, "source-disagreement")
IOS_SCENARIOS = (*SCENARIOS, "source-disagreement")
A3_OVERRIDES = {
    "invalid-policy": {"policyDisallowed": False},
    "source-disagreement": {"records": True},
}

RELEASED = {
    "live": False, "loads": 1, "retireCalls": 1, "released": True,
    "attached": False, "groupInactiveAtRelease": True,
}
REFUSED = {
    "live": False, "loads": 0, "retireCalls": 1, "released": False,
    "attached": False, "groupInactiveAtRelease": False,
}
PENDING = dict(REFUSED, live=True, retireCalls=0)
LIVE = dict(PENDING, loads=1, attached=True)
EMPTY_COOKIE_STATE = {"policyDisallowed": True, "records": False, "cookies": False, "fixturePresent": False}
PRESENT_COOKIE_STATE = {"policyDisallowed": True, "records": True, "cookies": True, "fixturePresent": True}


def retirement_failures(states):
    failures = []
    for name in ("a1", "a2"):
        if states.get(name) != RELEASED:
            failures.append(f"{name}: admitted WebView retirement differs")
    for name in ("a3", "a4"):
        if states.get(name) != REFUSED:
            failures.append(f"{name}: new admission was not refused before a guest load")
    return failures


def cookie_verdict(sample):
    records = sample.get("records")
    cookies = sample.get("cookies")
    if (sample.get("policyDisallowed") is not True
            or type(records) is not bool or type(cookies) is not bool or records != cookies):
        return "unknown"
    return "present" if records else "empty"


def classify(report, *, expect_cleared_weak_references=False):
    failures = []
    run = report["run"]
    scenario = report.get("scenario", "present")
    if scenario not in IOS_SCENARIOS:
        return ["unexpected retirement scenario"]
    wrote_cookie = scenario == "present"
    evidence_override = A3_OVERRIDES.get(scenario)
    verdict = "present" if wrote_cookie else "unknown"
    retained_cookie_state = PRESENT_COOKIE_STATE if wrote_cookie else EMPTY_COOKIE_STATE
    if (report.get("complete") is not True or report.get("platform") != "ios" or report.get("initializedWebKit") is not True
            or not all(report.get(key) for key in ("release", "pid"))):
        failures.append("native collection or WebKit initialization did not complete")
    origins = {key: f"moonpool://com.example.retirement.{run}.{key}" for key in ("a", "b")}
    stores = report.get("stores", {})
    identifiers = {key: stores.get(key, {}).get("id", "") for key in origins}
    try:
        uuids = {UUID(value) for value in identifiers.values()}
    except (TypeError, ValueError, AttributeError):
        uuids = set()
    if (len(uuids) != 2 or UUID(int=0) in uuids
            or stores != {key: {"id": identifiers[key], "origin": origins[key]} for key in origins}):
        failures.append("the assigned persistent stores or origins differ")

    initial = report.get("initial", {})
    if set(initial) != {"a1", "a2", "b1"}:
        failures.append("initial WebView samples differ")
    for name in ("a1", "a2", "b1"):
        sample = initial.get(name, {})
        document = sample.get("document", {})
        key = name[0]
        if sample.get("state") != LIVE or sample.get("store") != identifiers[key]:
            failures.append(f"{name}: initial attached WebView state differs")
        if (document.get("name") != name or document.get("origin") != origins[key]
                or document.get("marker") != f"{run}-{key}" or document.get("cookie") != ""
                or not document.get("instance") or type(document.get("pulse")) is not int or document["pulse"] <= 0):
            failures.append(f"{name}: initial fixture document evidence differs")

    if not wrote_cookie:
        if "writer" in report:
            failures.append("the injected recheck must have no fixture cookie write")
    elif report.get("writer") != {"completed": True, "name": "mp_retirement", "value": "fixture"}:
        failures.append("the fixture write did not complete")
    if report.get("pending") != {"a3": PENDING, "a1": LIVE, "a2": LIVE}:
        failures.append("a3 was not pending without a load during the live recheck")
    inspections = report.get("inspections", {})
    expected = {name: EMPTY_COOKIE_STATE for name in ("a1", "a2", "b1")}
    expected["a3"] = PRESENT_COOKIE_STATE if wrote_cookie else {"policyDisallowed": True, "records": False}
    if evidence_override:
        expected["a3Native"] = EMPTY_COOKIE_STATE
        expected["a3"] = dict(EMPTY_COOKIE_STATE, **evidence_override)
    if (inspections != expected or any(type(value) is not bool for state in inspections.values() for value in state.values())
            or (evidence_override and cookie_verdict(inspections["a3Native"]) != "empty")
            or cookie_verdict(inspections["a3"]) != verdict):
        failures.append("the two native cookie sources or verified policy differ")

    states = report.get("states", {})
    failures.extend(retirement_failures(states))
    if states.get("b1") != LIVE or report.get("bPolicy") != EMPTY_COOKIE_STATE:
        failures.append("the separate B view or browser cookie state changed")
    before = initial.get("b1", {}).get("document", {})
    after = report.get("continuedB", {})
    pulse = after.get("pulse")
    initial_pulse = before.get("pulse")
    if (not before.get("instance") or type(pulse) is not int or type(initial_pulse) is not int
            or pulse <= initial_pulse or after != dict(before, pulse=pulse)):
        failures.append("b1: the original document did not continue")
    retained = {
        "store": identifiers["a"], "origin": origins["a"], "marker": f"{run}-a",
        "nonceMatched": True, "hostReceipts": 1, "cookieState": retained_cookie_state,
    }
    if report.get("preservedA") != retained:
        failures.append("the original A store's data preservation was not established")
    expected_events = [f"{name}:{event}" for name in ("a1", "a2", "b1") for event in ("inspect", "empty", "load")]
    if wrote_cookie:
        expected_events.append("a:write-complete")
    expected_events.extend(["a3:inspect", "a3:pending", f"a3:{verdict}",
                            "a1:release", "a2:release", "a3:refuse", "a4:refuse"])
    if scenario in IOS_LOCALITY_SCENARIOS:
        expected_events[:0] = [f"{role}:before" for role in ROLES]
        expected_events.extend(f"{role}:after" for role in ROLES)
        store = report.get("controls", {}).get("U", {}).get("before", {}).get("partition", "")
        try:
            unrelated = UUID(store)
            if unrelated in uuids or unrelated.int == 0:
                failures.append("U must use a separate identified store")
        except (TypeError, ValueError, AttributeError):
            failures.append("U must use a separate identified store")
        failures.extend(locality_failures(report, {"H": "default", "U": store}))
    if report.get("events") != expected_events:
        failures.append("admission, inspection or retirement order differs")
    if report.get("loader") != ["a1", "a2", "b1"]:
        failures.append("guest document receipts differ")
    if report.get("retiredAccess") != {"a1": False, "a2": False}:
        failures.append("a retired handle can still select its WebView")
    weak = report.get("weakReferencesCleared", {})
    if set(weak) != {"a1", "a2"} or any(type(value) is not bool for value in weak.values()):
        failures.append("the post-release weak-reference observation is missing")
    elif (not wrote_cookie or expect_cleared_weak_references) and not all(weak.values()):
        failures.append("both weak references must clear")
    return failures


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_fingerprints():
    experiments = ROOT.parent.parent
    files = [
        *LOCALITY_SOURCES,
        ROOT / "check.py", ROOT / "run_probe.py", ROOT / "Probe.swift", ROOT / "CookiePresence.swift", ROOT / "guest.js",
        ROOT.parent / "runner.py", ROOT.parent / "worker-admission/store.js",
        experiments / "native-cookie-admission-probe/ios/AdmissionGate.swift",
        experiments / "probe_support/source_archive.py",
    ]
    return {Path(os.path.relpath(path, ROOT)).as_posix(): sha(path) for path in sorted(files)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--expect-cleared-weak-references", action="store_true",
                        help="Require the observed A1 and A2 weak references to clear")
    parser.add_argument("--source-archive", type=Path, help="Verify against the report's archived sources")
    args = parser.parse_args()
    report = json.loads(args.report.read_text())
    probe = ROOT.relative_to(ROOT.parents[2]).as_posix()
    sources = archived_source_fingerprints(args.source_archive, probe) if args.source_archive else source_fingerprints()
    if report["build"]["sources"] != sources:
        raise RuntimeError("Changed build sources")
    if report["installedArtifactSha256"] != report["build"]["artifactSha256"]:
        raise RuntimeError("Installed simulator app differs")
    failures = classify(report, expect_cleared_weak_references=args.expect_cleared_weak_references)
    for issue in failures:
        print(issue)
    print(f"{args.report.stem}: {len(failures)} failures")
    raise SystemExit(int(bool(failures)))


if __name__ == "__main__":
    main()
