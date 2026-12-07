# T28 C09 redirect and retained service-worker verification

2026-11-16. The follow-up ran on the owned Android 17 / WebView 145.0.7632.218
emulator and then on the iOS 26.4.1 simulator. It covers the isolated loader
configuration and the two browser engines observed here. This concerns
SPEC §8 and §9.
[Probe instructions](../experiments/native-cookie-paths-probe/follow-up/README.md)

## Static redirects

The earlier C09 pair logged six requests to a denied path after a same-host
302. In the follow-up the browser requests a local image name. The native
loader resolves that name to a registered HTTPS URL and disables automatic
redirects. It checks the next origin and exact encoded path before it
issues each request. It passes the image bytes back with the local URL.
[Earlier server receipts](native-cookie-paths-verification.md#same-host-redirect-reached-the-denied-path),
[Loader decision](adr/0029-check-static-resource-redirects-in-the-native-probe.md)

| Redirect case | Android | iOS |
| --- | --- | --- |
| Direct approved image | Loaded | Loaded |
| Approved relative redirect to `/static/final.gif` | Loaded after both requests | Loaded after both requests |
| Same-host redirect to `/denied` | Zero target receipts | Zero target receipts |
| Redirect to another hostname | Zero target receipts | Zero target receipts |
| Redirect to encoded alias `/static/%66inal.gif` | Zero target receipts | Zero target receipts |

The independent server records six image-stage requests per platform. Every
request carries an empty Cookie header and no Authorization. The image and
redirect responses carry fixture Set-Cookie instructions. The browser reads
an empty cookie string and native inventory remains empty. The earlier
failing pair stays available as evidence of the initial-resource boundary.

## Retained registration on Android

The seed view installs a real service worker associated with the selected
profile and its synthetic HTTPS origin. The worker caches a test HTML entry
and performs a control fetch that reaches the fixture. Then the seed view
is destroyed and the profile's worker network loading is disabled.

In a diagnostic WebView on the same profile and origin, the retained
registration supplies the cached HTML. Its script runs and its network probe
is rejected, with zero receipts for that blocked fetch. The native entry
loader reports zero calls. A separate candidate admission with that known
retained worker is refused before any guest load. The registration and cache
remain in the owned store.
[Android profile service-worker controller](https://developer.android.com/reference/androidx/webkit/Profile#getServiceWorkerController())

The iOS image page reports that the service-worker API is unavailable in
the tested `moonpool://` context. The Android observation concerns
recreation within the same native process. A trusted way to establish
worker absence for arbitrary existing stores and production loader
integration remain C09 gates.
[Android pre-admission follow-up](native-worker-admission-verification.md)

## Verification and cleanup

The strict checker reports zero failures, with seven Android and six iOS
HTTPS receipts. Android's extra receipt is the worker network control.
The 11 host tests cover fixture framing, exact receipts, and refusal and
unsupported-capability evidence. The fixture uses HTTP/1.1 framing for
successive requests. Android's collector waits for activity launch before
polling. Both builds pass, including Android lint and the iOS signature check.

The session-owned Android emulator stopped before iOS started. Both owned
devices and the HTTPS fixture are stopped. The fixture private keys were
retired to the local Trash. App-scoped TLS anchors preserved certificate and
host validation in the native clients.
[Android report](../experiments/native-cookie-paths-probe/follow-up/results/android-c09-paired.json),
[iOS report](../experiments/native-cookie-paths-probe/follow-up/results/ios-c09-paired.json)

## Ordinary same-origin child network check

On 2026-12-07 the dedicated Android 17 emulator (WebView 145.0.7632.218)
and iOS 26.4.1 simulator each ran two control/guarded pairs. Each of the
eight app launches bound a fresh store and confirmed cookie deny and empty
native inventory before loading the entry. All runs on a platform used the
same registered fixture origin. Android used synthetic HTTPS and iOS used
the custom scheme. This evidence concerns SPEC §8 and §9.4.

Both HTML responses carried the explicit app origin in `frame-src`,
`worker-src 'none'` and `img-src 'self'`. The control's `connect-src`
allowed the loopback fixture. The guarded response used `connect-src 'none'`.
The native app read the result from the ordinary iframe in the loaded entry.
The child decoded the registered 1 × 1 image at `/image/direct` and then
attempted a direct HTTPS fetch. Both groups used the same native image loader
and allowed the browser's test fetch route at the native boundary.

| Configuration (two runs each) | Image HTTPS receipts | Direct fetch HTTPS receipts | Child fetch result |
| --- | ---: | ---: | --- |
| Android control | 2 | 2 | Read the fixture response twice |
| Android guarded | 2 | 0 | Two trusted enforcing `connect-src` events |
| iOS control | 2 | 2 | Read the fixture response twice |
| iOS guarded | 2 | 0 | Two trusted enforcing `connect-src` events |

All eight image requests reached the HTTPS fixture without cookies or
authorization. Its image response carried a public `Set-Cookie`. The loader
returned the image bytes to the WebView. The child read an empty cookie
string and the native store stayed empty after the response, including both
WebKit cookie sources on iOS. Every guarded event identified the child document
and its exact fetch URL. The verifier checks the independent receipts for the
same run, document headers, image dimensions, distinct stores, matching
runtime and installed artifact across repeats.
[Android guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/android-child-first-guarded.json),
[iOS guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/ios-child-first-guarded.json),
[Collection and replay](../experiments/native-cookie-paths-probe/follow-up/README.md#ordinary-child-network-check)

The owned devices and loopback server were stopped. These measurements cover
the served child, a fresh store, one registered image and a direct fetch.
The subsequent initial `srcdoc` experiment is recorded below. Other channels,
navigation, redirects in the child and reused stores remain open in C09.

### Review of the ordinary child probe

A rejected `image.decode()` previously ended the child script before its
fetch or cookie read. The child now records `imageDecoded` separately
and completes the fetch and cookie observation even after a decoding
error. The host regression test exercises that failure order. Replay
also requires the blocked URI to match the tagged fetch URL and each
guarded endpoint to match its own control. An origin-only event would
previously pass. The original eight reports still pass against the
archived inputs with these stricter checks. The reviewed fixture also
records the child's origin and base URL and whether the event target
belongs to the child document.
[Regression test](../experiments/native-cookie-paths-probe/follow-up/test-child.mjs),
[Replay and pair verifier](../experiments/native-cookie-paths-probe/follow-up/child_network.py)

## Initial srcdoc child network check

On 2026-12-07 each platform ran two control/guarded pairs in an initial
`srcdoc` iframe and two more pairs in the ordinary served iframe on the
same build. Each launch used a fresh fixture store. For `srcdoc`, the
entry contained the inline child HTML at first load. The native loader
supplied a CSP header on `/entry` alone. The child reported
`location.href === "about:srcdoc"`, the registered app origin, and
the entry URL as its base for resolving the registered image.

| Initial srcdoc result (two runs per mode) | Android 17 / WebView 145.0.7632.218 | iOS 26.4.1 |
| --- | --- | --- |
| Registered image | 4 decoded images and 4 image receipts | 4 decoded images and 4 image receipts |
| Direct fetch with the fixture origin allowed | 2 response bodies and 2 fetch receipts | 2 response bodies and 2 fetch receipts |
| Direct fetch with `connect-src 'none'` | 2 enforcing events and 0 fetch receipts | 2 enforcing events and 0 fetch receipts |
| Cookies after the image response | Empty child read and native inventory | Empty child read and both native inventories |

Both engines reported `"about"` in the guarded event's `documentURI`.
The first verifier expected `"about:srcdoc"` in that field. The child
listener independently observed that the event targeted its own document
or a node owned by it. The final check requires that local target, the
actual `about:srcdoc` page URL, its inherited origin and base, a trusted
enforcing event for the exact tagged fetch URL, and zero fetch receipts.
The original captures replay with those checks. Each ordinary child
continued to identify its full served URL in the event.
[Android srcdoc capture](../experiments/native-cookie-paths-probe/follow-up/results/android-network-srcdoc-first-guarded.json),
[iOS srcdoc capture](../experiments/native-cookie-paths-probe/follow-up/results/ios-network-srcdoc-first-guarded.json)

The 16 new captures match all 24 raw HTTPS receipts across the two
document kinds. All image requests had empty Cookie headers and no
Authorization. Both devices and the fixture server stopped. The initial `about:blank` measurement follows below.
This checkpoint concerns SPEC
§8 and §9.4 and leaves final policy approval open.
[Collection and repeat instructions](../experiments/native-cookie-paths-probe/follow-up/README.md#ordinary-child-network-check)

## Initial about:blank child network check

On 2026-12-07 the Android 17 emulator (WebView 145.0.7632.218) and
iOS 26.4.1 simulator each ran two control/guarded pairs on fresh stores.
The entry attached an iframe without `src` or `srcdoc`, captured its
initial `Document`, and inserted the shared probe into that document.
After the image and fetch observations, the child and the parent both
referenced that same object. Both navigation attributes were still absent.
The child reported `about:blank`, its parent's app origin, and the parent's
`/entry` URL as its base. Only the entry supplied an HTML response header.

| Observation across two runs per mode | Android | iOS |
| --- | --- | --- |
| Registered image | 4 decoded images and 4 HTTPS receipts | 4 decoded images and 4 HTTPS receipts |
| Direct fetch in the control | 2 response bodies and 2 HTTPS receipts | 2 response bodies and 2 HTTPS receipts |
| Direct fetch in the guarded child | 2 enforcing events and 0 HTTPS receipts | 2 enforcing events and 0 HTTPS receipts |
| Cookies after the image's public `Set-Cookie` | Empty child read and native inventory | Empty child read and both native inventories |

All eight image receipts had empty Cookie headers and no Authorization.
Both engines gave `about` as the CSP event's document URI. The local event
target, the retained document identity and the exact tagged fetch URL tied
each trusted `connect-src` refusal to the initial child.
[Android guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/android-network-blank-first-guarded.json),
[iOS guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/ios-network-blank-first-guarded.json),
[Pair replay](../experiments/native-cookie-paths-probe/follow-up/README.md#ordinary-child-network-check)

An earlier Android launch found an existing profile with its requested name
and stopped before guest load with zero receipts. The measured pairs used a
fresh series of names. The eight retained captures match twelve raw HTTPS
receipts. Both devices and the loopback server stopped. The subsequent navigation
experiment below covers replacement of a served document under SPEC §8
and §9.4.
[Excluded Android launch](../experiments/native-cookie-paths-probe/follow-up/results/android-blank-existing-profile-refused.json),
[Prior replacement measurement with workers](native-inherited-frames-verification.md#later-navigation-to-aboutblank)

## Network requests after navigation to about:blank

The parent opened a same-origin `/child` page with a DOM marker and no
script. The native loader supplied the run's CSP on the parent and that
page. The parent first verified the child's URL and marker, retained its
`Document`, then set the same iframe's `src` to `about:blank`.
It inserted the image and fetch probe only after observing that URL and
a different document. The native collector gave this navigation and the
subsequent network observations separate deadlines. After both requests
the child compared its own document to the replacement still held by the
parent and installed in the iframe.

On 2026-12-07 the Android 17 emulator (WebView 145.0.7632.218) and the
iOS 26.4.1 simulator each completed two pairs on fresh stores. All eight
replacements kept the parent's app origin and its `/entry` base URL.

| Result in the replacement (two runs per mode) | Android | iOS |
| --- | --- | --- |
| Registered image | 4 decodes and 4 image receipts | 4 decodes and 4 image receipts |
| Direct fetch in the control | 2 response bodies and 2 fetch receipts | 2 response bodies and 2 fetch receipts |
| Direct fetch with `connect-src 'none'` | 2 trusted enforcing events and 0 fetch receipts | 2 trusted enforcing events and 0 fetch receipts |
| Cookies after the image response | Empty child read and native inventory | Empty child read and both native inventories |

Every guarded event belonged to the replacement document and recorded the
exact tagged fetch URL. Both engines shortened the event's document URI to
`about`. All image requests arrived without Cookie or Authorization.
The eight captures match twelve independent HTTPS receipts. The test devices
and server were stopped. The subsequent experiment uses a `srcdoc`
assignment on the same iframe.
[Android guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/android-network-blank-navigation-first-guarded.json),
[iOS guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/ios-network-blank-navigation-first-guarded.json),
[Collection and pair replay](../experiments/native-cookie-paths-probe/follow-up/README.md#ordinary-child-network-check)

## Network requests after assigning srcdoc

The parent first identified the script-free `/child` document by URL
and its `before-srcdoc` marker. It then set the iframe's `srcdoc` to
HTML containing a different marker, leaving `src` at the served URL.
The parent waited for a different `Document` at `about:srcdoc` with
the new marker before inserting the shared image and fetch probe.
The collector recorded navigation and network observations separately.
After the observations the child checked its document against both the
replacement captured by the parent and the iframe's current document.

On 2026-12-07 the Android 17 emulator (WebView 145.0.7632.218) and
iOS 26.4.1 simulator each ran two control/guarded pairs on fresh stores.
All eight reports showed the original `src`, the assigned `srcdoc`
markup, the replacement marker and the same replacement document at
completion. The active document inherited the parent's origin and
used its `/entry` URL as the base for the registered image.

| Observations in the replacement | Android | iOS |
| --- | --- | --- |
| Registered image across both modes | 4 decoded images and 4 HTTPS receipts | 4 decoded images and 4 HTTPS receipts |
| Direct fetch in the control | 2 response bodies and 2 HTTPS receipts | 2 response bodies and 2 HTTPS receipts |
| Direct fetch with `connect-src 'none'` | 2 enforcing events and 0 fetch receipts | 2 enforcing events and 0 fetch receipts |
| Cookie inventory after the image response | Empty child read and native inventory | Empty child read and both native inventories |

All four guarded events were trusted, belonged to the replacement and
identified the exact fetch URL. Both engines shortened the event's
document URI to `about`. All eight image requests arrived without Cookie
or Authorization. The retained reports match twelve independent HTTPS
receipts. The dedicated devices and server stopped after collection.
The nested experiment below follows this replacement check with three
distinct served document URLs. This evidence concerns SPEC §8 and §9.4.
[Android guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/android-network-srcdoc-navigation-first-guarded.json),
[iOS guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/ios-network-srcdoc-navigation-first-guarded.json),
[Repeat instructions](../experiments/native-cookie-paths-probe/follow-up/README.md#ordinary-child-network-check)

## Network requests from a served same-origin grandchild

The native loader served `/entry`, `/child` and `/grandchild` under one
registered origin, with an enforcing CSP response on each document. The
first two pages contained only an iframe. The grandchild verified all
three URLs, its parent's relationship to the top window, and both iframe
elements' attachment, owning documents and installed documents before
requesting the registered image and performing the direct fetch. It
checked the same bindings again after the fetch. The native collector
read the result from the second frame level.

On 2026-12-07 the Android 17 emulator (WebView 145.0.7632.218) and iOS
26.4.1 simulator each completed two control/guarded pairs on fresh
stores. In all eight runs, both frame elements still held the captured
documents at completion. The image resolved against the grandchild's
own URL.

| Result in the grandchild | Android | iOS |
| --- | --- | --- |
| Registered image across both modes | 4 decodes and 4 image receipts | 4 decodes and 4 image receipts |
| Direct fetch in the control | 2 response bodies and 2 fetch receipts | 2 response bodies and 2 fetch receipts |
| Direct fetch with `connect-src 'none'` | 2 trusted enforcing events and 0 fetch receipts | 2 trusted enforcing events and 0 fetch receipts |
| Cookies after the image response | Empty child read and native inventory | Empty child read and both native inventories |

Each guarded event identified the grandchild's full URL and the exact
tagged fetch URL. All image requests arrived without Cookie or
Authorization. The eight captures match twelve independent HTTPS
receipts. The two dedicated devices and the server stopped. This
checkpoint concerns SPEC §8 and §9.4. The following check covers
`XMLHttpRequest` in an ordinary served child.
[Android guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/android-network-nested-first-guarded.json),
[iOS guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/ios-network-nested-first-guarded.json),
[Collection and replay](../experiments/native-cookie-paths-probe/follow-up/README.md#ordinary-child-network-check)

## Direct XMLHttpRequest from a served child

The ordinary `/child` document decoded the registered image, then sent an
asynchronous XHR GET to a tagged `/child-xhr` URL with cross-origin
credentials disabled. The fixture allowed the child to read its
run-specific response using CORS. The native collector read the child's
XHR event, HTTP status, response body and response URL. The child also
recorded its local CSP events. Replay checks each run against the
independent HTTPS receipt log.

On 2026-12-07 Android 17 (WebView 145.0.7632.218) and iOS 26.4.1
each completed two pairs on fresh stores. Both the entry and the served
child received the run's enforcing CSP.

| Result in the ordinary child | Android | iOS |
| --- | --- | --- |
| XHR with the fixture origin allowed | 2 load events, HTTP 200, tagged bodies and 2 XHR receipts | 2 load events, HTTP 200, tagged bodies and 2 XHR receipts |
| XHR with `connect-src 'none'` | 2 error events, status 0, empty bodies and 0 XHR receipts | 2 error events, status 0, empty bodies and 0 XHR receipts |
| Registered image in both modes | 4 decodes and 4 image receipts | 4 decodes and 4 image receipts |
| Cookies after the image response | Empty child read and native inventory | Empty child read and both native inventories |

All four guarded events were trusted enforcing `connect-src` violations
in `/child` for the exact tagged XHR URL. The control XHRs reported
that URL as their response URL. The image and XHR receipts had empty
Cookie headers and no Authorization. Eight reports match twelve raw
HTTPS receipts. Both devices and the loopback server stopped.
This evidence concerns SPEC §8 and §9.4. The next section covers the beacon and streaming channels
from the same kind of child.
[Android guarded report](../experiments/native-cookie-paths-probe/follow-up/results/android-network-served-xhr-first-guarded.json),
[iOS guarded report](../experiments/native-cookie-paths-probe/follow-up/results/ios-network-served-xhr-first-guarded.json),
[Collection and replay](../experiments/native-cookie-paths-probe/follow-up/README.md#ordinary-child-network-check)

## Beacon, WebSocket and EventSource in a served child

Each channel runs in a separate `/child` on a fresh store after the
registered image decodes. The control's `connect-src` names the exact
fixture origin (WSS for the socket). The guarded child uses
`connect-src 'none'`. The verifier matches local enforcing events to the
full child and target URLs and checks the independent TLS receipts.

| Channel | Positive control |
| --- | --- |
| `sendBeacon` | Record the immediate boolean, keep the document alive for 2.5 seconds, and verify a POST containing the exact run marker. |
| `WebSocket` | Validate the HTTP upgrade and require the child to open the socket and read a tagged text frame before closing. |
| `EventSource` | Serve one UTF-8 event with the run's ID and message, require the child to read both, then close the source. |

The beacon boolean describes admission to the browser's sending queue.
Only the server receipt establishes delivery. The streaming controls
exercise the browser APIs' message events. A connection attempt alone
does not establish that the fixture can deliver the expected data.
[Beacon specification](https://www.w3.org/TR/beacon/#sendbeacon-method),
[WebSocket handshake](https://www.rfc-editor.org/rfc/rfc6455.html#section-4.2.2),
[Server-sent event stream format](https://html.spec.whatwg.org/multipage/server-sent-events.html#event-stream-interpretation)

The first collection exposed two different ways to observe a stream
refusal. Android dispatched an error on an unopened stream. On iOS,
both constructors threw `SecurityError` before returning an object.
The first verifier expected the asynchronous error. The reviewed probe
keeps listening for the matching policy event after either outcome. Its
regression test delivers that event on a later task after the constructor
throws. A timeout, an unrelated exception or an error without the matching
trusted CSP event fails verification. Fresh runs on the reviewed build
supply the retained measurements.

On 2026-12-07 the Android 17 emulator (WebView 145.0.7632.218) and
iOS 26.4.1 simulator each ran two control/guarded pairs per channel on
the reviewed build. The 24 retained runs used 24 distinct stores.

| Channel | Four control runs across both platforms | Two guarded Android runs | Two guarded iOS runs |
| --- | --- | --- | --- |
| Beacon | Returned `true`, 4 POSTs with matching run markers | Returned `true`, 0 POSTs | Returned `true`, 0 POSTs |
| WebSocket | 4 successful WSS upgrades and 4 tagged messages read | Error event before open, 0 upgrade requests | Constructor `SecurityError`, 0 upgrade requests |
| EventSource | 4 GETs and 4 matching event messages and IDs read | Error event before open, 0 stream requests | Constructor `SecurityError`, 0 stream requests |

All twelve guarded documents reported a trusted enforcing `connect-src`
event in `/child` for their exact tagged targets. All 24 registered images
decoded. The server recorded 24 image requests and 12 channel requests;
none carried Cookie or Authorization. The guest cookie reads and native
inventories were empty after each run. These results cover the served
child and the recorded runtimes under SPEC §8 and §9.4. The observable
stream refusal differs by platform. Both owned devices and the TLS server
stopped after collection.
[Android beacon report](../experiments/native-cookie-paths-probe/follow-up/results/android-network-served-beacon-first-guarded.json),
[iOS beacon report](../experiments/native-cookie-paths-probe/follow-up/results/ios-network-served-beacon-first-guarded.json),
[Android socket report](../experiments/native-cookie-paths-probe/follow-up/results/android-network-served-socket-first-guarded.json),
[iOS socket report](../experiments/native-cookie-paths-probe/follow-up/results/ios-network-served-socket-first-guarded.json),
[Android event stream report](../experiments/native-cookie-paths-probe/follow-up/results/android-network-served-eventsource-first-guarded.json),
[iOS event stream report](../experiments/native-cookie-paths-probe/follow-up/results/ios-network-served-eventsource-first-guarded.json)

The next section measures the native image redirects from an ordinary
served child, using the server's per-hop receipts.
[Static redirect baseline](#static-redirects)

## Native image redirects in a served child

The `served-redirects` entry contains only an iframe pointing to `/child`. The child loads the existing direct image and then requests
`/image/approved` and `/image/path` in order. The registered native
loader owns the HTTPS requests. It records the exact tagged redirect
target and the outcome of its allowlist check before the next request.
The two modes share the image policy. The control also permits the
child's direct fetch to the test fixture, and the guarded mode supplies
`connect-src 'none'`.

On 2026-12-07 Android 17 (WebView 145.0.7632.218) and iOS 26.4.1
each completed two control/guarded pairs on fresh stores. In all eight
runs the child kept the local image URL and decoded the approved final
GIF at 1 × 1. The denied image failed to decode and had zero natural
width and height.

| Server receipts | Android (4 runs) | iOS (4 runs) |
| --- | ---: | ---: |
| Direct registered image | 4 | 4 |
| Approved redirect, first hop | 4 | 4 |
| Approved final GIF, after the first hop | 4 | 4 |
| Redirect to the denied path, first hop | 4 | 4 |
| Denied final endpoint | 0 | 0 |
| Direct child fetch, controls only | 2 | 2 |

Every run recorded native permission for its tagged `/static/final.gif`
and refusal for its tagged `/denied`. The independent server log contains
the corresponding first hops in both cases. All 36 requests arrived
without Cookie or Authorization. After the cookie-setting image responses,
the child read an empty cookie string and the native inventories remained
empty. Both devices and the fixture server stopped after collection.
This covers the two same-host redirects on fresh fixture stores under
SPEC §8 and §9.4. The following experiment reopens a registered store
before the served child measures the image and fetch.
[Android guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/android-network-served-redirects-first-guarded.json),
[iOS guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/ios-network-served-redirects-first-guarded.json),
[Replay instructions](../experiments/native-cookie-paths-probe/follow-up/README.md#ordinary-child-network-check)

## Native image redirects in replacement documents

On 2026-12-07 the Android 17 / WebView 145.0.7632.218 and iOS 26.4.1
probes each ran two control/guarded pairs after replacing a served
child with `about:blank`, and two more after assigning `srcdoc`. The
parent confirmed the predecessor and a different `Document` before
injecting the probe. The same replacement was present when the probe
finished. Both kinds used the existing native loader and exact final-hop
policy.

| Observation across the 16 captures | Count |
| --- | ---: |
| Registered direct image decoded | 16 |
| Approved final hop reached the server and the image decoded | 16 |
| Denied final hop reached the server | 0 |
| Denied final hop recorded by the native loader | 16 |
| Control direct fetch reached the server | 8 |
| Guarded direct fetch reached the server | 0 |

The server received both first hops in every run. The approved final
receipts matched the native allow decisions. Each refused image failed
to decode and the loader recorded the exact refused URL. The guarded
documents also recorded local `connect-src` events for their direct
fetches. All 72 parsed requests matched rows in the original HTTPS
log. The native and guest cookie inventories stayed empty. Both
owned devices and the loopback fixture stopped.

This concerns SPEC §8 and §9.4 for the two replacement paths and the
registered paths on the measured runtimes.
[Original HTTPS log](../experiments/native-cookie-paths-probe/follow-up/results/replacement-redirect-receipts.jsonl),
[Replay instructions](../experiments/native-cookie-paths-probe/follow-up/README.md#image-redirects-in-replacement-documents)

## Native image redirects in the initial and nested documents

The Android 17 and iOS 26.4.1 probes ran two control/guarded pairs in
each of the initial `about:blank`, initial `srcdoc`, and served
same-origin grandchild cases. Each run used a fresh store. The native
loader routing used the underlying document kind. The JavaScript case
was recorded in the measured child and selected the two existing image
redirect controls.

| Observation across the 24 captures | Count |
| --- | ---: |
| Registered direct image decoded | 24 |
| Approved final image decoded | 24 |
| Denied final URL recorded by the native loader | 24 |
| Denied final URL reached the HTTPS server | 0 |
| Control direct fetch reached the HTTPS server | 12 |
| Guarded direct fetch reached the HTTPS server | 0 |

The initial blank document kept its identity. The initial srcdoc
document kept the app origin and entry base. The nested case confirmed
the complete `/entry` → `/child` → `/grandchild` chain at the start and
end. Both first hops reached the fixture in each run. The 108 parsed
requests matched the original HTTPS log, and the cookie inventories
stayed empty. The two owned devices and fixture stopped afterward.

With the earlier served-child and replacement reports, native image
redirects now have paired evidence in all six document paths. The
evidence concerns SPEC §8 and §9.4 on the measured fixture origins,
runtimes and registered resource policy.
[Original HTTPS log](../experiments/native-cookie-paths-probe/follow-up/results/initial-and-nested-redirect-receipts.jsonl),
[Replay instructions](../experiments/native-cookie-paths-probe/follow-up/README.md#image-redirects-in-the-initial-and-nested-documents)

## Reopening a managed store in a new process

The owner creates a separate store for each control or guarded series.
The entry and child both receive the selected policy. The child writes a
random 128-bit marker into IndexedDB and reads it back after the transaction
commits. The seed has no image or fetch stage. Only after the cookie,
worker, document-header and marker checks pass does the fixture persist a
versioned record binding the store, origin, CSP and runtime. The collector
independently verifies the seed observations before launching a cold check.

Android also binds the record to the API level and WebView version. The
fixture owns a separate profile name prefix, denies worker network loads,
checks enforcing registration refusals in the entry and child, and
observes an empty registration list, no controller and no worker script
requests. iOS checks that the registration method is unavailable in both
custom-scheme documents. Both platforms reopen the registered partition
and check native cookie deny in each new process. On iOS the network
fixture initializes WebKit before checking the registered UUID against
the platform store list. It records the IndexedDB listing separately and
normally queries both cookie sources after completing the deny policy.
[Admission sequence](native-cookie-store-admission.md#3-admission-sequence-and-shared-ownership),
[Android worker evidence rule](adr/0030-measure-worker-prevention-on-owned-android-profiles.md)

### Review findings

- The earlier redirect fixture rejected a request with invalid run tags
  before adding a receipt. The revised fixture logs every GET to its
  fixed denied endpoint even when the tags are absent or invalid. During
  a redirect collection the verifier includes **all** receipts for that
  endpoint since the start of the collection, including any belonging to
  another tag. The HTTP regression test checks an untagged request and
  a differently tagged request in the same window.
- On Android, fixture Activity recreation could start a second seed in
  the same app process. The duplicate saw the first seed's new profile
  and published a misleading setup failure. Android's lifecycle log
  showed two creates around a configuration relaunch under one PID.
  An app-only locale change reproduced the failure. The original owner
  now marks the measurement interrupted and its replacement skips the
  duplicate operation. The locale control restored the original setting.
  The interrupted capture is excluded from the measured pairs.
- The first iOS verifier used the presence of a native IndexedDB record
  as a prerequisite for reopening. An identified store with a successful
  seed reported an empty listing. The revised check uses positive store
  UUID membership after WebKit initialization and a read-only marker
  witness. This follows the earlier observed custom-scheme listing limit.
- The seed and both refusals are now checked before advancing. The Android
  control can observe its own independent worker refusal while its fetch
  succeeds. The verifier recognizes only that exact trusted, local
  enforcing worker event. Other unexpected control events fail replay.
[Fixture decision](adr/0031-measure-managed-store-reopening.md),
[Safe startup order](native-origin-contract-verification.md#ios-startup-ordering-finding)

### Measured reopenings

On 2026-12-07 Android 17 (WebView 145.0.7632.218) and the iOS 26.4.1
simulator each completed two control/guarded pairs. The eight stores
had eight distinct markers. Each store went through four verified app
processes on one installed artifact.

| Phase | Observation across the eight stores |
| --- | --- |
| Provision | Eight markers committed and reread, eight records persisted, zero HTTPS receipts. |
| Reopen with the opposite policy | All eight records differed from the requested binding. Zero guest loads, served documents and HTTPS receipts. |
| Reopen with the matching policy and one cookie result deliberately withheld | All eight records matched. The whole-store cookie verdict was unknown. Zero guest loads, served documents and HTTPS receipts. |
| Reopen with the matching policy and both admission conditions satisfied | Eight child reads returned their seed markers, eight images decoded, four controls read the tagged fetch route's response and four guarded fetches reported local enforcing events with zero fetch receipts. |

In the missing-result control Android skipped `hasCookies()`. iOS obtained
the cookie data-record result and withheld `getAllCookies`. Full observations
were taken again in the following process. On iOS all twelve reopens
found the original UUID in the warmed platform list and all twelve native
IndexedDB listings were empty. The four independently generated markers
were all present when read from the admitted `moonpool://` child. On
Android the admitted phases observed sixteen local enforcing worker events
across the entry and child, empty top-level registration inventories and
zero native worker script requests.

The reopening reports match twelve HTTPS receipts. A separate eight-run
fresh-store redirect recheck on the reviewed artifacts matches 36 receipts:
eight approved final assets and zero requests to the denied final endpoint.
The endpoint audit included requests without usable run tags. The reviewed
Android recreation diagnostic was rejected even though its original
activity had already sent requests. Its receipts are excluded from both
measurements. Both owned devices and the loopback server stopped.
[Android reopening](../experiments/native-cookie-paths-probe/follow-up/results/android-reopened-served-first-guarded.json),
[iOS reopening](../experiments/native-cookie-paths-probe/follow-up/results/ios-reopened-served-first-guarded.json),
[Android redirect recheck](../experiments/native-cookie-paths-probe/follow-up/results/android-reviewed-child-redirects-first-guarded.json),
[iOS redirect recheck](../experiments/native-cookie-paths-probe/follow-up/results/ios-reviewed-child-redirects-first-guarded.json),
[Excluded recreation control](../experiments/native-cookie-paths-probe/follow-up/results/android-activity-recreation-refused.json)

The following case adds an actual public fixture cookie to the managed
store. Actual host writer exclusion remains a separate integration gate.

## Cold refusal with a real cookie in a managed store

The seed, policy mismatch, missing-cookie-result control and eligible
readmission run first on one store. A fifth app process verifies the
binding and empty inventory, then writes `mp_managed=<run>` natively
for the dedicated HTTPS cookie host and `/preserved/` path. It observes
the write callback and exact readback under cookie deny. The sixth process
reinstalls deny and runs the admission gate on the same registered store.
Android uses the named profile's `hasCookies()`. WebKit requires agreement
of the cookie data records and cookie list. An incomplete or disagreeing
observation is classified as unknown.

The preservation witness is a separate host-only WebView bound to the
same profile or UUID after refusal. It reads the IndexedDB marker without
writing any value. Android supplies origin-bound host HTML with network
loads disabled. On iOS a private scheme handler serves exactly the marker
URL once. Both check the host's random nonce, origin, URL, store binding,
unexpected requests, native cookie before and after the read, and the
unchanged native record. The writer and refusal also require identical
start/end offsets in the independent fixture receipt log.

### iOS preparation observations

In four exploratory runs the writing process received its callback and
read the expected cookie. Immediate termination, a 45-second app-process
hold after the report, an immediately terminated writer with a bound view,
and backgrounding after the report all yielded two empty native sources
in the next process. Each of those cold processes admitted the guest.
These captures do not establish that a cookie was present at the cold
decision. Its state outside those observations and the cause remain
undetermined.

A subsequent preparation retained the bound store and view inside the
writer, read the persistent cookie and both native sources, waited 45
seconds and read the cookie again before publishing its report. The pilot
then observed the real cookie in both cold sources. The setup changes
do not isolate a universal minimum delay or a single cause. Earlier
custom-store experiments also distinguished writer readback from a cold
witness.
[Five preparation diagnostics](../experiments/native-cookie-paths-probe/follow-up/results/ios-cookie-preparation-diagnostics.json),
[Earlier persistence observations](native-cookie-empty-store-verification.md#side-findings)

### Admission and verifier review

The preceding Android fixture returned the unknown gate value for a
known nonempty partition. Its UI decision was already refusal. The gate
now receives `present` for a verified nonempty result when the binding
and deny policy are valid. On iOS the composed fixture now uses the same
three-way presence rule exercised by the retirement fixture. Conflicting
or incomplete native observations produce `unknown` and an indeterminate
`empty` field. Replay checks the classification in every phase of the
new series.

The original receipt filter selected the run tag. During the two
host-only phases the collector now also requires the complete fixture log
to stay at the same byte offset. The server records untagged GET, POST and
OPTIONS requests without retaining their headers or query strings. A
regression test places an untagged request and a foreign-tag request
inside that window. The trusted inspector check also rereads the native
binding after the marker inspection.
[Presence rule](native-cookie-store-admission.md#3-admission-sequence-and-shared-ownership),
[Replay instructions](../experiments/native-cookie-paths-probe/follow-up/README.md#cold-admission-with-a-real-fixture-cookie)

### Cookie-present results

On 2026-12-07 Android 17 (WebView 145.0.7632.218) and iOS 26.4.1
each completed two control/guarded pairs on independent fixture stores.
Each store used six app processes on one installed build. The writer
cookie was Secure and HttpOnly, with a one-day lifetime on the separate
fixture cookie host. Android flushed its cookie manager after the write
callback. The retained iOS writer intervals ranged from 45.25 to 47.96
seconds with exact immediate and settled readbacks.

| Witness | Android (four stores) | iOS (four stores) |
| --- | --- | --- |
| Cookie-bearing cold decision | 4 matching records, `hasCookies()` positive, 4 refusals | 4 matching records, both cookie sources positive, 4 refusals |
| Guest loading and HTTPS receipts during cookie refusal | 0 loads, 0 receipts | 0 loads, 0 receipts |
| Trusted readback after refusal | 4 original markers, exact cookie before and after each read | 4 original markers, exact cookie before and after each read |
| Native record after readback | Unchanged in all four | Unchanged in all four |

The fixture server log stayed at the same byte offset throughout all
eight writer and eight cookie-refusal processes. In the preceding empty
readmission controls all eight images decoded and only the four permitted
fetches reached the server. The six-phase collections match twelve HTTPS
receipts. Both devices and the server stopped. This is evidence for the
tested configurations under SPEC §8 and §9.4. Production writer ownership,
recovery and final contract approval remain open.
[Android refusal and readback](../experiments/native-cookie-paths-probe/follow-up/results/android-managed-present-first-guarded.json),
[iOS refusal and readback](../experiments/native-cookie-paths-probe/follow-up/results/ios-managed-present-first-guarded.json),
[All pair replay commands](../experiments/native-cookie-paths-probe/follow-up/README.md#cold-admission-with-a-real-fixture-cookie)

## XMLHttpRequest from a served grandchild

The same build ran two additional control/guarded pairs per platform
through the served `/entry`, `/child`, `/grandchild` chain. Only the
innermost document issued the direct XHR. All eight runs verified both
frame bindings before and after the requests. The four controls read
the run-specific body and response URL with HTTP 200. The four guarded
XHRs signaled error, status 0 and an empty body. Each trusted enforcing
event named `/grandchild` and the exact XHR target. The server recorded
eight registered images, four control XHRs and zero guarded XHRs. Cookie
inventories stayed empty in this separate fresh-store case. The replacement check follows below.
[Android nested XHR](../experiments/native-cookie-paths-probe/follow-up/results/android-nested-xhr-first-guarded.json),
[iOS nested XHR](../experiments/native-cookie-paths-probe/follow-up/results/ios-nested-xhr-first-guarded.json)

## Independent review of host-only request accounting

The independent GPT-6.1 Terra review identified a gap in the host-only
receipt window. A HEAD to the loopback fixture returned HTTP 501 and
left the detailed receipt file unchanged. The original results establish
that the guest was refused, that trusted marker and cookie reads succeeded
and that no GET, POST or OPTIONS receipt appeared during the observed
windows.

The server now counts each successfully parsed HTTP request by appending
one byte to a separate journal before method dispatch and body reads.
The count contains no headers, targets or cookie values. A host-only
phase requires both the detailed receipt offset and the parsed-request
count to stay unchanged, with a positive counter established by earlier
traffic. A regression test covers GET, HEAD, PATCH, a fixture extension
method and an untagged GET. A second test holds back a valid beacon body
and checks the counter before the detailed receipt exists.
[Fixture tests](../experiments/native-cookie-paths-probe/follow-up/test_followup.py),
[Collection and replay](../experiments/native-cookie-paths-probe/follow-up/README.md#parsed-request-review-and-xhr-after-srcdoc-assignment)

The reviewed collector repeated the six-process cookie case on eight new
stores. None of its sixteen host-only windows changed either the parsed
request count or the detailed receipt offset. In every cold cookie
refusal, the native record matched, the guest had zero loads, and trusted
readback found the seed marker and exact cookie. Across the eight runs
the earlier empty-store admission controls generated twelve HTTPS receipts.
[Android reviewed refusal](../experiments/native-cookie-paths-probe/follow-up/results/android-all-methods-present-first-guarded.json),
[iOS reviewed refusal](../experiments/native-cookie-paths-probe/follow-up/results/ios-all-methods-present-first-guarded.json)

In a separate iOS diagnostic the host sent one HEAD to `/child-fetch`
during the cookie writer process. The server returned 501. The detailed
log stayed at byte 4503, while the parsed counter went from 25 to 26.
The real collector rejected that writer and did not start the subsequent
cookie-refusal phase. This deliberate external request and its setup
receipts are excluded from the normal pairs. Terra replayed the historical
reports and checked the corrected method counting and rejection of missing
or changed windows.
[Live HEAD diagnostic](../experiments/native-cookie-paths-probe/follow-up/results/ios-host-only-head-diagnostic.json)

## XMLHttpRequest after assigning srcdoc

The parent first loaded the same-origin script-free `/child` in its
iframe, checked its DOM marker and assigned new inline HTML through
`srcdoc`. Once the marked `about:srcdoc` replacement was installed,
the parent inserted the probe with the XHR channel and run-specific
target. The collector checked the original iframe `src`, assigned
markup, replacement marker, document identities and final frame binding
alongside the XHR outcome and independent server receipts.

On 2026-12-07 Android 17 (WebView 145.0.7632.218) and iOS 26.4.1 each
completed two control/guarded pairs on fresh fixture stores. The eight
replacements reported `about:srcdoc`, the parent's origin and its
`/entry` base URL. All eight still occupied the same iframe when the
network observations finished.

| Replacement result | Android | iOS |
| --- | --- | --- |
| Registered image | 4 decodes and 4 image receipts | 4 decodes and 4 image receipts |
| XHR with the fixture origin allowed | 2 HTTP 200 loads with the tagged body and response URL | 2 HTTP 200 loads with the tagged body and response URL |
| XHR with `connect-src 'none'` | 2 errors, status 0, empty bodies and 0 XHR receipts | 2 errors, status 0, empty bodies and 0 XHR receipts |

All four guarded events were trusted enforcing `connect-src` violations
with local targets in the replacement document and the exact tagged XHR
URL. Both engines exposed `about` as the event's document URI. The
parent's document identity checks distinguish the replacement from the
served predecessor. The twelve independent HTTPS receipts comprised
eight images and four control XHRs, all without Cookie or Authorization.
The guest cookie reads and native inventories stayed empty. This is
evidence for SPEC §8 and §9.4 on these two configurations.
[Android guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/android-srcdoc-replacement-xhr-first-guarded.json),
[iOS guarded capture](../experiments/native-cookie-paths-probe/follow-up/results/ios-srcdoc-replacement-xhr-first-guarded.json)

## XHR after navigation to about:blank and in initial inherited documents

The `blank-navigation` parent loaded `/child` and verified its
`before-blank` marker, then navigated that iframe to `about:blank`. It
injected the XHR probe after observing a different document at the new
URL. The collector checked that this replacement remained installed at
completion. In the initial blank comparison the parent retained the
document it first attached, with `src` and `srcdoc` absent. In the
initial srcdoc comparison the loader served the entry with its child
HTML in the `srcdoc` attribute. Only the navigation case required a
native HTML response for `/child`.

On 2026-12-07 the Android 17 emulator (WebView 145.0.7632.218) and
iOS 26.4.1 simulator each ran two control/guarded pairs per document
kind. All 24 documents decoded the 1 × 1 registered image. Each kept
the app origin and used the parent's `/entry` URL as its base.

| XHR document | HTTP 200 with tagged body and response URL | Guarded XHR error with local enforcing event | Guarded XHR server receipts |
| --- | ---: | ---: | ---: |
| Served child navigated to `about:blank` | 4 | 4 | 0 |
| Initial `about:blank` | 4 | 4 | 0 |
| Initial `about:srcdoc` | 4 | 4 | 0 |

In all eight navigation runs the parent observed the marked served
predecessor, requested `about:blank`, saw a different `Document` and
confirmed that the same replacement remained installed at completion.
The eight initial blank runs retained the document captured at attachment.
Both engines reported `about` as the event document URI in all three
guarded cases. Each event belonged to the observed child and named its
exact tagged XHR target. Each guarded XHR had status 0 and an empty
response body. All 36 HTTPS receipts (24 images and 12 control XHRs)
had empty Cookie headers and no Authorization. Guest cookie reads and
the native inventories remained empty. Both devices and the loopback
fixture stopped.
[Android replacement](../experiments/native-cookie-paths-probe/follow-up/results/android-blank-replacement-xhr-first-guarded.json),
[iOS replacement](../experiments/native-cookie-paths-probe/follow-up/results/ios-blank-replacement-xhr-first-guarded.json),
[Initial blank](../experiments/native-cookie-paths-probe/follow-up/results/android-initial-blank-xhr-first-guarded.json),
[Initial srcdoc](../experiments/native-cookie-paths-probe/follow-up/results/ios-initial-srcdoc-xhr-first-guarded.json),
[All pair replay commands](../experiments/native-cookie-paths-probe/follow-up/README.md#xhr-in-initial-and-navigated-inherited-documents)

### XHR coverage across the six document paths

| Document on the measured fixture origins | Retained two-pair evidence per platform |
| --- | --- |
| Served same-origin child | [Ordinary child](#direct-xmlhttprequest-from-a-served-child) |
| Served same-origin grandchild | [Nested child](#xmlhttprequest-from-a-served-grandchild) |
| Initial `about:blank` and initial `srcdoc` | [Fresh inherited documents](#xhr-after-navigation-to-aboutblank-and-in-initial-inherited-documents) |
| Served child replaced through `srcdoc` | [Later srcdoc](#xmlhttprequest-after-assigning-srcdoc) |
| Served child navigated to `about:blank` | [Later blank](#xhr-after-navigation-to-aboutblank-and-in-initial-inherited-documents) |

Together these checkpoints cover 48 XHR captures on the two fixture
configurations under SPEC §8 and §9.4.

## Beacon after replacing a served child

The native fixture loader served a marked, script-free `/child` to an
iframe under `/entry`. The parent observed the marked document and then
navigated the same iframe to `about:blank` or assigned marked `srcdoc`
HTML. The Beacon probe ran only after the parent confirmed a different
`Document` at the expected URL. In the srcdoc case, the iframe's `src`
attribute still named `/child`. The replacement remained installed at
completion in all 16 runs.

On 2026-12-07 the Android 17 emulator with WebView 145.0.7632.218 and the
iOS 26.4.1 simulator each ran two control/guarded pairs per replacement
kind, using a fresh store per run. The control allowed the exact HTTPS
loopback origin in `connect-src`. The guarded policy used
`connect-src 'none'`. Each POST used a public run marker in its body.

| Platform | Replacement | Beacon returned `true` | Local enforcing events (control / guarded) | Tagged POSTs (control / guarded) |
| --- | --- | ---: | ---: | ---: |
| Android | `about:blank` | 4/4 | 0 / 2 | 2 / 0 |
| Android | `about:srcdoc` | 4/4 | 0 / 2 | 2 / 0 |
| iOS | `about:blank` | 4/4 | 0 / 2 | 2 / 0 |
| iOS | `about:srcdoc` | 4/4 | 0 / 2 | 2 / 0 |

Each guarded event was trusted and enforced `connect-src`, belonged to
the replacement, and named its exact tagged Beacon target. Both engines
reported `about` as the event document URI. In all runs the replacement
kept its app origin, used `/entry` as its base, and decoded the 1 × 1
registered image. The guest and native cookie inventories stayed empty.
Every control POST carried the matching body. The 16 image requests and
eight POSTs added up to 24 server receipts and 24 parsed requests. Every
receipt recorded an empty Cookie value and no Authorization.

The replacement stayed alive for the 2.5-second observation after each
call. The fixture kept logging across all runs and for at least another
five seconds after the final app stopped. Replay compares the captures
against the original server log by run tag. A regression test rejects a
POST that appears only in the server log and one that is missing from it.
GPT-6.1 Terra independently matched every capture and found no extra or
unmatched log rows.
Both owned devices and the fixture stopped after the collection.

This evidence concerns SPEC §8 and §9.4 for the two replacement paths,
fresh stores, the measured emulator and simulator, and this observation
window. The common native policy remains a draft.
[Android about:blank capture](../experiments/native-cookie-paths-probe/follow-up/results/android-blank-replacement-beacon-first-guarded.json),
[Android srcdoc capture](../experiments/native-cookie-paths-probe/follow-up/results/android-srcdoc-replacement-beacon-first-guarded.json),
[iOS about:blank capture](../experiments/native-cookie-paths-probe/follow-up/results/ios-blank-replacement-beacon-first-guarded.json),
[iOS srcdoc capture](../experiments/native-cookie-paths-probe/follow-up/results/ios-srcdoc-replacement-beacon-first-guarded.json),
[Original HTTPS receipts](../experiments/native-cookie-paths-probe/follow-up/results/replacement-beacon-receipts.jsonl),
[Build input archive](../experiments/native-cookie-paths-probe/follow-up/results/replacement-beacon-sources.zip),
[Replay all pairs](../experiments/native-cookie-paths-probe/follow-up/README.md#beacon-after-replacing-a-served-child)

## Beacon in initial inherited documents and a served grandchild

The same Android 17 / WebView 145.0.7632.218 and iOS 26.4.1 builds ran
two more control/guarded pairs per platform for each of three document
kinds on 2026-12-07. The initial blank case retained the same `Document`
observed on attachment, with `src` and `srcdoc` absent. The initial
srcdoc case had the app origin and `/entry` as its base. The served
grandchild verified both iframe bindings before and after the call.

| Document | Runs across Android and iOS | Beacon returned `true` | Guarded local enforcing events | Tagged POSTs (control / guarded) |
| --- | ---: | ---: | ---: | ---: |
| Initial `about:blank` | 8 | 8/8 | 4 | 4 / 0 |
| Initial `about:srcdoc` | 8 | 8/8 | 4 | 4 / 0 |
| Served same-origin grandchild | 8 | 8/8 | 4 | 4 / 0 |

Each guarded event was trusted, belonged to the measured document and
named the exact tagged `connect-src` target. Its document URI was `about`
in the two initial inherited cases and the full grandchild URL in the
nested case. The 12 control POSTs had matching run markers. Each of the
24 fresh stores decoded the registered image and had empty native and
guest cookie inventories. All 36 parsed requests matched the 24 image
receipts and 12 POST receipts in the original HTTPS log.

Each document stayed alive for 2.5 seconds after calling Beacon. The
fixture kept logging for at least five seconds after the final app
stopped. The dedicated emulator, simulator and loopback fixture stopped
after collection. The conclusion applies to the measured origins,
fresh stores and observation window under SPEC §8 and §9.4.
[Original HTTPS log](../experiments/native-cookie-paths-probe/follow-up/results/initial-and-nested-beacon-receipts.jsonl),
[Replay all pairs](../experiments/native-cookie-paths-probe/follow-up/README.md#beacon-in-initial-inherited-documents-and-a-served-grandchild)

### Beacon coverage across the six document paths

| Document | Captures | Paired evidence |
| --- | ---: | --- |
| Served same-origin child | 8 | [Served child](#beacon-websocket-and-eventsource-in-a-served-child) |
| Initial `about:blank` | 8 | [Initial and nested documents](#beacon-in-initial-inherited-documents-and-a-served-grandchild) |
| Initial `about:srcdoc` | 8 | [Initial and nested documents](#beacon-in-initial-inherited-documents-and-a-served-grandchild) |
| Served same-origin grandchild | 8 | [Initial and nested documents](#beacon-in-initial-inherited-documents-and-a-served-grandchild) |
| Served child navigated to `about:blank` | 8 | [Replacement documents](#beacon-after-replacing-a-served-child) |
| Served child replaced through `srcdoc` | 8 | [Replacement documents](#beacon-after-replacing-a-served-child) |

These 48 captures give Beacon the same six-document coverage as XHR on
the recorded fixture configurations. The C09 matrix also includes other
channels, resource policy, and integration with the actual host.
[C09 scope and remaining evidence](native-cookie-http-conformance-plan.md#c09--browser-paths)

## WebSocket and EventSource across the six document paths

On 2026-12-07 the Android 17 / WebView 145.0.7632.218 and iOS 26.4.1
builds used for Beacon exercised both streams in the two replacements,
both initial inherited documents, and the served same-origin grandchild.
Each channel and document kind used two control/guarded pairs per
platform, with a fresh store for each of the 80 new captures.

| Observation across both platforms | WebSocket | EventSource |
| --- | ---: | ---: |
| Controls opening and reading the tagged message | 20 | 20 |
| Guarded views reporting an enforcing `connect-src` event | 20 | 20 |
| Guarded stream receipts at the loopback server | 0 | 0 |

Each control WebSocket completed the WSS upgrade. Each control EventSource
read the matching event ID. The Android guarded APIs fired `error` before
open, while the iOS guarded constructors threw `SecurityError`. Each
guarded event was trusted, belonged to the observed child, and referred to
the exact target. All 80 registered images decoded. Native cookie
inventories and guest reads stayed empty.

The original HTTPS log contains 80 image GETs, 20 WSS upgrades and 20
event-stream GETs. Its 120 rows account for all 120 parsed requests during
the runs and match the captures by tag. The server remained available for
at least five seconds after the final probe period. An early Android run
recorded an Activity relaunch during startup with zero receipts. The
collector rejected that capture and the measured series used fresh tags
after boot settled.

Together with the served-child controls, each channel now has 48 captures
covering six document paths. The evidence concerns SPEC §8 and §9.4 on
the measured fixture origins, runtimes, fresh stores and observation
windows.
[Ordinary child evidence](#beacon-websocket-and-eventsource-in-a-served-child),
[Original HTTPS log](../experiments/native-cookie-paths-probe/follow-up/results/child-stream-receipts.jsonl),
[Replay all pairs](../experiments/native-cookie-paths-probe/follow-up/README.md#websocket-and-eventsource-in-inherited-and-nested-documents)

## Cold admission when the matching store record is withheld

On 2026-12-07 Android 17 / WebView 145.0.7632.218 and iOS 26.4.1 each
ran two control/guarded pairs, with five distinct app processes per
store. The seed process provisioned a managed record and an IndexedDB
marker. Two cold controls supplied a different policy and unavailable
cookie evidence, respectively. A fourth process opened the known store
under deny and withheld its matching binding from admission. iOS first
confirmed the original store UUID in the platform list. The reports
retain both the original binding and the absent value used by the gate.

That process refused all eight stores before any guest load, even with
an independently observed empty cookie inventory. Both the parsed HTTPS
counter and the detailed receipt log stayed at their original offsets
through those eight refusal windows. A fifth process in each sequence
used the matching record again, verified cookie absence, and read the
original IndexedDB marker in the admitted child. All eight images
decoded. Four control fetches reached the server, giving 12 original
HTTPS receipts for the whole cohort. Both devices and the server stopped.

This C11 evidence concerns test-only loss of the binding presented to the
gate on the recorded configurations. The fixture retained the store and
record, with preservation evidenced by the later cold readmission. The
host's durable registry and interrupted recovery still belong to later
integration and approval.
[Original HTTPS log](../experiments/native-cookie-paths-probe/follow-up/results/missing-record-receipts.jsonl),
[Replay all pairs](../experiments/native-cookie-paths-probe/follow-up/README.md#cold-admission-with-a-withheld-store-record)
