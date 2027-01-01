# T28 — Common native cookie and HTTP contract proposal

Date: 2026-11-03
Status: The maintainer approved the common async native cookie and HTTP
interface for Android and iOS and the T29 public contract. [ADR 0027](adr/0027-unify-cookie-sessions-through-async-native-http.md)
records the interface and its boundaries, and [ADR 0032](adr/0032-define-native-json-text-and-service-contract.md)
records the method, scope and error schemas. T30 assigns native `0.2` in SPEC
§5.2, and T31 records lifetime rules in §4.9 and §6.5. Production verification
is scheduled.
This concerns SPEC §3, §6–§9.

**Accepted amendments, 2026-11-03:** after [native HTTP transport evidence](native-http-transport-verification.md), the maintainer accepted
one cookie pipeline (§4), OS behavior for HTTP authentication challenges (§5) and commit at header delivery (§5) as
design directions. The Android broker client followed on 2026-11-04 (§2). On 2026-11-05 the maintainer accepted keeping the pipeline and stating
what its limit does to `HttpOnly` (§4), and committing the first response of an iOS `Basic` challenge (§5). On 2026-11-09, after
[comparing the OS parsers](native-cookie-parser-comparison.md), the maintainer reaffirmed the shared parser (§4, ADR 0027).
On 2026-11-11 the maintainer selected the D2-A public-suffix and exact-IP rules, the D3-B cookie identity, the D4-A path rule,
the D5 expiry rules including the 400-day lifetime cap, the D6 prefix rules, D8 header ordering and D9 attribute handling (§4).
On 2026-11-13 the maintainer accepted ASCII-only whitespace in the line split (§4) and canonical request hosts (§2).
On 2026-12-24 the maintainer accepted comparing a `Domain` with the public suffix of the request host (§4, profile `c04-2`),
and on 2027-01-01 a limit on the number of cookies (§4, profile `c04-3`).
The December 7 decision accepts the common interface with host-approved HTTPS
services, one native jar per app, explicit omit, manual redirects and app-wide
session reset. The exact API and integrated gates below define the follow-up work.

## 1. Required outcome and compatibility

The same supported call sequence must produce the same cookie selection,
response projection, error categories and lifetime behavior on Android and iOS.
Do not offer Android-only raw cookies while describing iOS unavailability as an
acceptable implementation difference. A configuration is unsupported until both
adapters pass the same contract vectors; no platform-default fallback.

The accepted direction is an asynchronous native service client. Its supported
request adapter features will be specified as part of the public contract.

| Developer's situation | Migration and promise |
| --- | --- |
| New mini app using the SDK | One API on both OSes; server cookies managed automatically |
| Existing centralized API client | Replace its transport at one integration point where supported |
| Client accepting an injected request adapter | An explicit adapter can translate its supported request/result subset |
| Code reading document.cookie directly | Change to an awaited cookie API, or remove manual login-cookie handling |
| Library depending on global fetch/XHR, browser form/redirect login or workers | Compatibility is not automatic; evaluate the actual library/flow before claiming support |

All method names below are **proposed**, not existing exports. No global fetch,
XHR or cookie monkeypatch is introduced. A future request adapter needs an honest
supported-feature table, including credentials and redirects, rather than a
blanket Fetch-compatible label. It must live outside the platform-free kernel
where it uses browser Request/Response APIs.

```js
// Illustrative future API; both platforms would run this same mini-app code.
await moonpool.http.request({
  url: 'https://api.example.com/login',
  method: 'POST',
  json: { username, password },
});
// Eligible server Set-Cookie fields have committed to this app's native jar.
const me = await moonpool.http.request({ url: 'https://api.example.com/me' });
// Native session attaches eligible cookies without a JS read of the cookie jar.
```

## 2. Authority, ownership and request context

The native manager selects the full manifest id from the authenticated Portal
binding and retains one jar per app. Same-app Portals share it; different apps,
host HTTP clients and host-authenticated WebViews do not. Guest appId/jar/context
claims are rejected. Do not copy host cookies, tokens, client credentials or
default native authentication state into it. The broker keeps protected values
in native providers under ADR 0025; never directly project them into guest or
private-runtime bootstrap, cookie APIs, request metadata, header projections,
diagnostics, errors or notifications. HttpOnly cannot stop an approved service
from reflecting a received cookie in its own response body; normal service
response data remains that service's responsibility.

