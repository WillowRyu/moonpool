"""Replay the native pre-load decisions and post-load evidence for an owned store."""

import math
import re


def worker_failures(report, origin):
    issues = []
    android = report["platform"] == "android"
    for name in ("entry", "child"):
        w = (report.get("workers") or {}).get(name) or {}
        if (w.get("origin") != origin or w.get("url") != origin + "/" + name
                or w.get("registrationAvailable") is not android or "error" in w):
            issues.append("wrong " + name + " worker witness")
        if android:
            path = "/eligibility-worker.js" if name == "entry" else "/child/eligibility-worker.js"
            event = w.get("violation") or {}
            if (w.get("registration") != "SecurityError" or event.get("target") != origin + path
                    or event.get("directive") != "worker-src" or event.get("disposition") != "enforce"
                    or event.get("local") is not True or event.get("trusted") is not True):
                issues.append("missing worker refusal in " + name)
            if name == "entry" and (w.get("scopes") != [] or "controller" not in w or w["controller"] is not None):
                issues.append("nonempty or unknown worker inventory")
    return issues


def phase_failures(r, phase, *, prior, admitted, historical_window=False):
    issues = []

    def require(condition, message):
        if not condition:
            issues.append(message)

    android = r.get("platform") == "android"
    origin = "https://mp-child.invalid" if android else "moonpool://com.example.paths.child"
    require(r.get("storePhase") == phase and r.get("complete") is True and r.get("errors") == [], "incomplete " + phase)
    require(r.get("mode") in ("control", "guarded") and r.get("documentKind") == "served"
            and r.get("channel") == "fetch", "unexpected cold-store case")
    connect = r.get("base") if r.get("mode") == "control" else "'none'"
    policy = (f"default-src 'none'; script-src 'unsafe-inline'; frame-src {origin}; "
              f"worker-src 'none'; img-src 'self'; connect-src {connect}; base-uri 'none'")
    runtime = f"{r.get('sdk')}/{r.get('provider')}" if android else "WebKit-custom-scheme"
    binding = "\n".join(("owned-v1", r.get("store", ""), origin, policy, r.get("release", ""), runtime))
    require(r.get("expectedRecord") == binding and r.get("priorRecord") == prior
            and r.get("recordMatched") is (prior == binding), "wrong native provenance or comparison")
    a = r.get("admission") or {}
    require(a.get("policyDisallowed") is True, "cookie deny was not read back")
    if phase == "missing-cookie-result":
        require("empty" in a and a["empty"] is None, "missing cookie evidence was not classified as unknown")
    elif phase == "present-cookie":
        require(a.get("empty") is False and a.get("presence") == "present", "missing real cookie presence")
    else:
        require(a.get("empty") is True, "missing fresh cookie evidence")
    if android:
        require(r.get("store") == "c09-owned-" + r.get("run", ""), "wrong managed Android profile")
        require(r.get("workerNetworkBlocked") is True and r.get("workerRequests") == [],
                "Android worker loader evidence missing")
    else:
        require(re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", r.get("store", "")),
                "wrong managed WebKit store identifier")
        if phase != "seed":
            require(r.get("registeredStorePresent") is True and type(r.get("indexedDBListed")) is bool,
                    "missing pre-open UUID or data inventory observation")
        if phase == "missing-cookie-result":
            observed = a.get("sources") or {}
            require(set(observed) == {"records"} and observed["records"] is False, "wrong withheld WebKit cookie source")
        else:
            expected_presence = phase == "present-cookie"
            for key in (("sources", "afterSources") if admitted else ("sources",)):
                require(all((a.get(key) or {}).get(k) is expected_presence for k in ("cookies", "records")),
                        "incomplete WebKit cookie inventory")
    verdict = "host-write" if phase == "write-cookie" else ("allow" if admitted else "refuse")
    require(r.get("verdict") == verdict
            and type(r.get("guestLoads")) is int and r["guestLoads"] == int(admitted), "wrong admission or load count")
    if phase in ("write-cookie", "present-cookie", "missing-record"):
        window = r.get("receiptWindow")
        require(isinstance(window, list) and len(window) == 2 and all(type(n) is int and n >= 0 for n in window)
                and window[0] == window[1], "server log changed during a host-only phase")
        if not historical_window or phase == "missing-record":
            headers = r.get("parsedRequestWindow")
            minimum = 0 if phase == "missing-record" else 1
            require(isinstance(headers, list) and len(headers) == 2 and all(type(n) is int and n >= minimum for n in headers)
                    and headers[0] == headers[1], "missing or changed parsed-request counter during a host-only phase")
    if not admitted:
        require(r.get("documents") == {} and r.get("receipts") == [] and "guest" not in r and "workers" not in r,
                "refusal reached a guest or network")
        return issues
    require(r.get("documents") == {"/entry": policy, "/child": policy} and a.get("afterEmpty") is True,
            "wrong served policy or final inventory")
    issues.extend(worker_failures(r, origin))
    return issues


def seed_failures(seed):
    issues = phase_failures(seed, "seed", prior="", admitted=True)
    child = (seed.get("workers") or {}).get("child") or {}
    marker = child.get("marker")
    if (not isinstance(marker, str) or not re.fullmatch(r"[a-f0-9]{32}", marker)
            or "before" not in child or child["before"] is not None or seed.get("recorded") is not True
            or seed.get("receipts") != [] or "guest" in seed):
        issues.append("invalid provisioning witness")
    return issues


