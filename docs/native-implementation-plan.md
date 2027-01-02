# Android and iOS follow-up implementation plan

Date: 2026-10-26
Last updated: 2026-12-07

T22–T27 and T29–T34 are complete. T35's separate local host/client bundle smoke
is complete. The T28 native host baseline is recorded with bounded origin,
suppression and admission evidence. SPEC §8 records the approved
platform origin mapping, guest WebView store binding, iOS store startup, local
package loader and C09 frame, worker, registered image, connection and form policies.
ADR 0027 records the approved common async native cookie/HTTP interface and
the first-party service context in SPEC §8.7.
SPEC §3.1 and §9.1 record native sender checks and bootstrap; §9.2 records
navigation containment and retirement. Both isolated brokers passed the C04
corpus and HTTPS suite. Full T28 conformance, integrated and physical-device
evidence, and recovery stay open. The T29
[native JSON and service contract](adr/0032-define-native-json-text-and-service-contract.md)
is accepted. T30's [version and document contract](adr/0033-bind-native-frames-to-negotiated-document-generations.md)
assigns native `0.2`. T31's [lifetime contract](adr/0034-settle-native-pending-calls-at-lifetime-boundaries.md)
is accepted. T32–T34 cover the shared document binding, pending-call and text
codec behavior. Native adapter implementation and evidence remain scheduled.
[C04 broker evidence](native-cookie-c04-broker-verification.md)

The December 7 follow-up covers six C09 paths for XHR, Beacon,
WebSocket, EventSource and registered image redirects. It adds C10
policy-readback refusal with live host controls and C11 cold admission,
reset failure and volatile owner lifetime observations. One C12 fixture
script calls both native brokers from their respective JavaScript
runtimes. Live host integration, durable storage recovery and the final
contract remain open.
[Cookie and HTTP conformance evidence](native-cookie-http-conformance-plan.md)

Targets confirmed by the maintainer: Android (AOS) and iOS, both required.
SDK/reference-host model: framework-neutral Swift/Kotlin facade with private JavaScriptCore / JavaScriptSandbox runtimes (ADR 0025). Actual consumer app/framework remains a T56 decision.
Baseline: browser v0.1 complete, published through 91d7b46; 1131 tests / 39 files.
Normative source: SPEC.md and accepted ADRs. This plan does not amend them.

Maintenance before T24: the requested [code-quality pass](code-quality-workflow.md)
consolidates proven duplication and adds regression/loopback tests. The later
[T24 iOS experiment](ios-origin-probe-verification.md) resumed on request and
records independent simulator evidence; host-only tests remain separate.

The maintainer's [scheme/origin discussion](native-origin-options.md) records
the Android HTTPS candidate and remaining iOS/message/cookie checks. It does
not approve a SPEC change or complete T28. [T25 Android message evidence](android-message-probe-verification.md)
now records origin/frame-aware callbacks, port bootstrap and provenance gaps;
[T26 iOS message evidence](ios-message-probe-verification.md) now adds per-world
metadata and direct-reply versus generic-execution behavior. The separate
[runtime comparison](native-document-lifetime-comparison.md) is source research,
not vendor-device testing or a production contract decision.

After the comparison, the maintainer selected explicit document generations
in [ADR 0024](adr/0024-bind-rpc-work-to-document-generations.md). This accepts
the design direction for T30 and supplies an [isolated kernel regression probe](../experiments/document-generation-contract/README.md).
T30's versioned wire/bootstrap contract and T31's pending/close semantics remain
open; T32 implementation has not started. T27–T29 dependencies still apply.

T27 selects [private native host runtimes](adr/0025-own-native-kernels-in-private-runtimes.md)
after [paired common-kernel probes](trusted-runtime-verification.md). Native,
RN and Flutter apps can use the native facade; framework bindings are separate,
unimplemented work. The consumer app is not selected by this SDK model decision.

## Scope and completion levels

The maintainer requested detailed next-phase tasks for both mobile platforms.
This authorizes a post-v0.1 plan, not implementation, SDK installation, a protocol
change, package publication or app distribution in this planning turn. The
completed T01–T21 browser plan remains available separately.
Subsequent task requests authorize their bounded work: T23 adds an experimental
Android probe, not the native SDK implementation gated by the contracts below.

Use the existing TypeScript protocol/client/host kernel as the common authority.
Do not duplicate dispatch/permission/correlation logic in Kotlin and Swift as a
routine implementation shortcut. Where and how the trusted host kernel runs is
an explicit architecture gate. Native probes may use minimal platform apps;
they do not select the final host framework or public SDK packaging.

| Level | Tasks through | What completion permits |
| --- | --- | --- |
| M0 — browser baseline | T21, complete | Existing browser-development experiments |
| M1 — native contracts ready | T31 | Native implementation against measured, approved contracts |
| M2 — both-platform PoC | T45 | Development use in Android and iOS reference apps with public sample data and memory storage |
| M3 — integrated/device-verified candidate | T61 | Internal evaluation in the selected real app(s), with durable storage, lifecycle/security/pool checks |
| M4 — deployment decision | T65 | Evidence-based decision on a bounded pilot/release for the tested configuration |

M2 requires both Android and iOS tracks; one platform's result never closes its
counterpart. M2 is not customer-production readiness. M4 is a decision supported
by evidence, not automatic permission to publish or a guarantee for every device.
No v0.2/v1.0 number, minimum OS, engine dependency or release date is assigned here.

