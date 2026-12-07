# C09 native resources, child fetch and retained service workers

This probe keeps the earlier WebView configuration and its failing receipts
available for comparison. The follow-up uses a same-origin native loader
for its five registered image cases. The Android retained-worker fixture
registers and caches an entry on the exact same synthetic origin and profile
before closing the seed view. The diagnostic view measures the response and
the worker's network attempt after native network suppression.
[Initial browser paths](../README.md),
[Native loader decision](../../../docs/adr/0029-check-static-resource-redirects-in-the-native-probe.md)

From this directory, prepare and serve the owned HTTPS fixture.

```sh
python3 -B -m unittest discover -s . -p 'test_*.py'
node --test test-child.mjs test-reopen.mjs
python3 -B probe.py build android
python3 -B probe.py build ios
python3 -u -B https_fixture.py
```

In a second terminal, collect one owned device at a time. Shut down Android
before booting iOS. Use a fresh run tag and the explicit device owner record.

```sh
python3 -B probe.py run android --run repeat --owner /path/to/android-owner.json
python3 -B probe.py run ios --run repeat --owner /path/to/ios-owner.json
```

Each collector verifies the installed build and stops the owned probe app.
The iOS native client evaluates TLS against the fixture CA for the exact
loopback endpoint. The Android probe uses its APK-scoped CA. Stop the
fixture and the owned device after collection.

Verify the original redirect and worker evidence. The checker compares the
November builds to the measured files in the [source archive](results/redirect-worker-sources.zip)
from commit `910725b`.

```sh
python3 -B check.py results/android-c09-paired.json results/ios-c09-paired.json
```

## Ordinary child network check

Use the build and HTTPS server commands above. Select one booted fixture
device and its owner record. Select `--document served` for an ordinary
child, `--document srcdoc` for inline iframe HTML, or `--document blank`
for the initial document of an iframe attached without a navigation URL.
Both `--document blank-navigation` and `--document srcdoc-navigation` load
a marked, script-free `/child` first. The parent sets the same iframe's
`src` to `about:blank` or assigns marked inline HTML through `srcdoc`.
It installs the probe only after observing the expected replacement. The collector waits for
replacement evidence and then the network result in separate windows.
With `--document nested`, `/entry` embeds `/child`, which embeds
`/grandchild`. Only the grandchild runs the network script. The collector
reads its result through both frame levels. Its retained fetch runs use the
[archived nested inputs](results/nested-network-sources.zip).
Run both modes twice with fresh tags on that device, then repeat on the
other platform. The control permits the exact
fixture origin in `connect-src`. The guarded child uses `connect-src 'none'`.
Both request the same registered local image. Each run opens a fresh store.
The `served-redirects` child also decodes the two local image names
`/image/approved` and `/image/path` through the registered native loader.
In each run the checker compares both decode results with the native
decisions and the ordered server hops. The default channel is `fetch`. Use `xhr`, `beacon`, `socket` or
`eventsource` to select the corresponding direct browser API. In the
ordinary child the beacon posts a run marker, the WebSocket receives
one WSS text frame and the EventSource receives one tagged event. The
socket control allows the fixture's exact WSS origin.

```sh
platform=android
owner=/path/to/android-owner.json
document=served-redirects
channel=fetch
series=$(python3 -c 'import secrets; print("redir-" + secrets.token_hex(4))')
for round in first repeat; do
  for mode in control guarded; do
    python3 -B probe.py run "$platform" --owner "$owner" \
      --mode "$mode" --document "$document" --channel "$channel" --run "$series-$round-$mode" || exit 1
  done
done
```

Replay the original ordinary child reports from this directory. The checker
reads their measured inputs from the [source archive](results/served-child-sources.zip).
Each platform needs
four distinct stores and run tags with a matching installed build and runtime.

```sh
for platform in android ios; do
  python3 -B child_network.py "$platform" \
    "results/$platform-child-first-control.json" "results/$platform-child-first-guarded.json" \
    "results/$platform-child-repeat-control.json" "results/$platform-child-repeat-guarded.json" || exit 1
done
```