Proposed method namespaces are permission scopes: http and cookies. Declare and
grant them using the existing model, then check at dispatch. Reading script-
visible cookies does not grant HTTP access; HTTP use does not grant JS access
to protected cookies. HTTP requests and URL-targeted cookie operations also need
a host-selected approved HTTPS service origin for that app. App-wide resetSession
needs the bound app's http grant and has no service target. The native provider
canonicalizes a targeted operation's URL and
resolves the registration; guest URLs do not supply policy or an origin allowlist.

**Canonical request hosts, accepted 2026-11-13.** The provider refuses a target
whose host is not canonical before approval, sending or any cookie step. The
same check guards the shared cookie jar. Hosts are lowercase ASCII, with A-labels
for DNS names. A DNS name has no empty label, apart from one trailing dot, which
names a different host from the same name without it. If the last label is a
number as a URL parser reads it, decimal digits or `0x` and hexadecimal digits,
the host is IPv4. It must then be exactly four decimal octets from 0 to 255,
without leading zeros or a trailing dot. So `a..example.com`, `127.0.0.1.`,
`127.1`, `0x7f.0.0.1` and `010.0.0.1` are refused on both platforms. On the
desktop, Foundation passed the first four through and OkHttp the numeric ones.
Resolvers commonly read such numeric forms as IPv4, and a leading zero as octal;
this was not measured on a device. Otherwise the jar would treat them as DNS
names, and a domain cookie could reach another IP. IPv6 literals are bracketed.
The C04 probes compress equivalent expanded spellings in service registrations
and requests, keep the port in the approval key and refuse IPv4-mapped IPv6
literals before service approval. The public URL and error contract for
refused targets stays under review. This concerns SPEC §9.
[Probe decision](adr/0028-prepare-one-service-url-in-the-broker-probes.md)
No endpoint-discovery API or plugin registry is added.

Use normal TLS validation. Reject userinfo, fragments and non-HTTPS service URLs.
Recheck the owner before queued work starts. Native clients must disable their
ambient cookie handlers and shared credential stores; Cookie and Set-Cookie
processing belongs to this broker. Never modify application-global native settings.
**Android client accepted, 2026-11-04:** [Android `HttpURLConnection`](native-http-global-handlers-verification.md) cannot meet both
sentences while a host has set a global `CookieHandler` or `Authenticator`. [OkHttp](native-http-okhttp-verification.md) ignored
both when measured, so the maintainer accepted OkHttp, pinned to 5.5.1, as a design direction; see [ADR 0027](adr/0027-unify-cookie-sessions-through-async-native-http.md).