| Current task range | State | Evidence |
| --- | --- | --- |
| T22 | Complete | [Local toolchain/target inventory and T23/T24 criteria](native-target-matrix.md); no native build/boot evidence |
| T23 | Research complete | [Android build/emulator observations](android-origin-probe-verification.md); custom-scheme app isolation fails in the tested configuration |
| T24 | Research complete | [iOS simulator observations](ios-origin-probe-verification.md); distinct custom origins/DOM/storage, unavailable custom cookies and observed HTTP session-cookie loss |
| T25 | Research complete | [Android message observations](android-message-probe-verification.md); metadata and authenticated initial port handoff work, origin-only replacement and transferable-port provenance gaps remain |
| T26 | Research complete | [iOS replies/worlds](ios-message-probe-verification.md); direct native replies stay with their original Promise; global/old-frame execution can reach the replacement document |
| T27 | Complete | [Accepted runtime/ownership model and paired evidence](trusted-runtime-verification.md); 12 native runtime owners, 180 kernel vectors, 120 evidence checks and two Node VM tests |
| T28 | In progress | Platform origins, guest stores, local package loading, [native sender and navigation](../SPEC.md#9-security-requirements), C09 frame, worker, [image](../SPEC.md#85-native-routes-for-registered-remote-images), [connection and form policies](../SPEC.md#86-native-webview-connections-and-forms) and the [common async cookie/HTTP interface](adr/0027-unify-cookie-sessions-through-async-native-http.md#accepted-common-interface--2026-12-07) are approved. The [origin evidence](native-origin-contract-verification.md) covers 44 Android and 52 iOS samples and six startup controls. Remaining native host rules and integrated acceptance stay open |
| T29 | Design complete | [Native JSON and service contract](adr/0032-define-native-json-text-and-service-contract.md); activation and implementation remain scheduled |
| T30 | Design complete | [Native version and document generation contract](adr/0033-bind-native-frames-to-negotiated-document-generations.md) in SPEC §5.2 |
| T31 | Design complete | [Native pending-call and lifetime rules](adr/0034-settle-native-pending-calls-at-lifetime-boundaries.md) in SPEC §4.9 and §6.5 |
| T32–T34 | Shared implementation complete | Trusted document binding, local-close coverage and shared native JSON text codec. Native adapter ownership and termination evidence remain scheduled |
| T35 | In progress | [Native runtime entry](../native-runtime/README.md); separate host/client artifacts pass in local VM realms and, through T36/T37, in Android JavaScriptSandbox and iOS JavaScriptCore. T42 and T43 verify the providers and the native services in both |
| T36 | Complete | [Android host runtime](android-host-runtime-verification.md) in the Kotlin [reference library](../native/android/README.md) ([ADR 0035](adr/0035-run-the-android-host-runtime-through-a-hash-checked-adapter.md)); two collections pass 356 checks on Android 17 / WebView 145. T40 extended it from one guest document to one after another, and T42 connected providers |
| T37 | Complete | [iOS host runtime](ios-host-runtime-verification.md) in the Swift [reference package](../native/ios/README.md) ([ADR 0036](adr/0036-run-the-ios-host-runtime-in-an-actor-per-portal.md)); two collections pass 397 checks on iOS 26.4.1 with output identical to T36. T41 extended it from one guest document to one after another, and T43 connected providers |
| T38 | Complete | [Android local loader](android-loader-verification.md) in the Kotlin [reference library](../native/android/README.md#t38-local-loader-part-1) ([ADR 0037](adr/0037-serve-android-packages-through-an-exact-origin-asset-loader.md), accepted) and [store gate](android-store-gate-verification.md) ([ADR 0038](adr/0038-gate-android-guest-stores-on-a-recorded-rule-and-a-fresh-cookie-check.md), accepted): cookie admission, store eligibility and writer exclusion; and [registered image routes](android-image-routes-verification.md) ([ADR 0039](adr/0039-fetch-registered-android-images-through-a-checked-native-client.md), accepted); a store that was lost in its first seconds is made again and emptied ([evidence](android-first-registration-verification.md), [ADR 0048](adr/0048-complete-an-android-store-in-a-later-process.md)); two collections pass 3,435 checks for the three parts together on Android 17 / WebView 145 |
| T39 | Complete | [iOS local loader](ios-loader-verification.md) in the Swift [reference library](../native/ios/README.md#t39-local-loader-part-1) ([ADR 0040](adr/0040-serve-ios-packages-from-checked-file-descriptors.md), accepted) and [store gate](ios-store-gate-verification.md) ([ADR 0041](adr/0041-gate-ios-guest-stores-on-the-answers-of-one-network-process.md), accepted): cookie admission, store eligibility and retirement; and [registered image routes](ios-image-routes-verification.md) ([ADR 0042](adr/0042-fetch-each-ios-image-hop-in-its-own-urlsession.md), accepted); two collections pass 5,695 checks for the three parts together on iOS 26.4.1 |
| T40 | Complete | [Android guest bridge](android-guest-bridge-verification.md) in the Kotlin [reference library](../native/android/README.md#t40-guest-bridge) ([ADR 0043](adr/0043-bind-the-android-guest-channel-to-one-documents-reply-object.md), accepted): sender checks, one generation for each document, and the end of a Portal; two collections pass 752 checks on Android 17 / WebView 145 |
| T41 | Complete | [iOS guest bridge](ios-guest-bridge-verification.md) in the Swift [reference library](../native/ios/README.md#t41-guest-bridge) ([ADR 0044](adr/0044-bind-the-ios-guest-channel-to-one-documents-key.md), accepted): the same `window.moonpool` as on Android, sender checks, one generation and one key for each document, and the end of a Portal; two collections pass 834 checks on iOS 26.4.1. |
| T42 | Complete | Part 1: [Android providers](android-provider-verification.md) in the Kotlin [reference library](../native/android/README.md#t42-providers) ([ADR 0045](adr/0045-start-android-providers-from-the-kernels-calls.md), accepted): the full manifest check, `profile` and `storage`; two collections pass 552 checks on Android 17 / WebView 145. Part 2: [Android services](android-service-verification.md) ([ADR 0046](adr/0046-send-a-mini-apps-requests-from-a-session-of-its-own.md), accepted): native cookies and HTTP with C01–C12; two collections pass 3,130 checks |
| T43 | Complete | First part: [iOS providers](ios-provider-verification.md) in the Swift [reference library](../native/ios/README.md#t43-providers) ([ADR 0047](adr/0047-give-ios-mini-apps-the-providers-and-sessions-of-android.md)): the full manifest check, `profile` and `storage`; two collections pass 298 checks on iOS 26.4.1. Second part: [iOS services](ios-service-verification.md): native cookies and HTTP with C01–C12; two collections pass 3,626 checks. |
| T44 | Complete | [Android navigation containment](android-navigation-verification.md) in the Kotlin [reference library](../native/android/README.md#t44-navigation-and-closing) ([ADR 0049](adr/0049-end-an-android-portal-that-tries-to-leave.md)): a mini app that tries to leave its package ends its own Portal, tapped links can go to the system browser, only documents that the loader served get a bridge, and `portal.close`; two collections pass 1,270 checks on Android 17 / WebView 145 |
| T45 | Complete | [iOS navigation containment](ios-navigation-verification.md) in the Swift [reference library](../native/ios/README.md#t45-navigation-and-closing) ([ADR 0050](adr/0050-end-an-ios-portal-that-tries-to-leave.md)): the rules of T44 with the means of WebKit, documents that a script made get no bridge, `portal.close`, and what the end of a Portal promises; two collections pass 1,483 checks on iOS 26.4.1. Verified on the simulator only: the maintainer put the check on an iPhone off on 2026-12-26, [until T60 at the latest](#before-t45-the-ios-27-check) |
| T46 | Complete | [Lost processes and hidden Portals on Android](android-process-loss-verification.md) in the Kotlin [reference library](../native/android/README.md#t46-lost-processes-and-hidden-portals) ([ADR 0051](adr/0051-end-the-android-portals-of-a-lost-process.md)): the end of the process of the pages or of the runtimes ends the Portals concerned and not the host app, which can open the apps again; a hidden Portal rests; two collections pass 536 checks on Android 17 / WebView 145 |
| T47 | Complete | [Lost processes and hidden Portals on iOS](ios-process-loss-verification.md) in the Swift [reference library](../native/ios/README.md#t47-lost-processes-and-hidden-portals) ([ADR 0052](adr/0052-end-an-ios-portal-whose-page-is-lost.md)): the end of a page's process ends its Portal, where WebKit loaded the page again without a word, and the host can open the app again; two collections pass 345 checks on iOS 26.4.1; the check on an iPhone is put off until T60 |
| T48 | Complete | What a mini app was told is stored stays stored ([ADR 0053](adr/0053-keep-what-a-mini-app-was-told-is-stored.md), accepted), and one account's data is kept from the next ([ADR 0054](adr/0054-keep-one-accounts-data-from-the-next.md), accepted). SPEC §6.3 and §8.2 have the rules. No code yet: T49 and T50 build both, with the erasing of an app's data and the cookies that outlive the process |
| T49 | Complete | [Lasting data, accounts and erasing on Android](android-storage-verification.md) in the Kotlin [reference library](../native/android/README.md#t49-storage-and-accounts) ([ADR 0055](adr/0055-erase-an-android-store-after-its-last-page.md)): stored values and cookies outlive a killed host app, another account finds a store that has been emptied, and an erasing goes on in the next process; two collections pass 980 checks on Android 17 / WebView 145 |
| T50 | Complete | [Lasting data, accounts and erasing on iOS](ios-storage-verification.md) in the Swift [reference library](../native/ios/README.md#t50-storage-and-accounts) ([ADR 0056](adr/0056-remove-an-ios-store-until-it-stays-away.md)): the contract of T49, with stores that are removed until they stay away; two collections pass 665 checks on iOS 26.4.1; the check on an iPhone is put off until T60 |
| T51 | Complete | [A hostile mini app on Android](android-security-verification.md), in a debug and a minified release build of the Kotlin [reference library](../native/android/README.md#t51-a-hostile-mini-app): lies about grants, apps and documents, broken texts, ways out of the package, private errors; three defects fixed, one of them in the shared kernel ([ADR 0057](adr/0057-read-deeply-nested-texts-without-the-engines-parser.md)); two collections pass 920 checks on Android 17 |
| T52 | Complete | [The same mini app on iOS](ios-security-verification.md), in a debug and a release build of the Swift [reference library](../native/ios/README.md#t52-a-hostile-mini-app): the texts and answers of T51, what only iOS has, and the way of a page's texts to the host, which now lets nothing but text through ([ADR 0058](adr/0058-keep-the-ios-message-handler-out-of-the-page.md)); two collections pass 644 checks on iOS 26.4.1 |
| T53 | Complete | [Measured on both platforms](native-capacity-verification.md), two collections each, with the [probe](../experiments/native-capacity-probe/README.md). Approved on 2027-01-01: three open Portals by default ([ADR 0060](adr/0060-end-hidden-portals-first-and-keep-three.md)), limits for texts and calls ([ADR 0061](adr/0061-limit-what-a-mini-app-can-send-and-leave-waiting.md)), and for cookies, files and databases ([ADR 0062](adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md)). SPEC §4.8.1 and §6.5 have the rules |
| T54 | Complete | [Limits for open Portals and for what a mini app sends, on Android](android-capacity-verification.md), in the Kotlin [reference library](../native/android/README.md#t54-open-portals): the pool of ADR 0060, SPEC §4.8.1, the number of cookies, and databases that close with their last Portal. Long texts lie outside of the Java heap ([ADR 0063](adr/0063-keep-what-mini-apps-send-out-of-the-java-heap.md)), and the shared kernel looks at a value without copying it ([ADR 0064](adr/0064-look-at-large-values-without-copying-them.md)). Three hostile mini apps at once had at most 21 of the 192 MB of the host app's heap in use and did not hold up a fourth. Two collections pass 438 checks of the pool and 640 of the load on Android 17 / WebView 145 |
| T55 | Complete | [The same limits on iOS](ios-capacity-verification.md), in the Swift [reference library](../native/ios/README.md#t55-open-portals), where the kernels run inside the host app. New there is what ends the waiting for a page that takes nothing ([ADR 0065](adr/0065-bound-what-a-page-leaves-in-its-ios-host.md)): at most 32 MiB of files are on their way, one long answer at a time leaves the kernel, and the garbage of an idle kernel is given back. Three hostile mini apps at once made the host app at most 610 MB larger for a few seconds and did not hold up a fourth. Two collections pass 68 checks of the pool and 280 of the load on iOS 26.4.1. Physical iPhones belong to T60 |
| T56 | Draft, on the branch `feat/example-host-app` | [The contract between a host app and its mini app](host-integration-contract.md), with an example app in the place of a real one ([ADR 0067](adr/0067-try-the-libraries-in-an-example-host-app.md), proposed). The maintainer has not named a real host app, so real-app readiness stays pending, and T57 and T58 can only be done for the example until then |
| T57 | Done for the example alone, on the same branch | [An example host app for Android](../examples/android-host/README.md) shows a mini app as a card and on a whole screen. H01 to H14 of the contract hold for a debug and a release build ([verification](android-example-host-verification.md)). No real host app has been tried |
| T58–T65 | Planned | Platform integration and production SDK verification remain scheduled |

## Decisions that precede implementation

1. **Target/host constraints:** framework, candidate OS/WebView versions, real
   host integration, required native build tooling/devices and supported features
   are recorded in T22. Unknown values stay unknown until evidence/maintainer input.
2. **Origin and loader:** T23/T24 and the supplementary T28 probes informed the
   approved platform origin mapping in SPEC §8. Android uses locally intercepted
   HTTPS and iOS uses the exact `moonpool://<mini-app-id>/` origin. The native
   loader, store integration and sender checks retain their separate gates.
3. **Trusted kernel location:** T27 selected framework-neutral native facades,
   per-Portal private JSC VM/context on iOS and an isolate in one app-owned Android
   JavaScriptSandbox. Native owners serialize controls and retain credentials/
   providers outside the disposable runtime. The kernel must not share an
   untrusted guest context or receive authority from guest ids/URLs/objects.
4. **Wire/codec:** T29 assigns text encoding, decoding and error ownership. Native
   conversion must not silently repair invalid values or change JSON semantics,
   validation precedence, numbers/Unicode or the meaning of a send failure.
5. **Document identity:** T30 defines how old initialize replies, results, errors
   and notifications are kept out of a new document, including reused request ids.
   Field names/version changes are decided there, not invented in this plan.
6. **Termination/lifecycle:** T31 reconciles §11, ADR 0002 and dismissal acceptance.
   Graceful shutdown and sudden renderer loss have different possibilities.
   Sending paused does not prove persistence or receipt. Any new event, grace
   period, timeout or Transport change needs its explicit contract first.
7. **Durability and resources:** T48 defined the storage guarantees (ADR 0053 and
   ADR 0054), and T53 defines measured pool/resource defaults before their implementations. Numeric limits and error
   mappings are not chosen just to make a test pass.

T28 now includes a common-cookie/HTTP substep under its existing id. The
maintainer requires the same application-facing behavior on Android/iOS and
prefers a common async SDK, with explicit developer compatibility review.
[ADR 0027](adr/0027-unify-cookie-sessions-through-async-native-http.md) proposes
native jar ownership, automatic sessions, browser-cookie suppression and C01–C12.
No raw iOS-cookie limitation may be treated as completion of this requirement.
The [paired evidence plan](native-cookie-http-conformance-plan.md) now defines
procedures, independent server observations, response-header/reset barriers and
remaining profile/schema decisions. The explicitly resumed
[bounded C09/C10 experiment](native-cookie-suppression-verification.md) retains
200 samples/400 HTTPS receipts: policy locality works; iOS seeded cookies remain
readable/sent, while fresh disabled stores pass on both. Retained-store admission
has an accepted baseline; migration requires review. Full cases and all acceptance gates remain open;
both owned devices are stopped and intentional crash controls remain excluded.
The [admission baseline](native-cookie-store-admission.md) was accepted as a direction
on 2026-11-03: common cookie-present/unknown refusal, data preservation and same-app
shared retirement, without automatic deletion/import. Cookie-only recovery remains
separately gated. This does not implement a loader or migration, accept the rest
of ADR 0027, or grant new device scope. Do not ask again about the accepted baseline.
[The requested bounded admission follow-up](native-cookie-admission-verification.md)
now records 48 native presence/admission samples, 76 HTTPS receipts and nine
controlled callback scenarios. Prepared cookie-bearing cases refuse and retain
data; empty controls execute. These experimental controllers are not production
SDKs. iOS partitioned coverage and real writer exclusion remain open; devices are
stopped and T28 completion is unchanged.
Cookie setters/HTTP requests are new capability proposals, not current exports
or manifest scopes. Keep SPEC, runtime and protocol version unchanged until the
contracts are approved. The bounded cookie authorization does not reopen crash controls.

[iOS partition and writer verification](native-cookie-partition-writer-verification.md) measured partitioned listing and
separation, and web-writer exclusion by the deny policy. It also found a blocker: a new
process's first enumeration falsely reported empty in 38 of 38 stores with no prior step,
and 0 of 54 after a policy call, `fetchDataRecords` or a load. The maintainer accepted its
iOS evidence rule as a design direction on 2026-11-03. [A later bounded run](native-cookie-empty-store-verification.md) gave the
correct verdict for all 168 cookie-free and cookie-bearing stores, and
[Android's `hasCookies`](native-cookie-android-restart-verification.md) was correct in all 250 stores. On iOS,
[all 36 stores asked about first in a new process](native-cookie-first-question-verification.md) also got the correct verdict. T28 stays incomplete.

[Native HTTP transport evidence](native-http-transport-verification.md) is the first broker-side measurement: both platforms' standard clients support
most broker needs, but iOS folds `Set-Cookie`, resends a request after a `Basic` challenge and delivers headers only with
the first body byte. The maintainer accepted one cookie pipeline and otherwise following OS behavior as a design
direction on 2026-11-03; items to measure before building are listed in that report.
[Android global handlers](native-http-global-handlers-verification.md), the first of those items, conflict with the contract: a
host's `CookieHandler` and `Authenticator` reach `HttpURLConnection` with no per-request opt-out. [OkHttp](native-http-okhttp-verification.md)
ignored both when measured and met the Android transport requirements, with one resend path to block. The maintainer accepted OkHttp,
pinned to 5.5.1, as the Android broker's client on 2026-11-04, to be reviewed at T56; see [ADR 0027](adr/0027-unify-cookie-sessions-through-async-native-http.md).

Decision tasks finish when the concrete outcome is recorded and the required
maintainer approval is explicit. A proposed ADR alone does not open a dependent
implementation gate. Present previous behavior, the new problem and each option's
consequences in Korean when asking. Keep unrelated work moving while a gate waits.
Use the next free ADR number when the task runs; do not create placeholder ADRs.

## A. Target evidence and shared contracts — T22–T31

| ID | Target | Task / deliverable | Acceptance | Depends on |
| --- | --- | --- | --- | --- |
| T22 | Both/shared | Completed 2026-10-27: target/toolchain inventory and host-framework decision points. | Existing ARM64 API 37 AVD and iOS 26.4 simulator candidates recorded, with tool warnings, unknown WebView/support/device details and P01–P10 probe criteria. [Evidence and handover](native-target-matrix.md). No native build or SDK install. | T21 |
| T23 | Android | Completed 2026-10-27: bounded origin/local-content probe with two app ids. | Real API 37/WebView 145 observations: official loader rejects moonpool; public interception loads assets but collapses A/B origin, DOM and storage. HTTPS positive/negative controls, process restart and fallback observations recorded. [Evidence](android-origin-probe-verification.md). T28 resolution remains required. | T22 |
| T24 | iOS | Completed 2026-11-02: matching WKWebView origin/local-content probe. | Five final runs / 55 observations: distinct A/B custom origins, DOM/storage denial, localStorage/IndexedDB persistence, cookie limitations, offline delivery and started-task cancellation. [Evidence](ios-origin-probe-verification.md). T26/T28 remain open. | T22 |
| T25 | Android | Completed 2026-11-02: native message-channel/authentication probe. | Four runs / 44 snapshots, 175 controls and 11 JVM gate cases. Actual listener origin/frame/instance metadata, exact injection, native/guest-created ports, replacement/reload/late reply, proof/delegation and retirement observations. [Evidence](android-message-probe-verification.md). T28 adopted per-message listener ingress; T40 verifies the integrated transport. | T23 |
| T26 | iOS | Completed 2026-11-02: native message/reply/world probe. | Four runs / 80 snapshots, 187 controls and ten Swift admission cases. Native view/origin/frame/world checks, direct versus global/old-frame replies, replacement/reload, isolated globals/shared DOM and retirement/removal observations. [Evidence](ios-message-probe-verification.md). No production epoch/runtime decision. | T24 |
| T27 | Both/shared | Completed 2026-11-02: accepted ADR 0025 for trusted runtime/native facade ownership. | Maintainer selected the generic Swift/Kotlin SDK model. Unchanged common kernel passes in iOS JSC / Android JavaScriptSandbox, with explicit executor, lifetime, credential and bundle ownership. [Evidence](trusted-runtime-verification.md): four runs, 12 owners / 180 vectors, 120 checks, two Node tests. Production scheduler/providers, framework bindings and real consumer app remain later work. | T22–T26 |
| T28 | Both/shared | ADR 0026 records the native host baseline, including bootstrap. ADR 0029 records registered image routes. ADR 0027 records the cookie/HTTP interface, including guest cookie admission and service credential isolation. | The design baseline is recorded. Full conformance requires the [C01–C12 integration gates](native-cookie-http-conformance-plan.md#evidence-needed-after-the-bounded-fixture-review), including public schemas and error/lifetime details from T29/T31. | T23–T27 |
| T29 | Both/shared | Accepted [native JSON and service contract](adr/0032-define-native-json-text-and-service-contract.md) in SPEC §4.8 and §6.5. | Codec ownership, validation and errors and public service schemas are defined. T34 pins native codec vectors and T42/T43 verify service dispatch and projection. | T25–T28 design baseline |
| T30 | Both/shared | Accepted [version and document-generation contract](adr/0033-bind-native-frames-to-negotiated-document-generations.md) in SPEC §5.2. | Defines bootstrap, frame metadata, retry, reentry and migration. T32 implements the pure kernel rule; T40/T41 verify the native binding. T31 specifies pending-call lifetimes. | T25–T29 |
| T31 | Both/shared | Accepted [close, renderer loss, eviction and session lifetime contract](adr/0034-settle-native-pending-calls-at-lifetime-boundaries.md) in SPEC §4.9 and §6.5. | Defines verified local termination, pending-call outcomes, teardown ordering and the independent session-reset fence. Shared local-close behavior is implemented in T33. Native integration remains in T42/T43/T46/T47. | T25–T30 |

T22's first output is a small target matrix and the T23/T24 experiment checklists.
It retained the then-undecided host framework. T27 subsequently selected a
concrete generic native SDK model, without choosing T56's consumer app or adding
RN/Flutter bindings. Probe code is experimental evidence, not a production core.
If a candidate channel lacks origin/frame metadata on each message, T25/T26
must demonstrate authenticated channel bootstrap and document binding. A cached
URL or load callback alone is not an authority check.

## B. Shared implementation foundations — T32–T35

| ID | Target | Task / deliverable | Acceptance | Depends on |
| --- | --- | --- | --- | --- |
| T32 | Shared | Complete: `0.2` document binding in the pure Host and Client. | Tests cover generation and id order, initialization retry, terminal admission, notifications and accepted provider effects. T40/T41 prove the trusted binding on each platform. | T29–T31 |
| T33 | Shared | Complete: verified native local close uses the existing Client close path. | Tests cover endpoint-local settlement, timeout without verified loss and separation from session reset. T40/T41 and T46/T47 verify actual termination signals. | T31, T32 |
| T34 | Shared | Complete: native JSON text codec, shared snapshot and [conformance vectors](../packages/protocol/test/fixtures/native-text-vectors.json). | Tests cover escaped duplicate names, malformed text, signed zero, UTF-8 adapter cases and the existing browser JSON boundary. T40/T41 verify native byte/text adapters. | T29, T32, T33 |
| T35 | Shared | [Native host/client builds and entry contract](../native-runtime/README.md), with typed service outcomes in the host kernel. | Local bundles are reproducible and their isolated smoke passes. T36/T37 prove execution in the selected Android/iOS runtimes. T42/T43 verify native target authorization and provider behavior. | T27, T34 |

## C. Android/iOS reference PoCs — T36–T45

| ID | Target | Task / deliverable | Acceptance | Depends on |
| --- | --- | --- | --- | --- |
| T36 | Android | Complete: boot the selected trusted host runtime in a minimal native module/reference app. | Clean build and create/destroy cycle; common bundle executes in the trusted owner; no live guest authority before configuration. | T28, T35 |
| T37 | iOS | Complete: matching trusted host runtime/reference app. | The same ownership and create/destroy checks pass with explicit actor/thread handling. | T28, T35 |
| T38 | Android | Implement the approved manifest/asset loader and pinned app origins. | Valid bundled app loads; traversal, wrong app, missing resource and unintended network fallback fail closed; policy hooks, including approved cookie suppression/network rules, are verified before enabling the guest bridge. | T23, T28, T36 |
| T39 | iOS | Complete: matching native resource/scheme loader. | Same admission/confinement cases plus approved store-specific cookie suppression, network guards and cancellation/cleanup of outstanding resource tasks; no file:// fallback. | T24, T28, T37 |
| T40 | Android | Complete: native Transport with authenticated instance/frame binding. | Actual messages preserve order/data and use approved codec/authentication; unsupported features fail closed; stale or unauthorized senders cannot dispatch. | T25, T28, T34, T38 |
| T41 | iOS | Complete: matching authenticated native Transport. | Same vector outcomes and sender/document binding with actual WKWebView replies; no unguarded string interpolation or stale reply delivery. | T26, T28, T34, T39 |
| T42 | Android | Connect the real kernel to sample profile and app-partitioned memory providers. | First initialize, ping, profile, storage success/denial and all specified producer errors run through actual native transport; no duplicate native dispatcher; the kernel's manifest parser checks the whole manifest before the guest loads; each provider call compares its document again where it enters Kotlin, because text of a replaced document may still be evaluated (T40); after contract approval integrate the proposed app-owned native cookie/HTTP providers and C01–C12 controls. | T40 |
| T43 | iOS | Matching capability integration. | Same observable results, grants and app identity as Android, including two distinct app ids and the approved native cookie/HTTP provider vectors; the kernel's manifest parser checks the whole manifest before the guest loads; each provider call compares its document again where it enters Swift. The answer to `portal.close` moved to T45 (ADR 0047). | T41 |
| T44 | Android | Complete native navigation containment and guest-requested dismissal. | Redirect/form/subframe/foreign and same-origin reload cases follow the approved contract; close acceptance/teardown order, stale handles and A/B independence pass. | T31, T42 |
| T45 | iOS | Matching containment/dismissal verification. | Equivalent negative/positive cases and cleanup pass; new instances never inherit retired authority. The answer to `portal.close` is handed over before the Portal ends, which drops what its document has not asked for (T41). Covers what T41 measured: WebKit runs `javascript:` URLs without asking the navigation delegate, and a `blob:` document can take a package URL and come back with it from the page cache. Record iOS evidence for the joint M2 gate. | T31, T43, [iOS 27 check](#before-t45-the-ios-27-check) |

M2 gate: both reference apps build and run the same minimal feature/security
flow. Label emulator/simulator evidence honestly; physical-device coverage is
mandatory before the pilot gate. Partial native branches remain experimental.
Browser wrappers/CSP are not automatically the native containment mechanism.

### Before T45: the iOS 27 check

The maintainer made this a condition for T45 on 2026-12-23. On an iOS 27.0
simulator, a page whose script never returns kept its process and a processor core
after its Portal had ended, until the host app ended. Criterion IL21 of T39 fails
there, while it passes on iOS 26.4.1
([what was measured](ios-store-gate-verification.md#not-established)).
The table lists what had to be found out. On 2026-12-26 the maintainer first let T45 begin on the simulator and then,
without an iPhone at hand, put the iPhone part off so that the work can go on. **It is still open and has to be done
in T60 at the latest**, or as soon as there is an iPhone. The simulator part was done on
2026-12-24 ([evidence](ios-ended-page-verification.md)):

| Question | Answer so far |
| --- | --- |
| Does the newest iOS 27 release still do this? | No, measured on iOS 27.3: such a page ends one second after its Portal. It was a bug in WebKit. By the source, about iOS 26.5.2 to 27.2 are affected. |
| Does an iPhone, with the host app in the foreground and in the background? | Open, put off on 2026-12-26. A simulator cannot answer for the background. |
| Do such processes add up when Portals are opened and closed several times? | On iOS 27.0 yes, one for each Portal. On 27.3 no. |
| Can the script still write to its app's store? | On iOS 27.0 yes, and the host can neither clear nor remove that store for good before its own process ends. On 27.3 for that one second. |

No public call ends such a page. ADR 0050 says what ending a Portal can promise, on the
affected versions and during that second. T47 does not notice such a page. ADR 0054 says what it means
for deleting an app's data. T53 takes it up for resource limits and T60 for the minimum version. The rest
of the check needs an iPhone that the maintainer provides for it.

## D. Lifecycle, data and native safety — T46–T55

| ID | Target | Task / deliverable | Acceptance | Depends on |
| --- | --- | --- | --- | --- |
| T46 | Android | Implement renderer-loss, background/resume and exception-safe teardown behavior. | Handle the affected WebView(s), remove owned references/listeners/ports and settle work per T31; surface/recover through a fresh authorized instance without taking down the host. | T44 |
| T47 | iOS | Matching process/lifecycle handling. | Termination, repeated close, queued callbacks and recreation tests pass; no assumption that an abrupt loss can deliver a final guest notification. | T45 |
| T48 | Both/shared | ADR for retained durable storage and host/account ownership boundaries. | Define per-app partitioning, acknowledged-write durability, ordering/failure semantics and explicit reset behavior. Host account transitions remain explicit app integration concerns, never guest-selected identities. | T27, T44, T45 |
| T49 | Android | Implement/adapt the approved persistent storage provider (ADR 0053), and the accounts, the erasing and the lasting cookies of ADR 0054. | Data survives Portal and app-process recreation as specified; same-app sharing, cross-app denial, null/falsy JSON, delete and interrupted-write behavior are tested. | T46, T48 |
| T50 | iOS | Matching persistent provider, accounts, erasing and lasting cookies. | The same storage contract and failure cases pass on its real backend. | T47, T48 |
| T51 | Android | Complete native security/adversarial integration cases. | Wrong frame/origin/instance, forged grants, invalid native JSON, stale document traffic, path escapes and private provider errors do not cross the approved boundary. Release-mode settings are checked. | T44, T49 |
| T52 | iOS | Matching native security integration cases. | Same contract/corpus and platform-specific negative controls pass without relaxing checks to match platform behavior. | T45, T50 |
| T53 | Both/shared | Measure owned-view capacity and approve ADR 0002 pool/resource defaults. | Decide active cap/LRU, prewarming, memory-pressure response, reuse/reset rules and any numeric/error policy from both platforms' evidence. No app-wide memory manager or telemetry. | T46, T47, T49, T50 |
| T54 | Android | Implement approved owned-WebView pool mechanisms. | Cap/LRU/prewarm/pressure behavior and per-instance cleanup follow T53; eviction/reuse cannot leak grants, callbacks or another app's data. | T51, T53 |
| T55 | iOS | Matching pool mechanisms. | Equivalent lifecycle/eviction contract and cleanup evidence; distinguish released owned references from immediate OS memory reclamation. | T52, T53 |

ADR 0002 remains part of the native lifecycle/pool target. Its sample numbers
are not chosen defaults for this plan. Do not promise B survives a renderer
termination that the OS actually reports as affecting both A and B; isolate
handling per affected instance and retain data in its independent owner.

## E. Real-app integration and parity — T56–T61

| ID | Target | Task / deliverable | Acceptance | Depends on |
| --- | --- | --- | --- | --- |
| T56 | Both/shared | Select the real host app(s), one useful screen and integration contract. | Identify actual repositories/host framework, public data/provider bindings, durable storage needs, lifecycle owner and supported matrix. If no real host is selected, real-app readiness stays pending. | T27, T48 |
| T57 | Android | Integrate the selected app screen with the native SDK. | Useful mini-app flow runs in the actual host app; framework-specific bindings are limited to the selected host model; credentials stay host-side. | T54, T56 |
| T58 | iOS | Matching real-app screen integration. | Equivalent function/data/lifetime behavior in the selected iOS host, with explicit platform differences documented. | T55, T56 |
| T59 | Android | Verify the declared real-device/OS/WebView matrix. | Physical-device evidence covers lifecycle, process loss, storage, navigation, sender identity and unsupported-feature paths, with exact versions and reproducible traces. | T57 |
| T60 | iOS | Verify the declared real-device/OS matrix. | Physical-device evidence covers the same contract, memory/termination conditions and current/minimum supported versions; simulator results are labeled separately. It includes the [iPhone check that was put off in T45](#before-t45-the-ios-27-check) and what iOS 27 asks before a page sees [the screen](ios-security-verification.md#open-for-the-maintainer). The minimum version considers that only WebKit 26.4 is known to refuse a sender whose origin is not that of the document in its frame ([ADR 0044](adr/0044-bind-the-ios-guest-channel-to-one-documents-key.md)), and that about iOS 26.5.2 to 27.2 let a hung page outlive its Portal ([evidence](ios-ended-page-verification.md)). | T58 |
| T61 | Both/shared | Reconcile cross-platform conformance and run browser/native regressions. | Both device matrices, shared vectors (including approved C01–C12 cookie/HTTP cases) and existing browser tests agree with the approved versioned contract; differences and failures are resolved or explicitly exclude a configuration. | T34, T59, T60 |

T56 can be prepared once its prerequisites are ready; it need not wait for
all later-numbered implementation work. Independent platform tasks may be
scheduled separately, but this plan does not request multi-agent delegation.

## F. Artifacts and deployment decision — T62–T65

| ID | Target | Task / deliverable | Acceptance | Depends on |
| --- | --- | --- | --- | --- |
| T62 | Android | Package a reproducible consumable native/JS artifact. | The selected packaging route imports/builds in a clean consumer; assets, types/API metadata and kernel/protocol versions are consistent. Public registry publication is not required. | T61 |
| T63 | iOS | Matching consumable artifact and clean-consumer build. | The selected packaging route includes the same contract/bundle and documented integration, without requiring this repository's undeclared paths. | T61 |
| T64 | Both/selected apps | Prepare and run a bounded pilot acceptance exercise. | Use the intended artifacts and declared device matrix; collect pass/fail evidence for real user flows and recovery. External distribution requires the maintainer's chosen destination/audience, not this planning request. | T62, T63 |
| T65 | Both/shared | Write native readiness/conformance record and release recommendation. | Every promised requirement maps to both-platform evidence; unresolved blockers stay visible; document compatibility, integration and recovery procedures. A maintainer can make a concrete deployment decision. | T64 |

## Working rules

- Keep the browser v0.1 baseline and previous task ids/lessons. T22–T65 are 44
  follow-up tasks; use the progress ledger for their actual state. Split a task further
  if evidence warrants it; retain its id and record the substeps/dependency change.
- One task ends with a small verified result and a Korean explanation with code.
  Add failing tests before functional implementation; write observation criteria
  before probes and record actual device/simulator results separately.
- Update HANDOFF, this plan and study/ as tasks complete. Commit/push when asked.
- A design task can be awaiting_decision; dependent implementation must not run
  on an unapproved draft. A probe may complete with evidence of incompatibility,
  while the implementation gate remains closed until an approved resolution.
- Never infer one OS's success from the other's result. Keep exact OS, WebView,
  SDK/toolchain and device versions in evidence. Do not invent minimum versions,
  performance guarantees, completion dates or task-duration estimates now.
- Keep JSON-RPC, async capabilities, host-held identity/grants and the pure kernel.
  The production origin invariant changes only through explicit approval.
- Select the first useful app flow within the approved capability set. New
  domain methods/scopes need their own explicit contract; real-app integration
  is not implicit authorization to introduce a plugin system or generic registry.
- Dynamic updates/CDN distribution, bundle signing, developer portal, plugin
  systems, Flutter wrappers, analytics and capability discovery are not added by
  this follow-up plan. Inter-Portal messaging is not required for native PoC.
- If a new automated browser runner is later adopted, follow the existing
  reportError/diagnostic decision requirement. Native test tooling must likewise
  be chosen explicitly; no runner or SDK is installed by this planning task.

## Primary documentation checked for planning

These references inform experiment design; they are not device verification.

- [Android in-app content](https://developer.android.com/develop/ui/views/layout/webapps/load-local-content): WebViewAssetLoader serves local assets through HTTP(S) origins; this is why the current production-scheme assumption needs a probe.
- [Android WebViewCompat](https://developer.android.com/reference/androidx/webkit/WebViewCompat): message APIs have runtime feature checks and origin restrictions; custom-scheme allow rules have different matching semantics from HTTP(S).
- [Android message listener](https://developer.android.com/reference/androidx/webkit/WebViewCompat.WebMessageListener): native callbacks expose the WebView, sender origin and main-frame information. T40 verifies the integrated instance binding, and T30 specifies document binding.
- [Android renderer termination](https://developer.android.com/reference/android/webkit/WebViewClient#onRenderProcessGone(android.webkit.WebView,%20android.webkit.RenderProcessGoneDetail)): an affected view needs cleanup and multiple views may share a renderer.
- [Apple scheme registration](https://developer.apple.com/documentation/webkit/wkwebviewconfiguration/seturlschemehandler(_:forurlscheme:)): custom handler registration is constrained; registering an already handled scheme is not a general HTTPS interception route.
- [Apple script message](https://developer.apple.com/documentation/webkit/wkscriptmessage) and [frame security origin](https://developer.apple.com/documentation/webkit/wkframeinfo/securityorigin): T26 measured custom-origin and frame metadata on the retained iOS simulator configuration. T41 verifies the integrated transport on its claimed configurations.

## Current checkpoint

T22–T27, T29–T34 and T36–T41 are complete (18 of 44 tasks). T35's local
bundle smoke passes. T36 runs the same host bundle in Android
JavaScriptSandbox through the Kotlin reference library in `native/android/`,
and T37 in iOS JavaScriptCore through the Swift package in `native/ios/`, with
identical output. T38 part 1 serves registered packages at their exact origins
from APK assets, with app-specific Profiles and the frame, worker, connection
and form policy verified in seven document paths. T38 part 2 gates each
store before loading: a recorded worker rule, verified cookie deny and an
empty cookie store, with retirement of every Portal on a refused store. T38
part 3 fetches registered remote images through a dedicated client that checks
every hop and carries no credentials. T39 follows the same three parts on iOS.
Its part 1 serves registered package directories at `moonpool://<id>/` through
a scheme handler, with one identified data store per app and the same policy.
Its part 2 gates each store before loading: verified cookie deny and two empty
cookie sources, answered by one network process, with retirement of every
Portal on a refused store. Its part 3 fetches registered remote images, each
request in a `URLSession` of its own that carries no credentials. T40 connects
guest and kernel on Android: every message is checked against what WebView itself
reports, and each document has its own generation. T41 does the same on iOS, where
WebKit does not name a document, so each one proves itself with a key that only it
was told. T42 connects the first providers on Android: the full manifest check, `profile` and
`storage`, and then the native cookie and HTTP services with a session for each app. T43
does both on iOS, where `URLSession` repeats requests and unpacks bodies by itself, so
each request has one connection and asks for an unpacked answer.
T23–T26 retain independent native origin,
message and document-lifetime evidence. T27 accepts the generic native facade
and private host engines in ADR 0025; actual providers, authenticated guest
transport and framework bindings are not implemented by its compatibility probe.
T28 is in progress. [SPEC §8](../SPEC.md#8-origin-and-isolation) adopts fixed
Android local HTTPS, exact iOS custom origins, a persistent guest WebView
store per exact manifest id and a local loader bound to a trusted package root.
SPEC §8.2.1 requires verified iOS startup before identified-store enumeration.
T39 retains integrated verification on the claimed native configurations.
SPEC §8.4 requires enforcing frame and worker policy and verified store eligibility.
SPEC §8.5 adopts separate host-registered image routes with pre-request HTTPS
hop checks. T38 part 3 verifies them on Android and T39 part 3 on iOS.
SPEC §8.6 requires direct remote WebView connection and off-origin form
refusal before sending. T38/T39, T42/T43 and T44/T45 retain integrated checks.
SPEC §3.1 and §9.1 require per-message sender checks and verified native
bootstrap delivery on both platforms. SPEC §9.2 records navigation containment
and terminal retirement. T44/T45 own integrated verification. The [native baseline](native-origin-contract.md)
records the resource coverage gates. SPEC §8.7 records the host-defined
[C05 service context](native-cookie-http-conformance-plan.md#accepted-c05-native-service-session-context).
T42/T43 retain the native service integration checks.
The namespace/store/cookie cases have
[bounded supplementary evidence](native-origin-contract-verification.md).
Android four runs/44 samples and iOS four runs/52 samples plus six startup controls
are independently verified. Retain the measured iOS enumeration/startup ordering
limit. After the maintainer reported disruptive crash dialogs, the crash
controls were stopped and routine verification used retained evidence. T29
records the native text and service contract. T30 fixes the `0.2` profile and
its document binding. T31 specifies endpoint-local pending outcomes and the
session fence. T28 completion still depends on integrated evidence.

[ADR 0027](native-cookie-http-contract.md) records the common async interface
approved on 2026-12-07. The paired broker and suppression fixtures supply
separate C01–C12 evidence, with the integrated suite and remaining host
contract still open.


The maintainer requested Git publication of the current T28 research and cookie
proposal on 2026-11-03. Android/shared probes are e40b95c; iOS probes are 44b5550;
contracts/reports are b7c25fc. The following study/progress checkpoint records
this grouping. Publication preserves proposed status and does not complete T28,
authorize new device experiments or publish packages/tags. Resume at the open
common-cookie/HTTP design and evidence gates after the requested Git handoff.

The paused broker experiment was resumed on request and collected on 2026-11-05. After
the code review fixes and the first-response rule for iOS `Basic` challenges, four
collections, two per platform, pass all 63 cases with identical guest-visible results;
read [the broker report](native-http-broker-verification.md). The iOS resend itself stays:
the server sees a second attempt, with the guest's own `Authorization`. T28 remains
incomplete — C04, C09–C12, real Portals and the bridge are still uncovered — and the
SPEC, the protocol and the production packages are unchanged.

On 2026-11-16 both broker probes compiled the C04 reference implementations
and passed the 109-case corpus and 70 HTTPS scenarios with the pinned PSL.
Android shut down before the iOS simulator booted. C04 broker evidence is
complete. C09–C12, real Portals, the bridge and T28 approval remain open.
[Broker results](native-cookie-c04-broker-verification.md)

The follow-up IPv6 registration fix applies the same host normalization to
registrations and requests. The new paired collection passed 71 scenarios.
[IPv6 registration check](native-cookie-c04-broker-verification.md#ipv6-registration)

The C09 browser-path pair confirms pre-load cookie admission, reload and
recreation for the same synthetic app, and C10's H/U/B cookie controls.
The candidate sends requests to a denied path when an approved image redirects
within its host. Redirect policy and retained service workers remain open.
[Browser-path evidence](native-cookie-paths-verification.md)

The C09 follow-up proves native checks of all tested redirect hops and
observes Android's retained worker serving cached HTML after network
suppression. The service-worker API is unavailable at the tested iOS
custom origin. C09 remains open for trusted worker absence evidence and
production loader integration.
[Follow-up evidence](native-cookie-paths-follow-up-verification.md)

The 2026-11-17 Android worker-admission probe finds no usable registration
list from the tested host-supplied data and same-origin frame contexts.
Ordinary navigation still receives a cached worker document with page
scripts disabled. All five unresolved cases stay closed before guest load.
Trusted eligibility evidence for an existing store is the next C09 decision.
[Cold-process worker evidence](native-worker-admission-verification.md)

The 2026-11-24 worker-prevention probe guards the entry and same-origin frame
from first use of an owned Android profile. Two collections record eight
enforcing CSP violations, both cold managed reopenings retaining data, and
four refusals before guest load for profiles without the required record.
Review policy coverage across executable documents and exclusive profile
ownership before selecting a production C09 rule.
[Worker-prevention evidence](native-worker-prevention-verification.md)

The Android inherited-document follow-up observes enforcing worker CSP in
the initial about:blank and srcdoc frames. Dedicated worker controls run in
both contexts. Service-worker registration has a positive control in
srcdoc and returns InvalidStateError even in the initial about:blank
control. Continue at exclusive ownership and remaining document coverage.
[Inherited document evidence](native-worker-contexts-verification.md)

The Android ownership follow-up observes native writes under deny after
a second caller retrieves the same named profile. The original handle
also observes the peer's policy change, while the control profile retains
its own policy and cookie. The SDK and host still need an enforceable
coordination boundary for supported integrations.
[Android ownership evidence](android-profile-ownership-verification.md)

In the Android C10 retirement probe, a real inspection sees a test
cookie in the shared profile. The gate invalidates and destroys
A1/A2, refuses two new A admissions, preserves their data and leaves the
same B document running. Two iOS runs match the event sequence with the
Swift gate, the accepted dual-source cookie inspection and native
WebView release. Writer exclusion and the other C10 controls stay open.
[Android retirement evidence](android-profile-retirement-verification.md),
[iOS retirement evidence](ios-profile-retirement-verification.md)

The Android writer-order follow-up records both orderings of admission
and a native cookie write coordinated by the fixture owner. Admission
holds the write through the first guest script, and a write started first
finishes before the inspection that refuses admission. The iOS fixture
matches both orders using its two native cookie sources. Both platforms
pass two retained collections. The production owner boundary remains open.
[Android writer-order evidence](android-admission-writer-order-verification.md),
[iOS writer-order evidence](ios-admission-writer-order-verification.md)

The ownership audit at `68a5bc8` finds the tracked native code in the
experimental tree. It records the store bindings, writer entry points
and control evidence to obtain once T38/T39 and T56 supply the loader
adapters and actual host integration.
[Native writer ownership checkpoint](native-writer-ownership-verification.md)

The Android C09 generated-frame follow-up compares real WebView control
and guarded pages. The ordinary same-origin frame still executes under
the candidate header, with its worker blocked. Blob and data frames
execute in the control and receive frame-policy refusals in the guarded
case. The paired iOS `moonpool://` fixture also refuses the guarded data
frame. Its guarded blob frame starts with the parent origin and reports
an enforcing worker refusal. Two collections per configuration pin these
outcomes. A common generated-document policy and the remaining C09
browser paths stay open.
[Android generated-frame evidence](android-local-document-frames-verification.md),
[iOS generated-frame evidence](ios-local-document-frames-verification.md)

The explicit frame source follow-up uses each fixture's literal app
origin and observes matching frame outcomes on both platforms. The
guarded `blob:` and `data:` frames are refused, and the guarded ordinary
frame starts with its worker blocked. A same-artifact iOS comparison
with `'self'` still starts the `blob:` frame. These collections cover the
listed frame cases in the fixture configurations.
[Explicit frame source evidence](ios-local-document-frames-verification.md#explicit-frame-source-follow-up)

The paired inherited-frame follow-up uses that candidate for initial
`about:blank` and `srcdoc` documents. Both children start with the
parent origin while their dedicated workers receive enforcing CSP
refusals. Both control workers run with independent script receipts.
[Inherited frame evidence](native-inherited-frames-verification.md)

The later `about:blank` follow-up verifies an actual document replacement
after an ordinary same-origin load. The replacement starts at the parent
origin on both platforms and reports the inherited worker refusal.
[Later navigation evidence](native-inherited-frames-verification.md#later-navigation-to-aboutblank)

The 2026-12-02 Android existing-store follow-up adds two cold refusal
controls. A matching worker-prevention record with a retained native
cookie yields present. A cookie-free profile with the control's record
yields unknown. Both leave the original IndexedDB marker intact across
two runs. The fixture's managed, empty profile continues to reopen.
[Existing-store evidence](native-worker-prevention-verification.md#existing-store-evidence-follow-up)

The later `srcdoc` follow-up verifies replacement of an already loaded
iframe on Android and iOS. The replacement starts at the parent origin.
Both control workers run in each platform's pair and both guarded workers
report an enforcing refusal with zero loader receipts.
[Later srcdoc evidence](native-inherited-frames-verification.md#later-navigation-to-srcdoc)

The paired C09 SharedWorker runs confirm an enforcing worker refusal
in a regular iOS frame and record constructor availability as false
on the measured Android WebView. Dedicated worker controls work on
both platforms.
[C09 SharedWorker evidence](ios-local-document-frames-verification.md#sharedworker-in-a-same-origin-frame)

The C09 draft ties the literal frame source and worker restriction to the
paired observations. On 2026-12-07 both platforms combined that policy
with a native image and direct fetch in a served same-origin child. Each
platform's two guarded runs decoded the image and produced zero fetch
receipts. The reviewed fixture also passed two pairs per platform in an
initial `srcdoc` child inheriting the entry's policy. Two further pairs per
platform confirmed the initial `about:blank` child kept its original
document during image loading and fetch refusal. Another two pairs on each
platform observed a served child replaced by `about:blank` before the image
and fetch, with the same resource outcomes. The later `srcdoc` assignment
confirmed the same image and fetch behavior in eight marked replacements.
A served same-origin grandchild also passed two pairs per platform with
both ancestor frame bindings verified. Two more pairs per platform
verified the XHR response body in the ordinary child and zero XHR
receipts on an enforcing refusal. Two pairs per platform then verified
Beacon, WebSocket and EventSource using independent POST, upgrade and
stream receipts. Android and iOS surfaced stream refusals differently.
Two pairs per platform then verified the native final-hop decisions,
decoded images and server receipts for approved and denied same-host
redirects in that child. The composed fixture also reopened eight managed
stores, refused the policy-mismatch and missing-cookie-result controls
before loading, and recovered all eight original markers on readmission.
The follow-up adds a real native cookie to the matching record in a separate
host-only writer process. Eight cold refusals preserved the exact cookie,
original marker and native binding. Nested XHR also passed two pairs per
platform. XHR also passed after `srcdoc` replacement with four tagged
control responses and zero guarded XHR receipts. The later blank navigation
and both initial inherited documents also passed two XHR pairs per platform.
The next comparison measures Beacon in the two replacement cases.
[Six XHR document paths](native-cookie-paths-follow-up-verification.md#xhr-coverage-across-the-six-document-paths),
[Replacement XHR measurements](native-cookie-paths-follow-up-verification.md#xmlhttprequest-after-assigning-srcdoc),
[Nested XHR measurements](native-cookie-paths-follow-up-verification.md#xmlhttprequest-from-a-served-grandchild),
[Cookie-present experiment](native-cookie-paths-follow-up-verification.md#cold-refusal-with-a-real-cookie-in-a-managed-store),
[Cold managed-store measurements](native-cookie-paths-follow-up-verification.md#measured-reopenings),
[Child image redirect measurements](native-cookie-paths-follow-up-verification.md#native-image-redirects-in-a-served-child),
[Beacon and stream measurements](native-cookie-paths-follow-up-verification.md#beacon-websocket-and-eventsource-in-a-served-child),
[Served-child XHR measurements](native-cookie-paths-follow-up-verification.md#direct-xmlhttprequest-from-a-served-child),
[Nested document measurements](native-cookie-paths-follow-up-verification.md#network-requests-from-a-served-same-origin-grandchild),
[Later srcdoc measurements](native-cookie-paths-follow-up-verification.md#network-requests-after-assigning-srcdoc),
[Later blank measurements](native-cookie-paths-follow-up-verification.md#network-requests-after-navigation-to-aboutblank),
[Initial blank measurements](native-cookie-paths-follow-up-verification.md#initial-aboutblank-child-network-check),
[Initial srcdoc measurements](native-cookie-paths-follow-up-verification.md#initial-srcdoc-child-network-check),
[Child network measurements](native-cookie-paths-follow-up-verification.md#ordinary-same-origin-child-network-check),
[Subsequent C09 frame and worker decision](native-cookie-http-conformance-plan.md#accepted-c09-frame-and-worker-policy)

The 2026-12-04 C10 follow-up checks `unknown` retirement on both platforms
by withholding one presence observation from A3. A1/A2 retire, A3/A4
have zero loads, and B's document and A's IndexedDB data survive.
[C10 missing-evidence verification](ios-profile-retirement-verification.md#refusal-when-a-cookie-source-is-unavailable)

The paired C10 host locality runs confirm both controls keep their
original HTTPS documents and isolated cookie behavior through A's
unknown retirement. A's stored data and B's document remain available.
[C10 host locality evidence](ios-profile-retirement-verification.md#host-and-unrelated-webview-controls-during-retirement)

The requested T25/T26/generation publication is confirmed through b4b7721 after
four logical commits. The maintainer subsequently requested T27 publication:
42ece91 retains probes/evidence, followed by the decision/study documentation
checkpoint f585961. The current session resumed T28 as a proposal; no package/tag
release, new Git publication or production native implementation is implied.

## Earlier publication checkpoints

The initial planning checkpoint was committed/pushed as 10d75d3 at the
maintainer's request. The maintainer also requested committing and pushing the
completed T22 documentation checkpoint on 2026-10-27, published as db8d6ed.
The maintainer requested Git publication of T23, paused T24 preparation and the
cleanup checkpoint on 2026-10-27. T24 was paused without iOS measurements then;
it resumed and completed on 2026-11-02.
That batch is published as 9f6f300. The additional scheme discussion and study
notes are also explicitly requested for Git publication; no origin policy is
approved by publishing them.
