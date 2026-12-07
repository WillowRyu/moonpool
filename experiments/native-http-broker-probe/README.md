# T28 isolated native broker experiment

**Both platforms passed 71 broker scenarios and the 109-case C04 corpus on
2026-11-16 after the IPv6 registration fix.** [Paired C04 evidence](../../docs/native-cookie-c04-broker-verification.md)

It asks whether a native broker built on the accepted clients, OkHttp 5.5.1 on Android and `URLSession` on iOS, meets the
[proposed contract](../../docs/native-cookie-http-contract.md) under the [C01–C08 procedures](../../docs/native-cookie-http-conformance-plan.md).
OkHttp is a dependency of this probe. The field names and error values are
proposals under test. Both builds compile the C04 reference jar sources and
bundle the same pinned PSL data.

`cases.json` holds the 63 original scenarios, eight C04 scenarios, two
C11 controls and three C12 native client cases. The in-app replay covers the
full controlled-clock C04 corpus.
A case that misses the oracle is a contract finding. Missing evidence or a
failed control fails verification. C09–C12, real Portals and the bridge
remain open.

## Rerun

Verify the retained `android-c04.json` and `ios-c04.json` reports with
`verify_results.py --summary`. The four reports for the original 63-case
broker use the [historical verifier](../../docs/native-http-broker-verification.md#reproduce).
To collect again, first prepare the
[pinned PSL](../../docs/native-cookie-c04-profile.md#public-suffix-list-snapshot)
as `../native-cookie-profile/local-results/public_suffix_list.dat` or pass its
path with `--psl`. From this directory run the following.

```sh
python3 -B -m unittest discover -s . -p 'test_*.py'
python3 -B build.py android
python3 -B build.py ios
```

Start `fixture.py` after building. Write `local-results/android-owner.json`
and `ios-owner.json` for the dedicated devices. Boot Android, collect using
`run_probe.py android --run c04-repeat --install`, then shut it down. Boot
iOS for its collection, shut it down and verify the two reports.
Use a fresh run tag because fixture receipts, attempts and holds use it.
`build.py` creates a test CA under `local-results/c04-tls` on first use.

Nothing is added to a device trust store. An unexpected process exit stops the run without retry.

## Reset failure replay

The C11 case declares a fixture-only reset failure for one app. The
native probes retain its old jar for the host witness while blocking
new operations through the broker. Use the independent JSONL to check
the captured response and service rows by run tag.

```sh
python3 -B verify_results.py --summary --receipts-log results/c11-reset-receipts.jsonl \
  results/android-c11-reset-failure.json results/ios-c11-reset-failure.json
```

The original 71-case reports replay against their fingerprint-matched
source archive. To collect with the active dedicated fixture environment,
pass its device record to `run_probe.py` with `--owner`.

## Developer migration replay

The same small JavaScript client runs in Node against guest-visible
outcomes from the retained Android and iOS broker reports. An injected
async call supplies the recorded responses from separate broker cases.
The client distinguishes HTTP success from the experimental broker's
successful completion of an HTTP 404 or 302. It exposes the redirect
location for an app decision and issues a session reset through the
injected call. The tests check positive server receipts for the selected
requests and require zero arrivals at the redirect target.

Run from the workspace root. The first command verifies the archived
native observations and the second exercises the fixture client with
those observations.

```sh
python3 -B experiments/native-http-broker-probe/verify_results.py --summary \
  experiments/native-http-broker-probe/results/android-c04.json \
  experiments/native-http-broker-probe/results/ios-c04.json
node --test experiments/native-http-broker-probe/test-migration-client.mjs
```

This covers the recorded results and the fixture's call handling. A live
adapter over the actual Portal bridge and compatibility with named
libraries require further integration evidence.

## Native migration client replay

The owned Android and iOS apps run the same fixture client script in
JavaScriptSandbox and JavaScriptCore. Their drivers match each call to
the stated internal scenario before dispatch and return the projected
results. Replay checks the script digest, client observations and
original receipt rows together.

```sh
python3 -B verify_results.py --summary --receipts-log results/c12-live-receipts.jsonl \
  results/android-c12-live.json results/ios-c12-live.json
```

The body failure and failed reset exercise the same script with fixed
broker errors. The native drivers confirm that the client leaves no
pending call. The receipt log also records rejected paths for the two
failure scenarios, so an unplanned follow-up fails replay.

```sh
python3 -B verify_results.py --summary --receipts-log results/c12-failure-receipts.jsonl \
  results/android-c12-failure.json results/ios-c12-failure.json
```

## Broker owner restart replay

The lifetime control observes an empty new owner, seeds a session cookie
and an expiring cookie, and rebinds a Portal to the same broker. Two
captures on each owned device use the same installed artifact and
distinct processes. The second invocation reuses the installed app and
starts the same in-memory fixture from an empty jar.

```sh
for platform in android ios; do
  python3 -B verify_results.py --owner-restart --receipts-log results/c11-owner-receipts.jsonl \
    "results/$platform-c11-owner-first.json" "results/$platform-c11-owner-restart.json" || exit 1
done
```