**Accepted native service-session context (2026-12-07).** Treat each explicitly
granted request to an approved HTTPS service as a first-party native service
transaction. Derive context from the trusted registration for that app and
service origin. The physical guest URL, navigation and request-body flags
carry no context authority. Select only the app's cookies that meet the matching
rules, including `Strict`, `Lax`, default and valid `None`. Explicit omit
suppresses sending and storing cookies. An explicitly requested redirect target
requires fresh service authorization and context. [SPEC §8.7](../SPEC.md#87-native-service-cookie-context),
[Accepted C05 rule](native-cookie-http-conformance-plan.md#accepted-c05-native-service-session-context)

Native networking does not silently become subject to browser CORS. This profile
uses explicitly granted native HTTP authority. CORS headers do not decide SDK
response visibility, and a CORS failure from an ordinary browser request is not
reinterpreted as a successful SDK request. Transparent Fetch/CORS semantics would
be a different compatibility profile.

## 3. Native application surface

The accepted wire schema is in [SPEC §6.5](../SPEC.md#65-native-service-capability-contract)
and [ADR 0032](adr/0032-define-native-json-text-and-service-contract.md). SPEC
§5.2 assigns the native `0.2` profile. SPEC §4.9 and §6.5 define the native
pending-work and reset rules.

| Method | Behavior |
| --- | --- |
| http.request | HTTPS service request; GET if method omitted; credentials include by default, or explicit omit; returns status, sanitized headers and supported response body |
| http.resetSession | Clear this app's entire native cookie jar and fence its old in-flight HTTP work; retain browser/provider storage and other apps |
| cookies.get | Awaited read for an approved URL. Return only script-readable matching cookies in an array that preserves separate identities with the same name |
| cookies.set | Awaited script-cookie update for an approved URL; no HttpOnly option, creation or overwrite of protected cookies |
| cookies.delete | Delete the exact script-cookie identity; no protected-cookie mutation or cross-app selection |

http.request's include mode selects outgoing jar cookies and commits eligible
response cookies before its success Promise resolves. Omit does **both**: no
jar cookies sent and no response cookie writes. It does not remove a caller's
explicit, guest-owned Authorization header or promise an anonymous request.
There is no host-credential injection. The credentials default is deliberately
stated; it is not Fetch's same-origin default.

Reject caller-supplied Cookie/Cookie2, Host, Origin, Proxy-Authorization,
Content-Length and transport-control/Sec-* headers. The native transport owns
those fields; credentials mode cannot be bypassed by spelling a Cookie header.
Header comparison is case-insensitive. Never expose raw Set-Cookie or Set-Cookie2
through success headers, errors, observers or an adapter. Guest-controlled header
fields cannot opt into another app's session.

The initial native HTTP client has no shared response cache. Disable ambient
cache and cached credential/challenge reuse; any later app-specific cache needs
the same isolation and conformance evidence. Normal TLS validation is retained.

Return HTTP 4xx/5xx as HTTP results, not bridge failures. Initial redirects are
manual: return a sanitized 3xx response, never issue the next request or navigate
a WebView automatically. Eligible cookies from that original allowed response
must commit in include mode while its session generation is current, as with
returned 4xx/5xx results. Location is data; any later explicit request passes
fresh endpoint authorization and selects its own service session. Redirect-based
browser authentication is outside this initial surface.

Request and response bodies use strict UTF-8 text. Clients encode JSON
explicitly. SPEC §6.5 defines the lowercase portable response header projection
and the repeated-field policy. The adapter and both native providers must
verify it through T42/T43, including body decoding and redirect-location checks.
Cancellation and pending-work behavior belong to T31.

## 4. Cookie behavior shared by both adapters

Use the behavior of profile `c04-3` and one conformance corpus for parsing,
domain/public-suffix data, replacement, matching, expiry and the number of cookies. The C04 profile
defines the accepted rules and names the exact snapshot. RFC 6265 and
6265bis-22 inform the design. `c04-2`, accepted on 2026-12-24, changed one rule
about `Domain` in `c04-1`, and `c04-3`, accepted on 2027-01-01, says which cookies go when there
are too many. [C04 profile](native-cookie-c04-profile.md)

Under D2-A, both SDKs bundle the same verified PSL source, including ICANN
and PRIVATE rules. New revisions ship through SDK releases on both platforms.
For an IP request host, a nonempty `Domain` must match the request IP exactly.
Store a matching cookie as host-only.
[C04 domain rules and snapshot](native-cookie-c04-profile.md#d2--domain-attribute-and-public-suffixes-9)

| Area | Required behavior |
| --- | --- |
| Selection | Match host-only/Domain, Path and Secure rules for the approved request URL; ports are not cookie partitions |
| Cookie header | Order matching entries by descending `Path` length and earlier creation for equal lengths. Preserve creation order on replacement. Serialize the entries as `name=value` pairs joined by `; `, preserving repeated names |
| Path | Match the parsed `Path` as written against the percent-encoded request path. Use literal `/` separators. Derive the default cookie path from that encoded path |
| Line extraction | iOS cannot expose separate Set-Cookie fields, so each adapter folds received fields with `, ` and both split them by one rule before one shared parser. A value containing `, name=` becomes an extra cookie on both platforms, and the pieces before the last lose every attribute, including `HttpOnly`, so a script can read them ([measured](native-http-broker-verification.md)). This needs a server outside RFC 6265's grammar. Whitespace in the split rule is only ASCII SP, HTAB, LF, VT, FF and CR. A Unicode space such as U+00A0 is an ordinary character, so D1 rejects its line on both platforms. Native cookie parsers are not used |
| Validation | Reject public-suffix/sibling Domain escalation and invalid names/values from those lines without repairing them |
| Unsupported attributes | Ignore attributes outside the profile, including `Partitioned` and `Priority`. Store eligible cookies in the app's jar using the normal D3-B identity |
| Identity | Within an app's jar, key by `(name, canonical domain, path, host-only)`. Replacement and expiry target that exact identity. Matching cookies with the same name remain separate entries |
| HttpOnly | Server may set it; script APIs cannot directly read, create, overwrite or delete that protected cookie identity; SDK HTTP can send it when eligible. A piece that lost the attribute under the Line extraction limit is not protected |
| SameSite | Store the normalized attribute; None requires Secure; use the explicit first-party service context from §2, never claim browser cross-site filtering |
| Prefixes | Check `__Secure-` and `__Host-` case-insensitively before any response cookie commit. Both require `Secure` on HTTPS. `__Host-` also requires explicit `Path=/` and omission of `Domain`. Keep original name spelling for identity. The proposed `cookies.set` rejects either prefix |
| Expiry | Prefer the last valid `Max-Age`, falling back to the last valid `Expires` or a session cookie. Cap persistent expiry at 400 days after receipt. A valid server expiry at or before receipt deletes the matching entry, whether script-readable or `HttpOnly`. Remove expired entries before building a `Cookie` header or `cookies.get` result |
| Lifetime | Session cookies survive Portal reload/recreation but end on native host-process restart; persistent cookies retain their defined expiry across controlled restart |

Manual setters use structured fields rather than a raw Set-Cookie string and
cannot supply HttpOnly. Script values must satisfy the published cookie syntax;
Unicode encoding is caller-explicit, not platform-specific coercion. T53 supplies
measured common defaults for cookie counts, total size and eviction.
[ADR 0054](adr/0054-keep-one-accounts-data-from-the-next.md) defines
durable-write and backup/recovery guarantees. The paired C04 probes pass the
frozen syntax and attributes corpus. Full cookie parity includes the open
lifetime, resource and integration work.
[Paired C04 evidence](native-cookie-c04-broker-verification.md)

## 5. Ordering, reset and errors

Serialize selection/mutations in the native app owner, independently of disposable
Portal JS runtimes. Awaited set/delete completion must be visible to the next
request or read. Concurrent response-cookie batches commit in the order the HTTP client
delivers response headers to the broker, not request-start order; do not promise which
remote response arrives first. On iOS that delivery needs a first body byte or completion. When a `Basic` challenge makes iOS resend a
request, the first response reaches the challenge handler instead of the broker's response callback. The broker commits that batch from
the challenge's [`failureResponse`](native-http-failure-response-verification.md), under the same reset fence, and ignores cookies on the
resend, so the jar holds the first response's cookies on both platforms. Commit each batch
before that operation's successful result settlement. A later body/network
failure is not a rollback guarantee; T29 must pin body/error projection cases.

resetSession advances an internal native session generation, clears this app's
jar and establishes a completion barrier for subsequent work. Old requests are
prevented from committing cookies even if their underlying network operation
finishes later. They cannot restore the session in another same-app Portal.
Fence actual mutation paths, not merely late bridge callbacks. The generation is
host-owned and separate from document generations; the guest cannot choose it.
Do not use an uncontrolled platform auto-jar that writes before the fence.

An ordinary client timeout or document replacement does not undo accepted
network effects or eligible later cookie writes. The session-reset generation
is the explicit cookie-write fence; document generations control reply delivery.

Session reset is local. Server logout/revocation is a separate explicit request;
accepted server effects are not rolled back. Portal close is not session reset.
If reset fails, keep the native session unavailable rather than reviving old
credentials. Reloading a document cannot erase the jar or undo a completed reset.

The native bridge mappings in SPEC §6.5 preserve existing validation and scope precedence:
invalid request fields -32602; denied grant/service or protected-cookie mutation
-32000; unavailable implementation -32001; native network/session failures
-32007 with fixed nonsecret reason values (including sessionReset); internal
faults -32603. HTTP statuses stay in normal results. Existing client timeout,
send failure and terminal-close rules remain their own outcomes. The SDK never retries
requests: a local error does not prove remote effects were absent. iOS may send a request
once more after a `Basic` challenge, without host credentials. A guest's own `Authorization` goes on both attempts, so a server counting
failures sees two, and the status and body a guest receives come from the last attempt. This OS behavior is documented, and
a 401 stays a normal result on both platforms, because ambient credential stores stay disabled.

The native provider must return typed outcomes for these errors. The current
Host projects provider throws to fixed -32603. T35 implements the provider
boundary and T31 specifies when reset and other lifetime outcomes settle.

## 6. Browser-cookie suppression and developer ergonomics

Engine-managed cookies must be unavailable on **both** native platforms before
guest code runs. No WebView/native-jar synchronization, default-host jar seeding
or Android-only fallback. Raw document.cookie reads must be empty and writes
ineffective in this profile; the SDK APIs are the supported cookie surface.
Development diagnostics can flag legacy cookie use, but a JS wrapper is not a
security boundary across prototypes, frames and newly created realms.

Public candidates are iOS per-store cookie policy disallow and the CookieManager
obtained from Android's selected Profile. Android documentation also contains
application-wide cookie-policy wording: **profile-local effects must be measured**,
including unchanged host/other profiles. If suppression cannot be enforced with
public, isolated settings, the configuration cannot claim this profile. Existing
cookies/registration migration also needs an explicit policy; never silently
erase data or alter a host's global cookie setting.

The [2026-11-03 bounded C09/C10 measurements](native-cookie-suppression-verification.md)
now establish policy locality in the tested Android/iOS configurations. Android
suppresses seeded cookies; iOS disallow blocks new writes but leaves existing
HTTPS cookies readable and transmitted. Fresh empty partitions blocked before
first load pass on both. Policy installation alone therefore does not satisfy
this contract for retained iOS cookies. The maintainer accepted cookie-bearing/
unverified partition refusal as the design baseline on 2026-11-03; recovery remains
separate. Full network containment and production integration remain unverified.

The [accepted admission baseline and recovery draft](native-cookie-store-admission.md) specify
the same refusal rule on both OSes: inspect the entire owned engine cookie store
under serialized admission; cookies present or an unknown result prevent guest
execution. Cookie-free does not mean data-free: retain localStorage, IndexedDB,
storage.* and the independent native HTTP jar. Keep stable registrations and
reject stale owner callbacks. Automatic deletion/import is excluded; cookie-only
host recovery remains a separately gated future workflow. [SPEC §8.2.2](../SPEC.md#822-native-guest-cookie-admission)
records the accepted baseline. Production implementation and the remaining
public HTTP contract have their own gates.

Subsequent [native admission evidence](native-cookie-admission-verification.md)
records successful refusal for prepared ordinary/hidden-cookie cases and matching
controlled callback traces on both platforms. It does not establish complete iOS
partitioned inventory, actual writer exclusion or a production admission adapter.

The managed profile routes session and API requests through the SDK. SPEC §8.6
blocks direct remote WebView connections and off-origin forms before sending
requests, while retaining same-app local resources. SPEC §8.5 covers delivery of
registered remote images through a credential-free native client. A permitted
remote script/module executes in the app's realm and can invoke its granted SDK
methods; executable resources therefore join app trust. Existing origin/frame
containment still applies. CSP alone is not proof of
every network path: workers, cached registrations, frames, redirects and initial
script timing need actual platform negatives. Do not claim that arbitrary tokens
in a guest's URL/body can be recognized or prevented as credentials.
[Accepted C09 connection and form policy](native-cookie-http-conformance-plan.md#accepted-c09-direct-webview-connection-and-form-policy)

This reduces the chance that code works only on Android. It also makes the
migration cost explicit: libraries using their own global browser requests or
document.cookie need adaptation, and browser login navigation is not supported
automatically. Favor an explicit adapter for compatible API clients; no hidden
fallback to whichever platform happens to accept cookies.

## 7. Acceptance and roadmap

The [contract review and paired evidence plan](native-cookie-http-conformance-plan.md)
expands C01–C12 into procedures, independent observations and pending decisions.
Start with isolated C09/C10 suppression feasibility before a broker experiment;
the full acceptance corpus remains required. Bounded suppression results cover
only part of C09/C10 and retain the iOS failure; other cases remain pending.

Write failing tests against this proposed contract before implementation. The
same inputs and expected outcomes run on both adapters; use public markers and
an actual controlled server to observe Cookie receipt and Set-Cookie responses.

| Cases | Required observations |
| --- | --- |
| C01 ownership | A/B/host distinct; same-app Portals shared; forged app/jar/service/context cannot select authority |
| C02 automatic login | Login Set-Cookie commits, next authorized request carries it; include/omit test both outgoing and incoming effects |
| C03 HttpOnly | Controlled server records receipt; broker does not disclose the value through cookie APIs, request metadata, headers, errors or events; script mutation cannot overwrite the protected identity |
| C04 syntax/attributes | Domain/public suffix/Path/duplicate names, expiry/deletion, Secure, SameSite and prefixes have common expected outcomes |
| C05 context | First-party service-session semantics identical despite physical guest schemes; unapproved targets/context flags denied |
| C06 redirects | Original 3xx sanitized; eligible original-response writes pinned; controlled server confirms no follow-up request |
| C07 ordering | Awaited set→request, concurrent Portals/responses, shared read/delete visibility and reload/close retention |
| C08 reset | Hold a response with Set-Cookie, reset, then release it; no stale write/restored session, proper old-call rejection |
| C09 browser paths | document.cookie unavailable, browser API requests constrained, no native jar access through frames/prototypes/resources |
| C10 isolation | Cookie suppression affects only owned guest partitions; host and other profiles keep their working controls |
| C11 lifetime/errors | Session versus persistent restart, reset failure, supported/unsupported configuration and nonsecret common error projections |
| C12 migration | A small existing API client uses the explicit adapter; incompatible cookie/global-network libraries fail clearly on both OSes |

T28 adds a cookie-parity substep under its existing task id; it is not complete.
T29 defines codecs, schemas and errors; T31 defines pending/reset semantics;
T35 defines native provider outcomes. T38/T39 verify browser-cookie policy and containment;
T42/T43 integrate app-isolated native HTTP/cookie providers; T51/T52/T61 require
the same security/compatibility corpus. T48/T53 retain durability/resource gates.
No new task ids, production implementation or device launch is authorized merely
by writing this proposal. Original T28 evidence is preserved and does not test
the newly proposed broker, suppression or server-observed session behavior.

## Primary references

- [HTML document.cookie](https://html.spec.whatwg.org/multipage/dom.html#dom-document-cookie): non-HTTP(S) documents are cookie-averse; a synchronous native shim is a separate compatibility mechanism.
- [RFC 6265](https://httpwg.org/specs/rfc6265.html) and [6265bis-22 work in progress](https://datatracker.ietf.org/doc/html/draft-ietf-httpbis-rfc6265bis-22): cookie scope, protection and storage-profile design references.
- [Fetch credentials/CORS](https://fetch.spec.whatwg.org/#cors-protocol-and-credentials): browser semantics differ from an explicitly granted native service client; CORS rejection does not undo accepted effects.
- [Capacitor Cookies](https://capacitorjs.com/docs/apis/cookies), [HTTP](https://capacitorjs.com/docs/apis/http), and [pinned native-bridge implementation](https://github.com/ionic-team/capacitor/blob/ef3ce6e4edfbc90b678f37138f387d1f524d6b35/core/native-bridge.ts#L379-L412): native support exists; document.cookie patching is optional and the inspected iOS path is synchronous.
- [iOS cookie-policy header](https://github.com/WebKit/WebKit/blob/main/Source/WebKit/UIProcess/API/Cocoa/WKHTTPCookieStore.h), [Android Profile](https://developer.android.com/reference/androidx/webkit/Profile) and [CookieManager](https://developer.android.com/reference/android/webkit/CookieManager): public suppression candidates; source availability does not establish isolated operation.
- [Apple HTTP cookie storage](https://developer.apple.com/documentation/foundation/urlsessionconfiguration/httpcookiestorage) and [shared session](https://developer.apple.com/documentation/foundation/urlsession/shared): ambient native session state must not select the app's credentials.
