# T28 C10 iOS WebKit retirement on shared-store refusal

2026-11-24. Two collections ran the same signed fixture app on the
dedicated iOS 26.4.1 simulator, built with Xcode 26.4.1 (17E202)
and the iPhone Simulator 26.4 SDK. This concerns SPEC §8 and §9.
[Probe and commands](../experiments/native-cookie-paths-probe/profile-retirement-ios/README.md)

## Live WKWebView observations

The app first creates a never-loaded, nonpersistent initializer view.
The actual fixture views use identified persistent WebKit stores. A1 and
A2 share A's store and origin, and B1 has a separate store and origin.
The existing Swift gate sets cookie deny, verifies its readback and
compares cookie data records and the cookie list before each admission.
Both sources report empty before the first three views load their local
`moonpool://` pages. A2 reads the IndexedDB marker A1 wrote.
[Accepted iOS evidence ordering](native-cookie-store-admission.md#3-admission-sequence-and-shared-ownership)

A test-owned native writer adds a public fixture cookie to A. A3
requests admission and remains pending without starting a load.
After its deny-policy call completes, both `fetchDataRecords` and
`getAllCookies` report cookies on A and the readback finds the
fixture value. The gate declares A present and invalidates its
handles before releasing its views.

| Observation | Result in both iOS runs |
| --- | --- |
| A1 and A2 | Both handles became inactive before either view was removed and released. The weak references to both views were empty by the end of measurement. |
| A3 and A4 | A3 completed the inspection without a guest load. A4 was refused before inspection and before any load. |
| B1 | Its original view stayed attached. Its document token stayed the same and its JavaScript counter advanced without reloading. Its follow-up inspection completed under deny and both cookie sources reported empty. |
| A data | A host-owned witness on the original identified store read the IndexedDB marker. The two native sources still reported the test cookie after retirement. |

Only the three initially admitted guest documents reached the loader.
Both original reports pass with their archived sources. Their ordered
events match both Android runs when cleanup is expressed as iOS view release or Android
view destruction. Each platform used its accepted native cookie
inspection. The iOS build, signing check and both host tests passed.
The fixture app and owned simulator stopped after collection.
[First iOS report](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-profile-retirement.json),
[Repeat iOS report](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-profile-retirement-repeat.json),
[Paired Android evidence](android-profile-retirement-verification.md)

## Review follow-up

Retained-report verification now requires both weak references to clear.
The capture command records the observed lifetime for later review.
A host regression uses a copy with a live weak reference and confirms that
it fails the stricter check. The original reports replay against their
bundled source archive.

The gate now calls the same Swift cookie presence function exercised by
the host tests. Missing policy or cookie evidence and disagreement
produce `unknown`. The fixture JavaScript generates its document token
when the page executes. A host test runs the same script in two document
contexts with identical inputs and observes distinct tokens.

Both reviewed iOS collections passed the stricter check. The six initial
documents have distinct tokens, and each B1 retains its original token
and advances its counter after A retires. The observed order still
matches the paired Android runs. The reviewed app build and signature
passed and the owned simulator stopped.
[Reviewed report](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-profile-retirement-review.json),
[Reviewed repeat](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-profile-retirement-review-repeat.json),
[Original report replay](../experiments/native-cookie-paths-probe/profile-retirement-ios/README.md#replay-the-original-reports)

## Refusal when a cookie source is unavailable

2026-12-04. Two independent `unknown` runs and one `present` comparison
passed on each platform. The Android runs used API 37 and WebView
145.0.7632.218. The iOS runs used iOS 26.4.1 and the same Xcode 26.4.1
toolchain as the earlier reports. Each platform used one installed
artifact and fresh stores for each run.

The fixture simulates missing evidence during A3's recheck on A.
On Android the check supplies only the deny readback. On iOS it also
reads empty cookie data records and omits the cookie list. The existing
gate receives `unknown` in both configurations. The test cookie writer
runs only in the `present` comparison.

| Observation in the four `unknown` runs | Result |
| --- | --- |
| A1/A2 | All eight handles became inactive before their views were destroyed on Android or released on iOS. Both weak references cleared in each iOS run. |
| A3/A4 | A3 remained pending during inspection. Both candidates refused before any guest load, and A4 refused before another inspection. |
| B1 | The original document token and storage marker survived, and its counter advanced. The separate store still reported deny and no cookies. |
| A store | A host-owned witness read the original IndexedDB marker. The complete cookie check after retirement confirmed an empty store under deny. |

This verifies the retirement path for injected missing evidence under
SPEC §8 and §9 in the tested configurations. Host and unrelated-profile
controls during retirement, production writer exclusion and the T31
pending-call contract remain open.

[Android first](../experiments/native-cookie-paths-probe/profile-retirement/results/android-unknown-dec04.json),
[Android repeat](../experiments/native-cookie-paths-probe/profile-retirement/results/android-unknown-dec04-repeat.json),
[Android present comparison](../experiments/native-cookie-paths-probe/profile-retirement/results/android-present-dec04.json),
[iOS first](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-unknown-dec04.json),
[iOS repeat](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-unknown-dec04-repeat.json),
[iOS present comparison](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-present-dec04.json).

## Host and unrelated WebView controls during retirement

2026-12-04. Two runs per platform use Android 17 / WebView 145.0.7632.218
and iOS 26.4.1. H uses the fixture app's default store. U uses a separate
named Android profile or identified WebKit store. Both navigate to the
same localhost HTTPS origin. They write the same cookie names at the
same run-specific path, with different public values for H and U.

| Point in the run | Observations |
| --- | --- |
| Before admission installs A and B's policies | Each control starts with an empty cookie view for this path, writes its first marker and reads it after the HTTPS response. The server receives exactly that view's marker. |
| After A3 returns `unknown` and A4 refuses | H and U keep their original attached documents, distinct stores and allow readbacks. Each reads its first marker, writes a second and reads both after the HTTPS response. The server receives both markers for that role. |
| A and B | A1/A2 retire, A3/A4 produce zero guest loads, B1 continues in its original document, and the original A IndexedDB marker survives. |

The verifier checks the two observations of each document and six
ordered HTTPS requests per run. It uses the server's actual Cookie
headers to check delivery separately from JavaScript readback. Each
platform's two runs share one verified installed build.

In both final iOS runs, immediately reading `document.cookie` after
the second write returned only the earlier marker for H and U. The
server received both markers, and the read after the response exposed
both in the same document. Android exposed both on the immediate
read in its two runs. The fixture retains both read timings and
requires an exact readback after the response.

This covers SPEC §8 and §9 for these fixture stores during an injected
unknown recheck. The HTTPS trust anchor is scoped to the probe on each
platform. Production writer exclusion and live host integration
remain open.

[Android first](../experiments/native-cookie-paths-probe/profile-retirement/results/android-host-locality.json),
[Android repeat](../experiments/native-cookie-paths-probe/profile-retirement/results/android-host-locality-repeat.json),
[iOS first](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-host-locality.json),
[iOS repeat](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-host-locality-repeat.json).

## Retirement when the A3 policy readback is invalid

On 2026-12-07 two runs on Android 17 / WebView 145.0.7632.218 and two on
iOS 26.4.1 repeated the locality control with an injected policy-readback
failure. The selected A store still reported actual deny and an empty
native cookie inventory. The fixture substituted a failed policy
readback only in the evidence supplied to the gate for A3. On iOS both
cookie sources still agreed on empty. The report records the actual
observation and the evidence sent into the gate separately.

In all four runs A1/A2 handles became inactive before view teardown.
A3 and A4 refused before a guest load. The original B document continued,
and a host-owned readback recovered A's original IndexedDB marker. The
original H and U documents continued to read, write and send their own
cookies. The two platforms retained 24 independent HTTPS receipts for H
and U. Android recorded destruction of both A views and iOS recorded
release and clearance of their weak references.

This covers a failed policy observation at the fixture gate under SPEC
§8 and §9.4. The measured A policy stayed under deny throughout. The
original and new source archives reproduce both locality variants.
[Android first](../experiments/native-cookie-paths-probe/profile-retirement/results/android-invalid-policy.json),
[Android repeat](../experiments/native-cookie-paths-probe/profile-retirement/results/android-invalid-policy-repeat.json),
[iOS first](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-invalid-policy.json),
[iOS repeat](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-invalid-policy-repeat.json)

## Retirement when the A3 cookie sources disagree

Two iOS 26.4.1 runs used distinct owned stores and processes. The probe
retained the actual deny policy and two empty cookie observations. Its
driver supplied A3's gate with a positive data-records bit and the
observed empty cookie list. The gate reported unknown and retired A1
and A2 before A3 or A4 could load. Both retired WebViews were released.

The original B, H and U documents continued. The host readback returned
A's original IndexedDB marker, and the independent H/U controls kept
their own cookies across twelve HTTPS receipts. The iOS simulator and
fixture listeners were shut down afterward. This covers the injected
disagreement case under SPEC §8 and §9.4 in the measured simulator.
[First report](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-source-disagreement.json),
[Repeat report](../experiments/native-cookie-paths-probe/profile-retirement-ios/results/ios-source-disagreement-repeat.json),
[Replay](../experiments/native-cookie-paths-probe/profile-retirement-ios/README.md#cookie-source-disagreement)

## Remaining evidence

Production writer exclusion during admission, locality through the
selected host integration, and the T31 pending-call contract stay open.
[C10 conformance plan](native-cookie-http-conformance-plan.md#c10--suppression-locality)