[Measured child and server outcomes](../../../docs/native-cookie-paths-follow-up-verification.md#ordinary-same-origin-child-network-check)

The checker compares the earlier served and `srcdoc` runs to the
[archived build inputs](results/served-srcdoc-network-sources.zip).
The initial `about:blank` case compares the child's final document to
the object captured at attachment, using its [archived inputs](results/initial-blank-network-sources.zip).
Both navigation cases compare the marked predecessor, the replacement and
the document still in the iframe after the requests. The earlier blank
navigation uses its [archived inputs](results/blank-navigation-network-sources.zip).
The `srcdoc` case also checks the assigned markup, the replacement marker
and the iframe's retained `src` attribute using its
[archived inputs](results/srcdoc-navigation-network-sources.zip). The
nested case checks the three document URLs and both iframe bindings. Replay each set in
collection order.

```sh
for platform in android ios; do
  for document in served srcdoc blank blank-navigation srcdoc-navigation nested; do
    prefix="results/$platform-network-$document"
    python3 -B child_network.py "$platform" --document "$document" \
      "$prefix-first-control.json" "$prefix-first-guarded.json" \
      "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
  done
done
```

Replay the served-child XHR reports against their [archived inputs](results/served-xhr-network-sources.zip). Each control must have a load event,
HTTP 200, the run's response body and the tagged response URL. A guarded
XHR must report a network error together with a local enforcing CSP
event for its target and zero XHR receipts.

```sh
for platform in android ios; do
  prefix="results/$platform-network-served-xhr"
  python3 -B child_network.py "$platform" --document served --channel xhr \
    "$prefix-first-control.json" "$prefix-first-guarded.json" \
    "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
done
```

The retained beacon and streaming runs use the [archived build inputs](results/served-beacon-stream-sources.zip).
Collect each additional channel with fresh tags, then replay the two
control/guarded pairs on each platform. The verifier checks the beacon's
POST and body, the WSS upgrade and text frame, or the event-stream GET,
message and event ID. Each guarded result needs a local enforcing event
and zero matching channel receipts.

```sh
for platform in android ios; do
  for channel in beacon socket eventsource; do
    prefix="results/$platform-network-served-$channel"
    python3 -B child_network.py "$platform" --document served --channel "$channel" \
      "$prefix-first-control.json" "$prefix-first-guarded.json" \
      "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
  done
done
```

Replay the served-child redirect pairs from this directory.

```sh
for platform in android ios; do
  prefix="results/$platform-network-served-redirects"
  python3 -B child_network.py "$platform" --document served-redirects \
    "$prefix-first-control.json" "$prefix-first-guarded.json" \
    "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
done
```

## Reopen a fixture-owned store

Use the same booted fixture device, build and loopback server for all four
processes within a run. The collector checks the installed artifact each
time. Provisioning creates the store and writes a random IndexedDB marker.
The next process requests the opposite resource policy. A third process
matches the record but withholds one native cookie result. The last
process requests the original policy with full cookie evidence.

```sh
platform=android
owner=/path/to/android-owner.json
series=$(python3 -c 'import secrets; print("owned-" + secrets.token_hex(4))')
for round in first repeat; do
  for mode in control guarded; do
    python3 -OB probe.py run "$platform" --reopen --mode "$mode" \
      --run "$series-$round-$mode" --owner "$owner" || exit 1
  done
done
```

Repeat on the other platform. The final report includes the seed and both
refusals in `history`. Phases also have separate captures in `local-results/`.
On iOS, after initializing WebKit with a never-loaded nonpersistent view,
the collector's app requires the recorded UUID in the platform store list
before opening it. It records whether WebKit lists IndexedDB data and
checks persistence by reading the marker in the admitted child. Android resolves the existing named profile
without creating one. The fixture's worker record is private to its app
and covers stores that it has owned since creation. Its evidence rule is
based on [ADR 0030](../../../docs/adr/0030-measure-worker-prevention-on-owned-android-profiles.md).

```sh
for platform in android ios; do
  prefix="results/$platform-reopened-served"
  python3 -OB child_network.py "$platform" --reopen \
    "$prefix-first-control.json" "$prefix-first-guarded.json" \
    "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
done
```

## Cold admission with a real fixture cookie

On the dedicated fixture device, `--present-cookie` extends the managed
reopening run with two independent app processes. After the verified
empty-store network control, a host-only writer installs a public
`Secure; HttpOnly` cookie for `cookie-witness.invalid/preserved/` and
reads back the run-specific value. The cold gate still uses the native
whole-store inventory. Only after a refusal does a separate trusted
inspector load its private marker document. The inspector reads the original IndexedDB value without a seed argument. The verifier compares the returned
marker with the seed and checks the synthetic cookie before and after
the inspection.

Run both modes twice per platform using fresh tags. The collector records
both the detailed receipt offsets and the parsed-request counter in the
write and cookie-refusal phases. The server appends one byte to
`parsed-requests.count` after parsing request headers and before dispatch
or body reads, including when a method receives a 501 response.
The aggregate's main guest observation is the preceding cookie-free
network control. Inspect `history.cookieWriter` for native setup and
`history.presentCookie` for the final cold refusal and trusted readback.
Traffic from another run during a host-only phase invalidates that phase.

```sh
series=$(python3 -c 'import secrets; print("cookie-"+secrets.token_hex(4))')
for round in first repeat; do
  for mode in control guarded; do
    python3 -OB probe.py run "$platform" --present-cookie --mode "$mode" \
      --run "$series-$round-$mode" --owner "$owner" || exit 1
  done
done
```


The iOS positive-cookie setup binds a never-loaded view to the identified
store and keeps it alive while the writer observes the exact persistent
cookie, reads both native sources and settles for 45 seconds before
another readback. The cold process must independently obtain two positive
native observations. This interval is an experimental setup parameter.
[Setup diagnostics](results/ios-cookie-preparation-diagnostics.json)

Replay the complete six-process records, including both host-only phases.

```sh
for platform in android ios; do
  prefix="results/$platform-managed-present"
  python3 -OB child_network.py "$platform" --present-cookie \
    "$prefix-first-control.json" "$prefix-first-guarded.json" \
    "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
done
```

The preceding four-process managed reopenings and reviewed redirect
reports replay against their [archived inputs](results/managed-reopen-sources.zip).

For the nested XHR recheck, use `--document nested --channel xhr` to
collect, and replay `results/<platform>-nested-xhr-{first,repeat}-{control,guarded}.json`
in the same control/guarded order.

## Parsed-request review and XHR after srcdoc assignment

The original six-process reports and the first nested XHR reports replay
against the [previous build inputs](results/managed-present-sources.zip).
Their host-only receipt windows cover the detailed receipt logger. The
reviewed six-process reports additionally carry `parsedRequestWindow`
for the native writer and the refusal's trusted inspector.

Use `--document srcdoc-navigation --channel xhr` to measure XHR after a
served child is replaced. Both mode groups verify the marked old and new
documents. Each control reads the run's XHR body and each guarded
observation must belong to the replacement and identify the tagged target.

```sh
for platform in android ios; do
  prefix="results/$platform-all-methods-present"
  python3 -OB child_network.py "$platform" --present-cookie \
    "$prefix-first-control.json" "$prefix-first-guarded.json" \
    "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
  prefix="results/$platform-srcdoc-replacement-xhr"
  python3 -OB child_network.py "$platform" --document srcdoc-navigation --channel xhr \
    "$prefix-first-control.json" "$prefix-first-guarded.json" \
    "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
done
```

## XHR in initial and navigated inherited documents

Select `blank-navigation` to load the marked, script-free `/child` first
and issue the XHR in its `about:blank` replacement. For the initial
`blank` case the entry attaches an iframe without `src` or `srcdoc`
and injects the script into the captured initial document. For `srcdoc`
the entry contains the child HTML in the iframe's initial `srcdoc`
attribute. All three cases use `--channel xhr` and fresh run tags.

```sh
for platform in android ios; do
  for kind in blank-navigation blank srcdoc; do
    case "$kind" in
      blank-navigation) name=blank-replacement ;;
      blank) name=initial-blank ;;
      srcdoc) name=initial-srcdoc ;;
    esac
    prefix="results/$platform-$name-xhr"
    python3 -OB child_network.py "$platform" --document "$kind" --channel xhr \
      "$prefix-first-control.json" "$prefix-first-guarded.json" \
      "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
  done
done
```

## Beacon after replacing a served child

Use `--channel beacon` with `--document blank-navigation` or
`--document srcdoc-navigation` on the same loopback fixture. The probe
records the boolean in the confirmed replacement and observes that
document for 2.5 seconds. Replay requires a tagged POST with the matching
body in each control. Each guarded run requires a local enforcing CSP
event for its target and zero tagged POSTs.

Keep the server log through the end of the collection. The replay checks
each report's receipts against the raw JSONL for the same run tag, including
records written after the collector read its snapshot. The source archive
pins the build inputs for both replacement cases.

```sh
for platform in android ios; do
  for child in blank srcdoc; do
    prefix="results/$platform-$child-replacement-beacon"
    python3 -B child_network.py "$platform" --document "${child}-navigation" --channel beacon \
      --receipts-log results/replacement-beacon-receipts.jsonl \
      "$prefix-first-control.json" "$prefix-first-guarded.json" \
      "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
  done
done
```

## Beacon in initial inherited documents and a served grandchild

Use `--channel beacon` with `--document blank`, `--document srcdoc`, or
`--document nested`. The blank capture identifies the `Document` that
first attached. The srcdoc capture records the inherited origin and the
entry as its base. The nested capture verifies both frame links before
and after the call. All three paths use the same archived build inputs
as the [replacement runs](results/replacement-beacon-sources.zip).

```sh
for platform in android ios; do
  for document in blank srcdoc nested; do
    case "$document" in
      blank|srcdoc) name="initial-$document" ;;
      nested) name=nested ;;
    esac
    prefix="results/$platform-$name-beacon"
    python3 -B child_network.py "$platform" --document "$document" --channel beacon \
      --receipts-log results/initial-and-nested-beacon-receipts.jsonl \
      "$prefix-first-control.json" "$prefix-first-guarded.json" \
      "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
  done
done
```

## WebSocket and EventSource in inherited and nested documents

Select `--channel socket` or `--channel eventsource` with one of the five
document kinds below. A control must open and read the run's message.
The guarded result must identify the stream refusal and the enforcing
CSP event in the same document. The server log supplies the independent
upgrade or event-stream receipt and is shared across these report pairs.

```sh
for platform in android ios; do
  for document in blank-navigation srcdoc-navigation blank srcdoc nested; do
    case "$document" in
      blank-navigation) name=blank-replacement ;;
      srcdoc-navigation) name=srcdoc-replacement ;;
      blank|srcdoc) name="initial-$document" ;;
      nested) name=nested ;;
    esac
    for channel in socket eventsource; do
      prefix="results/$platform-$name-$channel"
      python3 -B child_network.py "$platform" --document "$document" --channel "$channel" \
        --receipts-log results/child-stream-receipts.jsonl \
        "$prefix-first-control.json" "$prefix-first-guarded.json" \
        "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
    done
  done
done
```

## Cold admission with a withheld store record

Select `--missing-record` with `--mode control` or `--mode guarded` on the
owned fixture. The additional process withholds the matching binding
from the new admission decision after resolving the existing store. It
records the actual binding and the empty value used for admission, and
requires zero guest loads and no new parsed HTTPS requests. The next
process reads the original binding and IndexedDB marker on the same
store. Both app processes use the established cookie-policy check.

```sh
for platform in android ios; do
  prefix="results/$platform-missing-record"
  python3 -B child_network.py "$platform" --missing-record \
    --receipts-log results/missing-record-receipts.jsonl \
    "$prefix-first-control.json" "$prefix-first-guarded.json" \
    "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
done
```

## Image redirects in replacement documents

Select `blank-navigation-redirects` or `srcdoc-navigation-redirects` to
run the two registered redirect images in the confirmed replacement.
Each run requires both first hops, one admitted final hop and a native
refusal for the other final URL. The verifier uses both the collector's
image/loader observations and the original HTTPS receipt log.

```sh
for platform in android ios; do
  for document in blank srcdoc; do
    prefix="results/$platform-$document-replacement-redirects"
    python3 -B child_network.py "$platform" --document "$document-navigation-redirects" \
      --receipts-log results/replacement-redirect-receipts.jsonl \
      "$prefix-first-control.json" "$prefix-first-guarded.json" \
      "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
  done
done
```

## Image redirects in the initial and nested documents

Select `blank-redirects`, `srcdoc-redirects`, or `nested-redirects` to
run the same registered image controls. The verifier also checks the
initial document identity, the inherited srcdoc base, or the nested
document chain, respectively.

```sh
for platform in android ios; do
  for document in blank srcdoc nested; do
    case "$document" in
      blank|srcdoc) name="initial-$document" ;;
      nested) name=nested ;;
    esac
    prefix="results/$platform-$name-redirects"
    python3 -B child_network.py "$platform" --document "$document-redirects" \
      --receipts-log results/initial-and-nested-redirect-receipts.jsonl \
      "$prefix-first-control.json" "$prefix-first-guarded.json" \
      "$prefix-repeat-control.json" "$prefix-repeat-guarded.json" || exit 1
  done
done
```