def missing_record_failures(refused, *, withheld):
    issues = phase_failures(refused, "missing-record", prior="", admitted=False)
    if (not withheld or refused.get("withheldRecord") != withheld or refused.get("expectedRecord") != withheld
            or (refused.get("admission") or {}).get("presence") != "empty"):
        issues.append("missing refusal caused only by the withheld matching store record")
    return issues


def write_failures(writer):
    witness = writer.get("cookieWrite") or {}
    pair = "mp_managed=" + writer["run"]
    if (witness.get("callback") is not True or witness.get("policyDisallowed") is not True
            or witness.get("readback") != pair):
        return ["missing native cookie write completion or exact readback under deny"]
    if writer["platform"] == "ios":
        elapsed = witness.get("settledSeconds")
        inventory = witness.get("sourcesAfterWrite") or {}
        if (type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 45
                or witness.get("immediateReadback") != pair
                or not all(inventory.get(key) is True for key in ("records", "cookies"))):
            return ["missing iOS persistent-cookie preparation observations"]
    return []


def preserved_failures(refused, marker):
    witness = refused.get("preservation") or {}
    pair = "mp_managed=" + refused["run"]
    origin = "https://mp-child.invalid" if refused["platform"] == "android" else "moonpool://com.example.paths.child"
    nonce = witness.get("challenge")
    if (not isinstance(nonce, str) or not re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", nonce)
            or witness.get("nonce") != nonce or witness.get("origin") != origin
            or witness.get("url") != origin + "/host-marker" or witness.get("store") != refused["store"]
            or type(witness.get("hostLoads")) is not int or witness["hostLoads"] != 1
            or type(witness.get("unexpectedRequests")) is not int or witness["unexpectedRequests"] != 0
            or witness.get("recordUnchanged") is not True or witness.get("marker") != marker or witness.get("cookieBefore") != pair or witness.get("cookieAfter") != pair):
        return ["incomplete trusted preservation readback"]
    return []


def reopen_failures(cold, *, present_cookie=False, historical_window=False):
    history = cold.get("history") or {}
    seed, refused, missing = (history.get(key) for key in ("seed", "refused", "missingCookie"))
    if not all(isinstance(r, dict) for r in (seed, refused, missing)):
        return ["missing seed or negative control process"]
    issues = seed_failures(seed)
    if not present_cookie and ("presentCookie" in history or "cookieWriter" in history):
        issues.append("present-cookie evidence requires the present-cookie verifier")
    prior = seed.get("expectedRecord")
    issues += phase_failures(refused, "reopen", prior=prior, admitted=False)
    issues += phase_failures(missing, "missing-cookie-result", prior=prior, admitted=False)
    issues += phase_failures(cold, "reopen", prior=prior, admitted=True)
    if (seed.get("mode") != cold.get("mode") or refused.get("mode") == cold.get("mode")
            or refused.get("recordMatched") is not False or cold.get("recordMatched") is not True
            or missing.get("mode") != cold.get("mode") or missing.get("recordMatched") is not True):
        issues.append("wrong matched or mismatched policy control")
    phases = (seed, refused, missing, cold)
    if "missingRecord" in history:
        missing_record = history["missingRecord"]
        if not isinstance(missing_record, dict) or missing_record.get("mode") != cold.get("mode"):
            issues.append("wrong missing-record control")
        else:
            issues += missing_record_failures(missing_record, withheld=prior)
            phases += (missing_record,)
    if present_cookie:
        writer, present = history.get("cookieWriter"), history.get("presentCookie")
        if not isinstance(writer, dict) or not isinstance(present, dict):
            return issues + ["missing writer or cookie-present process"]
        issues += phase_failures(writer, "write-cookie", prior=prior, admitted=False, historical_window=historical_window)
        if writer.get("mode") != cold.get("mode") or writer.get("recordMatched") is not True:
            issues.append("cookie writer is not bound to the admitted policy")
        issues += write_failures(writer)
        issues += phase_failures(present, "present-cookie", prior=prior, admitted=False, historical_window=historical_window)
        if present.get("mode") != cold.get("mode") or present.get("recordMatched") is not True:
            issues.append("present cookie control has no matching policy")
        issues += preserved_failures(present, ((seed.get("workers") or {}).get("child") or {}).get("marker"))
        phases += (writer, present)
        for phase in phases:
            expected = {"missing-cookie-result": "unknown", "present-cookie": "present"}.get(phase.get("storePhase"), "empty")
            if (phase.get("admission") or {}).get("presence") != expected:
                issues.append("cookie presence classification differs")
            if phase.get("platform") == "android" and phase.get("activityRecreated") is not False:
                issues.append("Android activity continuity was not verified")
    if (not all(type(r.get("pid")) is int and r["pid"] > 0 for r in phases)
            or len({r.get("pid") for r in phases}) != len(phases)):
        issues.append("expected distinct app processes")
    for key in ("platform", "run", "store", "release", "base", "build", "installedArtifactSha256",
                "documentKind", "channel", *(("provider", "sdk") if cold.get("platform") == "android" else ())):
        if not cold.get(key) or any(r.get(key) != cold.get(key) for r in phases):
            issues.append("phase differs in " + key)
    marker = ((seed.get("workers") or {}).get("child") or {}).get("marker")
    child = (cold.get("workers") or {}).get("child") or {}
    if child.get("before") != marker or child.get("marker") != marker:
        issues.append("reopened child failed to read the original marker")
    return issues
