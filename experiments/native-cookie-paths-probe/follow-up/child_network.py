"""Replay two control/guarded pairs for a C09 child document."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from reopen_evidence import reopen_failures
from check import ROOT, ROUTES, sources

MODES = ("control", "guarded")
CHANNELS = ("fetch", "xhr", "beacon", "socket", "eventsource")
REPLACEMENTS = ("blank-navigation", "srcdoc-navigation")
REPLACEMENT_REDIRECTS = tuple(f"{kind}-redirects" for kind in REPLACEMENTS)
INITIAL_AND_NESTED_REDIRECTS = ("blank-redirects", "srcdoc-redirects", "nested-redirects")
REDIRECT_DOCUMENT_KINDS = ("served-redirects", *REPLACEMENT_REDIRECTS, *INITIAL_AND_NESTED_REDIRECTS)
DOCUMENT_KINDS = ("served", "srcdoc", "blank", "nested", *REPLACEMENTS, *REDIRECT_DOCUMENT_KINDS)


def check_group(platform, report, kind="served", *, channel="fetch", legacy=False, reopened=False, present_cookie=False, historical_window=False):
    problems = []

    def require(condition, message):
        if not condition:
            problems.append(message)

    if reopened or present_cookie:
        problems.extend(reopen_failures(report, present_cookie=present_cookie, historical_window=historical_window))
    else:
        require("storePhase" not in report and "history" not in report, "unexpected cold-store evidence")
    run, mode, base = (report.get(key, "") for key in ("run", "mode", "base"))
    document_kind = kind
    redirects = document_kind in REDIRECT_DOCUMENT_KINDS
    if redirects:
        kind = document_kind.removesuffix("-redirects")
    origin = "https://mp-child.invalid" if platform == "android" else "moonpool://com.example.paths.child"
    entry = origin + "/entry"
    inherited = kind in ("srcdoc", "blank", *REPLACEMENTS)
    parent_url = origin + "/child" if kind == "nested" else entry
    child = origin + ("/grandchild" if kind == "nested" else "/child")
    if inherited:
        child = "about:" + kind.removesuffix("-navigation")
    require((legacy and channel == "fetch" and document_kind == "served" and "documentKind" not in report)
            or report.get("documentKind") == document_kind,
            "unexpected child document kind")
    require(report.get("channel", "fetch") == channel, "unexpected request channel")
    route = "/child-" + channel
    endpoint = base.replace("https://", "wss://", 1) if channel == "socket" else base
    target = f"{endpoint}{route}?run={run}&case={channel}"
    require(report.get("platform") == platform and mode in MODES and run.startswith(platform + "-")
            and re.fullmatch(r"https://localhost:[1-9][0-9]{0,4}", base), "invalid group identity or endpoint")
    require(report.get("complete") is True and report.get("errors") == [], "incomplete collection")
    require(report.get("store") and report.get("release"), "missing store or runtime identity")
    if platform == "android":
        require(report.get("provider"), "missing WebView version")
    digest = report.get("installedArtifactSha256", "")
    require(re.fullmatch("[a-f0-9]{64}", digest) and report.get("build", {}).get("artifactSha256") == digest,
            "installed build differs")

    gate = report.get("admission", {})
    require(all(gate.get(k) is True for k in ("policyDisallowed", "empty", "afterEmpty")),
            "store admission or readback failed")
    if platform == "ios":
        for key in ("sources", "afterSources"):
            inventory = gate.get(key, {})
            require(all(inventory.get(k) is False for k in ("cookies", "records")), "missing iOS cookie inventory")

    connect = endpoint if mode == "control" else "'none'"
    policy = (f"default-src 'none'; script-src 'unsafe-inline'; frame-src {origin}; "
              f"worker-src 'none'; img-src 'self'; connect-src {connect}; base-uri 'none'")
    documents = {"/entry": policy}
    if kind in ("served", "nested", *REPLACEMENTS):
        documents["/child"] = policy
    if kind == "nested":
        documents["/grandchild"] = policy
    require(report.get("documents") == documents, "document headers differ")
    guest = report.get("guest", {})
    require(guest.get("framed") is True and guest.get("url") == child
            and guest.get("parentUrl") == parent_url, "missing same-origin child start")
    if not legacy:
        require(guest.get("origin") == origin and guest.get("baseURI") == (entry if inherited else child),
                "wrong child origin or document base")
        require(guest.get("imageDecoded") is True, "child image decode failed")
    if kind == "nested":
        chain = guest.get("chain") or {}
        require(chain.get("urls") == [entry, parent_url, child] and chain.get("linkedAtStart") is True
                and chain.get("linkedAtEnd") is True, "missing connected grandchild document chain")
    if kind == "blank":
        proof = guest.get("initialBlank") or {}
        require(proof.get("urlAtAttach") == "about:blank" and all(
            proof.get(key) is True for key in ("sameDocument", "srcAbsent", "srcdocAbsent")),
            "missing initial blank document identity or navigation attributes")
    if kind in REPLACEMENTS:
        navigation = report.get("navigation") or {}
        previous_url = origin + "/child"
        require(navigation.get("previousUrl") == previous_url and navigation.get("replacementUrl") == child
                and navigation.get("documentReplaced") is True and guest.get("sameReplacement") is True,
                "missing served document or replacement identity")
        if kind == "srcdoc-navigation":
            require(navigation.get("previousMarker") == "before-srcdoc" and navigation.get("srcAtReplacement") == previous_url
                    and navigation.get("srcdocMatches") is True and navigation.get("replacementMarker") == "srcdoc-replacement",
                    "missing srcdoc assignment or document marker")
        else:
            require(navigation.get("previousMarker") == "before-blank" and navigation.get("requestedUrl") == child,
                    "missing about:blank navigation or predecessor marker")
    dimensions = (guest.get("imageWidth"), guest.get("imageHeight"))
    require(guest.get("imageUrl") == origin + "/image/direct"
            and all(type(size) is int and size == 1 for size in dimensions), "child image did not decode")
    require(guest.get("cookie") == "", "child cookie inventory differs")
    require(guest.get("target") == target, "unexpected direct request target")
    events = guest.get("events")
    require(isinstance(events, list), "missing CSP event observations")
    if channel == "xhr":
        xhr = guest.get("xhr")
        if not isinstance(xhr, dict):
            xhr = {}
        control_observed = (xhr.get("event") == "load" and xhr.get("status") == 200
                            and xhr.get("body") == "xhr response for " + run and xhr.get("responseUrl") == target)
        refused = (xhr.get("event") == "error" and type(xhr.get("status")) is int
                   and xhr["status"] == 0 and xhr.get("body") == "")
    elif channel == "beacon":
        result = guest.get(channel)
        queued = result.get("queued") if isinstance(result, dict) else None
        control_observed = queued is True
        # The boolean records queue admission; CSP and the POST receipts establish delivery.
        refused = type(queued) is bool
    elif channel in ("socket", "eventsource"):
        result = guest.get(channel)
        if not isinstance(result, dict):
            result = {}
        control_observed = (result.get("opened") is True and result.get("event") == "message"
                            and result.get("data") == f"{channel} {run}"
                            and (channel != "eventsource" or result.get("id") == run))
        security_exception = result.get("event") == "exception" and result.get("name") == "SecurityError"
        refused = result.get("opened") is False and (result.get("event") == "error" or security_exception)
    else:
        control_observed = guest.get("fetch") == "child response"
        refused = guest.get("fetch") == "rejected"
    if mode == "control":
        if (reopened or present_cookie) and platform == "android" and isinstance(events, list):
            # The independent cold worker check may deliver its own CSP event during the fetch.
            worker_event = {"directive": "worker-src", "disposition": "enforce", "trusted": True,
                            "document": child, "localTarget": True, "blocked": origin + "/child/eligibility-worker.js"}
            events = [event for event in events if event != worker_event]
        require(control_observed and events == [], f"direct {channel} control failed")
    else:
        # For inherited documents the event may expose only the URL scheme.
        event_documents = (child, "about") if inherited else (child,)
        require(refused and any(
            e.get("directive") == "connect-src" and e.get("disposition") == "enforce" and e.get("trusted") is True
            and e.get("document") in event_documents and e.get("blocked") == target and (legacy or e.get("localTarget") is True)
            for e in (events or [])), f"missing enforcing child {channel} refusal")

    rows = report.get("receipts", [])
    expected = [("direct", "/static/direct.gif")]
    if redirects:
        results = guest.get("redirectImages")
        if not isinstance(results, dict):
            results = {}
        checks = report.get("redirectChecks")
        valid_checks = isinstance(checks, list) and len(checks) == 2 and all(isinstance(row, dict) for row in checks)
        require(valid_checks, "expected two native redirect decisions")
        for name, final_path, permitted in (("approved", "/static/final.gif", True), ("path", "/denied", False)):
            image = results.get(name, {})
            local_url = origin + "/image/" + name
            size = 1 if permitted else 0
            require(isinstance(image, dict) and image.get("requestedUrl") == local_url and image.get("decoded") is permitted
                    and all(type(image.get(k)) is int and image[k] == size for k in ("width", "height"))
                    and (not permitted or image.get("currentUrl") == local_url), f"{name} redirect image outcome differs")
            decision = [row for row in checks if row.get("image") == name] if valid_checks else []
            target_url = f"{base}{final_path}?run={run}&case={name}"
            require(len(decision) == 1 and decision[0].get("target") == target_url
                    and decision[0].get("allowed") is permitted, f"missing native {name} target decision")
            paths = [row.get("path") for row in rows if row.get("case") == name]
            require(paths == ROUTES[name], f"{name} redirect hop sequence differs")
            expected.extend((name, path) for path in ROUTES[name])
    if mode == "control":
        expected.append((channel, route))
    require(Counter((row.get("case"), row.get("path")) for row in rows) == Counter(expected),
            f"image or direct {channel} HTTPS receipts differ")
    require(all(row.get("run") == run and row.get("tls") is True
                and row.get("method") == ("POST" if row.get("case") == "beacon" else "GET")
                and row.get("host") == "localhost" and row.get("cookie") == "" and "authorization" in row
                and row["authorization"] is None for row in rows), "unexpected receipt identity or credentials")
    if channel == "beacon":
        require(all(row.get("bodyMatches") is True for row in rows if row.get("case") == "beacon"),
                "beacon POST body differs from the run marker")
    if channel == "socket":
        require(all(row.get("upgradeAccepted") is True for row in rows if row.get("case") == "socket"),
                "missing WebSocket upgrade")
    return problems


def check_collection(platform, reports, kind="served", *, channel="fetch", legacy=False, reopened=False,
                     present_cookie=False, historical_window=False, server_receipts=None):
    problems = [f"{report.get('run')}: {problem}" for report in reports
                for problem in check_group(platform, report, kind, channel=channel, legacy=legacy, reopened=reopened, present_cookie=present_cookie,
                                           historical_window=historical_window)]
    if [report.get("mode") for report in reports] != list(MODES) * 2:
        problems.append("expected control, guarded, repeat control and repeat guarded")
    if (reopened or present_cookie) and not problems:
        markers = {r["history"]["seed"]["workers"]["child"]["marker"] for r in reports}
        if len(markers) != 4:
            problems.append("expected distinct seed markers in the four independent stores")
        if present_cookie:
            challenges = {r["history"]["presentCookie"]["preservation"]["challenge"] for r in reports}
            if len(challenges) != 4:
                problems.append("expected independent host readback challenges")
    for control, guarded in zip(reports[::2], reports[1::2]):
        if control.get("base") != guarded.get("base"):
            problems.append("control and guarded request endpoints differ")
    for key in ("store", "run"):
        if len({report.get(key) for report in reports}) != 4:
            problems.append("reused " + key)
    for key in ("installedArtifactSha256", "release", "provider", "build"):
        if any(report.get(key) != reports[0].get(key) for report in reports):
            problems.append("collections differ in " + key)
    if server_receipts is not None:
        rows_by_run = defaultdict(list)
        for row in server_receipts:
            rows_by_run[row["run"]].append(row)
        for report in reports:
            run = report["run"]
            if rows_by_run[run] != report["receipts"]:
                problems.append(f"{run}: captured receipts differ from the server log")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=("android", "ios"))
    parser.add_argument("--document", choices=DOCUMENT_KINDS, default="served")
    parser.add_argument("--channel", choices=CHANNELS, default="fetch")
    parser.add_argument("--reopen", action="store_true")
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument("--present-cookie", action="store_true")
    variant.add_argument("--missing-record", action="store_true", help="require the cold refusal with withheld ownership evidence")
    parser.add_argument("--receipts-log", type=Path, help="compare captures to the independent HTTPS JSONL log by run tag")
    parser.add_argument("reports", type=Path, nargs=4, metavar="REPORT")
    args = parser.parse_args()
    if args.missing_record:
        if args.document != "served" or args.channel != "fetch":
            parser.error("the missing-record recheck collects the served-child fetch pair")
        args.reopen = True
    reports = [json.loads(path.read_text()) for path in args.reports]
    server_receipts = None
    if args.receipts_log:
        with args.receipts_log.open() as log:
            server_receipts = [json.loads(line) for line in log]
    legacy = (args.channel == "fetch" and args.document == "served"
              and all("documentKind" not in report for report in reports))
    archive = ROOT / "results/served-child-sources.zip" if legacy else None
    current = sources(args.platform, archive)
    retained_archive = {
        "served": "served-srcdoc-network-sources.zip",
        "served-redirects": "served-redirects-network-sources.zip",
        "srcdoc": "served-srcdoc-network-sources.zip",
        "blank": "initial-blank-network-sources.zip",
        "blank-navigation": "blank-navigation-network-sources.zip",
        "srcdoc-navigation": "srcdoc-navigation-network-sources.zip",
        "nested": "nested-network-sources.zip",
        **dict.fromkeys(REPLACEMENT_REDIRECTS, "replacement-redirect-sources.zip"),
        **dict.fromkeys(INITIAL_AND_NESTED_REDIRECTS, "initial-and-nested-redirect-sources.zip"),
    }.get(args.document)
    if args.channel != "fetch":
        retained_archive = None
        if args.document == "served":
            if args.channel == "xhr":
                retained_archive = "served-xhr-network-sources.zip"
            elif args.channel in ("beacon", "socket", "eventsource"):
                retained_archive = "served-beacon-stream-sources.zip"
        elif args.channel in ("beacon", "socket", "eventsource") and args.document in ("blank", "srcdoc", "nested", *REPLACEMENTS):
            retained_archive = "replacement-beacon-sources.zip"
        elif args.channel == "xhr" and args.document in ("blank", "srcdoc", *REPLACEMENTS):
            retained_archive = "replacement-beacon-sources.zip"
    candidates = []
    if not args.present_cookie and not legacy:
        if args.missing_record:
            candidates.append("missing-record-sources.zip")
        elif (args.reopen and args.document == "served") or args.document == "served-redirects":
            candidates.append("managed-reopen-sources.zip")
        if not args.reopen and retained_archive:
            candidates.append(retained_archive)
    if args.document == "served" and args.present_cookie:
        candidates.append("replacement-beacon-sources.zip")
    if (args.document == "served" and args.present_cookie) or (args.document, args.channel) == ("nested", "xhr"):
        candidates.append("managed-present-sources.zip")
    historical_window = False
    for name in candidates:
        if reports[0]["build"].get("sources") == current:
            break
        current = sources(args.platform, ROOT / "results" / name)
        historical_window = args.present_cookie and name == "managed-present-sources.zip"
    problems = check_collection(args.platform, reports, args.document, channel=args.channel, legacy=legacy,
                                reopened=args.reopen, present_cookie=args.present_cookie,
                                historical_window=historical_window, server_receipts=server_receipts)
    if args.missing_record and any("missingRecord" not in (report.get("history") or {}) for report in reports):
        problems.append("missing cold refusal with withheld ownership evidence")
    if any(report["build"].get("sources") != current for report in reports):
        problems.append("measured source fingerprints differ")
    if historical_window and not problems:
        print("Archived capture: host-only windows used the handled-method receipt log.")
    for problem in problems:
        print(problem)
    print(f"{args.platform}: {sum(len(r['receipts']) for r in reports)} HTTPS receipts, {len(problems)} failures")
    raise SystemExit(bool(problems))


if __name__ == "__main__":
    main()
