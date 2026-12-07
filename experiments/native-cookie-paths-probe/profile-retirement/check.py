"""Verify C10 profile retirement and independent WebView continuity."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT.parent))
from probe_support.source_archive import archived_source_fingerprints
from retirement_locality import LOCALITY_SCENARIOS, LOCALITY_SOURCES, ROLES, SCENARIOS, locality_failures

DESTROYED = {
    "live": False, "loads": 1, "retireCalls": 1, "destroyed": True,
    "attached": False, "groupInactiveAtDestroy": True,
}
REFUSED = {
    "live": False, "loads": 0, "retireCalls": 1, "destroyed": False,
    "attached": False, "groupInactiveAtDestroy": False,
}
PENDING = dict(REFUSED, live=True, retireCalls=0)
LIVE = dict(PENDING, loads=1, attached=True)
EMPTY_COOKIE_STATE = {"accept": False, "present": False}
PRESENT_COOKIE_STATE = {"accept": False, "present": True}
COOKIE_MARKER = "mp_retirement=fixture"


def cleanup_failures(states):
    failures = []
    for name in ("a1", "a2"):
        if states.get(name) != DESTROYED:
            failures.append(f"{name}: admitted WebView teardown differs")
    for name in ("a3", "a4"):
        if states.get(name) != REFUSED:
            failures.append(f"{name}: new admission was not refused before a guest load")
    return failures


def continuity_failures(before, after):
    pulse = after.get("pulse")
    initial_pulse = before.get("pulse")
    if (not before.get("instance") or type(pulse) is not int or type(initial_pulse) is not int
            or pulse <= initial_pulse or after != dict(before, pulse=pulse)):
        return ["b1: original document did not continue"]
    return []


def classify(report):
    run = report["run"]
    scenario = report.get("scenario", "present")
    if scenario not in SCENARIOS:
        return ["unexpected retirement scenario"]
    wrote_cookie = scenario == "present"
    invalid_policy = scenario == "invalid-policy"
    retained_cookie_state = PRESENT_COOKIE_STATE if wrote_cookie else EMPTY_COOKIE_STATE
    cookie = COOKIE_MARKER if wrote_cookie else None
    profiles = {key: f"profile-retirement-{run}-{key}" for key in ("a", "b")}
    origins = {key: f"https://mp-{run}-{key}.invalid" for key in ("a", "b")}
    failures = []
    if report.get("complete") is not True or not all(report.get(field) for field in ("sdk", "release", "provider", "pid")):
        failures.append("native collection did not complete")
    if report.get("profiles") != {key: {"name": profiles[key], "origin": origins[key]} for key in profiles}:
        failures.append("the assigned profiles or origins differ")
    initial = report.get("initial", {})
    if set(initial) != {"a1", "a2", "b1"}:
        failures.append("initial WebView samples differ")
    for name in ("a1", "a2", "b1"):
        sample = initial.get(name, {})
        document = sample.get("document", {})
        key = name[0]
        if sample.get("state") != LIVE or sample.get("profile") != profiles[key]:
            failures.append(f"{name}: initial attached WebView state differs")
        if (document.get("name") != name or document.get("origin") != origins[key]
                or document.get("marker") != f"{run}-{key}" or document.get("cookie") != ""
                or not document.get("instance") or type(document.get("pulse")) is not int
                or document["pulse"] <= 0):
            failures.append(f"{name}: initial fixture document evidence differs")
    if not wrote_cookie:
        if "writer" in report:
            failures.append("the injected recheck must have no fixture cookie write")
    elif report.get("writer") != {"callback": True, "state": PRESENT_COOKIE_STATE, "cookie": COOKIE_MARKER}:
        failures.append("the completed native cookie write was not observed under deny")
    if report.get("pending") != {"a3": PENDING, "a1": LIVE, "a2": LIVE}:
        failures.append("a3 was not pending without a load during the live recheck")
    expected_inspections = {name: EMPTY_COOKIE_STATE for name in ("a1", "a2", "b1")}
    expected_inspections["a3"] = PRESENT_COOKIE_STATE if wrote_cookie else {"accept": False}
    if invalid_policy:
        expected_inspections["a3Native"] = EMPTY_COOKIE_STATE
        expected_inspections["a3"] = {"accept": True, "present": False}
    inspections = report.get("inspections", {})
    if (inspections != expected_inspections or inspections["a3"]["accept"] is not invalid_policy
            or (invalid_policy and (inspections["a3Native"]["accept"] is not False
                                    or inspections["a3Native"]["present"] is not False))):
        failures.append("initial and subsequent native inspection results differ")
    states = report.get("states", {})
    failures.extend(cleanup_failures(states))
    if states.get("b1") != LIVE or report.get("bPolicy") != EMPTY_COOKIE_STATE:
        failures.append("the separate B view or its browser cookie state changed")
    failures.extend(continuity_failures(initial.get("b1", {}).get("document", {}), report.get("continuedB", {})))
    preserved = {
        "profile": profiles["a"], "marker": f"{run}-a", "origin": origins["a"], "nonceMatched": True,
        "unexpectedRequests": [], "cookie": cookie, "state": retained_cookie_state,
    }
    if report.get("preservedA") != preserved:
        failures.append("the original A profile's data preservation was not established")
    expected_events = [f"{name}:{event}" for name in ("a1", "a2", "b1") for event in ("inspect", "empty", "load")]
    if wrote_cookie:
        expected_events.append("a:write-complete")
    verdict = "present" if wrote_cookie else "unknown"
    expected_events.extend(["a3:inspect", "a3:pending", f"a3:{verdict}",
                            "a1:destroy", "a2:destroy", "a3:refuse", "a4:refuse"])
    if scenario in LOCALITY_SCENARIOS:
        expected_events[:0] = [f"{role}:before" for role in ROLES]
        expected_events.extend(f"{role}:after" for role in ROLES)
        failures.extend(locality_failures(report, {"H": "Default", "U": f"profile-retirement-{run}-u"}))
    if report.get("events") != expected_events:
        failures.append("admission, inspection or cleanup order differs")
    if report.get("loader") != ["a1", "a2", "b1"]:
        failures.append("guest document receipts differ")
    if report.get("retiredAccess") != {"a1": False, "a2": False}:
        failures.append("a retired handle can still select its WebView")
    return failures


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_fingerprints():
    experiments = ROOT.parent.parent
    wrapper = experiments / "android-origin-probe"
    android = ROOT / "android"
    files = [
        *LOCALITY_SOURCES,
        ROOT / "check.py", ROOT / "run_probe.py", ROOT.parent / "runner.py",
        ROOT.parent / "worker-admission/store.js",
        experiments / "probe_support/source_archive.py",
        experiments / "native-cookie-admission-probe/android/app/src/main/java/org/moonpool/cookieadmission/AdmissionGate.java",
        experiments / "native-cookie-admission-probe/android/app/src/main/res/xml/network_security_config.xml",
        wrapper / "gradlew", wrapper / "gradle/wrapper/gradle-wrapper.jar",
        wrapper / "gradle/wrapper/gradle-wrapper.properties",
        android / "settings.gradle", android / "build.gradle", android / "gradle.properties",
        android / "app/build.gradle", android / "app/src/main/AndroidManifest.xml",
    ]
    files.extend(path for path in (android / "app/src/main/java").rglob("*.java") if path.is_file())
    return {Path(os.path.relpath(path, ROOT)).as_posix(): sha(path) for path in sorted(files)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--source-archive", type=Path, help="Verify against the report's archived sources")
    args = parser.parse_args()
    report = json.loads(args.report.read_text())
    probe = ROOT.relative_to(ROOT.parents[2]).as_posix()
    sources = archived_source_fingerprints(args.source_archive, probe) if args.source_archive else source_fingerprints()
    if report["build"]["sources"] != sources:
        raise RuntimeError("Changed build sources")
    if report["installedArtifactSha256"] != report["build"]["artifactSha256"]:
        raise RuntimeError("Installed APK differs")
    failures = classify(report)
    for issue in failures:
        print(issue)
    print(f"{args.report.stem}: {len(failures)} failures")
    raise SystemExit(int(bool(failures)))


if __name__ == "__main__":
    main()
