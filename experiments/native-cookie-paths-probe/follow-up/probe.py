"""Build and collect the C09 follow-up on an explicitly owned device."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import time

from check import sha, sources
from reopen_evidence import missing_record_failures, phase_failures, seed_failures, write_failures
from child_network import CHANNELS, DOCUMENT_KINDS, MODES, REDIRECT_DOCUMENT_KINDS, check_group
from https_fixture import ROOT, TLS_DIR, certificates
from runner import command, poll

EXPERIMENTS = ROOT.parent.parent
ADMISSION = EXPERIMENTS / "native-cookie-admission-probe"
LOCAL = ROOT / "local-results"
PACKAGES = {"android": "org.moonpool.cookiepaths.followup", "ios": "org.moonpool.ioscookiepaths.followup"}
APK = ROOT / "android/app/build/outputs/apk/debug/app-debug.apk"
APP = ROOT / "build/CookiePathsFollowup.app"


def app_digest(app):
    names = ["CookiePathsFollowup", "Info.plist", "Fixtures/images.js", "Fixtures/child.js", "Fixtures/reopen.js", "Fixtures/host-marker.html", "Fixtures/ca.der", "_CodeSignature/CodeResources"]
    return hashlib.sha256("".join(sha(app / name) for name in names).encode()).hexdigest()


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def build(platform):
    certificates(TLS_DIR)
    metadata = {"sources": sources(platform), "caSha256": sha(TLS_DIR / "ca.pem")}
    reopen_asset = ROOT / "build/assets/reopen.js" if platform == "android" else APP / "Fixtures/reopen.js"
    reopen_asset.parent.mkdir(parents=True, exist_ok=True)
    store_script = (ROOT.parent / "worker-admission/store.js").read_text()
    reopen_asset.write_text(store_script + "\n" + (ROOT / "reopen.js").read_text())
    reopen_asset.with_name("host-marker.html").write_text((ROOT / "host-marker.html").read_text().replace("/* STORE_READER */", store_script))
    if platform == "android":
        for name in ("images.js", "child.js", "worker.js", "worker-seed.html", "worker-entry.html"):
            copy(ROOT / name, ROOT / "build/assets" / name)
        copy(TLS_DIR / "ca.pem", ROOT / "build/res/raw/probe_ca.pem")
        copy(ADMISSION / "android/app/src/main/res/xml/network_security_config.xml",
             ROOT / "build/res/xml/network_security_config.xml")
        gate = "org/moonpool/cookieadmission/AdmissionGate.java"
        copy(ADMISSION / "android/app/src/main/java" / gate, ROOT / "build/shared" / gate)
        env = os.environ.copy()
        env.setdefault("JAVA_HOME", "/Applications/Android Studio.app/Contents/jbr/Contents/Home")
        env.setdefault("ANDROID_HOME", str(Path.home() / "Library/Android/sdk"))
        subprocess.run([str(EXPERIMENTS / "android-origin-probe/gradlew"), "-p", str(ROOT / "android"),
                        "--no-daemon", ":app:assembleDebug", ":app:lintDebug"], env=env, check=True)
        metadata["artifactSha256"] = sha(APK)
    else:
        for name in ("images.js", "child.js"):
            copy(ROOT / name, APP / "Fixtures" / name)
        subprocess.run(["openssl", "x509", "-in", str(TLS_DIR / "ca.pem"), "-outform", "DER",
                        "-out", str(APP / "Fixtures/ca.der")], check=True)
        (APP / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleExecutable": "CookiePathsFollowup", "CFBundleIdentifier": PACKAGES["ios"],
            "CFBundleName": "Cookie Paths Follow-up", "CFBundlePackageType": "APPL",
            "CFBundleVersion": "1", "CFBundleShortVersionString": "0.0.1", "MinimumOSVersion": "17.0",
            "UIDeviceFamily": [1, 2], "UILaunchScreen": {}, "LSRequiresIPhoneOS": True,
        }))
        sdk = subprocess.check_output(["xcrun", "--sdk", "iphonesimulator", "--show-sdk-path"], text=True).strip()
        subprocess.run(["xcrun", "--sdk", "iphonesimulator", "swiftc", "-swift-version", "5",
                        "-parse-as-library", "-sdk", sdk, "-target", "arm64-apple-ios17.0-simulator",
                        "-framework", "UIKit", "-framework", "WebKit", str(ADMISSION / "ios/AdmissionGate.swift"),
                        str(ROOT.parent / "profile-retirement-ios/CookiePresence.swift"), str(ROOT / "ios/HostMarker.swift"),
                        str(ROOT / "ios/Probe.swift"),
                        "-o", str(APP / "CookiePathsFollowup")], check=True)
        subprocess.run(["codesign", "--force", "--sign", "-", str(APP)], check=True)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", str(APP)], check=True)
        metadata["artifactSha256"] = app_digest(APP)
        metadata["xcode"] = subprocess.check_output(["xcodebuild", "-version"], text=True).strip()
    (LOCAL / f"{platform}-build.json").write_text(json.dumps(metadata, indent=2) + "\n")


def android(owner, tag, port, expected, mode, kind, channel, phase=None):
    path = Path.home() / "Library/Android/sdk/platform-tools/adb"
    package = PACKAGES["android"]

    def adb(*parts, **options):
        return command([str(path), "-s", owner["serial"], *parts], **options)

    if adb("emu", "avd", "name").stdout.splitlines()[0] != owner["avd"]:
        raise RuntimeError("Wrong emulator")
    mapping = f"tcp:{port}"
    adb("reverse", mapping, mapping)
    try:
        if phase in (None, "seed"):
            adb("install", "-r", str(APK))
        installed_path = adb("shell", "pm", "path", package).stdout.strip().removeprefix("package:")
        installed = hashlib.sha256(adb("exec-out", "cat", installed_path, binary=True).stdout).hexdigest()
        if installed != expected:
            raise RuntimeError("Unexpected installed APK")
        adb("shell", "am", "force-stop", package)
        adb("shell", "run-as", package, "rm", "-f", "files/report.json")
        launch = adb("shell", "am", "start", "-W", "-n", package + "/org.moonpool.cookieadmission.FollowupActivity",
                     "--es", "run", tag, "--es", "base", f"https://localhost:{port}",
                     *(["--es", "storePhase", phase] if phase else []),
                     *(["--es", "mode", mode, "--es", "document", kind, "--es", "channel", channel] if mode else []))
        if "Error" in launch.stdout:
            raise RuntimeError(launch.stdout)
        report = poll(lambda: adb("exec-out", "run-as", package, "cat", "files/report.json", check=False).stdout,
                      lambda: bool(adb("shell", "pidof", package, check=False).stdout.strip()), tag)
        if mode and str(report.get("pid")) != adb("shell", "pidof", package).stdout.strip():
            raise RuntimeError("Unexpected Android report process")
        return report, installed
    finally:
        adb("shell", "am", "force-stop", package, check=False)
        adb("reverse", "--remove", mapping, check=False)


def ios(owner, tag, port, expected, mode, kind, channel, phase=None):
    device, package = owner["owned"], PACKAGES["ios"]

    def sim(*parts, **options):
        return command(["xcrun", "simctl", *parts], **options)

    if device in owner["protected"]:
        raise RuntimeError("The requested simulator is protected")
    devices = json.loads(sim("list", "devices", "available", "-j").stdout)["devices"]
    state = next(item for group in devices.values() for item in group if item["udid"] == device)
    if state["name"] != owner["name"] or state["state"] != "Booted":
        raise RuntimeError("Wrong or inactive simulator")
    if phase in (None, "seed"):
        sim("install", device, str(APP))
    sim("terminate", device, package, check=False)
    installed = app_digest(Path(sim("get_app_container", device, package, "app").stdout.strip()))
    if installed != expected:
        raise RuntimeError("Unexpected installed app")
    output = Path(sim("get_app_container", device, package, "data").stdout.strip()) / "Documents/report.json"
    output.unlink(missing_ok=True)
    launch = sim("launch", device, package, "--run", tag, "--base", f"https://localhost:{port}",
                 *(["--store-phase", phase] if phase else []),
                 *(["--mode", mode, "--document", kind, "--channel", channel] if mode else []))
    pid = int(launch.stdout.rsplit(":", 1)[1].strip())

    def alive():
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False

    try:
        report = poll(lambda: output.read_text() if output.exists() else None, alive, tag)
        if mode and report.get("pid") != pid:
            raise RuntimeError("Unexpected iOS report process")
        return report, installed
    finally:
        sim("terminate", device, package, check=False)


def receipts_since(log, offset, tag, *, audit_denied=False, audit_all=False):
    if not log.exists():
        return []
    with log.open("rb") as stream:
        stream.seek(offset)
        rows = (json.loads(line) for line in stream)
        return [row for row in rows if audit_all or row["run"] == tag or (audit_denied and row["path"] == "/denied")]


def run(platform, name, owner_path, mode, kind, channel="fetch", reopen=False, present_cookie=False, missing_record=False):
    tag = f"{platform}-{name}"
    if not re.fullmatch("[a-z0-9-]{1,48}", tag):
        raise ValueError("Invalid run tag")
    target = LOCAL / f"{tag}.json"
    opposite = "guarded" if mode == "control" else "control"
    reopen = reopen or present_cookie or missing_record
    phases = (("seed", mode), ("reopen", opposite), ("missing-cookie-result", mode), ("reopen", mode))
    if present_cookie:
        phases += (("write-cookie", mode), ("present-cookie", mode))
    if missing_record:
        phases += (("missing-record", mode),)
    if target.exists() or (reopen and any((LOCAL / f"{tag}-{phase}-{m}.json").exists() for phase, m in phases)):
        raise ValueError("Use a fresh run tag")
    metadata = json.loads((LOCAL / f"{platform}-build.json").read_text())
    if metadata["sources"] != sources(platform) or metadata["caSha256"] != sha(TLS_DIR / "ca.pem"):
        raise RuntimeError("Changed source or fixture CA")
    owner = json.loads(owner_path.read_text())
    port = json.loads((LOCAL / "server.json").read_text())["port"]
    log = TLS_DIR / "receipts.jsonl"
    if log.exists() and any(json.loads(line)["run"] == tag for line in log.read_text().splitlines()):
        raise ValueError("Run tag already has receipts")
    collect = android if platform == "android" else ios
    parsed = TLS_DIR / "parsed-requests.count"
    def launch(requested_mode, phase=None):
        host_only = phase in ("write-cookie", "present-cookie", "missing-record")
        parsed_before = parsed.stat().st_size if host_only and parsed.exists() else 0
        offset = log.stat().st_size if log.exists() else 0
        report, installed = collect(owner, tag, port, metadata["artifactSha256"], requested_mode, kind, channel, phase)
        report.update(build=metadata, installedArtifactSha256=installed,
                      receipts=receipts_since(log, offset, tag, audit_denied=kind in REDIRECT_DOCUMENT_KINDS, audit_all=host_only),
                      capturedUtc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        if host_only:
            report["receiptWindow"] = [offset, log.stat().st_size if log.exists() else 0]
            report["parsedRequestWindow"] = [parsed_before, parsed.stat().st_size if parsed.exists() else 0]
        if phase:
            diagnostic = LOCAL / f"{tag}-{phase}-{requested_mode}.json"
            with diagnostic.open("x") as output:
                output.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
            if report.get("storePhase") != phase or report.get("mode") != requested_mode or not report["complete"]:
                raise RuntimeError(f"{diagnostic}: {report.get('errors')}")
        return report

    if reopen:
        seed = launch(mode, "seed")
        failures = seed_failures(seed)
        if failures:
            raise RuntimeError("Store provisioning: " + ", ".join(failures))
        refused = launch(opposite, "reopen")
        failures = phase_failures(refused, "reopen", prior=seed["expectedRecord"], admitted=False)
        if failures or refused.get("recordMatched") is not False:
            raise RuntimeError("Policy-mismatched reopening: " + ", ".join(failures))
        missing = launch(mode, "missing-cookie-result")
        failures = phase_failures(missing, "missing-cookie-result", prior=seed["expectedRecord"], admitted=False)
        if failures or missing.get("recordMatched") is not True:
            raise RuntimeError("Missing-cookie reopening: " + ", ".join(failures))
        history = {"seed": seed, "refused": refused, "missingCookie": missing}
        if missing_record:
            withheld = launch(mode, "missing-record")
            failures = missing_record_failures(withheld, withheld=seed["expectedRecord"])
            if failures:
                raise RuntimeError("Missing-record reopening: " + ", ".join(failures))
            history["missingRecord"] = withheld
        report = launch(mode, "reopen")
        report["history"] = history
        if present_cookie:
            failures = check_group(platform, report, kind, channel=channel, reopened=True)
            if failures:
                raise RuntimeError("Admitted control: " + ", ".join(failures))
            writer = launch(mode, "write-cookie")
            failures = phase_failures(writer, "write-cookie", prior=seed["expectedRecord"], admitted=False) + write_failures(writer)
            if failures or writer.get("recordMatched") is not True:
                raise RuntimeError("Cookie setup: " + ", ".join(failures))
            report["history"]["cookieWriter"] = writer
            report["history"]["presentCookie"] = launch(mode, "present-cookie")
    else:
        report = launch(mode)
    with target.open("x") as output:
        output.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"{tag}: complete={report['complete']}, receipts={len(report['receipts'])}")
    if not report["complete"]:
        print(report["errors"])
        raise SystemExit(1)
    if mode:
        problems = check_group(platform, report, kind, channel=channel, reopened=reopen, present_cookie=present_cookie)
        if report.get("mode") != mode or report.get("base") != f"https://localhost:{port}":
            problems.append("Wrong collection mode or endpoint")
        if problems:
            for problem in problems:
                print(problem)
            raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["build", "run"])
    parser.add_argument("platform", choices=PACKAGES)
    parser.add_argument("--run")
    parser.add_argument("--mode", choices=MODES, help="collect the child network case")
    parser.add_argument("--document", choices=DOCUMENT_KINDS, help="child document for --mode")
    parser.add_argument("--channel", choices=CHANNELS, help="direct child request (default: fetch)")
    parser.add_argument("--reopen", action="store_true", help="provision and cold-reopen a served child store")
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument("--present-cookie", action="store_true", help="extend managed reopening with a native fixture cookie")
    variant.add_argument("--missing-record", action="store_true", help="withhold the matching record during a cold admission")
    parser.add_argument("--owner", type=Path)
    args = parser.parse_args()
    if (args.document or args.channel) and not args.mode:
        parser.error("--document and --channel require --mode")
    if (args.reopen or args.present_cookie or args.missing_record) and (args.action != "run" or not args.mode or args.document not in (None, "served")
                        or args.channel not in (None, "fetch")):
        parser.error("managed reopening collects the served-child fetch pair and requires --mode")
    if args.action == "build":
        build(args.platform)
    elif args.run is not None and args.owner is not None:
        run(args.platform, args.run, args.owner, args.mode, args.document or "served", args.channel or "fetch",
            reopen=args.reopen, present_cookie=args.present_cookie, missing_record=args.missing_record)
    else:
        parser.error("run needs a tag and the device owner record")


if __name__ == "__main__":
    main()
