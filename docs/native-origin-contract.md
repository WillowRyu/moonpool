# T28 — Native origin, local-loader and bootstrap contract proposal

Date: 2026-11-02
Status: The platform origin mapping, guest WebView store binding, iOS store
startup, local package loading, native sender checks, native navigation, and
C09 frame, worker, image, connection and form policies were approved on
2026-12-07. SPEC records them in [§8](../SPEC.md#8-origin-and-isolation) and
§8.2–§8.6, [§3.1](../SPEC.md#31-transport-contract), and
[§9.1–§9.2](../SPEC.md#9-security-requirements). Remaining resource coverage
and bootstrap rules are under review.
[Measured results and support limits](native-origin-contract-verification.md)
inform the decision in [ADR 0026](adr/0026-bind-native-origins-loaders-and-bootstrap.md).
The [common async cookie/HTTP interface](native-cookie-http-contract.md) is
approved, with its public details and integrated evidence still under review.

## Evidence and the proposed change

| Existing rule / evidence | Consequence | Proposal |
| --- | --- | --- |
| The original SPEC §8 mandated the same custom origin shape on both OSes | [T23](android-origin-probe-verification.md) observes Android A/B custom origins collapse and DOM/storage mix | Accepted Android local HTTPS with a stable per-app host and the retained iOS custom scheme |
| [T24](ios-origin-probe-verification.md) separates iOS DOM/localStorage/IndexedDB; custom cookies stay empty | Raw browser cookies differ; the maintainer requires equal product behavior | Approved common async cookie/HTTP API and the accepted browser-cookie admission baseline |
| T23/T24 use shared website stores with public fixtures | Neither protects an integrating app's authenticated default store or separates cookies for a common remote API host | Accepted persistent per-app guest website stores, separate from host stores |
| [T25](android-message-probe-verification.md) observes listener metadata and the limits of later port callbacks | Port callbacks lack independent source origin and main-frame metadata | Accepted native metadata checks on every inbound bridge message |
| [T26](ios-message-probe-verification.md) distinguishes direct replies from generic execution | Correct origin is insufficient for document lifetime | Retain ADR 0024; finalize bootstrap/generation details in T30 |

The original measurements justify changing the platform contract. The new
[supplementary evidence](native-origin-contract-verification.md) now measures the
Android .invalid namespace and both per-app store APIs. Its O01–O06 table separates
actual observations, modeled negatives and remaining limitations. The six iOS
startup controls expose an initialization-order requirement in the tested setup;
no broad platform-conformance claim follows.

## 1. Trusted registration and stable identity

Before creating a guest, the native manager validates its bundled manifest and
creates a trusted registration containing the exact app id, package root,
physical origin, website-store identity and host-selected grants. The manifest
permission declaration cannot grant itself access. Provider partitions remain
keyed by the full manifest id; origin hosts, hashes and guest messages never
replace that id. The host runtime remains private under ADR 0025.

For Android, SPEC §8 and §8.2 fix the key, origin and profile name. The entry
URL construction remains part of the loader proposal.

```text
key = lowercase RFC 4648 base32(SHA-256(ASCII(exact manifest.id))), no padding
origin = https://mp-<key>.invalid   (default HTTPS port, no alternate port)
profile name = moonpool-v1-<key>
entry URL = origin + / + individually URL-encoded accepted entry path segments
```

The full digest yields 52 base32 characters; mp- makes a 55-character DNS label.
Do not truncate the digest, hash a version/path, case-fold the id, add a shared
parent label, or select a random host per Portal. Verify URL parsing preserves
the expected scheme/host/port. The registry checks full-id-to-origin/profile
uniqueness; a collision is an admission error, never app merging. This is stable
within an integrating host's installation and across app version/Portal changes.
The key is public naming data, not a secret or authorization proof.

[RFC 6761 §6.4](https://www.rfc-editor.org/rfc/rfc6761#section-6.4) reserves `.invalid`
and its descendants. The approved Android mapping uses that reserved namespace
to avoid registered-site collisions. Android's loader documentation recommends
its reserved default domain or a domain the integrator owns. The approved
mapping requires the host's local interceptor to deny misses without involving
DNS, TLS or an HTTP server.

For iOS, retain moonpool://<exact manifest.id>/ with no credentials or port.
Registration must round-trip the exact scheme/host through native URL parsing
and the supported security-origin representation without aliases. The manifest
grammar permits ids beyond ordinary DNS label/length limits. Such an id can be a
valid manifest yet unsupported by the native loader: report a host-local
registration failure, not -32602 over a nonexistent bridge. Do not silently trim,
rewrite or hash an unsupported iOS id. A supported-platform id matrix must pin
the actual admission boundary before the loader is claimed complete.

Both platforms pin the registration independently of the current URL. Parsed
sender origin must equal the registration's origin; null/opaque, wildcard or
prefix matches are insufficient. The origin root is an identity, not permission
to list files. The manifest's accepted entry text stays unchanged (§7); URL
encoding when constructing a load request does not relax manifest validation.

## 2. Website stores, cookies and retained data

SPEC §8.2 requires one persistent guest website-data partition per registered
app, shared by same-app Portals. Other apps, the platform default store and
every host-authenticated WebView stay outside that partition, even when they
access the same remote service hostname.

| Platform | Accepted ownership | Admission and lifetime |
| --- | --- | --- |
| Android | App-specific WebView Profile, named above | Require MULTI_PROFILE; setProfile before using/loading the WebView; use its own cookie/storage APIs |
| iOS | App-specific identified persistent WKWebsiteDataStore | Persist a nonzero UUID against the full id before creating/loading its WebView; reuse it across Portals and launches |

Verify the persistent registration before guest load. Loss or mismatch of an
existing assignment refuses admission and preserves the existing data. Portal
teardown preserves the app's website store and the retained `storage.*`
provider. T48 retains recovery and provider durability work.

Host session cookies, tokens and credentials must never be copied into these
stores. Any later remote-service authentication must use separate app-scoped
credentials under SPEC §9.4; no token service is implemented here. This also
requires integrators to keep their own authenticated WebViews out of guest
partitions. A global cookie-disable switch would affect unrelated views and is
not a substitute for ownership.

Different origins are not enough for cookies: a Domain cookie can cover sibling
hosts, and ports do not separate it. The .invalid layout deliberately avoids a
shared registrable parent beneath the suffix. Parent-domain rejection is now measured on the retained Android target, alongside
the independent per-app-store boundary; each newly claimed configuration still
requires the same evidence. Test host-only, parent-domain and persistent cookies;
an empty cookie is not a passing isolation control unless cookie unavailability
is the expected case and a working HTTP(S) control is recorded.

Portable guest requirements include app-isolated DOM, localStorage and IndexedDB.
Browser storage is not a provider durability guarantee. T28's retained iOS
custom-scheme document.cookie remains unavailable in the measured configuration.
That observation is preserved; it no longer closes the product cookie contract.

The maintainer requires equal Android/iOS cookie behavior. The approved
[common cookie/native-HTTP interface](native-cookie-http-contract.md) makes engine
cookies unavailable on both platforms and supplies an app-owned asynchronous
session interface. Native HTTP automatically handles eligible server cookies;
raw document.cookie is not emulated through synchronous bridge calls. Independent
native-jar ownership remains unimplemented. Later
[C09/C10 suppression measurements](native-cookie-suppression-verification.md)
establish bounded policy locality but expose existing-cookie read/send on iOS.
The [admission baseline](native-cookie-store-admission.md), accepted as a direction
on 2026-11-03, requires refusing
cookie-bearing or unverified stores while preserving the same registration and
non-cookie data. This is not an approved migration or evidence of full containment.
Original tests remain unchanged; their passing controls are not new broker tests.

## 3. Loader confinement and network separation

### Accepted local package rules

Before loading the guest, bind each Portal's local loader to its registration's
exact origin and package root. A request URL cannot select a different app or
root. [SPEC §8.3](../SPEC.md#83-native-local-package-loader) records the following
rules. On Android, a `WebViewAssetLoader` behind the bound interceptor must turn
misses into local failures. iOS serves its registered `moonpool` origin with
`WKURLSchemeHandler` under SPEC §8.

1. Admit only the exact registered local authority and GET/HEAD. Serve only
   regular packaged files, with correct MIME; HEAD has no body. No directory
   listing, automatic SPA index fallback, native file/content access or redirects
   from the local namespace to a network URL.
2. Treat manifest paths as unencoded paths (§7). For resource URLs, parse using
   the platform URL API and decode each escaped path segment exactly once using
   strict UTF-8. Reject malformed escapes, decoded separators/backslashes,
   controls and traversal above the selected root. A decoded percent sign is
   literal; never decode a second time. Query/fragment do not select filesystem
   paths. URL normalization cannot replace actual resolved-file confinement.
3. Resolve canonical filesystem paths, including symlinks where available, and
   verify containment in the trusted immutable root before reading. A shared
   text prefix is insufficient. Keep lookup/read protected from a mutable-root
   swap. APK entry lookup must likewise remain inside the selected app prefix.
4. Missing, unreadable, unsupported-method and denied local resources produce a
   local failure response. A WebViewAssetLoader null result must not become
   default network fallback. Reject other Moonpool app authorities locally;
   never serve their bytes through this Portal. No wildcard CORS response.

### Accepted WebView request policy

SPEC §8.4 requires the native frame and worker response policy and verified
store eligibility. SPEC §8.5 covers host-registered remote images through
the isolated native client. SPEC §8.6 blocks direct remote WebView connections
and off-origin form submission before sending requests. Guest access to
remote services uses an explicit native service grant. Same-app package
resources stay with their approved loader.

### Proposed remaining resource coverage and scheme-task rules

- Other remote resource types remain in review. Executable remote content joins
  the app's trust and can invoke its granted SDK authority, so such delivery
  needs its own policy and tests.
- Interception and navigation gaps, including redirects and unsupported URL
  schemes, must fail closed for local content. Verify cache and restart behavior
  as well as online and offline misses. The approved worker and document guards
  still apply under SPEC §8.4 and §9.2.
- iOS stopped `WKURLSchemeTask`s receive no further response, data or finish
  calls. Release outstanding task owners on retirement.

T38/T39 must derive failing loader tests before code, including real filesystem
cases and actual network observers.

## 4. Navigation and bootstrap authority

### Accepted native sender checks

The native host uses callback metadata to verify the active Portal's WebView,
exact registered origin and main-frame sender on every inbound bridge message.
Drop the message if verification fails. The binding must remain active at
kernel delivery, including after a queued hop. Payload fields cannot select the
app, origin, frame or grants. The kernel checks granted scopes at dispatch.

Android uses `WebMessageListener` registered for the exact app origin before
load. It supplies the WebView, source origin and main-frame flag. iOS retains
`WKScriptMessageHandlerWithReply` with the equivalent native checks.
[SPEC §3.1](../SPEC.md#31-transport-contract), [SPEC §9.1](../SPEC.md#9-security-requirements)

Main-frame-only admission restricts direct bridge callers. An authorized top
frame can still proxy application data on someone else's behalf; neither this
contract nor a document generation proves the provenance of its arguments.
The declared scope/grant remains the authority to execute a capability.

### Accepted native navigation and retirement

Install document guards before guest load. Permit ordinary same-app navigation
and reload, and block foreign main-frame and subframe documents. Bridge-enabled
main documents use the registered local loader. The initial empty WebView has
no bridge authority, and popups or new windows cannot inherit it. Same-origin
child documents share the app's trust, while direct bridge messages must still
pass the native main-frame check.

A user-activated external link may open in the system browser under host
policy. The host may preserve the current document and Portal only if it
definitively cancelled the in-Portal navigation before document replacement
and retirement. Other forbidden navigation or an enforcing containment
violation retires only the affected Portal, even when the destination was
blocked. Mark it inactive before bridge and WebView cleanup. Another visit to
the registered origin cannot reactivate it. After retirement, only an explicit
host action can create a fresh Portal.

T44/T45 must verify redirects, form/POST submissions, frames, popups, history
restoration and programmatic replacement in each claimed configuration. When
coverage cannot be enforced or verified, keep the bridge disabled.
[SPEC §9.2](../SPEC.md#9-security-requirements)

### Proposed document bootstrap

The native manager chooses the app, WebView, host-runtime owner, origin, store
and grants before loading. T30 will specify the document binding used after the
native metadata checks. T29 and SPEC govern JSON/kernel validation. Native
registration/support errors stay host-local. Guest-facing handlers use the
guest-accessible world. A content-world label by itself carries no sender or
host-runtime authority.

Public bootstrap snapshots flow only to the bound admitted document and private
runtime owner. They contain no credentials and are not selected by guest URL
parameters. Direct native replies are preferred over generic global JS execution,
but neither an observed reply-proxy object identity nor navigation load callback
is a universal document identifier. T30 must specify generation issuance, initial
binding, duplicate/retry behavior, notifications and stale queued replies. T29
owns text/codec failures; T31 owns pending-call/renderer-loss/close semantics.
This draft deliberately adds none of those wire fields or error codes.

## 5. Compatibility and support failures

The proposal changes Android's physical origin and introduces explicit native
store ownership. The repository currently retains research fixtures, not a
conforming published native SDK. Preserve those fixtures/evidence as historical
data. Never import collapsed custom-origin storage as if it belonged to one app;
the original ownership may be ambiguous. Do not delete or silently migrate any
existing browser data. Future installed mappings require an explicit migration
decision; changing an origin or store re-keys browser data.

Keep browser-development §8.1.1 and the provider app id unchanged. No automatic
protocol version bump follows merely from a native URL change; T30 separately
owns the future wire migration. If approved, record native compatibility changes
in CHANGELOG and update CLAUDE.md itself, preserving its instruction symlinks.

Before loading, check the runtime/transport/store features as well as origin and
package registration. [SPEC §8.2.1](../SPEC.md#821-ios-identified-store-startup)
requires verified WebKit startup before enumerating identified stores for guest
admission. The retained iOS 26.4.1 configuration succeeds after an empty
nonpersistent view initializes the engine. The host releases this temporary
view, and each guest uses its assigned persistent store under §8.2. Unsupported
configurations report a host-local failure before enabling guest authority.
No file://, shared-origin/default-store, wildcard
listener, guest-realm kernel or JavascriptInterface fallback. No product minimum
OS, broad provider range or numeric resource cap is established by API existence.
Per-app profile/storage overhead must feed the already planned T53 measurements.

## 6. Proposed SPEC edits and acceptance gates

### Accepted platform origin mapping

T23 observed collapsed app origins and shared DOM and storage on the
measured Android WebView under the original custom-scheme rule. The
supplementary probe verified separate Android app origins with the fixed
HTTPS mapping and retained the exact iOS custom scheme.

The maintainer approved the platform origin mapping on 2026-12-07.
SPEC §8 now pins the Android origin and local interception requirement,
retains the iOS mapping, and requires refusal of collisions and remapping.
The common async cookie/HTTP interface was also approved, with its public
details tracked separately. The measured WebKit startup condition and
integrated loader and transport gates remain in scope for review.
[Origin and store verification](native-origin-contract-verification.md),
[Cookie and HTTP evidence boundary](native-cookie-http-conformance-plan.md#evidence-needed-after-the-bounded-fixture-review)

### Accepted guest WebView store binding

The maintainer approved the persistent binding in §2 on 2026-12-07.
SPEC §8.2 fixes Android's named Profile and iOS's persistent identified
`WKWebsiteDataStore` UUID. Same-app Portals reopen the store assigned to
their exact manifest id. The host refuses guest load before execution when it
cannot verify an existing binding or use the required store, preserving data.

Retained Android and iOS runs cover stable ownership and cold reopening.
Contract tests cover modeled unsupported, collision and lost assignment cases.
The measured iOS startup constraint still applies to the tested configuration.
T38/T39 cover the integrated loaders, and T48 covers durable registration
and recovery semantics.
[SPEC §8.2](../SPEC.md#82-native-guest-website-stores),
[Platform store evidence](native-origin-contract-verification.md),
[Accepted admission boundary](native-cookie-store-admission.md#3-admission-sequence-and-shared-ownership)

### Accepted per-message native sender verification

The maintainer approved the checks in §4 on 2026-12-07. SPEC §3.1 selects
Android `WebMessageListener` scoped to the registration's exact origin and
retains iOS `WKScriptMessageHandlerWithReply`. SPEC §9.1 requires checks of the
active Portal's WebView, exact source origin and main frame before kernel
delivery. T25 confirms the listener supplies the metadata absent from later
port callbacks. T26 confirms the equivalent native iOS metadata checks.

The bounded archive replays pass 175 Android controls and 187 iOS controls.
T40/T41 verify the integrated transports on their claimed configurations.
T30 owns document binding for same-origin replacement, and T31 owns
pending-work behavior. Local package loading is recorded separately in §8.3.
[T25 evidence](android-message-probe-verification.md),
[T26 evidence](ios-message-probe-verification.md)

### Accepted native local package loading

The maintainer approved the local resource rules in §3 on 2026-12-07.
SPEC §8.3 binds the native loader to the registered app's exact origin and
trusted package root. It specifies `GET` and `HEAD` for regular packaged files,
single decoding and actual file confinement, and local failure without network
fallback. SPEC §7 still governs validation of the manifest entry.

The manifest test suites pass 196 syntax and validation cases. The T23/T24
archive verifiers pass 344 Android and 790 iOS assertions, including bundled
resources with the loopback controls stopped. These fixtures support local
delivery; O07 at T38/T39 verifies confinement with actual packaged files,
resolution controls and network observers. T28's local research resolvers were
designed for origin comparisons, so their results establish no per-Portal
loader conformance. Remote request policy and navigation retain their own gates.
[SPEC §8.3](../SPEC.md#83-native-local-package-loader),
[T23 local resource evidence](android-origin-probe-verification.md#evidence-matrix),
[T24 local resource evidence](ios-origin-probe-verification.md#evidence-matrix),
[T28 verification boundary](native-origin-contract-verification.md#interpretation-boundaries)

### Accepted native navigation and Portal retirement

The maintainer approved the native navigation profile in §4 on 2026-12-07.
SPEC §9.2 now requires pre-load navigation guards, retirement of the affected
Portal on forbidden navigation and definitive cancellation before a system-browser
handoff may preserve the current document. It requires coverage verification in
each claimed configuration and explicit host action to create a new Portal after
retirement.

T24 observed navigation among test documents in a permissive fixture. The C10
host-locality replays pass two reports per platform. They confirm that after a
cookie-policy refusal retires A, B and the control WebViews retain their
original documents. T44/T45 must verify that actual forbidden navigation
triggers retirement, that a definitively cancelled handoff preserves the
original document, and that required frame, redirect, form, popup and history
paths obey the same rule. Document generations remain T30, and pending-work
semantics remain T31. The C09 remote-resource and worker gates remain separate.
[SPEC §9.2](../SPEC.md#9-security-requirements),
[T24 navigation observations](ios-origin-probe-verification.md#evidence-matrix),
[C10 retirement evidence](ios-profile-retirement-verification.md#host-and-unrelated-webview-controls-during-retirement)

SPEC §8.4 records the [accepted C09 frame and worker policy](native-cookie-http-conformance-plan.md#accepted-c09-frame-and-worker-policy).
SPEC §8.5 records the [accepted C09 remote image policy](native-cookie-http-conformance-plan.md#accepted-c09-registered-remote-image-policy).
SPEC §8.6 records the [accepted direct WebView connection and form policy](native-cookie-http-conformance-plan.md#accepted-c09-direct-webview-connection-and-form-policy).

### Accepted iOS identified-store startup

The maintainer approved verified iOS startup on 2026-12-07. SPEC §8.2.1
requires a configuration-verified WebKit startup sequence before identified
persistent store enumeration for guest admission. Initialization runs without
guest content or authority. Unverified or failed startup results in a host-local
admission failure before enumeration or guest load.

The iOS archive verifier passes 1,344 assertions with 52 retained observations
and 92 identity rows. Six separately retained API-order controls record four
historical cold crashes and two successful initialized cases. The positive
controls used an empty, never-loaded nonpersistent `WKWebView` for engine
initialization and then enumerated successfully. The measured initializer
belongs to that simulator/toolchain configuration. T39 verifies a safe sequence
and the assigned persistent guest store on each claimed configuration, and T53
measures startup cost. Routine checks use retained reports.
[SPEC §8.2.1](../SPEC.md#821-ios-identified-store-startup),
[Measured startup controls](native-origin-contract-verification.md#ios-startup-ordering-finding)

SPEC §8.7 records the [accepted C05 native service-session context](native-cookie-http-conformance-plan.md#accepted-c05-native-service-session-context).

### Native bootstrap ownership decision for approval

SPEC §9.1 verifies sender metadata on inbound messages. ADR 0025 selects a
private host runtime for each native Portal. The remaining decision assigns
who chooses initial native configuration and where public bootstrap data can
be delivered.

| Decision | Consequence |
| --- | --- |
| Adopt the native bootstrap ownership rule in §4 | The host selects the trusted app registration, WebView, native runtime owner and Portal grants before loading the guest. Derive the public bootstrap snapshot from that binding and deliver it only to the admitted document and its matching private host runtime. Verify both bindings at delivery. Guest URL parameters and message fields cannot select app identity, policy, grants or provider partitions. |
| Defer the native bootstrap rule | The native sender and private-runtime decisions apply. The bootstrap selection and delivery requirements stay under review. |

The snapshot contains public configuration and excludes credentials under SPEC §9.4.

The archived T27 checks pass across 12 owners and 180 common-kernel vectors,
with 120 evidence checks and two local VM contract tests. They cover private
owner selection, fixture snapshot seeding and retired-owner fencing. T25/T26
replay 175 Android and 187 iOS controls for native callback identity and reply
delivery. The evidence does not establish integrated guest bootstrap or a
cross-platform document identifier. T29 owns the codec and wire validation,
T30 owns document generation and initial binding, and T31 owns pending work.
T40–T43 verify the native transport and actual host integration.
[T27 ownership evidence](trusted-runtime-verification.md#tests-and-measured-runtimes),
[T25 sender evidence](android-message-probe-verification.md),
[T26 reply evidence](ios-message-probe-verification.md)

Further proposed amendments require explicit approval.

| Location | Proposed amendment |
| --- | --- |
| SPEC §7 | Clarify that syntactic manifest validity does not establish platform loader support; native admission never rewrites ids |
| SPEC §8 | Integrate the agreed portable cookie behavior for approved guest stores |
| SPEC §9.1 | Document-specific bootstrap ownership |
| SPEC §9.4 | Credential isolation for the portable cookie profile |

Acceptance cases to write before any supplementary probe/loader implementation:

| Cases | Required positive and negative observations | Gate |
| --- | --- | --- |
| O01 identity | Same exact id retains origin/store across two Portals, version and restart; different ids differ; collision/remap rejected | T28 supplementary + T38/T39 |
| O02 parsing | Long/boundary labels and numeric/hyphen ids; exact scheme/host/port; invalid iOS roundtrip rejects without rewriting | T28 supplementary + loader unit tests |
| O03 local storage | Real loaded A/B DOM, localStorage and IndexedDB controls in the newly selected stores, including restart | T28 supplementary |
| O04 cookies | Working HTTPS host-only/persistent control; Domain=invalid and sibling/parent negatives; iOS custom absence labeled unavailable | T28 supplementary |
| O05 shared service | Same remote HTTPS cookie host through A/B/host-auth partitions: distinct public sentinel cookies, same-app sharing and restart | T28 supplementary |
| O06 unsupported stores | Missing MULTI_PROFILE / identified-store support, early initialization, lost/duplicate assignments: no guest load or default fallback | T28 supplementary + T38/T39 |
| O07 loader | Actual files, symlinks, Unicode/space/percent paths, separators/traversal, misses, methods and wrong app; no network fallback online/offline | T38/T39 |
| O08 sender | Correct origin/wrong view, direct subframe, foreign/null origin, forged fields and retired owner rejected; main frame succeeds; same-origin child access via top is explicitly shared app trust | T40/T41 |
| O09 navigation | Same-app control plus foreign redirects/POST/frames/popups/history; violation retires only A while B works; definitively cancelled host-handled external link keeps its original document active | T44/T45 |
| O10 lifetime | Old initialize/result/error/notification excluded on reload and A→B→A; grants/provider data and accepted effects retained | T30/T31 contract, T32/T33 and native integration |

The maintainer selected this direction for the supplementary probes on
2026-11-03. Those probes and independent verification are complete within
the recorded limits. T28 records the approved origin mapping, guest WebView
store binding, sender verification, local package loading, native navigation,
C09 frame, worker, registered image, connection and form policies, iOS startup,
and the common async interface. Review of the remaining native host rules and
the C01–C12 parity gates precedes the remaining SPEC amendments and dependent
implementation.

## Primary sources

- [Android local content](https://developer.android.com/develop/ui/views/layout/webapps/load-local-content) and [WebViewAssetLoader](https://developer.android.com/reference/androidx/webkit/WebViewAssetLoader): HTTP(S) interception, domain guidance and nullable misses.
- [Android native message metadata](https://developer.android.com/reference/androidx/webkit/WebViewCompat.WebMessageListener): actual WebView/sourceOrigin/isMainFrame, separate from message payload.
- [Android setProfile](https://developer.android.com/reference/androidx/webkit/WebViewCompat#setProfile(android.webkit.WebView,java.lang.String)) and [Profile](https://developer.android.com/reference/androidx/webkit/Profile): runtime feature gate, early selection and partition-specific services.
- [Apple identified website data stores](https://developer.apple.com/documentation/webkit/wkwebsitedatastore/init(foridentifier:)) and [public WebKit header](https://github.com/WebKit/WebKit/blob/main/Source/WebKit/UIProcess/API/Cocoa/WKWebsiteDataStore.h): persistent UUID-selected stores; API availability is not device evidence.
- [Apple scheme registration](https://developer.apple.com/documentation/webkit/wkwebviewconfiguration/seturlschemehandler(_:forurlscheme:)): cannot replace an already-handled scheme.
- [RFC 4648 base32](https://www.rfc-editor.org/rfc/rfc4648#section-6), [RFC 6761 .invalid](https://www.rfc-editor.org/rfc/rfc6761#section-6.4), [RFC 6265 cookie scope](https://httpwg.org/specs/rfc6265.html): naming and domain rules, not a native conformance claim.
