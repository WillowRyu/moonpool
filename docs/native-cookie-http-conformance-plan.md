# T28 — Common cookie/HTTP review and paired evidence plan

Date: 2026-11-03
Review and test design are complete. The C01–C08 broker suite, including C04,
passed on both native probes on 2026-11-16. C09/C10 have bounded measurements.
[Broker evidence](native-cookie-c04-broker-verification.md),
[Suppression evidence](native-cookie-suppression-verification.md)
The iOS retained-cookie failure, the full corpus and final contract approval remain open;
the iOS `Basic` 401 parity item was closed by committing the first response.
This accompanies the [proposed contract](native-cookie-http-contract.md) and
[ADR 0027](adr/0027-unify-cookie-sessions-through-async-native-http.md).
It tracks evidence for the common cookie/HTTP contract and its approval.

The subsequent [accepted admission baseline and recovery draft](native-cookie-store-admission.md)
adds reviewable subcases for C09–C12: whole-partition presence, preserved non-cookie
data, same-app concurrency, stale callbacks and explicit recovery. These subcases
are pending despite baseline acceptance on 2026-11-03; recovery remains unapproved,
and the original seeded-cookie iOS failures remain recorded as failures.

[iOS partition and writer verification](native-cookie-partition-writer-verification.md) adds a C09 blocker: a new process's
first enumeration falsely reported empty. Its evidence rule is an accepted design direction,
and [a bounded run](native-cookie-empty-store-verification.md) measured it on cookie-free and cookie-bearing stores. [Android's new-process answer](native-cookie-android-restart-verification.md) was also
measured, as was [iOS's first question in a new process](native-cookie-first-question-verification.md). C09 stays open.

[Bounded admission verification](native-cookie-admission-verification.md) now covers
the prepared native presence/refusal/data-preservation cases and nine controlled
callback scenarios. Whole-backend iOS partitioned coverage and real writer/owner
exclusion remain open; do not mark the entire admission or C09/C10 corpus complete.

[Native HTTP transport evidence](native-http-transport-verification.md) is the first broker-side measurement. It covers transport prerequisites of
C02, C03, C06 and C08, not those cases. The maintainer accepted its transport rules as a design direction on
2026-11-03, and the procedures below reflect them.

[Android global handler evidence](native-http-global-handlers-verification.md) found a host's `CookieHandler` and `Authenticator`
reach `HttpURLConnection` with no per-request opt-out. [OkHttp evidence](native-http-okhttp-verification.md) measures the alternative the
maintainer accepted on 2026-11-04, pinned to 5.5.1. Android broker experiments for C01–C08 use that client.

[Broker evidence](native-http-broker-verification.md) is the first paired broker measurement, collected on 2026-11-05: 63 cases
drawn from the C01–C03 and C05–C08 subsets pass on both platforms, with identical guest-visible results, receipts and jar effects.
It answers both questions the transport report left open about the accepted iOS `Basic` 401 resend: the jar keeps the second
response's cookie, and the guest's own `Authorization` is replayed. The first of those broke parity, until [a later measurement](native-http-failure-response-verification.md) found the first cookie readable at the
challenge and the broker started committing it. It also measures that a comma in a cookie value can drop `HttpOnly` on both
platforms, which the contract now states.
The [C04 port](native-cookie-c04-broker-verification.md) repeated the 63
scenarios and added seven HTTPS scenarios plus the full in-app corpus on
each platform. A follow-up added an eighth scenario for expanded IPv6 service
registration. C09–C12 remain open.

The paired C09 browser-path probe records first execution after the cookie gate,
reload/recreation, and C10 host/other-profile controls. An approved static
image redirected to a denied path on the same host reached the server on both
platforms. The full C09 boundary remains open.
[C09 browser-path evidence](native-cookie-paths-verification.md)

## 1. Review outcome and decisions still required

The maintainer approved the common async service and cookie interface for
Android and iOS on 2026-12-07. It builds on the accepted store admission,
transport and cookie-parser decisions. The C01–C12 fixture results below
inform the remaining contract work. SPEC §6.5 records the public schemas and
typed errors. SPEC §4.9 and §6.5 record the T31 pending and lifetime semantics.

| Existing behavior / constraint | Interface direction and details to review | Consequence and remaining evidence |
| --- | --- | --- |
| Browser cookie support differs in retained Android/iOS probes | Both guest WebViews have ineffective cookie writes and empty reads. The app-owned native jar handles service sessions | `document.cookie` callers migrate to the SDK. C09/C10 show bounded suppression and host locality. Store and writer ownership still require integration |
| The current capability set has no native HTTP client | An explicit HTTP grant and host-approved HTTPS origins authorize native service requests. SPEC §8.7 derives first-party cookie context from the trusted registration | C01/C05 measure dispatch authorization, the fixture request context and host credential isolation |
| Native credentials and redirect behavior need a portable default | Include cookies by default, omit both sending and storing when requested, and return 3xx for explicit client handling | Fetch credentials and redirect login call sites need adaptation. C02/C06/C12 cover these behaviors in the fixture clients |
| Portal and native session lifetimes are separate | One app jar is shared across Portals. An app-wide reset fences older writes, and session cookies end on host-process restart | C07/C08/C11 cover warm sharing, reset and fresh in-memory processes. T48 owns persistent restoration |
| Current providers map throws to fixed -32603 | SPEC §6.5 fixes request/result schemas and native provider error semantics | T35 implements typed provider outcomes; T42/T43 verify the native adapter and T33 verifies local pending-call behavior |

This touches **SPEC §9.1–§9.7**, particularly credential separation, dispatch
authorization, asynchronous operation and schema validation. Service registration
restricts an existing grant; it never grants a capability by itself. Preserve
§4.2 validation order, §4.5 timeouts and §4.6/§4.7 first-settlement behavior.
The platform origin mapping in §8 and capability set in §6.3 remain normative.

### Accepted common interface

The portable profile uses the app's native cookie jar, a host grant and an
approved HTTPS service for targeted operations. It provides explicit omit,
manual redirects and a separate app-wide session reset. WebView cookie
suppression follows the accepted admission baseline. Clients using browser
sessions migrate through an explicit adapter at their request boundary.

The [C12 native client evidence](native-cookie-c04-broker-verification.md#c12-shared-javascript-client-calls-both-native-brokers)
and [failure controls](native-cookie-c04-broker-verification.md#c12-stops-after-a-broker-failure)
show the migration consequences in both native fixtures. T48 governs durable
restoration and the [integration gates](#evidence-needed-after-the-bounded-fixture-review)
govern real Portal support.

The first technical uncertainty is suppression without collateral effects.
Android's [CookieManager reference](https://developer.android.com/reference/android/webkit/CookieManager#setAcceptCookie(boolean))
describes application-wide acceptance, while
[Profile.getCookieManager](https://developer.android.com/reference/androidx/webkit/Profile#getCookieManager())
returns a profile's manager. These do not alone establish policy isolation.
Apple exposes a per-store
[cookie-policy API](https://developer.apple.com/documentation/webkit/wkhttpcookiestore/setcookiepolicy(_:completionhandler:)),
but its existence is not evidence for pre-existing cookies, all request paths or
an unaffected host control. References reviewed on 2026-11-03; the initial review
ran no device. Subsequent explicit authorization permitted the bounded experiment.

## 2. Execution order and honest completion

1. **First bounded experiment: C09/C10 suppression feasibility.** Use only owned
   test partitions and public markers. Establish working host/control cookies,
   then disable only the candidate guest partitions. No native HTTP broker is
   needed to decide this prerequisite. A global side effect fails the candidate.
2. **After that prerequisite:** build a controlled HTTPS fixture and isolated
   native broker experiments for C01–C08 and applicable C11/C12 behavior. Write
   tests before helper/probe implementation. Keep experimental schemas distinct
   from future public SDK exports. Native runs need a separate explicit resume.
3. **Final contract and integration:** retain all C01–C12 requirements, use the
   accepted T29 public schemas and T31 lifetime rules, and repeat the corpus
   through real loaders, transports, dispatchers and providers in T38–T43 and
   T51/T52/T61.

This work order does not waive T28 acceptance gates. Bounded fixtures are
separate from integration evidence. C11 durability and resource promises
depend on T48/T53. C12 requires an adapter conforming to SPEC §6.5. The native
host design baseline and T29/T31 contracts are recorded. Full T28 conformance
requires the integration path below. Browser `0.1` and native `0.2` remain
distinct profiles.

## 3. Fixture and evidence contract

Use two simultaneous Portals A1/A2 for one full manifest id, B for another,
an owned host-control WebView H, and a separate cookie-enabled control U. H and U
simulate unrelated consumers using public sentinels; never use the maintainer's
real sessions. Separate native host-client and broker jars as well as WebView
stores. Record each platform's versions, feature checks, source/artifact hashes,
policy-install completion and first guest execution.

The full corpus needs a controlled HTTPS service with normal certificate and
hostname validation. Provision names/certificates for a parent, two subdomains
and a distinct forbidden origin; record the chosen fixture configuration before
execution. Placeholder example domains in this document are not test targets.
Do not disable TLS checks or install a machine-wide trust root to get a pass.
If trust needs provisioning, scope it to the dedicated fixture environment and
record it. A fixture-only HTTP test is not native HTTPS evidence.

The server must support these actions with run/case/request correlation:

| Action | Independent observation |
| --- | --- |
| Issue script-readable and HttpOnly public marker cookies | Separate Set-Cookie fields and status; ordinary bodies never reflect protected markers |
| Record received requests | Raw Cookie fields, method, target, arrival id and guest/native request correlation in host-only evidence |
| Return 3xx to a controlled target | Count hits on both original and redirect target |
| Hold before response headers | Runner confirms request arrival, performs reset, then releases headers |
| Send headers but hold the body | Broker confirms header processing, then runner resets or induces a body failure |
| Finish an observation window | Correlated server counters plus successful positive controls; absence of a JS result alone is not a negative pass |

Keep control/status/release endpoints on a separate unregistered control
origin/listener, unreachable through the guest's approved service surface;
another path on an approved origin is not isolation. No probe control token or native ownership handle crosses the
bridge. An HttpOnly marker may occur in restricted runner/server evidence but
must not be returned in the guest-visible fixture response. An optional deliberate
reflection control must be labeled as service disclosure, not broker disclosure.

Use event barriers, not arbitrary sleeps, for ordering cases. Record the server
arrival, native response-header queue entry, cookie commit, reset barrier and
guest settlement separately. Independent verification reads these raw events;
it must not trust an app-generated passed flag. Negative runs need a healthy
positive control and a bounded completion/timeout record to distinguish a broken
fixture from denial.

Each result records case/subcase, Android/iOS status, expected observation,
actual observation, evidence references and limitation. Allowed states are
pending, pass, fail and unsupported; unsupported is never a parity pass. Compare
the normalized public result and server/jar effects, retaining platform details.
Run the verifier against deliberately altered evidence to ensure missing controls,
cross-app markers, a redirect hit and a stale post-reset commit are rejected.

## 4. C01–C12 procedures and expected observations

### C01 — Ownership and dispatch

Seed A, B, H and the native host client with distinct public marker values for
the same service. A1/A2 observe the same app session; B and H retain theirs.
Try forged app/jar/context fields, an unapproved target, missing grants, a retired
owner and a valid authorized call. No rejected operation reaches a network or
cookie mutation. Even A1/A2 sharing a jar does not share grants: the Portal making
each operation needs its own grant. Only native binding selects the app.

Pin the §4.2 order: missing scope wins over malformed method-specific fields;
with the scope present, unknown app/jar/context fields receive proposed -32602.
A syntactically valid but unapproved service receives proposed -32000. Exact
URL/header normalization vectors remain a T29 prerequisite, not native defaults.

### C02 — Automatic login and credentials

Return a login Set-Cookie in include mode, await completion, then request the
service from A2. Server evidence must contain A's marker without a JS cookie read.
Repeat with omit on outgoing and incoming paths separately: no jar cookie sent,
no response cookie stored, and the previous jar value preserved. Omitted
credentials behaves as include under the proposal. A guest-owned Authorization
header remains explicit data in omit mode; omit is not an anonymity claim.
Reject caller-supplied Cookie and case variants before network dispatch.

### C03 — HttpOnly and response projection

Set an HttpOnly marker from the server. Confirm its later receipt at the server,
and absence from cookie reads, returned headers, request metadata, errors,
diagnostics and events exposed to the guest/private runtime. Attempt create,
overwrite and delete through script-cookie operations, including expiry-based
deletion of the protected identity. The protected value survives; ordinary
script-readable cookie operations still work. Multiple Set-Cookie lines reach the shared
parser through the same fold-then-split pipeline on both platforms and are not accidentally exposed. Same-name cookies at other paths are tested
separately; this is not a promise to prevent every server-side cookie-shadowing
or response-body reflection behavior.

### C04 — Cookie syntax and attributes

Use profile `c04-3`, accepted on 2027-01-01. `c04-2` changed one rule of `c04-1`, frozen
on 2026-11-11, and added four cases to its 109. `c04-3` adds the number of cookies and 16
cases. The versioned corpus records
the exact inputs, cookie identities, ordered `Cookie` headers, script-visible
results and expiry times. The retained broker fails 56 of those 109 cases on the
desktop JVM. The JDK-only reference parser and its Swift port pass all 109,
and they agree on 120,000 generated cases. Use the profile ID and PSL revision
and checksum in the paired results. Use the controlled clock for algorithmic
expiry and record native clock observations separately.
[C04 profile](native-cookie-c04-profile.md),
[Baseline tests and evidence](../experiments/native-cookie-profile/README.md)

For D2-A, verify the pinned source and use both the ICANN and PRIVATE sections.
Exercise exact suffix, wildcard, exception and A-label matching. Check a
public suffix equal to the request host and a nonmatching `Domain`. Cover
matching and mismatched IP `Domain` and empty `Domain`.
[C04 snapshot and cases](native-cookie-c04-profile.md#public-suffix-list-snapshot)

For D3-B, set a host-only and a domain cookie with the same name, canonical
domain and path. Confirm both can match the parent. Replace the domain entry
from a different approved subdomain. In independent cases, expire each scope by
its exact identity and verify the other entry survives. Read both as an array
when both are script-readable.

For D4-A, check explicit and default `Path` on requests with `%2F` and literal
`/` at the same position. Record the encoded path received by the fixture with
the selected `Cookie` header on both adapters.

For D5, vary the order and validity of `Max-Age` and `Expires`. Exercise repeated
attributes with an invalid final value and with a valid final expiry. Verify a
session cookie can replace a persistent entry when both attributes are invalid.
Test exact-identity deletion from an expired response, including `HttpOnly`, and
the expiry boundary for both `Cookie` selection and `cookies.get`. Use a delayed
replacement to check that the duration and 400-day cap start at receipt.

For D6, test valid and invalid attributes for both prefixes, including case
variants. Check the explicit root path and `Domain` omission for `__Host-`.
Verify distinct names retain their spelling. An expiry line that fails prefix
validation preserves the existing entry. Check `cookies.set` rejects the prefixed names.

For D8, verify a longer path sorts first even when it was created later. With
equal path lengths, compare the serialized `Cookie` header before and after
replacement, then after deletion and reissue. Include matching duplicate names
in the expected header value.

For D9, check that cookies with unsupported attributes still use the supported
syntax, matching and expiry rules. Replace and expire one identity with and
without `Partitioned`. Include a line with an unsupported attribute that fails
a supported rule and verify the broker rejects it.

Include the pipeline's documented limit. A value containing `, name=`
becomes an extra cookie on both platforms, and the earlier pieces lose their
attributes, including `HttpOnly`. The 2026-11-16 paired run checked the same
corpus on both adapters and retained the fixture observations.
[C04 verification](native-cookie-c04-broker-verification.md)

### C05 — Service context and authorization

Run the same approved requests from each physical guest scheme with Strict,
Lax, default and valid None cookies. The approved first-party service context
selects the same cookies. Deny foreign service origins, insecure targets and
guest-supplied context claims without a server hit. Require an explicit grant
even where the server would allow browser CORS; absence of CORS permission does
not revoke granted native authority. Test distinct ports for service authorization
without treating cookie ports as jar partitions. H's credentials never appear.

#### Accepted C05 native service-session context

The maintainer approved the context on 2026-12-07. SPEC §8.7 derives each
granted request's first-party cookie context from the app's trusted HTTPS
service registration. `Strict`, `Lax`, default and valid `None` cookies are
eligible under the app jar's matching rules. Explicit omit excludes sending
and storing cookies. The guest's WebView origin, navigation or claims cannot
select the context. Each explicit request after a redirect needs its own
service authorization and context.
[SPEC §8.7](../SPEC.md#87-native-service-cookie-context),
[ADR 0027 decision](adr/0027-unify-cookie-sessions-through-async-native-http.md#accepted-native-service-session-context--2026-12-07)

Offline replay passes the eight C05 broker cases and eight planned C05 service
arrivals per platform. The compared outcomes, cookie headers and jar effects
agree. The fixtures cover accepted cookie modes, insecure or unapproved targets
and guest-provided context claims. The paired 71-case broker suites and shared
C04 corpus also pass. These isolated brokers use synthetic Portal owners. The
actual guest origins, bridge and dispatch checks remain T42/T43 integration
tests. SPEC §6.5 fixes public schemas and errors. SPEC §4.9/§6.5 fixes pending
semantics. T35 implements typed outcomes, T33 handles local settlement, and
T42/T43 verify those rules through the real service provider.
[C05 broker cases](native-http-broker-verification.md#what-the-63-cases-establish),
[Paired C04 and broker replay](native-cookie-c04-broker-verification.md#reproduce-and-scope)

### C06 — Redirects and HTTP status

Return 301/302/303/307/308 responses to both approved and forbidden controlled
targets. The original status and permitted headers are returned, while target
hit count remains zero. Include commits eligible original-response cookies;
omit does not. A later explicit request independently rechecks authorization.
Repeat cookie handling for 4xx/5xx normal results. No platform auto-follow, authentication
challenge credential reuse or SDK retry may hide a hit. An iOS resend after a `Basic` challenge is
OS behavior: count it from server receipts, require no credentials on it and a 401 result on both.

### C07 — Ordering and Portal lifetime

Await a script-cookie set in A1, then request/read in A2; repeat delete/read.
Start two requests and release their response headers in the opposite order.
Wait for the first header queue/commit barrier before releasing the second;
the final matching cookie follows native header-queue order, not start order.
Recreate a Portal and verify retained jar data and fresh connection grants.
Close a Portal with accepted HTTP work pending: document retirement excludes
late delivery, while accepted eligible cookie effects retain their independent
session lifetime. Final settlement details remain T30/T31 work.

### C08 — Reset and stale work

Exercise all three windows; count actual mutation events, not just UI results:

| Window | Sequence | Proposed expected effect |
| --- | --- | --- |
| Before headers | Server holds old request; await A's reset; release Set-Cookie | Old generation cannot commit or restore A's session; a still-pending native operation has the proposed sessionReset outcome |
| After headers, before body | Send one body byte so iOS delivers headers; confirm old header commit; hold the rest; reset; release | Reset removes the committed cookie; body completion cannot resurrect it or report a new old-session success |
| Already settled | Complete old request; reset; issue fresh request | Old settled Promise is unchanged; fresh request has no previous session cookie |

Run reset from A2 and observe A1; B and H continue normally. Repeat with a request
queued but not yet started, two resets and a fresh post-barrier login. Check the
post-reset generation's new cookie survives while the old one cannot return.
Client timeout/close may already have settled a Promise: never replace its first
outcome. Native cancellation is not assumed to undo a server effect. Inject reset
failure; session use stays unavailable, without restoring old credentials. Error
provider integration uses T35, and recovery admission remains separate T48 work.

### C09 — Browser paths

Before enabling any guest bridge, verify policy completion precedes its first
script. On admitted, cookie-free partitions, test document.cookie through the
ordinary property, prototype access, new same-origin frames and
reload/recreation. Reads are empty and writes have no effect. A pre-seeded
partition must refuse admission before the guest loads and preserve its data.
Test local and allowed remote
resource responses carrying Set-Cookie; no engine jar write or outgoing engine
Cookie is accepted as a fallback. Native broker cookies never enter these paths.

The full negative matrix includes fetch, XHR, sendBeacon, WebSocket, EventSource,
forms, subframes, popups, resource redirects, workers and retained service-worker
registrations where available. Keep same-app local assets and permitted static
resources as positive controls. A remote executable resource joins the app's
trust even though its resource request receives no broker cookie. Test initial
execution and an existing owned store; an empty fresh store alone cannot pass.
Unavailable features are labeled unsupported, not silently marked tested.

#### Accepted C09 frame and worker policy

The maintainer approved this policy on 2026-12-07 and SPEC §8.4 records it.
SPEC §8 assigns a stable local HTTPS origin on Android and the exact
`moonpool://<mini-app-id>/` origin on iOS. The frame measurements used a
synthetic HTTPS origin on Android and an app custom-scheme origin on iOS.
[SPEC §8.4](../SPEC.md#84-native-frame-and-worker-policy),
[Native frame and worker decision](adr/0026-bind-native-origins-loaders-and-bootstrap.md#accepted-native-frame-and-worker-policy--2026-12-07)

The trusted loader selects the exact origin from the app's registration
and supplies these directives in the enforcing CSP response on the entry
and each same-origin HTML response that can execute guest code.

```text
frame-src <registered-app-origin>; worker-src 'none'
```

Permit ordinary frames served by that app's loader. Allow the tested
parent-created and parent-replaced `about:blank` and `srcdoc` cases while
the child inherits the admitted origin and effective policy. Refuse
`blob:` and `data:` frames under the explicit origin policy. Apply the
worker restriction from first execution, including after a document
change. Bind this policy to the same trusted app registration used by the
approved local loader and native navigation guards. Same-origin frames share
the app's trust. Direct bridge admission requires the bound main frame.
[Local loader rule](../SPEC.md#83-native-local-package-loader),
[Native sender and navigation requirements](../SPEC.md#9-security-requirements)

Apply the accepted store admission sequence before permitting guest
execution. Cookie deny and verified cookie absence must be established
for the exact owned store. Previously used profiles also need adequate
worker and loader eligibility evidence. Retained Android registrations
have supplied cached content without reaching the native entry loader,
so that eligibility check matters before the first response can take
effect. [Accepted admission rule](native-cookie-store-admission.md#3-admission-sequence-and-shared-ownership),
[Retained registration evidence](native-cookie-paths-follow-up-verification.md#retained-registration-on-android)

Offline replay passes four report pairs per platform for the literal frame
origin, initial inherited documents and both document replacements. The iOS
`'self'` comparison also replays, and Android's retained managed profiles pass
12 cold admission checks. These are fixture observations. T38/T39 must verify
pre-execution enforcement across every document type and eligible existing
store in each claimed configuration. Remote resource requests and native
writer ownership retain their separate verification gates.
[Explicit frame origin results](ios-local-document-frames-verification.md#explicit-frame-source-follow-up),
[Inherited frame results](native-inherited-frames-verification.md#measured-results),
[Cold admission controls](native-worker-prevention-verification.md#existing-store-evidence-follow-up)

#### Retained frame evidence

The explicit-origin experiments cover Android 17 / WebView
145.0.7632.218 and iOS 26.4.1 under their respective fixture origins.
Treat worker refusal as enforcement evidence when the control runs
the worker and the guarded child reports a trusted enforcing event
with zero native worker script receipts.

| Path | Android observation | iOS observation | Evidence |
| --- | --- | --- | --- |
| Ordinary same-origin frame and dedicated worker | Frame starts. The control worker replies and the guarded worker is refused. | Frame starts. The control worker replies and the guarded worker is refused. | [Explicit origin](ios-local-document-frames-verification.md#explicit-frame-source-follow-up) |
| `blob:` and `data:` frames | Both controls start. The explicit origin refuses both guarded frames. | Both controls start. The explicit origin refuses both guarded frames. | [Explicit origin](ios-local-document-frames-verification.md#explicit-frame-source-follow-up) |
| Earlier `frame-src 'self'` comparison | Guarded `blob:` and `data:` frames are refused. | Guarded `blob:` starts and its dedicated worker is refused. Guarded `data:` is refused. | [Android comparison](android-local-document-frames-verification.md), [iOS comparison](ios-local-document-frames-verification.md#explicit-frame-source-follow-up) |
| Initial `about:blank` and `srcdoc` | Both start at the parent's origin. The guarded dedicated workers are refused. | Both start at the parent's origin. The guarded dedicated workers are refused. | [Initial inherited frames](native-inherited-frames-verification.md#measured-results) |
| Parent replacement with `about:blank` or `srcdoc` | A different `Document` starts at the parent's origin and the guarded worker is refused. | A different `Document` starts at the parent's origin and the guarded worker is refused. | [Later blank](native-inherited-frames-verification.md#later-navigation-to-aboutblank), [Later srcdoc](native-inherited-frames-verification.md#later-navigation-to-srcdoc) |
| `SharedWorker` from an ordinary frame | Both frames start with the constructor unavailable. | The control replies over the port. The guarded frame starts and records enforcement with zero shared worker script receipts. | [SharedWorker pair](ios-local-document-frames-verification.md#sharedworker-in-a-same-origin-frame) |
| Service-worker registration and retained state | The guarded entry and ordinary frame refuse registrations on managed profiles. The cold check requires worker evidence and fresh cookie evidence. | The registration method is unavailable in the measured custom-scheme frames. | [Android prevention and cold checks](native-worker-prevention-verification.md), [iOS API observation](native-inherited-frames-verification.md#measured-results) |

<a id="next-bounded-c09-check"></a>

#### Ordinary same-origin child network check

Measure an ordinary same-origin child with the explicit frame and
worker policy and the proposed resource policy active together. The
browser-path baseline exercised direct HTTPS channels from the main
document and cookie reads and writes from the ordinary child. The
redirect follow-up measured native static image loading separately.
[Browser-path baseline](native-cookie-paths-verification.md#guest-and-control-behavior),
[Native static-resource follow-up](native-cookie-paths-follow-up-verification.md#static-redirects)

Use a fresh owned fixture store for each group on both platforms.
Confirm that the test server records the image request and direct
`fetch` from the control child. In the guarded run, apply the frame
candidate and the browser-path probe's `connect-src 'none'` before
execution. Require the same-app child to start and the approved image
to display through the registered native resource path with a matching
server receipt. Require a trusted enforcing `connect-src` event for the
child's direct `fetch` and zero server receipts for that request.
Require an empty Cookie header in the guarded image request and an
empty guest cookie inventory after the fixture's cookie-setting
response. Keep child startup, resource outcomes and independent
receipts in the paired repeat reports. A control without a server
receipt leaves the corresponding guarded observation inconclusive.

On 2026-12-07 both platforms passed two control/guarded pairs. All
eight children decoded the image. Each control read the HTTPS fetch
response. Each guarded child reported an enforcing `connect-src`
event with zero fetch receipts, and both native inventories stayed
empty after the cookie-setting image response.
[Measured outcomes and scope](native-cookie-paths-follow-up-verification.md#ordinary-same-origin-child-network-check)

In a subsequent two-pair run per platform, the initial `srcdoc` child
decoded the registered native image and inherited the entry's direct
fetch restriction. All four control fetches reached the server and all
four guarded fetches had zero receipts. Both engines exposed `about`
as the event document URI. The verifier also checks the child URL,
origin, base URL and local event target.
[Initial srcdoc network evidence](native-cookie-paths-follow-up-verification.md#initial-srcdoc-child-network-check)

Two more pairs per platform used an initial `about:blank` child. Each child
kept its original document, decoded the registered image and inherited the
entry policy. All four control fetches reached the server. All four guarded
fetches reported enforcement with zero fetch receipts.
[Initial blank network evidence](native-cookie-paths-follow-up-verification.md#initial-aboutblank-child-network-check)

The later `about:blank` navigation also passed two pairs per platform.
The parent identified the marked served child and its replacement before
starting the image and fetch. Eight replacements decoded the registered
image, four control fetches reached the server and four guarded fetches
were blocked without a fetch receipt.
[Later blank network evidence](native-cookie-paths-follow-up-verification.md#network-requests-after-navigation-to-aboutblank)

Assigning `srcdoc` to a served iframe also passed two pairs per platform.
The iframe retained its original `src`, while the marked `about:srcdoc`
replacement decoded the registered image in all eight runs. Four control
fetches reached the server and four guarded fetches produced local
enforcement events with zero fetch receipts.
[Later srcdoc network evidence](native-cookie-paths-follow-up-verification.md#network-requests-after-assigning-srcdoc)

The served same-origin grandchild also passed two pairs per platform.
All three documents had the expected response policy, and both frames
remained attached to their observed documents. The registered image
decoded in every run. Four control fetches reached the server and four
guarded fetches produced local `connect-src` events in the grandchild
with zero fetch receipts.
[Nested document evidence](native-cookie-paths-follow-up-verification.md#network-requests-from-a-served-same-origin-grandchild)

The ordinary served child also exercised a direct asynchronous
`XMLHttpRequest`. Each platform ran two control/guarded pairs. The
controls read the tagged bodies with HTTP 200. Each guarded XHR reported
an error and a local enforcing `connect-src` event for its target with
zero XHR receipts.
[Served-child XHR evidence](native-cookie-paths-follow-up-verification.md#direct-xmlhttprequest-from-a-served-child)

Two pairs per platform also exercised Beacon, WebSocket and EventSource
in the ordinary child. Beacon returned true in both modes, with tagged
POSTs only in the controls. The stream controls opened and received
their tagged messages. Guarded Android streams fired an error before
open. The iOS constructors threw `SecurityError`. Each guarded operation
had a local enforcing event and zero channel receipts.
[Beacon and streaming evidence](native-cookie-paths-follow-up-verification.md#beacon-websocket-and-eventsource-in-a-served-child)

Two served-child pairs per platform exercised the existing native image
redirect policy. Both first hops reached the fixture. Each approved final
GIF decoded after the loader allowed its tagged URL. Each denied final
URL had a native refusal and zero target receipts. The reviewed collection also counts untagged requests to the denied endpoint.
[Served-child redirect evidence](native-cookie-paths-follow-up-verification.md#native-image-redirects-in-a-served-child)

Two pairs per platform then reopened managed stores across distinct app
processes. A policy mismatch and a deliberately missing current cookie
observation each refused before guest load. Matching records and full
fresh cookie evidence admitted the original stores. All eight children
read their original IndexedDB marker and decoded the registered image.
The four direct fetch controls succeeded and the four guarded fetches
received local CSP refusals. On iOS the store UUID was present while
the custom-scheme IndexedDB data-record listing was empty.
[Managed store evidence and review](native-cookie-paths-follow-up-verification.md#measured-reopenings)

The real-cookie case adds an isolated native writer and a cold refusal
to the same managed-store sequence. A trusted read-only host document
checks the original marker after the refusal. For the iOS fixture the
cookie must be observed again in the new process before that run can
count as a positive presence control. All eight reviewed stores refused
before guest load, and all eight original markers and exact fixture
cookies were recovered through host-only readback. The same builds also
checked XHR in a served grandchild, with four successful control bodies
and zero guarded XHR receipts. The served child subsequently replaced
through `srcdoc` also passed two XHR pairs per platform. The original
`src` still named `/child`. The marked `about:srcdoc` replacement read
four tagged control bodies and reported four guarded refusals with zero
XHR receipts.
[Replacement XHR](native-cookie-paths-follow-up-verification.md#xmlhttprequest-after-assigning-srcdoc),
[Nested XHR](native-cookie-paths-follow-up-verification.md#xmlhttprequest-from-a-served-grandchild),
[Cookie presence and preservation](native-cookie-paths-follow-up-verification.md#cold-refusal-with-a-real-cookie-in-a-managed-store)

The later `about:blank` navigation, initial `about:blank` and initial
`srcdoc` also passed two XHR pairs per platform. Together with the
ordinary, nested and replaced-srcdoc cases this covers the six documented
XHR paths.
[Inherited XHR measurements and coverage](native-cookie-paths-follow-up-verification.md#xhr-coverage-across-the-six-document-paths)

Beacon passed two pairs per platform in both the `about:blank` and
`about:srcdoc` replacements. All 16 calls returned `true`. Each control
delivered one tagged POST with the matching body. Each guarded replacement
recorded a trusted local `connect-src` event and had zero tagged POSTs in
the original HTTPS log.
[Replacement Beacon measurements](native-cookie-paths-follow-up-verification.md#beacon-after-replacing-a-served-child)

The initial blank and srcdoc documents and the served grandchild also
passed two Beacon pairs per platform. The 24 new captures complete Beacon
measurements for all six document paths. All 24 calls returned `true`.
The fixture received the 12 control POSTs and zero guarded POSTs. Each
guarded document reported a matching local enforcing event.
[Full Beacon document coverage](native-cookie-paths-follow-up-verification.md#beacon-coverage-across-the-six-document-paths)

WebSocket and EventSource added 80 captures in the two replacements, the
two initial inherited documents and the served grandchild. Each channel
now has 48 captures across the same six document paths as XHR and Beacon.
The 40 new controls read tagged messages. The 40 new guarded views
reported local enforcing events and produced zero stream receipts.
[Full stream document coverage](native-cookie-paths-follow-up-verification.md#websocket-and-eventsource-across-the-six-document-paths)

The native image redirect policy also passed on both platforms in the
`about:blank` and `srcdoc` replacements. All 16 approved final images
decoded. All 16 denied final URLs were refused by the native loader and
absent from the original server log.
[Replacement image redirect evidence](native-cookie-paths-follow-up-verification.md#native-image-redirects-in-replacement-documents)

The two initial inherited documents and the served grandchild add 24
captures and 108 independently recorded requests, with zero denied
final-hop arrivals. Native image redirects therefore have paired
evidence across the same six fixture paths as XHR and the streaming APIs.
[Initial and nested image redirect evidence](native-cookie-paths-follow-up-verification.md#native-image-redirects-in-the-initial-and-nested-documents)

#### Accepted C09 registered remote image policy

The maintainer approved the registered image policy on 2026-12-07. SPEC §8.5
permits fixed local image names at the Portal's exact registered origin.
The host selects image targets from its trusted per-app registry. Image routes
are distinct from package routes and package misses still fail locally under
SPEC §8.3. [SPEC §8.5](../SPEC.md#85-native-routes-for-registered-remote-images),
[ADR 0029](adr/0029-check-static-resource-redirects-in-the-native-probe.md#accepted-native-remote-image-policy--2026-12-07)

The dedicated native image client disables automatic redirects, ambient
credentials, cookies and caching. It checks the scheme, host, port and exact
encoded path before every request, including each redirect hop. Only approved
image bytes and an image media type are delivered at the local name. Upstream
`Set-Cookie` never enters the WebView or a native session.

Offline replay passes 48 captures across the six document paths and checks 216
recorded HTTPS receipts. Of these, 180 are also matched against the separate
server logs for the replacement, initial inherited and nested paths. Requests
for approved final images reach the server and the images decode. Denied final
URLs have no server receipts. The earlier native static redirect pair also
replays. These are image fixtures. T38/T39 still verify registered route
separation, response handling and credential isolation in the integrated
loader. Direct WebView connection and form policy and other resource types
retain their respective gates.
[Served child](native-cookie-paths-follow-up-verification.md#native-image-redirects-in-a-served-child),
[Replacement documents](native-cookie-paths-follow-up-verification.md#native-image-redirects-in-replacement-documents),
[Initial and nested documents](native-cookie-paths-follow-up-verification.md#native-image-redirects-in-the-initial-and-nested-documents)

#### Accepted C09 direct WebView connection and form policy

The maintainer approved this policy on 2026-12-07. SPEC §8.6 requires the
native host to install and verify enforcement before guest execution on each
admitted path. Block direct remote WebView requests from Fetch, XMLHttpRequest,
Beacon, WebSocket and EventSource, and block off-origin form requests before
sending them. Same-app packages and registered image routes remain available.
Remote service APIs use an explicit native grant and host-approved HTTPS
origins. SPEC §9.2 governs native navigation and system-browser handoff.
[SPEC §8.6](../SPEC.md#86-native-webview-connections-and-forms),
[ADR 0027 decision](adr/0027-unify-cookie-sessions-through-async-native-http.md#accepted-native-webview-connection-and-form-policy--2026-12-07)

All 240 archived channel captures replayed across six document paths on the
two measured configurations, with 360 HTTPS receipts accounted for by
permitted connection controls and registered image loads. Each guarded direct
channel was refused without a matching server receipt. The older baseline
records three guarded main-document form attempts per platform, one each
on initial load, reload and recreation. All six report `form-action` and
zero form receipts. The baseline verifier still reports its six historical
image-redirect failures. The image-route follow-up verifies those paths
through the separate native image client.

T38/T39 retain integrated enforcement, including eligible existing stores and
successful local controls. T44/T45 retain form and redirect navigation coverage
with positive target-server controls. T42/T43 prove the expressly granted
native service path in the integrated host. The evidence does not select a
new public API or establish whole-profile support on unmeasured devices.
[Initial form and navigation baseline](native-cookie-paths-verification.md#guest-and-control-behavior),
[Six-document XHR coverage](native-cookie-paths-follow-up-verification.md#xhr-coverage-across-the-six-document-paths),
[Six-document Beacon coverage](native-cookie-paths-follow-up-verification.md#beacon-coverage-across-the-six-document-paths),
[Six-document stream coverage](native-cookie-paths-follow-up-verification.md#websocket-and-eventsource-across-the-six-document-paths)

The following checks extend these results toward integrated C09 acceptance.

| Remaining area | Evidence to collect |
| --- | --- |
| Other document and network cases | Exercise further resource and navigation paths through the integrated loader. XHR, Beacon, WebSocket, EventSource and the registered image redirects have paired evidence for all six documented paths on fresh stores. |
| Redirect and native navigation handling | The two same-host image redirects are measured in the ordinary child. Verify foreign frame and new-window handling with native lifecycle and loader observations during integration. [Redirect follow-up](native-cookie-paths-follow-up-verification.md#static-redirects), [Native navigation gates](native-origin-contract.md#6-normative-decisions-and-acceptance-gates) |
| Existing stores and production ownership | Use the cold cookie-present and two unknown-evidence controls alongside the eligible reopenings. Keep fixture ownership limits explicit. Establish the actual adapter and host writer boundary at T38/T39 and T56. [Managed store evidence](native-worker-prevention-verification.md#existing-store-evidence-follow-up), [Host ownership review](native-writer-ownership-verification.md#acceptance-evidence-for-t38t39-and-t56) |

### C10 — Suppression locality

First prove H and U can set, read and send their cookies. Install the candidate
policy only on A; A1/A2 lose engine cookie access while H, U and B retain their
positive controls. Next apply B's policy and repeat H/U controls. Recreate the
owned views/stores and verify the intended policy before guest load again.

Compare policy reads, guest observations and server receipt. Do not use the
default CookieManager or an application-global switch as a substitute for a
selected Profile's manager. No unrelated app/profile or real host store is used.
If the selected public API changes H/U behavior, stop and report unsupported;
do not fix the experiment by deleting control cookies or weakening the oracle.

The Android retirement fixture adds real-view evidence for the accepted
shared partition rule. After a test write to A, the inspection invalidates
and destroys A1/A2, refuses pending A3 and later A4, and preserves A's data.
B's existing document continues without reloading. Other locality controls
and production writer exclusion remain open.
[Android retirement evidence](android-profile-retirement-verification.md)

The paired iOS fixture confirms this retirement path with an identified
shared store, a verified deny policy and agreement of both native cookie
sources. A1/A2 release, A3/A4 refuse, B continues and A retains its data.
[iOS retirement evidence](ios-profile-retirement-verification.md)

The missing-evidence follow-up exercises the same locality checks
when A3 cannot establish absence. Android omits the presence answer.
iOS omits the cookie list after reading cookie data records. A3's
`unknown` retires only A's live views and leaves A's stored data intact.
[Paired missing-evidence checks](ios-profile-retirement-verification.md#refusal-when-a-cookie-source-is-unavailable)

In the paired host locality runs, H and U keep their original documents
at one HTTPS origin. Both can read and write their own cookies before
admission installs the guest policies and after A retires. Independent
server receipts confirm each control sends only its own values.
[Host locality evidence](ios-profile-retirement-verification.md#host-and-unrelated-webview-controls-during-retirement)

Two more runs per platform supply an invalid A3 policy readback to the
gate while the real native deny and empty observations are retained. In
all four runs A retires, B and H/U retain their original documents and A's
data survives. H/U delivery matches 24 HTTPS receipts.
[Invalid-policy locality evidence](ios-profile-retirement-verification.md#retirement-when-the-a3-policy-readback-is-invalid)

Two iOS runs also inject a disagreement between the gate's cookie
records and list inputs. The native policy and both actual empty
observations remain recorded. A alone retires, with twelve HTTPS
receipts confirming H/U continuity.
[Cookie-source disagreement evidence](ios-profile-retirement-verification.md#retirement-when-the-a3-cookie-sources-disagree)

The Android owner-order experiment serializes the coordinated test writer
and admission. One trial holds the writer through the first guest
observation. The other holds admission until the native write completes,
then refuses the cookie-bearing store. The paired iOS runs match these
outcomes with the accepted two-source inventory. Production writer
exclusion remains open.
[Android admission and writer order evidence](android-admission-writer-order-verification.md),
[iOS admission and writer order evidence](ios-admission-writer-order-verification.md)

### C11 — Lifetime, unsupported states and failures

Distinguish Portal reload/recreation, renderer loss and native host-process
restart. The proposed session cookie survives the first two Portal operations
but not host-process restart; an unexpired persistent cookie survives a controlled
restart. Record native owner lifetime and store identity so renderer replacement
cannot masquerade as process restart. T48 still owns crash/power-loss durability.

Inject unavailable features, policy-install failure, TLS/network failure,
header success followed by body failure and reset failure. No guest loads under
an uninstalled policy and no ambient/default jar is selected. Received eligible
cookies need not roll back on later body failure. Exposed failures use the agreed
nonsecret schema, never raw native exceptions. Unsupported admission before a
bridge exists is host-local; it is not fabricated as a guest RPC response.
No intentional app crash or first-WebKit-call enumeration control is part of this
plan. Product size/eviction limits remain T53 work.

The managed-store follow-up supplied no matching binding during cold
admission on eight owned stores. Both runtimes observed empty cookie
inventories and refused before guest load with zero new parsed HTTPS
requests. A later process used the original binding to read the original
marker. This is a test-only omission of the binding for a known store.
[Cold ownership-evidence refusal](native-cookie-paths-follow-up-verification.md#cold-admission-when-the-matching-store-record-is-withheld)

The paired broker follow-up injects a failed in-memory jar replacement for
A. The old response is fenced, and new and queued A requests produce no
arrivals. A's cookie APIs and a newly bound same-app Portal receive the
fixed failure, while B and the host retain their cookies. This verifies
the fixture's fail-closed behavior. Durable recovery and the native
public error contract still require their respective follow-up work.
[Reset failure evidence](native-cookie-c04-broker-verification.md#c11-reset-failure-closes-the-affected-broker-session)

The broker lifetime control uses two processes per owned device and
the same installed artifact. Both cookie classes survive Portal
rebinding within the original in-memory owner. A fresh in-memory owner
in the next process starts with an empty jar. Persistence across a
restart remains a T48 prerequisite and renderer-loss evidence belongs
to the native lifecycle integration.
[Volatile owner lifetime evidence](native-cookie-c04-broker-verification.md#c11-cookie-scope-across-portal-rebinding-and-process-starts)

### C12 — Developer migration

Use a small fixture API client with an injected async request function: login,
read profile, receive 4xx, observe manual 3xx and reset. Run identical app code on
both OSes and enumerate changed call sites and supported body/header types.
No third-party library compatibility claim follows from this fixture. For any
named library, pin its version and test the actual adapter before claiming support.

Keep negative examples for direct document.cookie, unadapted global fetch/XHR,
redirect login and worker requests. Cookie writes must stay ineffective and
forbidden network paths must not reach the server. Do not promise a JS exception
for legacy cookie writes: silent no-op is the proposed raw behavior. A clear
development diagnostic can explain unsupported use; it is not an enforcement
mechanism or a transparent fallback.

The shared fixture client replays the retained Android and iOS broker
outcomes in Node through an injected async call. The replay covers a
login and authenticated read, an HTTP 404, a manual 302 and a session
reset. It requires the corresponding positive HTTPS receipts and zero
arrivals at the redirect target. The live guest-to-native adapter and
library compatibility remain integration evidence.
[Fixture client replay](../experiments/native-http-broker-probe/README.md#developer-migration-replay)

The live fixture runs that client against both native brokers from
JavaScriptSandbox and JavaScriptCore. The executed script hashes match.
The two native captures show login, profile, 404, manual 302, reset and
an unauthenticated read afterward. Independent receipts confirm both
cookie delivery and the absence of a redirect follow-up. The fixture
driver checks each call against the fixed scenario. Actual Portal
integration and named-library compatibility remain open.
[Native client evidence](native-cookie-c04-broker-verification.md#c12-shared-javascript-client-calls-both-native-brokers)

Both native runtimes also ran the profile body failure and failed reset
controls. With a fixed error from the broker, the shared client finishes
with zero pending calls and the original service log has zero follow-up
requests in either control.
[Client failure evidence](native-cookie-c04-broker-verification.md#c12-stops-after-a-broker-failure)

### Evidence needed after the bounded fixture review

| Area | Retained evidence | Remaining dependency |
| --- | --- | --- |
| C01–C08 broker behavior | Both isolated clients pass the shared suite and the C04 corpus. | Repeat through the approved dispatch and provider paths in T42/T43. |
| C09/C10 guest and host isolation | Six fixture document paths and paired host, store, and writer controls. | Integrated resource and navigation handling in T38/T39 and T44/T45, and the actual host's writer ownership at T56. |
| C11 lifetime and failure | Stale work fencing, failed resets, cold admission refusal, Portal rebinding and fresh volatile owners across process starts. | T31 fixes public error and pending-work semantics. T33/T35 implement shared outcomes; T42/T43/T46/T47 verify integration and renderer-loss behavior. T48 owns durable restoration. |
| C12 migration | One script with the same digest invokes both native brokers under the fixture driver. | Guest Portal transport and live application adapter, then any named-library compatibility claim. |

SPEC §8 records the platform origin mapping, guest WebView stores and cookie
admission, iOS startup, local package loading, the C09 resource policies and the
C05 native service cookie context. SPEC §9 records native bootstrap, navigation
and credential isolation.
ADR 0027 records the common interface approved on 2026-12-07. Public contract
details and the remaining native host rules retain their respective gates.
The native roadmap scopes real-device, version and integrated acceptance evidence.
[Native baseline and acceptance gates](native-origin-contract.md#6-normative-decisions-and-acceptance-gates),
[Native roadmap](native-implementation-plan.md#scope-and-completion-levels)

## 5. Suppression feasibility checkpoint and stop conditions

The initial C09/C10 device task examined suppression feasibility on one
session-owned Android emulator and one session-owned iOS simulator.
For subsequent checks, record existing device state first and protect unrelated devices. Use the retained
working iOS startup order without replaying the known crashing controls. An
unexpected crash ends that platform's run; retain evidence without automatic
retries. Shut down only newly task-owned devices and close fixture processes.

Deliver policy-order evidence, pre/post H/U controls, A/B local cookie behavior,
server-observed HTTPS cookie send/store controls and recreation observations.
This bounded result cannot close the full C09 network matrix or C01–C12 corpus.
If HTTPS fixture/trust is unavailable, report that gap; do not use an unrelated
public website as evidence of server receipt.

The maintainer subsequently explicitly authorized only the new cookie checks.
Four final runs retained 200 samples and 400 HTTPS receipts, including fresh-empty
and seeded-store controls. Both owned devices were stopped afterward. No broker,
final SPEC change, migration or publication was performed. Return to the decision
table with the measured iOS limitation; full C09/C10 and final normative approval
remain pending. Intentional crash controls remain excluded.

The next paired browser-path collection used the accepted admission gate and
retained separate H/U/B controls. It found a same-host static-resource
redirect gap and retained source/installed-artifact provenance.
[C09 follow-up](native-cookie-paths-verification.md)

The native-loader follow-up verifies each redirect target before sending.
The Android retained-worker case supplies cached HTML despite the network
block and refuses a candidate guest on the known retained store. iOS
reports worker API availability for its actual custom-scheme page.
Arbitrary-store worker evidence and production integration remain open.
[Redirect and worker evidence](native-cookie-paths-follow-up-verification.md)

The cold-process worker follow-up tried a native data document and its
same-origin frame. Both return InvalidStateError for registration listing
on the tested WebView. The known root and off-path workers still return
cached HTML in a scripts-disabled diagnostic navigation. The gate refuses
all five unknown results before guest load.
[Android worker-admission evidence](native-worker-admission-verification.md)

The Android worker-prevention probe applies the same loader to a guarded
profile and an unguarded control. Both registrations activate in the control.
`worker-src 'none'` blocks registration in the guarded entry and same-origin
frame across first load and cold reopening. Profiles without a matching
record stay closed and retain their data. C09 still requires coverage of
other executable contexts and verification of production profile ownership.
[Android worker-prevention evidence](native-worker-prevention-verification.md)

The existing-store follow-up checks the worker record and native cookie
presence together in a new Android process. A matching record with a
stored cookie yields a present verdict. A cookie-free profile with the
other origin's current record yields unknown. Both refuse before guest
load and preserve the original IndexedDB data.
[Existing-store evidence](native-worker-prevention-verification.md#existing-store-evidence-follow-up)

The inherited-document probe observes enforcing worker CSP in the initial
about:blank and srcdoc documents. The initial about:blank service-worker
control returns InvalidStateError, so its service-worker refusal remains
unattributed to CSP. The srcdoc control activates and its guarded copy
reports the enforcement event.
[Android inherited document evidence](native-worker-contexts-verification.md)

The Android ownership probe reacquires a named profile from a second
native caller in the same app process. Both lookups observe a native
cookie written under deny and a policy change made by the second caller.
A distinct profile retains its own marker and policy. Actual writer
exclusion and production Portal retirement remain open.
[Android ownership evidence](android-profile-ownership-verification.md)
