# Android reference host runtime

T36 boots the shared T35 host bundle in the Portal's private Android runtime.
This is reference PoC code for the M2 milestone, not a published SDK. The
`host-runtime` library owns one app-wide `JavaScriptSandbox` connection and one
`JavaScriptIsolate` per Portal runtime (ADR 0025). The `reference-app` module
drives the T36 scenarios and writes a report for the verifier.

T38 adds the guest WebView side in two more modules: the `portal-web` library
binds each registered app to its origin and WebView Profile and serves its
package from APK assets, and the `loader-app` module drives the T38 scenarios.

T40 connects the two: the `guest-bridge` library gives each admitted guest
document an authenticated channel to its Portal's private runtime, and the
`bridge-app` module drives the T40 scenarios.

T42 adds the providers: `host-runtime` starts a provider of the host app when the
shared kernel asks for one. The `native-http` library sends the requests of a mini
app and keeps its cookies. The `bridge-app` module also drives the T42 scenarios and those of T44 (navigation),
T46 (lost processes), T49 (lasting data), T51 (a hostile mini app) and T54 (open Portals).

[An example host app](../../examples/android-host) puts the libraries together for one screen and uses nothing but what they offer. What a host app
has to do around them, such as making room for the keyboard and keeping password managers out of a page, is in the
[contract](../../docs/host-integration-contract.md).

## T36 criteria

The criteria below were written before the implementation. T40 changed the
runtime from one document to a sequence of them: A05 to A07 were reworded and
A13 and A14 added. Since T54 the runtime reads one text at a time: A10 and A13 were
reworded and A15 added. The verifier checks the retained reports against them and against
the shared vectors.

| Case | Required evidence |
| --- | --- |
| A01 | The APK packages the exact `native-runtime/dist/host/host.js` built by `pnpm run build:native`. The library refuses an asset whose SHA-256 differs from the compiled hash. Debug build and lint pass. |
| A02 | `JavaScriptSandbox.isSupported()` is checked first. `JS_FEATURE_PROMISE_RETURN`, `JS_FEATURE_MESSAGE_PORTS` and, for long texts, `JS_FEATURE_EVALUATE_WITHOUT_TRANSACTION_LIMIT` and `JS_FEATURE_EVALUATE_FROM_FD` are required; other features are recorded. An unsupported runtime fails closed with no fallback realm. |
| A03 | One live engine per process. A second connection request while one is live is refused without creating another sandbox connection. |
| A04 | Before the adapter installs anything, the isolate's own globals are recorded: `queueMicrotask`, timers, `console`, `TextEncoder`, `structuredClone`, `window` and `document`. |
| A05 | The adapter and host bundle evaluate in the private isolate. The load check reports protocol `0.2`, the endpoint factory, microtask order and one captured host-only diagnostic. No document is admitted after loading. |
| A06 | Before configuration no document can be admitted, native delivery of guest text is refused without evaluating anything in the isolate, and no host text leaves the runtime. |
| A07 | A configuration the kernel cannot use fails before any document is admitted and retires the runtime. Later deliveries are dropped. |
| A08 | For the same input text, the configured runtime emits exactly the vector outputs that Node VM produces from the same adapter and bundle, in order. A wrong-generation frame emits nothing. |
| A09 | Two live runtimes keep separate app ids and outputs. Retiring A leaves B able to answer. B's host name carries an astral character and an unpaired surrogate through the inbound literal and back out through the port. |
| A10 | Retirement is terminal: deliveries are dropped, a text that waits is not read, what the isolate had sent before is dropped, the message port and isolate are closed and the runtime executor terminates. A runtime retired from inside a host-text callback delivers no later text, and a closed isolate refuses evaluation. |
| A11 | Five sequential create, configure, handshake and retire cycles each start from fresh state, so request id 1 is accepted every time. |
| A12 | Every listener callback runs on its own runtime's executor thread, never the main thread. Closing the engine retires live runtimes before the sandbox closes, then refuses new runtimes, and a new engine can connect afterwards. |
| A13 | The runtime numbers its documents itself: `"1"`, then `"2"`. Admitting the second drops text for the first that Kotlin has not yet handed to the isolate, including text queued before the admission, and the answer to the text that the isolate is reading just then. None of the first document's later host text reaches the listener. The second starts uninitialized with request id 1 free and gives exactly its vector outputs. |
| A14 | The environment can change only after configuration. A change that the kernel refuses retires the runtime, also when no document is there to hear of it. |
| A15 | For its document a runtime holds 1,100 texts and 9,437,184 code units, and drops every text beyond (SPEC §4.8.1). An answer takes the room of its text until it has left the host, and makes room once. The next document starts with nothing held. A text of 4,194,304 units is answered, and one of a unit more is dropped. |

Limits: these are reference-app observations on one emulator configuration.
They do not establish guest transport security (T40), native providers (T42),
navigation containment (T44), the loss of the sandbox process (T46) or resource
limits (T54). Intentional crash controls are excluded. The refusals for a
tampered packaged script and for a missing required feature are implemented
but not exercised: neither can be produced on this device without a separate
build or another WebView.

## Outbound channel and primitives

Host text leaves the isolate through one named message channel
(`JS_FEATURE_MESSAGE_PORTS`, JavaScriptEngine 1.1.0). Kotlin creates the channel
before configuration, and the adapter looks up its end during `configure`. The
engine documents ordered, reliable delivery once the channel exists, so no timer
or polling is involved. Port strings must be valid Unicode, so each host text
travels as a JSON string value, in which half of a surrogate pair is escaped,
next to the generation of the document it belongs to. A text of 16,384 units or
more follows as a message of its own, unless it has such a half. JSON text in JSON
text would take several times its memory in the host app. The same goes for stored
values and for the bodies of requests.

Kotlin delivers guest text by evaluating `receive` with a JavaScript string
literal. The engine gets the script as UTF-8, so an unpaired surrogate is escaped,
and so are quotes, backslashes and control characters. Other letters stay as they
are. The engine reads the script from a pipe while Kotlin writes it, so a long text
has no second copy in the host app on this way. `check_calls.py` checks every UTF-16
code unit on the development machine, and P08 in the engine.

The host kernel calls `queueMicrotask` to report provider failures on the host.
The adapter always installs its own `queueMicrotask`. It runs callbacks as
Promise jobs and counts thrown errors in a host-only diagnostic counter. Error
messages are not kept, because a provider error could contain private data.

## T38 local loader, part 1

`PortalWeb.inspect` runs steps 1 and 2. `PortalWeb.prepareStore` runs step 3 and is a
call of its own, because emptying a new store takes a moment. `PortalWeb.open` then
verifies that store, on a fresh WebView, and runs step 4. Only the last step loads
guest content, so any refusal leaves the WebView empty:

1. Check the registered id and package root, and derive
   `https://mp-<key>.invalid` and the Profile `moonpool-v1-<key>` (SPEC §8).
2. Read `moonpool.json` from the registered asset directory as strict UTF-8
   JSON. Its `id` must equal the registered id; its `entry` passes SPEC §7.
3. Bind the id to its Profile in trusted registration data (SPEC §8.2). For the
   first registration, `prepareStore` records the binding durably, creates the
   Profile, empties it and records that guests may use it. `open` makes nothing: it
   must find the same record, owner and Profile. How far a store has come is
   [part of its record](#first-registrations).
4. Select the Profile, confirm it, disable file and content access, install the
   loader client and load the normalized entry.

`PackageLoader` answers every request that reaches the Portal's client for a
host ending in `.invalid`, so such a request never falls back to the network
(SPEC §8.3). Only `GET` and `HEAD` at the exact origin are served. Each path segment is decoded once as
strict UTF-8. Decoded separators, controls and traversal above the package root
are refused. Directories are never listed or replaced by an index file. Every
response carries `X-Content-Type-Options: nosniff` and this enforcing policy,
naming the exact origin rather than `'self'`:

```
frame-src <origin>; object-src <origin>; form-action <origin>; report-uri <origin>/.moonpool/navigation,
worker-src 'none'; object-src 'none'; connect-src <origin>
```

These are two policies, and both apply. The browser reports what the first one stops, and a
Portal ends for it ([T44](#t44-navigation-and-closing)). `object-src 'none'` closes the other way to show a `data:` or `blob:` document:
`<object>` and `<embed>` (SPEC §8.4). Requests that bypass the WebView client
are covered by the policy instead: WebSockets, including one to the app's own
host, are refused by `connect-src`, and `worker-src 'none'` stops a new service
worker. A service worker kept in a reopened store is part 2's eligibility check.

### T38 part 1 criteria

The verifier recomputes keys, origins, policies and file digests from the
sources and checks the retained first and repeat reports against these cases.

| Case | Required evidence |
| --- | --- |
| L01 | Offline debug build and lint of `portal-web` and `loader-app` with no lint error. Every fixture asset is packaged byte for byte. The installed APK is the recorded build, on the owned AVD with `MULTI_PROFILE`, and every stage completed. |
| L02 | For each vector id, SPEC §7 validity. The key is the unpadded lowercase base32 SHA-256 of the ASCII id, 52 characters. The origin and Profile names follow from it, and `android.net.Uri` reads the origin back as `https`, that host, the default port and path `/`. L06 checks the origin Chromium gives the page. |
| L03 | The native reading of all shared manifest vectors matches the spec-derived results, including last-wins duplicate names, numeric forms of 1 and the entry rules. An invalid manifest is refused for the same field as the TS `parseManifest`, which passes the same vectors in `packages/host/test/native-manifest-vectors.test.ts`. |
| L04 | A Profile with no binding, a confirmed binding with no Profile, a different stored binding, or a Profile owned by another id (with or without a matching record) is refused, leaving the record and the Profile unchanged. No `MULTI_PROFILE` and a failed durable write create nothing. An invalid id or package root, or a missing, invalid or foreign manifest, is refused before binding. A and B are created in the first run and verified in the repeat, each in its own Profile. |
| L05 | All direct loader vectors: methods, exact origin (scheme, host, port, user info), strict decoding, traversal, directories, media types, `HEAD` without a body, policy headers on every response, and bodies equal to the packaged files. Other hosts are left to the request policy. |
| L06 | The entry `pages/../index.html` loads as `/index.html` through exactly one main-frame request, answered by the loader, at the exact origin Chromium reports to the page. B loads likewise. |
| L07 | `fetch` from the page reaches the same loader with the same statuses, media types, headers and bodies. Encoded dot segments and backslashes are removed by the URL parser before the request and stay inside the origin. |
| L08 | Every request for a `.invalid` host in either Portal was answered by its loader. The only unanswered request is the remote image control, which the test sink answers. B's origin requested from A is refused by A's loader. |
| L09 | A same-origin frame and a `srcdoc` frame run at the exact origin, and their workers are refused by the inherited policy. `data:`, `blob:`, remote and other-app frames are blocked and never run, and so are `data:` and `blob:` documents in `<object>` and `<embed>`. Dedicated and service workers are refused by `worker-src`, and no worker script is requested. |
| L10 | Remote `fetch`, XHR, `sendBeacon`, `EventSource` and WebSocket report `connect-src` violations and never reach interception, and an off-origin form is refused by `form-action`. This holds in all seven document paths: the main document, a served child and grandchild, initial `about:blank` and `srcdoc`, and a served child replaced by `about:blank` or `srcdoc`. Each path runs at the exact origin. A WebSocket to the app's own host is refused too. |
| L11 | A and B each read back only their own stored value, and it survives the process restart between the runs. Under the part 2 gate the pages' cookie writes are refused: afterwards neither Profile nor the default store holds a cookie for A or B. |

Limits:

- Part 1 alone does not cover cookie admission, store worker eligibility or
  writer exclusion (part 2), image routes (part 3), navigation containment
  (T44) or the guest bridge (T40).
- Before loading, this library checks only `manifestVersion`, `id` and `entry`.
  The guest bridge adds `protocolVersion` (T40) and the kernel's own parser,
  which checks the whole manifest (T42).
- The policy leaves other subresources, such as remote images and scripts, to
  the WebView. SPEC §8.6 names only the five connection APIs and forms.
- An entry outside the media type table opens the Portal, but its document
  fails with 415, so no guest code runs. The native reader also refuses JSON
  nested deeper than 512 levels, which `JSON.parse` would accept.
- In the part 1 and 2 stages a test sink answers every request the loader
  leaves to the network, so they observe no network behavior. L08 and L10 rest
  on the interception record and the policy reports of WebView 145.
- What an app stored within about ten seconds of its first start can be lost if the
  process dies, because WebView may forget the new Profile. The app then starts
  again with an empty store.
- A confirmed store that disappears is refused as `STORE_MISSING`, and nothing
  repairs it automatically. That also happens if backup restores the registration
  preferences without the Profiles, so a host must exclude them from backup.

### First registrations

WebView keeps a new Profile in memory for up to ten seconds. If the process dies
before WebView has written its list, the Profile is forgotten, and its files stay in
a directory that the next new Profile gets. So each record says how far its store has
come ([ADR 0048](../../docs/adr/0048-complete-an-android-store-in-a-later-process.md)):

| Stage | Meaning | If the Profile is missing |
| --- | --- | --- |
| `NEW` | It is being made and emptied. No guest has used it. | It is made again. |
| `UNCONFIRMED` | Guests may use it, but WebView may still forget it. | It is made again. |
| `CONFIRMED` | A later process has found it. A record without a stage counts as this. | `STORE_MISSING` |

A Profile is also emptied when the app is opened for another account, or its data is erased (T49).

`prepareStore` finds a store that is ready, or makes one. It never makes a second one
for an app whose record is confirmed, conflicting or unreadable. A new Profile is
emptied before any guest runs in it (`WebStorageCompat.deleteBrowsingData`, which
needs the WebView feature `DELETE_BROWSING_DATA`). If WebView has not finished after ten
seconds, the app is refused as `STORE_UNAVAILABLE`. Later attempts wait for the same
answer, and a new process empties the store again. If WebView throws, the app is refused
in the same way and the next attempt starts over. `BridgedPortals.prepare` includes all
this. A host that calls `PortalWeb.open` itself calls `prepareStore` first, or `open`
refuses with `STORE_NOT_PREPARED`.

WebView says when it has finished, but not whether it could delete everything. The
library cannot find that out.

A host app that makes Profiles of its own should empty them too: they can get the
files of a mini app whose store was forgotten.

| Case | Required evidence |
| --- | --- |
| L26 | With records and Profiles that a test controls, for every stage, with and without a Profile, in the process that made the store and in a later one: what `bind` and `prepare` answer, and what they record, make and empty, in that order. Two preparations at once share one emptying. An emptying without an answer, a WebView that throws and a record that cannot be written refuse once, and a later attempt goes on from there. Nothing keeps the callback of a caller that has its answer. In the real records, a failed write leaves the earlier record, also on the disk, and a record without a readable stage counts as confirmed. |
| L28 | With records, Profiles, sessions and values that a test controls: the steps of a change of account, of an erased app and of an erased account. After each step a copy of what is on the disk stands for the state after a crash. The next process then opens the app for either account, with its Profiles and without, and never finds data of the other one or data that was to be erased. Every step fails once: if it is the note at the beginning, nothing has changed, and otherwise nothing opens until a repetition has succeeded. |
| L27 | In real WebViews, over four processes. The first is killed before WebView has written its list, after a page has left local storage, a database, a cache, a file, a cookie and a service worker. The second starts the app again and gives another app the directory of the lost store: neither has anything of these. A Profile that the test does not empty has all of them, and its worker answers. The third finds every store, confirms it and keeps its data. The fourth refuses an app whose confirmed Profile is gone, makes nothing, and opens the other one. |

## T38 store gate, part 2

Part 2 puts the store gate between binding and loading. `PortalWeb.open` now
runs these steps after step 3 above, still on the UI thread and without
returning to it before the load:

3a. **Eligibility (SPEC §8.4).** The binding record must carry the loader's
    store rule `worker-src-none/2`. Only a first registration writes it, before
    the Profile exists, and no guest runs before the Profile has been emptied. So
    every document that the store has seen since carried `worker-src 'none'`,
    and no service worker for the app's origin can be in it. That holds while host code never
    loads the Profile outside `PortalWeb` and client subclasses keep the
    loader's answers. A record without the rule, or with rule 1 from before stores
    were emptied, is refused as `STORE_INELIGIBLE`. Android cannot list a Profile's service workers, and
    removing them would mean clearing the Profile's whole web storage, which a
    refusal must not do.
3b. **Cookie policy (SPEC §8.2.2).** If this process already installed deny on
    the Profile and the Profile now accepts cookies, the policy was lost:
    `POLICY_LOST`. Otherwise install deny for the Profile and third-party
    cookies for the WebView, and read both back: `POLICY_UNVERIFIED` if either
    still accepts. Android does not keep deny across a process restart, so the
    first admission in each process installs it.
3c. **Cookie presence (SPEC §8.2.2).** `hasCookies()` on the Profile's cookie
    manager covers the whole store, including `HttpOnly` cookies and other
    domains. A cookie gives `COOKIES_PRESENT`; a failed check gives
    `COOKIE_CHECK_FAILED`. Every admission runs this check; a passed check is
    never reused.

A refusal from the binding or the gate retires every live Portal bound to
the same store, whichever `PortalWeb` admitted it: all handles become
inactive first, then each WebView is stopped, detached and destroyed. Before
each cleanup, the listener of the `PortalWeb` that admitted that Portal hears
of it; a listener that throws does not stop the rest. Refusal never deletes
cookies, local data, the record or the Profile. `Portal.close()` ends one
Portal the same way without touching the store, and a host calls it when it
stops showing the Portal, at the latest in `onDestroy`. A WebView that `open`
refused may already be bound to the app's Profile, so the host destroys it
and never reuses it.

The library writes no cookies and exposes no cookie manager or Profile; a
test wrapper around the cookie operations sees only those operations. The
only native writer it coordinates is therefore itself. All gate work runs on the UI
thread, from the policy check to `loadUrl`, so two admissions cannot overlap.
Host code must not reach a `moonpool-v1-*` Profile through `ProfileStore` or
`WebViewCompat`; the reference app does exactly that, deliberately, to stand in
for a breach.

### T38 part 2 criteria

| Case | Required evidence |
| --- | --- |
| L12 | Every created binding records `worker-src-none/2`. A record without it or with an earlier rule, with its Profile present, is refused as `STORE_INELIGIBLE` and left unchanged. A legacy Profile seeded without the policy keeps a service worker that controls and serves its cached page while every native answer is a 404 and the worker's own loads are blocked; at most the cold navigation reaches the client. The gate refuses that store with no request and no document, in both runs. |
| L13 | Each admission reads the policy before reinstalling it once this process has installed it, installs and reads back deny for the Profile and for third-party cookies, and only then checks presence and loads. A new process finds the guest Profiles accepting again before its first admission. Pages that try to set cookies read none back, and after they run neither Profile nor the default store holds a cookie for A or B. The deny stays local: after every admission the default Profile still accepts, a host page in it stores and reads a cookie, and setting the default policy leaves the guests refusing. |
| L14 | An `HttpOnly` cookie at the app's origin and a cookie for an unrelated domain, each written natively into an admitted app's store, refuse the next admission as `COOKIES_PRESENT` with no request. In the repeat run, a new process refuses the first admission. The cookie and the page's stored marker survive refusal. |
| L15 | A presence check that fails refuses as `COOKIE_CHECK_FAILED`, and a deny that does not take refuses as `POLICY_UNVERIFIED`, each with no request. |
| L16 | With A1 and A2 live on one store, admitted through two `PortalWeb` instances, and B1 on another, a cookie written into A's store refuses A3 through a third instance as `COOKIES_PRESENT`. Each retired Portal is reported to the instance that admitted it, and none to the third. A1 and A2 are both inactive before either WebView is detached and destroyed, and A1 is cleaned up although its listener throws. A4 is refused by its own check. B1 keeps its document and its counter advances. A's marker and the written cookie survive. |
| L17 | With P1 live, switching P's Profile to accept cookies refuses P2 as `POLICY_LOST` and retires P1. A later admission P3 reinstalls deny, checks again and loads. |
| L18 | `close()` makes one Portal inactive, detaches and destroys its WebView, and keeps its store: the app reopens as `VERIFIED`. In the first run, a closed Portal is not retired by the next refusal of its store. |

Limits:

- One configuration: the owned API 37 AVD with WebView 145. `hasCookies()`
  coverage of partitioned cookies rests on T28; part 3 brings the HTTPS
  fixture that can set them.
- Writer exclusion is an integration rule. Code in the same process that
  reaches a guest Profile can still write cookies or switch the policy; the
  next admission finds it, but nothing polls between admissions, so live
  Portals keep running until then. A policy switched to allow and back to
  deny between admissions goes unseen.
- The failed presence check and the deny that does not take are simulated by
  wrapping the real operations, since the device cannot produce them.
- WebView ties a data directory to one process, so the gate's per-process
  state covers every user of these stores.
- WebView stores a newly registered service worker lazily. The reference app
  seeds the legacy store at the start of the first run so that it persists
  into the repeat run.

## T38 image routes, part 3

A registration may add remote images (SPEC §8.5). Each has a fixed path on the
app's exact origin, one HTTPS target and the image type it is delivered as:

```kotlin
MiniAppRegistration(
    "com.example.shop", "moonpool-apps/com.example.shop",
    RemoteImageRegistration(
        images = listOf(RemoteImage("images/banner.png", "https://cdn.example.com/a/banner", "image/png")),
        redirectTargets = listOf("https://img.example.net/a/banner-v2"),
    ),
)
```

The mini app uses `<img src="/images/banner.png">` and never learns the target.

- **Registration.** `PortalWeb.open` checks the images before it binds
  anything. A path uses only unreserved characters, so it has one spelling. A
  target is a canonical `https` URL with no user info or fragment, and a
  redirect target has no query either, because it is not checked. The type is
  PNG, JPEG, GIF, WebP or AVIF. SVG is not accepted, because an SVG document at
  the app's origin can run script. A malformed or repeated entry refuses with
  `INVALID_IMAGE_REGISTRATION`. A path the package already has as a file or
  directory, or at which it should have its entry, refuses with
  `IMAGE_ROUTE_CONFLICT`.
- **Route.** Only the exact registered path is an image route, and only for
  `GET`. Every other path stays with the package loader, so an image route
  never answers a package miss.
- **Requests.** A dedicated OkHttp client speaks only HTTP/1.1 over TLS, with
  redirects, retries, cookies, authentication, client certificates and caching
  turned off. It uses the device's HTTP proxies and never a SOCKS proxy, to
  which Java would give the host's process-wide password. Before the first
  request and each redirect, the scheme, host, port and exact encoded path must
  match a registered target of this app; user info and a `Location` over 8 KiB
  are refused. The guest's query and headers are never forwarded.
- **Delivery.** The upstream status must be 200 and its type the registered
  one. Any other answer becomes a 502 with the loader's own headers, and
  `LoaderResponse.imageFailure` tells the host why. The body is streamed, so an
  image that turns out too large or incomplete breaks off, which the page sees
  as a failed image. Upstream headers, `Set-Cookie` included, are never passed
  on.
- **Limits.** Five requests, 10 seconds without progress, and 30 seconds and
  10 MiB for the whole image. Looking up a host name is not covered, because
  the platform cannot cancel it. Ending a Portal cancels its image requests.
- **Shared threads.** WebView answers the requests of every WebView in the
  process on one small set of threads, and an image keeps its thread until it
  has arrived. One slow image does not delay a package file. Many at once do,
  in the same Portal and in other apps' Portals. Nothing caps this: an image
  beyond a cap could not wait without such a thread, and would fail
  ([ADR 0062](../../docs/adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md)). So
  register only images of servers that answer fast. A mini app should load its
  own files first.

### T38 part 3 criteria

`t38_fixture.py` runs three listeners on the development machine, reached
through `adb reverse`: HTTPS, HTTPS on another port, and plain HTTP. It records
a receipt for every request, including ones it did not expect. A fourth
listener is a SOCKS proxy that asks for a password and records it. For the whole
stage the host app holds a cookie for the fixture and has process-wide
credentials: a `CookieHandler`, an `Authenticator` and a TLS client certificate.
Its `ProxySelector` offers the SOCKS proxy for two hosts, once as the only way
and once before a direct connection.

| Case | Required evidence |
| --- | --- |
| L19 | Each malformed registration is refused as `INVALID_IMAGE_REGISTRATION` and each path the package has, or should have its entry at, as `IMAGE_ROUTE_CONFLICT`, before binding: no record, no Profile, no document. |
| L20 | Read directly from the loader, every case gives its expected bytes or failure, and the receipts are exactly the approved requests in order. A redirect to another path, host, port, scheme, encoded spelling or user info, or with a `Location` over 8 KiB, sends nothing, also as a second hop. Redirects to registered targets load for 301, 302, 303, 307 and 308. A loop stops after five requests. A `503` that asks for an immediate retry and a `408` are not retried. Another status, a wrong or missing type and a declared oversize give a 502; an undeclared oversize and a cut-off body break off while being read. An image loads again after the server has closed its idle connections. A server that stays silent fails after 10 seconds; a body that trickles and a chain of slow redirects each fail 30 seconds after the image was requested. |
| L21 | Every image request carries only the client's fixed headers with its own values: no cookie, credential, referrer or guest header, even after a redirect that set a cookie and after a `401`. A server that asks for a client certificate gets none, and one that prefers HTTP/2 is answered in HTTP/1.1. The SOCKS proxy is never contacted: an image with no other way fails, and one that may connect directly loads. Control requests show that the host's cookie, credentials and certificate were live: `HttpsURLConnection` sends all three, and a plain Java socket gives the proxy the password. Afterwards the default store holds only the host's cookie. |
| L22 | In a page, the same cases load or fail as in L20 with the same receipts, at the local URL. App B's identical path reaches B's own target. An unregistered path, another spelling of a registered one, and A's paths in B are package 404s with no receipt, and `POST` and `HEAD` are 405. |
| L23 | HTML delivered as `image/png` loads neither as an image nor as script, and runs nothing in a frame, while the same bytes run as package files. Every image response carries the loader's policy and `nosniff`, and none of the upstream headers. |
| L24 | While the server holds one image, the page reads a package file at once. The same read during twelve held images is recorded without a limit, because it depends on the device: for the loader, for a client that defers each download to the body, and for a second Portal of another app. Closing a Portal, or a store refusal that retires it, ends a request that waits for headers and one that waits for its body, and its loader then sends nothing. |
| L25 | A store that holds only a cookie WebView reports as partitioned, set by an HTTPS page while the policy was briefly switched to allow and back, is refused as `COOKIES_PRESENT` in the same process and in a new one. |

## T40 guest bridge

```kotlin
val registry = PortalRegistry(SharedPreferencesRegistrationStore(context), NativeSessions.shared(context))
val portals = BridgedPortals(context, engine, PortalWeb(registry), storage = null)  // T42 and T49 have more
portals.prepare(
    MiniAppRegistration("com.example.shop", "moonpool-apps/com.example.shop"),
    HostAccount.NONE,  // or HostAccount.named(userId), see T49
    HostConfiguration("Shop", "3.2.0", listOf("profile"), "ko-KR", ColorScheme.LIGHT),
) { preparation ->
    when (preparation) {
        is Preparation.Ready -> {
            shop = preparation.portal // The owner calls shop.close() when it is done.
            val opening = shop.open(webView)
            if (opening is PortalOpening.Refused) {
                webView.destroy() // It may be bound to the app's store already.
                showError(opening.refusal)
            }
        }
        is Preparation.Refused -> showError(preparation.refusal)
    }
}
```

A mini app needs no client of its own. Every main document of its package finds
one:

```js
const client = await window.moonpool.connect();
const session = await client.initialize();
```

**Opening.** `prepare` first checks what needs no store: the WebView's features, the
registration and the package, whose manifest must target protocol `0.2`
(SPEC §5.2). It then starts the Portal's private runtime and configures it with
that manifest. Once the kernel has accepted it, `prepare` makes the app's store or
verifies it. `open` verifies the store again, passes the T38 gate, installs the bridge
and loads the entry in one call on the UI thread. So no guest code runs before
its host side is ready, and nothing comes between the gate and the load.

**Channel.** `WebViewCompat.addWebMessageListener` injects one channel object,
restricted to the app's exact origin (SPEC §3.1). There is no
`@JavascriptInterface` and no fallback: without `WEB_MESSAGE_LISTENER` and
`DOCUMENT_START_SCRIPT` the Portal is refused. At the start of every main
document, before its scripts, `guest-adapter.js` takes the channel object off
`window`, says that the document started, and leaves only `window.moonpool`. In a
subframe of the same origin it leaves nothing. A hostile page can still get the object
of such a frame, because it can reach into that window before the script runs there.
The host drops what comes through it, as it is not the main frame's. That has
[a cost](#what-a-mini-app-can-cost-its-host).

**Sender.** For each message the bridge checks, in this order and before it looks
at the text (SPEC §9.1): the Portal is active, the callback's WebView is the
Portal's, the origin is exactly the registered one, the frame is the main frame,
and the message is one string without ports. The reply object must be the one of
the document admitted last. The text then goes to the runtime unread, with that
document's generation. Text that the isolate already has when its document ends
is still evaluated there and its answer is dropped. So a provider call compares
its document again where it enters Kotlin (T42, SPEC §5.2).

**Documents.** An unknown reply object that sends the fixed start text belongs to
a new document. Its committed URL must be one the package loader serves. The
previous generation ends, the runtime admits the next one, and the document's
first text is `{"documentGeneration":"2"}`. A replaced document's messages are
dropped, also if its reply object says the start text again.

**Host text.** The isolate sends each text with its generation. The runtime's
executor and then the UI thread drop it unless that document is still the current
one, and it leaves only through that document's own reply object.

**Environment.** Locale and color scheme belong to the Portal, not to a document.
`notifyEnvironment` tells the current document, if it has initialized, and every
later handshake answers the new values.

**Ending.** A Portal is marked inactive first. Then its runtime is retired, the
live document gets the fixed closed text, on which the adapter closes its client
(SPEC §4.9), and the start script and the listener are removed. The WebView is
cleaned up last. Every step is attempted. If the runtime ends on its own, its
Portal ends as `HOST_RUNTIME_FAILED`.

T40 does not contain navigation (SPEC §9.2). [T44](#t44-navigation-and-closing) adds the guards.

### T40 criteria

The criteria were written before the implementation. The first device runs changed
three rows: a frame's initial empty document has no channel at all (G07),
`document.open` runs the start scripts again in the same window (G08), and the
bridge could not tell a `javascript:` document from one of the package (G09). T44
changed G03 and G09: a foreign document or a `blob:` one now ends the Portal, and a
document proves with a ticket that the loader served it. A
review of the evidence then added the garbage collection (G04), the request with
two ids (G05), the malformed text and the calls in flight (G08), the start script
(G12) and what the private runtime itself says of its end (G09, G13 and G14). A
review of the library added the pending load (G09), the destroyed WebView (G13)
and the changed environment (G15); all three found a defect.

Where a case needs the channel itself, a test script that runs before the adapter
keeps a reference to it. Where a case needs a host that answers late, wrongly or
never, a recording host stands in for the runtime; the bridge and the WebView are
the real ones.

| Case | Required evidence |
| --- | --- |
| G01 | Offline debug build and lint of `host-runtime`, `guest-bridge` and `bridge-app` with no lint error. The APK packages the shared client and host bundles and both adapters byte for byte. The installed APK is the recorded build, on the owned AVD with `WEB_MESSAGE_LISTENER`, `DOCUMENT_START_SCRIPT` and `MULTI_PROFILE`, and every stage completed. |
| G02 | Refused before anything is bound, with no record, Profile or document: each missing WebView feature (`BRIDGE_UNSUPPORTED`), a manifest for `0.1` or without a version (`PROTOCOL_UNSUPPORTED`), one the kernel refuses (`MANIFEST_INVALID` since T42), and a closed engine (`HOST_RUNTIME_FAILED`). An app whose confirmed store is gone is refused as `STORE_MISSING`, and none is made. A runtime that ends while the store is being emptied is reported once, and nothing follows when the store is empty. |
| G03 | The WebView's initial empty document has neither the channel nor the API. In a package document the API is there before the page's first script, and the channel and the client bundle are not. A page that has changed every function of JavaScript finds no way to the channel on the call stack when the library calls them. The runtime was configured before the first guest request. |
| G04 | The page's own script connects, initializes and pings, and pings again after a garbage collection that took an object as old as its channel. The snapshot is exactly the registered app, its version, the host, the granted scopes the manifest also declares, and the environment. The first text of each document is exactly its generation, `"1"` in the first. Every later text is a kernel frame of that generation or the closed text. |
| G05 | In both directions the channel keeps each of the 65,536 UTF-16 code units, the order of 1,000 messages and the text of one 4 MiB message. Through the real kernel the T34 text vectors and the T36 vectors give exactly the expected answers, and a request that names its `id` twice, once as an escape, gets none. 500 requests are answered in order, and so is one of 4,194,304 code units, the most that a text may have. |
| G06 | A message that is otherwise accepted reaches nothing, starts no document and is counted under its own reason when one detail differs: the Portal has ended, or the WebView, the origin, the frame, the type, a port or the reply object is another one. |
| G07 | A same-origin subframe (a package document, `srcdoc` and a loaded `about:blank`) that posts through its own channel object is dropped as a subframe, gets no reply and has no API. The initial empty document of a frame and a sandboxed frame have no channel. |
| G08 | A reload, a link, `location.replace`, a form and history each give the new document the next generation, uninitialized, with id 1 free and the same grants. Malformed text is answered in that generation. The previous one has ended by then, although the host still had calls of its document. The new document gets none of their answers, and the previous reply object reaches nobody. `pushState`, a fragment and `document.open` keep the generation, the client and a pending call. |
| G09 | A main document that a `javascript:` URL made has the URL, the origin and the policy (SPEC §8.4) of a page, but the loader did not serve it. It gets no generation, also when the loader has just served a page that was given up. The previous one ends, and the kernel has no document. The next package document gets the next generation. A document that starts while another is loading cannot use a ticket again. |
| G10 | Host text for an ended generation is dropped on the UI thread even if it was sent while that generation was current. |
| G11 | With two Portals of one app and one of another live, each has its own runtime, generation and answers. The reply object of one is unknown to the others. Closing one leaves the others answering. |
| G12 | When a bridge ends while its document lives, that document's pending call and every later one reject with `-32008`. The closed text comes after every text the host had sent it and is the last thing it receives. No other Portal's document receives it, and neither does a document that replaced another one. A later document in the same WebView has neither the channel nor the API, and the start script is gone too. |
| G13 | Before a bridge is retired its Portal is inactive, and its WebView is still attached; when a store refusal retires two Portals, both are inactive by then. A failing step does not stop the others: the closed text is sent, and the WebView is detached and destroyed. A message after the end reaches nothing. The private runtime ends with a Portal that is closed, refused, retired by its store or never opened, and with one whose WebView was already destroyed. |
| G14 | When a runtime ends on its own, its Portal ends as `HOST_RUNTIME_FAILED` and its host hears of it once. A Portal with another runtime keeps answering. A document that starts after its host side has ended, before the Portal has, gets no generation. |
| G15 | Lifecycle and environment notifications reach the current document once it is initialized. None is sent before, and none reaches a new document before it initializes itself. Its handshake answers every environment change until then, whether it was reported before there was a document, before this one initialized or to an earlier one. |

## T42 providers

```kotlin
class ShopProfile(private val accounts: Accounts) : ProfileProvider {
    override fun get() = accounts.current().thenApply { Profile(it.nickname) }
}

val portals = BridgedPortals(context, engine, web, storage)  // DeviceStorage of T49, or a StorageProvider of your own
portals.prepare(registration, account, configuration, ShopProfile(accounts)) { preparation -> /* as above */ }
```

A host implements the capabilities it has. `HostConfiguration.grantedScopes` says
which of them this mini app may use.

**Decisions.** The shared kernel makes all of them: the grant, the parameters and
which error a mini app gets (SPEC §9.3, §9.6). Kotlin has no dispatcher and no
second check. It knows the four provider methods of SPEC §6.3 and starts the one
that the kernel names.

**Call.** The isolate sends a provider call through the port that also carries
host text, so Kotlin sees both in the kernel's order. A call names its document,
its own number, the method and the arguments. It does not name the app: Kotlin
takes that from the trusted registration (§9.1), so no text of a mini app can
choose a partition. A stored value travels as its JSON text. Kotlin neither reads
nor changes it, and `-0` or an unpaired surrogate comes back as it was.

**Places.** Six calls of a Portal run at a time, and six requests to services besides
them. The others wait in their order ([T54](#t54-limits)). So a provider that
never completes its stage takes one of six places for good: a provider that waits
for something outside the app needs a time limit of its own.

**Document.** The check that the asking document is still the current one and the
start of the provider run together under the lock that replacing a document takes.
Once a document has ended, no provider starts for it. What a provider has already
begun goes on, and its answer is dropped (SPEC §5.2). A provider therefore starts
its work, returns a `CompletionStage` at once and never waits for another thread.

**Failure.** A provider that throws, fails or answers what no mini app can have
stored gives the fixed `-32603`. Its message stays in the host app. The library
counts such calls and does not report them: a host that wants to know more has to
log it in its provider.

**Manifest.** The kernel's own parser checks the whole manifest while the runtime
is configured, before a WebView is bound (SPEC §7). A manifest that breaks a rule
is refused as `MANIFEST_INVALID`, like one that the package check refuses.

**Size.** The engine passes texts of up to 20 MiB out of an isolate. It answers a
longer one with an exception inside the sandbox process, which would end the
runtimes of all Portals. So the adapter does not send it, and the request it
belongs to fails with `-32603`. The size is that in UTF-8: three bytes for a Korean letter.

### T42 criteria

The criteria were planned with the implementation and written down here before
the first device run. The bridge app plays the host: its providers write down
every call as they get it.

| Case | Required evidence |
| --- | --- |
| P01 | The build record of G01, with the same rules, also covers this report. Every stage completed. |
| P02 | A manifest with an empty name, a version that is not SemVer or an unknown scope is refused as `MANIFEST_INVALID`: once, later on the UI thread, and with no record, Profile or document. The adapter test does the same for every invalid manifest of the shared vectors. |
| P03 | The own script of an ordinary mini app reads the profile, stores a value, reads it back and deletes it. A user without a picture gives a profile without `avatarUrl`. |
| P04 | One request after the other, the shared vectors lead to exactly their host texts and exactly their provider calls, in this order. Each storage call names the registered app, and each call comes on the Portal runtime's own thread. |
| P05 | The vectors contain every error the kernel produces: `-32700`, `-32600`, `-32601`, `-32602`, `-32000`, `-32001`, `-32004` and `-32005`. A scope is denied if the manifest does not declare it and if the host does not grant it. No provider hears of a refused request. |
| P06 | A provider that throws, whose stage fails or is cancelled, and a stored text that is not JSON, names a member twice or is not finite, each give the fixed `-32603` for their method. Nothing of the failure reaches the page, and the next call is answered. |
| P07 | A document that is replaced, or a Portal or engine that closes, while a provider works: the answer reaches nobody, what the provider did stays done, and the next document starts from id 1 with only its own answers. A call that the isolate had already made for the replaced document starts no provider, and neither does one that waited for a place. A replacement on another thread waits until a provider that is just starting has returned. When busy documents leave, each of their calls is accounted for. |
| P08 | Keys and values with every UTF-16 code unit and long texts come back unchanged. So do `0`, `-0`, `false`, `""`, empty and nested values, and members named `__proto__` and `toJSON`. The provider gets exactly their JSON text. An entry of exactly 1 MiB is stored. A larger one is refused as `-32602`, and no provider hears of it. |
| P09 | Two Portals of one app share their stored data. Another app with the same key has its own and cannot delete theirs. The data outlives the Portals. |
| P10 | The provider hears 500 calls in their order, and of six at a time. It answers the first six from the last to the first, and each call gets its own answer. Until then the same Portal and another one are answered as usual. |
| P11 | A call that its provider does not answer ends in the page with `-32003` after 30 seconds. The late answer changes nothing, and the next call is answered. |
| P12 | The first request of a process waits until the list of public suffixes has been read. If its Portal closes meanwhile, nobody is asked. The next Portal's request reaches the service. |
| P13 | The limits of SPEC §4.8.1, for a page that goes around the client. A request and a response of 4,194,304 code units pass, and so does an object with 4,096 members. A longer request and an object with one member more are dropped: no provider hears of them, and no answer comes. A longer response becomes an error. A read with a key that no entry can have is answered without a provider, and the next call goes on. Of 1,200 calls six run, 1,100 wait and 94 are dropped. When their document ends, those that wait have never begun, and those that run keep their places until their provider has ended, also from the next document. One of the longest calls takes all the places, and behind it exactly 9,437,184 units wait. Six requests run besides the other calls. A reset ends those that wait in every Portal of the app, and nobody gets the place of one that runs before its end. One long answer is on its way to the page at a time, and what comes after it waits. Short answers and the next document do not. |

Limits:

- The sample providers keep their data in memory. T49 has the storage that lasts.
- A provider runs on its Portal's runtime thread until it returns its stage. One
  that blocks there holds up its own Portal, and the UI thread as soon as a
  document starts or ends. A Kotlin `Error`, unlike an `Exception`, is not caught.

## T42 services

```kotlin
val registration = MiniAppRegistration(
    "com.example.shop",
    "moonpool-apps/com.example.shop",
    services = listOf("https://api.example.com"),
)
```

A host app registers the services of a mini app and grants the scopes `http` and
`cookies`. It implements nothing. The mini app then reaches its services through
the host, and only there:

```js
const answer = await client.call('http.request', { url: 'https://api.example.com/profile' });
const { status, headers, bodyText } = answer;
```

**Session.** All Portals of an app share one native session: its cookies, its
connections and its waiting requests (SPEC §6.5, §8.7). A cookie is stored as
soon as the header of its response is there, and goes with the next request. No
page has to do anything for that, or sees it: `cookies.get` leaves out `HttpOnly`
cookies, and a response shows seven fixed header fields. The app id comes from the
registration, so no text of a mini app can choose a session.

**Host credentials.** The client takes nothing from the host process: no cookie, no
password and no client certificate. It uses the proxies of the device except
SOCKS ones, because Java takes their password from the whole process. If there are
only such, the request fails.

**Service.** `services` holds HTTPS origins in the spelling that is compared. Any
other text is refused as `INVALID_SERVICE_REGISTRATION`. One parser reads a URL for
the approval, the request and the cookies. A redirect is an answer. Its target
takes another call, which is checked like the first one.

**Exchange.** A request is sent once, over HTTP/1.1. OkHttp gets to see neither the
mini app's header fields nor those of the response, because it would repeat,
answer or refuse some requests by itself. A response that breaks a rule of SPEC
§6.5, or never comes, gives `-32007` with the reason `network`. So does one that is too
long for a text to the page (SPEC §4.8.1). A URL of more than 8192
characters, or header fields of more than 64 KiB, are invalid parameters. Each field
counts 32 octets besides its name and value (RFC 9113 §6.5.2).

**Cookies.** The jar follows the [cookie profile](../../docs/native-cookie-c04-profile.md)
and uses the Public Suffix List of [native/shared](../shared/README.md). Cookies with an
expiry are in a file too (T49). A cookie is shared only below the public suffix of the host that sent it, as in
Chromium and Firefox. An app has at most 180 cookies for one domain and 1,000 in all. For a new one, the one goes that was
not used for longest. A page cannot push out an `HttpOnly` cookie in this way: if there is no other, `cookies.set` gets
`-32007` with the reason `storageFull` ([ADR 0062](../../docs/adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md)).

**Turns.** Six requests of an app are under way at a time, in all its Portals together,
and the others wait in their order. If the document of a waiting request ends, the
request is not sent. One that is under way goes on. Its cookies count, and its answer
is dropped (SPEC §5.2).

**Reset.** `http.resetSession` closes the old session first and empties the jar
then. Waiting requests are not sent. Those under way go on, but they change no
cookie. All of them end with `-32007` and the reason `sessionReset`. If the jar
cannot be emptied, the app has no session until the process ends or the host erases its data.

### T42 service criteria

The cases are those of the
[accepted plan](../../docs/native-cookie-http-conformance-plan.md#4-c01c12-procedures-and-expected-observations),
through real pages, the shared kernel and the native client. A service on the
development machine writes down every request before it answers, so a request
that must not be sent is missing there.
[`t42-services.json`](bridge-app/src/main/assets/t42-services.json) holds the steps
and what each of them must give.

| Case | Required evidence |
| --- | --- |
| P01 | The build record of G01, with the same rules, also covers these reports. Every stage completed. |
| C01 | Two Portals of an app share its session, and another app has its own. A grant belongs to one Portal and is checked before the method and the parameters. A page cannot name an app, a cookie jar or a context. A scheme, host or port that is not registered gives `-32000`, and a host without the service `-32001`. No refused call reaches a service or a cookie. |
| C02 | The cookie of a login goes with the next requests of both Portals, and no page sees it. With `omit` no cookie goes out or comes in. The page's own `Authorization` is sent in both modes. `Cookie` and the other reserved names are refused. |
| C03 | A page can neither read, replace, delete nor expire an `HttpOnly` cookie, and its value appears in no result. A response shows its seven fields and no other. |
| C04 | The library's jar gives the expected results of every case of the profile. In pages: paths as they are sent, IPv6 hosts, and expiry by the clock of the device. If only protected cookies could make room, a page hears `storageFull`, and the service can still store a cookie. |
| C05 | All kinds of `SameSite` are sent. Ports share cookies, but each needs its own registration. Of 33 registrations exactly the canonical ones are accepted. `cookies.delete` deletes the one cookie it names. |
| C06 | Redirects and every status from 200 to 599 are answers to one request, and their cookies count. All seven methods work, with a body or without one. Text is strict UTF-8 of up to 2 MiB, before and after gzip, and a longer body ends the request at once. The longest URL and header fields arrive whole, and longer ones are refused. After a broken connection nothing is sent again. With only a SOCKS proxy a request fails at once. |
| C07 | What a script changed is there for the next request of any Portal. Cookies are stored in the order in which the headers come. The login of a Portal that has closed counts. Six requests are under way at a time, and the others follow in their order. |
| C08 | A reset before the header, after it, and with waiting requests: no old cookie comes back, no waiting request is sent, and a new login stays. The other app goes on. No session resumes the TLS session of another one, also not after a reset. |
| C09 | In the web view of an ordinary app, `document.cookie`, its accessor on the prototype, `fetch`, XHR, `sendBeacon` and a worker change nothing and reach nobody. A registered image is loaded without a cookie. T38 has the other paths (L09–L11). |
| C10 | The host app signs in to the same service with its own client and its own web view. It is still signed in when all other cases are over. No request of a mini app carries its cookies, nobody asks for its password, and the web view of no mini app has a cookie. |
| C11 | A new process starts without the cookies that had no expiry. If a jar cannot be emptied, the app has no session in any Portal, and other apps go on. If only a body breaks off, its cookies count. |
| C12 | An ordinary app logs in, reads its profile, gets a 404, follows a redirect, keeps a cookie of its own and signs out, after three marked changes of its script. |

Limits:

- A session that a failed reset closed comes back only with a new process.
- A body has up to 2 MiB, and a request takes up to 40 seconds without progress and 120
  seconds in all. SPEC names no such limits. A gzip body made without compression may
  fail some 200 bytes below the 2 MiB. A body needs up to six code units for each of its
  characters in the text to the page, so one of control characters ends at about 700,000.
- OkHttp reads the line before a chunk without a limit, so a service can fill the
  memory of the host app until the time is over
  ([what a mini app can cost its host](#what-a-mini-app-can-cost-its-host)).
- The page's client gives up after 30 seconds (SPEC §4.5). The request goes on and
  keeps its turn.
- T38's image client has the evidence for redirects, client certificates and SOCKS
  proxies, with the same settings. Real proxies are not tested.

## T44 navigation and closing

```kotlin
val web = PortalWeb(
    registry,
    links = { portal, url -> openInBrowser(url) },   // optional; true once it is handed over
) { portal, refusal -> showUnavailable(portal) }     // NAVIGATION_FORBIDDEN, among others
val portals = BridgedPortals(context, engine, web, storage)
portals.prepare(registration, account, configuration, profile, { portal, reason -> dismiss(portal) }) { /* as above */ }
```

A mini app moves freely between the pages of its package. No page of another origin is shown, and
an attempt that WebView reports ends its Portal (SPEC §9.2), even if nothing was loaded: the Portal
is inactive first, then its bridge and its WebView go, and the host hears `NAVIGATION_FORBIDDEN` once.
Other Portals go on. The app is shown again only in a new Portal. What WebView refuses without a report
changes nothing ([ADR 0049](../../docs/adr/0049-end-an-android-portal-that-tries-to-leave.md)).

- **`links`** gets what the user tapped if it leads to an `http` or `https` address outside Moonpool.
  WebView has dropped the navigation by then, and the mini app goes on. `openInBrowser` returns `false` if
  there is no browser. That, or an exception, ends the Portal. The mini app chose the address: open it in
  a browser and nowhere else. A plain `ACTION_VIEW` can open any app that has claimed the address, also the
  host itself with a link that the mini app wrote, so name the browser: for example a
  [Custom Tab](https://developer.chrome.com/docs/android/custom-tabs) with its package set. Never open
  the address in a WebView of the host and never add anything private to it. Without `links` a tapped
  link ends the Portal too.
- **The close handler** gets each `portal.close` that was accepted, with the reason if the page gave one,
  after the answer was sent (SPEC §6.2). The library closes nothing by itself: the host dismisses its
  screen and calls `portal.close()`, at once or later. The page can ask again until then, and the reason
  can be long and say anything. Without a handler the method answers `-32001`.
- **A document that a script made** (`javascript:`) has the URL of the page before it but no bridge.
  WebView's page for a missing file has none either. In both cases the Portal stays.

Each Portal needs a `PortalWebViewClient` of its own. A host may subclass it, but
`shouldOverrideUrlLoading` is final, and an override of `shouldInterceptRequest` has to pass on every
request, also a `POST`, and return what the library answers. Never give the WebView another client.

### T44 criteria

`t44-ways.json` lists the 87 ways that a page tries in N01 to N04. Each has a Portal of its own, next
to one of the same app and one of another.

| Case | Required evidence |
| --- | --- |
| N01 | Links, `location`, the Navigation API, forms, a refresh, `_blank` and `window.open` after a tap, a frame that moves the page, and a page that was fetched ahead replace the document with another page of the package. It is the second document and starts from nothing. |
| N02 | The main document tries to leave: by the same means, with another scheme, port, host or user, to another mini app, to `blob:`, `about:` or an app, out of a frame, or with a form. Each ends its Portal once: inactive before its WebView goes, and nothing was asked for at another origin. A page fetched ahead by a speculation rule is the only one that asks. It gets a 403, not the network. |
| N03 | A frame, an embedded page and a form in or out of a frame do the same, also in a sandboxed frame without scripts. |
| N04 | A fragment, `pushState`, frames of the package, a remote image, one of another mini app (403), a refused `fetch` or worker, and what WebView itself refuses (a new window without a tap, `data:`, `file:` and others) change nothing. The page did each of them, its document is the same one and has its host. A page that a script fetches has no ticket. |
| N05 | With `links`, a tapped link, a new window, a move out of a frame and a form with `GET` are handed over once, on the UI thread, after WebView has its answer. The document and its pending call go on. If the host refuses or throws, the Portal ends. A second address after the same tap ends it too. Without a tap, for another scheme, a Moonpool address or one with user info, for a frame or a `POST`, the host is not asked and the Portal ends. A Portal that has closed meanwhile hands nothing over. |
| N06 | When a Portal ends with calls under way and others still waiting, no provider is called and no answer is sent afterwards. It cannot be opened again, and a ticket is good once and never after the end. A new Portal of the app has a new runtime, starts from its first document and finds the stored data. A client that serves another Portal is refused before anything loads. |
| N07 | A `javascript:` document gets no generation, although it has the URL of the page. The next page does. |
| N08 | A missing page and a `POST` to the app show WebView's error page. The Portal stays, and the host can load the app again. |
| N09 | `portal.close` is refused before the handshake (`-32005`), with bad parameters (`-32602`) and without a handler (`-32001`). Otherwise the host gets it once, with exactly its reason, after the answer. A host that closes at once hears nothing of the page's other requests. A handler that throws changes nothing for the page. A late dismissal closes the Portal that asked and not a newer one of the same app. A request whose document or Portal has ended is dropped. |
| N10 | A foreign page that the host itself loads ends the Portal and is not asked for on the network. New windows, links that an administrator sends to other apps and the back/forward cache are switched off. |
| N11 | The build record, the packaged files and the device, as in G01. |

## T46 lost processes and hidden Portals

```kotlin
val web = PortalWeb(registry) { portal, refusal ->
    when (refusal) {
        Refusal.RENDERER_GONE -> offerToOpenAgain(portal)      // the process of the app's pages has ended
        Refusal.EVICTED -> openAgainWhenSeen(portal)           // it was hidden, and has made room (T54)
        Refusal.HOST_RUNTIME_FAILED ->
            if (engine.isClosed) connectNewEngine() else offerToOpenAgain(portal)
        Refusal.HOST_MEMORY_EXCEEDED -> { connectNewEngine(); showUnavailable(portal) }  // this app ended them all
        else -> showUnavailable(portal)
    }
}
override fun onStop() { portal.notifyLifecycle(LifecycleState.PAUSED); super.onStop() }
override fun onStart() { super.onStart(); portal.notifyLifecycle(LifecycleState.RESUMED) }
```

The system can end the process that runs an app's pages, or the one that runs the private runtimes. A mini
app can end both by using up their memory. The host app goes on. The Portals concerned end like any other: inactive first, then the bridge and the runtime, then the
host is told once, then the WebView is destroyed ([ADR 0051](../../docs/adr/0051-end-the-android-portals-of-a-lost-process.md)).

- **`RENDERER_GONE`** ends every Portal of one mini app, because its pages share a process. Nothing opens again by
  itself. The host may prepare the app again at once, even in the listener. It gets a new Portal that
  starts from the first page; what was stored is there. Count the attempts: an app that uses up its memory
  will do it again.
- **`HOST_MEMORY_EXCEEDED`** means that this mini app has used up the memory of its private runtime, and that the
  engine and **the Portals of all apps** have ended with it. An app needs no scope for that. The largest texts that SPEC
  §4.8.1 allows did not get that far on a device with 4 GB ([T54](#what-a-mini-app-can-cost-its-host)), and nothing rules it out on one with
  less. So do not open the app again by itself, or it closes every other one again.
- **`HOST_RUNTIME_FAILED` with `engine.isClosed`** means that the engine has gone and every Portal of it ends,
  unless the host has closed the engine itself. Each listener is called. The first may connect a new
  engine; make sure that only one does, and give it a new `BridgedPortals`. If the engine is not closed, only this
  Portal has ended. A preparation that is refused as `HOST_RUNTIME_FAILED` means the same: nobody hears that an
  engine without a Portal has gone until the next one is prepared.
- **`notifyLifecycle`** is for a Portal that is covered or left, and for one that is seen again. The page hears it,
  becomes hidden, and does less. Its calls go on. WebView notices by itself only when the whole app is in the
  background or the view is detached. Before `open` there is nothing to tell: a Portal starts as shown.
- **A page that hangs** is not noticed by the library. Give the user a native way to close the Portal. A host app can also set a
  `WebViewRenderProcessClient` on the WebView of an open Portal: some seconds after a touch without an answer WebView calls it, and its
  `terminate()` ends the page's process, so every Portal of the app ends as `RENDERER_GONE` (the
  [example](../../examples/android-host) does this). To open the app again, close all of its Portals first and create the new WebView in a later UI task, as `prepare` followed by
  `open` does. A WebView made in the same task as the last `close` can join the process that hangs.
- **The host's own memory** does not end a Portal. What mini apps can take of it is limited since T54
  ([what a mini app can cost its host](#what-a-mini-app-can-cost-its-host)).
- **The host's own WebViews** must answer `onRenderProcessGone` themselves. Otherwise WebView ends the
  app when one of them loses its process. That includes a WebView without a Portal: create it right
  before `open`, and destroy it at once if `open` refuses.

### T46 criteria

No process crashes in these cases. WebView's `WebViewRenderProcess.terminate()` ends the process of the pages, and the
engine's own code ends its connection, as both do after a loss.

| Case | Required evidence |
| --- | --- |
| Q01 | The build record, the packaged files and the device, as in G01. |
| Q02 | The process of an app with two Portals ends while calls are under way. Each Portal ends once as `RENDERER_GONE`: inactive and its runtime retired when the host is told, its WebView destroyed after that. No provider starts afterwards. A Portal of another app and a WebView of the host go on. |
| Q03 | A host that prepares the app again while it is told gets a new Portal with a new runtime. It starts from generation 1 without a session and finds the data stored by the app and by the page. A Portal that was prepared before opens while the host is told. |
| Q04 | The same for a Portal whose first document has not been served yet. A WebView that got no Portal, because its bridge or its store was refused, loses its process and the host app goes on. |
| Q05 | A bridge and a listener that throw a checked exception stop no step of the end, neither of their own Portal nor of the next one. A runtime whose listener throws one retires. |
| Q06 | A page hangs, and with it the other pages of its app, but not those of another app. After its Portals are closed the app opens again. |
| Q07 | `PAUSED` makes one page hidden, also the next document of its Portal, and slows its timers. A pending call gets its answer, and the document keeps its session. `RESUMED` shows it again. Another Portal of the same app hears nothing. |
| Q08 | The whole app goes to the background and comes back: the document and its pending call go on. A process that ends meanwhile ends its Portals there, and the app can be opened again there. |
| Q09 | One isolate ends for a reason of its own, under an idle Portal: only that Portal ends, as `HOST_RUNTIME_FAILED`. The engine starts others. |
| Q10 | The engine's process ends under Portals with calls under way and a prepared one, while the last Portal is closing, and while nobody uses it. The Portals end as `HOST_RUNTIME_FAILED`, also while the provider of an older one blocks its own runtime, and the prepared one does not open. After one runtime has used too much memory, its Portal ends as `HOST_MEMORY_EXCEEDED` and the others as before, whether the runtime learns it from the engine or first from a failed evaluation. `isClosed` is true when the first host is told, and the new engine that it connects there opens the apps with their stored data. The old one refuses every preparation and answers `close`. |

## T49 storage and accounts

```kotlin
val storage = DeviceStorage(context) { partition, failure -> report(partition.miniAppId, failure) }
val portals = BridgedPortals(context, engine, web, storage)       // goes on with what an earlier process should have erased

portals.prepare(registration, HostAccount.named(user.id), configuration, profile) { /* as above */ }  // or HostAccount.NONE

portals.erase(Erasing.Account(HostAccount.named(user.id))) { refusal -> /* null: everything is gone */ }
portals.erase(Erasing.App("com.example.shop")) { refusal -> /* also repairs an app that is refused for its store */ }
```

A mini app has data in three places: its `storage.*` values, the browser store of its pages, and the cookies of
its native session. The host says for whom it opens the app, and there is no default
([ADR 0053](../../docs/adr/0053-keep-what-a-mini-app-was-told-is-stored.md),
[ADR 0054](../../docs/adr/0054-keep-one-accounts-data-from-the-next.md),
[ADR 0055](../../docs/adr/0055-erase-an-android-store-after-its-last-page.md)).

- **Values.** `{}` for `storage.set` and `storage.delete` means that the change is on the device. `DeviceStorage` keeps one
  SQLite file for each app and account. An entry may have 1 MiB and a file 10 MiB. A change without room gets `-32007` with
  `storageFull` and changes nothing. A damaged file is neither deleted nor replaced: every call fails, and the host hears of it
  each time. Only `erase` ends that. The file is open from the first call until the app's last Portal for the account has ended
  ([ADR 0062](../../docs/adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md)). To open it again SQLite makes another file beside it, so on a
  device without any room reading gets `storageFull` too, until there is some. A `StorageProvider` of your own is told of that end by `release`.
- **Another account.** `prepare` for another name than the last one deletes the browser store and the native session first, and only then
  the app opens. The values stay, one file for each account. While a Portal of the app is open or prepared for the last name, the answer is
  `OTHER_ACCOUNT_OPEN`: close it first. Give a name that never changes and never belongs to somebody else, such as a user id.
  Only its digest is stored. When the user of the host app changes, close the Portals of the last one, and compare the user again in the callback
  of `prepare` before you open: a preparation that has begun goes on for the account that it was given. It cannot be called off, and until its callback
  has come the next account is refused. So wait for the callback, close the Portal that it brings, and only then prepare the next one. A `ProfileProvider`
  belongs to one `prepare` and answers for its account too.
- **Erasing.** `erase` ends all Portals concerned at once as `DATA_ERASED`, also those that are being prepared, and deletes everything. If a
  part fails, the answer is `ERASING_UNFINISHED`, and that part stays closed. It is tried again with every `prepare` and in the next process.
  An app opens for another account as soon as its own data is gone. That takes a second or less, but over a minute if a mini app has made
  thousands of caches.
  `NOT_RECORDED` means that the erasing could not even be noted, for example on a full device: nothing has changed, and nobody tries again.
- **Cookies with an expiry** last over a restart of the host app, in one file for each app. Those without one end with the process. A file that
  cannot be read gives no session until the app resets it or the host erases the app. It has up to 1 MiB. If an app's cookies are longer, only those
  with `HttpOnly` are written, because a mini app must not take these off the device. If they alone are too long, all last as long as the process.
- **Backups.** Values and cookies are in `noBackupFilesDir`. The browser stores in `app_webview` and the records in
  `shared_prefs/moonpool-portal-registrations.xml` are not, so the host app has to exclude them in its
  [backup rules](https://developer.android.com/identity/data/autobackup), both or neither.
- **One process.** Use the library in one process of the host app only, with one `DeviceStorage`.

### T49 criteria

Each run starts from cleared data and goes over eight processes, which `am force-stop` ends. The apps A, B and C sign in at the service of the
fixture. "Data" means a mark in local storage, IndexedDB, a cache and a file of the browser store, a stored value, and the cookies that the
service receives.

| Case | Required evidence |
| --- | --- |
| D01 | The build record, the packaged files and the device, as in G01. All eight processes ran. The data of the pages was on the disk when the first, the sixth and the seventh were killed. |
| D02 | `0`, `-0`, `false`, `""`, empty and nested values with `null`, every UTF-16 code unit and 768 KiB of wide characters come back unchanged after the kill. Seven names that a careless store takes for the same one, such as `""`, two forms of `é` and halves of surrogate pairs, keep their own values. Another app sees none of them. |
| D03 | Of a hundred changes that a page sends without waiting, the last one stands. Another Portal of the app sees it after the answer, and so does a later process. A deleted entry stays deleted. |
| D04 | On a full device every call gets `storageFull`, also one that reads, whether the file was closed, was in use when its process was killed or is new. Nothing changes, and with room again all is there. Entries of exactly 1 MiB fit until the file is full. The next one gets `storageFull`, and every earlier one is still there. A small entry and a replacement still fit, and a deletion makes room for another large one. |
| D05 | After the kill each app finds its data. Cookies with an expiry are sent again. Those without one, and one whose ten seconds are over, are not. |
| D06 | A process is killed four times while a page stores without pause. Every change that was answered is there, whole. |
| D07 | A page stores without pause until its Portal closes. The next account finds nothing, neither at once nor a second later. When the library empties the store, the page's process is gone and half a second has passed, also if the page never returns from its script, and if the host app has destroyed the view itself and another view keeps the process. Nobody finds data of another account, also not with a host without accounts and an account named `none`. Whoever comes back finds the own value, and an empty browser store and session. |
| D08 | On the disk there is one file for each app and account with values and one for each app with cookies. Their names are digests. |
| D09 | An app that is prepared or open for one account is refused for another as `OTHER_ACCOUNT_OPEN`. Its own Portals go on. |
| D10 | WebView does not finish the deletion for the next account, and the process ends. The next one does not open the app before it has deleted the data, for either account. |
| D11 | An app is erased with one Portal open, one prepared and one being prepared: each ends once as `DATA_ERASED`, and nothing of any account is left. An account is erased: the Portals of its apps end, those of another account go on, and only its data is gone. An app that is being prepared for the account does not open, although it still has the data of somebody else. If the store of one app of the account never gets empty, the other one opens all the same for somebody else. Changes that a mini app has piled up are not carried out before the erasing. |
| D12 | The values cannot be deleted at first: `ERASING_UNFINISHED`, and the app does not open. The next preparation that can delete them opens it, without any data. |
| D13 | WebView does not finish an erasing, and the process ends. The next one finishes it without being asked, before the app opens. |
| D14 | The files with the values and the cookies of one app are damaged. Its storage calls fail and the host hears of each. Requests get `sessionReset` until the app asks for a new session. The file is left as it was, and another app goes on. After an erasing the app starts empty. |
| D15 | A lost store, a lost record, a record of another origin, a store of another rule and a cookie in the browser store are each refused as before. After an erasing the app opens, without any data. |
| D16 | The file of an app's values is open while one of its Portals for the account is there, and closed once the last one has ended: because the host closes it, because its page loses its process, or because the next account comes. A Portal of another app keeps nothing open. The next call opens the file again. Of 500 changes that were asked for before, all are stored first. |

`check_sessions.py` checks the cookie files on the development machine: every attribute and the order, answers only after the write, an interrupted write, files that
cannot be read, written, replaced or deleted, changes that share a write, and a reset or an erasing that meets a reading. L28 covers the steps of a change of account and of an erasing.

Limits:

- The kills end the app and not the device. What a loss of power leaves is tried on real devices (T59).
- WebView reports the end of a deletion and not whether every part succeeded. The four kinds of storage above are checked.
- D10 and D13 use a WebView that never reports the end, because no kill hits the right moment reliably. The data is still there then.
- Only Android 17 has run this. Android 12 to 16 have other versions of SQLite and WebView (T59).

## T51 a hostile mini app

T51 adds no feature. It runs what a mini app can try against the whole library, in the debug build and in a minified
release build. It found three defects, all fixed:

- A text with very many levels ended the process that all private runtimes share, and with it every Portal. The shared kernel now reads
  such texts itself ([ADR 0057](../../docs/adr/0057-read-deeply-nested-texts-without-the-engines-parser.md)).
- A file address of a million characters kept the loader busy for 1.6 seconds. A path of more than 8,192 characters now gets `414`.
- A megabyte of member names like `"65536"` kept the app's own kernel busy for 7.6 seconds, because V8 gives such strings hashes that
  everybody can work out. Its check for duplicate names now takes 0.15 seconds. Other Portals were never affected: each runtime has a thread of its own.

What the library cannot do for a host app:

- **No debugging in a release.** `WebView.setWebContentsDebuggingEnabled(true)` opens every page of the app, also those of the Portals, to
  whoever has the device on a cable. A debuggable app has it on by itself. Leave both out of a release.
- **No objects of the host in a Portal's page.** Never call `addJavascriptInterface` or `addWebMessageListener` on the WebView of a Portal. What
  they add gets past the kernel and its grants. The same goes for `evaluateJavascript` with anything private in it.
- **Errors stay in the host.** A mini app gets only the fixed text of the kernel when a provider fails. What a listener or handler of the host itself
  throws is in the log of the device under the tag `Moonpool`, with its message. So keep private data out of the messages of exceptions.
- **R8 needs no rules** for the library.

What a page can still do without its host, measured on Android 17 with WebView 145:

- **Reach other machines.** SPEC §8.6 closes five APIs, and they are closed. A page can still load images, scripts and styles from any server and
  prefetch from it. It can open an empty connection with `preconnect`, and use WebRTC. The address of an image is enough to send
  something away. So a mini app can tell anybody what it knows: give it only what it may know.
  For WebRTC the library has no means: WebView has no setting for it, Chromium does not know the `webrtc` directive of the policy, and a script that removes the API
  does not reach the empty documents of frames.
- **Use some features of the device.** It can ask for MIDI devices, read how the device moves and how it is held, keep the screen on, and after a tap put a text on
  the clipboard. The other features of S06 are refused, also right after a tap. The test app has no permission for the camera, the microphone or the location.
- **Use memory outside of the host app's heap.** What it sends is limited since T54, and so is what that costs the host app. Files that it asks
  for and does not read are not ([what a mini app can cost its host](#what-a-mini-app-can-cost-its-host)).

### T51 criteria

| Case | Required evidence |
| --- | --- |
| S01 | The build record, the packaged files and the device, as in G01, for the debug build in the first run and the release build in the repeat run. Only the first is debuggable and lets the shell act as the app. The release build has other names for the classes of the library. Neither has a backup, cleartext traffic, an open component besides the activity of the test, or a permission besides those for the network. |
| S02 | The settings of a Portal's WebView: no files, no content providers, no other windows, no mixed content, safe browsing. No code in either package names the method that turns web debugging on. The one debugging socket is that of the test image, on which WebView always opens it. |
| S03 | A page sends 28 texts past its client, 11 with very many levels or broken in other ways, 4 after a reload and 3 in a Portal with fewer grants. Each gets exactly the answer that SPEC §4, §5 and §9 give it, with the fixed text of its error, or none. Grants, an app id, a scope or a generation in a message or in the address change nothing. Only five calls reach a provider, all for the app itself. The Portal answers after every text, and the one of another app at the end. Thirty texts, each with an object of 4,096 names, get their answers, and names with alike hashes take less than five times as long as ordinary ones. Objects with 4,097 and 65,000 names get none (SPEC §4.8.1). Another app that asks meanwhile gets its answer within a second. A manifest of 500 levels opens. |
| S04 | A page asks for 16 addresses in six ways: files of the host app and its package, a content provider of the host app that has them, other origins, and eight spellings that climb out of the package. It gets only its own files. The loader answers `200` to no other address. A path of 8,192 characters is looked up, and longer ones are not. Seven storage keys that look like paths or statements are plain names: no file with such a name appears anywhere in the data of the app, and the entry of another app stays. |
| S05 | In a Portal with the network open, Fetch, XHR, `sendBeacon`, WebSocket and EventSource do not reach a port of the device. Each has a port of its own. Of eleven other ways, images, scripts, styles, prefetch, `preconnect` and WebRTC do, and the other three do not. |
| S06 | Of 26 features of the device, each asked for right after a tap, a page gets MIDI, motion, orientation, acceleration, the wake lock and writing to the clipboard. `vibrate` answers `true`, though the app may not vibrate. It learns no name of a camera, and the rest is refused or not there. |
| S07 | A provider throws, its answer fails, and a listener of the host throws, each with a private text. The page gets the fixed text of the kernel and goes on. The log of the device has only the failure of the listener. |

Limits:

- The debugging socket of a release build on a device for users is looked at in T59. The emulator runs a test image.
- One text at a time. Many of them, and the longest ones, are in [T54](#what-a-mini-app-can-cost-its-host).
- S05 counts connections. The other side never answers. Names that a page only looks up (`dns-prefetch`) were not tried.
- S06 does not show what a host app with a permission for the camera, the microphone or the location would let through.
- Whether a password manager offers the logins of the host app to a form in a Portal was not tried. The library leaves Android's autofill on.

## T54 open Portals

```kotlin
OpenPortals.limit = 5            // for all mini apps of the process together; 3 if the host says nothing
PortalWeb.warmUp(context)        // optional: the first Portal opens a little sooner
```

An open Portal costs about 25 MB with a small page, also while nobody sees it. So the library ends hidden ones as
`EVICTED` ([ADR 0060](../../docs/adr/0060-end-hidden-portals-first-and-keep-three.md)):

- **More than the number are open.** Opening one more ends the one that has been hidden longest, whichever mini app it has. A visible Portal never ends for
  another, and opening never fails for the number.
- **The system is short of memory** and says so with `RUNNING_LOW`, `RUNNING_CRITICAL`, `MODERATE` or `COMPLETE`. Then every hidden one ends, but if none is
  visible, the one that was seen last stays. Android 14 to 17 send none of the four. There the system can take the process of a hidden page before
  that of the host app, and its Portals end as `RENDERER_GONE`.

A mini app hears `paused` when it is hidden, and so has time to store what it needs. If it does not know by then, it hears
that right before the end, which waits for it, but for a second at most. The host hears of the end later, never while it opens or hides a Portal.

What the host has to do:

- **Say what is hidden**, with `notifyLifecycle`. Without that nothing counts as hidden, so nothing ends and the memory only grows.
- **Choose a larger number for a screen with more than three Portals.** When the user leaves the app for a moment, the host hides them all, and then only
  three stay.
- **Open the app again when the user goes back to it.** It starts from its first page and finds what it has stored.

What is prepared and not opened does not count.

### T54 criteria

| Case | Required evidence |
| --- | --- |
| E01 | The build record, the packaged files and the device, as in G01. |
| E02 | Three Portals of two apps stay. One more ends the one that was hidden first, not the one that was opened first. Hiding one again does not give it a later place, and one that is shown again is not hidden any more. One that the host has closed makes room. Nothing is left of the ended ones, and the others go on. |
| E03 | Five visible Portals stay. Each that is hidden then ends, until three are open. |
| E04 | A document hears once that it is hidden: when it is hidden, or right before the end if it initialized only after that or is hidden and ended at once. One that has not initialized hears nothing, and ends like one whose first document has not begun. The host never hears of an end inside its own call. |
| E05 | One that is hidden and shown again before its end stays. One whose runtime is busy ends after a second. |
| E06 | The number is at least one, and only the UI thread can set it. Five hidden ones stay with five, and three of them end at once with two. |
| E07 | The system sends six warnings. In front, `RUNNING_LOW` and `RUNNING_CRITICAL` end every hidden Portal and `RUNNING_MODERATE` none. After the user has left the app, `UI_HIDDEN` and `BACKGROUND` end none, and `MODERATE` and `COMPLETE` all but the one that was seen last. |
| E08 | The process of a page that is seen has the score 1 at most, next to the 0 of the host app in front. That of a hidden page has at least 900, so it goes before the host app. |
| E09 | The empty view of `warmUp` leaves no process and no Portal within ten seconds, also when it is asked for three times, and the next Portal opens as usual. |

Limits: `am send-trim-memory` makes the system send the warnings, because this Android sends none of the four by itself. That
the system takes the process of a hidden page first was read from its score and not provoked.

## T54 limits

A mini app needs no grant to send texts. So the library limits what it can send and leave waiting, with the same
numbers on every platform ([SPEC §4.8.1](../../SPEC.md#481-limits),
[ADR 0061](../../docs/adr/0061-limit-what-a-mini-app-can-send-and-leave-waiting.md)). The client refuses what is beyond them with an error, and
[the shared bundles](../../native-runtime/README.md#limits) read no text that is too large. A page can go around its client. This is what the host does then:

- **Texts.** A text has up to 4,194,304 UTF-16 code units. The packaged script of the page hands nothing longer to WebView, and the channel drops a
  longer one before anything copies it. One text at a time goes to the engine, and in pieces, because its script can be several times as long.
- **Pace.** WebView puts a text into the memory of the host app and into the queue of its UI thread before the library can look at it. So the
  packaged script of the page sends two batches of texts at most before the host tells it that the kernel has read one of them, and the other texts wait
  in the page. A batch ends with its 64th text, or earlier with the one by which it has 1,048,576 units. A text that finds no room counts as read one second later.
  Before this, 50,000 small texts kept the UI thread busy for 1.4 seconds. Now it is free again after 25 ms at most.
- **Room.** For each Portal the runtime holds up to 1,100 texts with 9,437,184 units together: guest texts that the kernel has not read, calls that
  wait, and the kernel's own answers until WebView has them. It drops a guest text that finds no room, without an answer. When a document ends,
  all that was held for it goes at once. An answer takes the room of its request, and can be a few hundred units longer than that. So a Portal can hold that
  much more.
- **Places.** Six provider calls of a Portal run at a time, and six `http.request` besides them, each group with 4,194,304 units of guest
  texts, which is half of what SPEC allows. The others wait in their order. A call keeps its place until its provider has ended and WebView has the answer, also if its document
  ends before that. A request to a service ends with its worker, so a reset of the session frees no place by itself. An `http.request` that is too long for the place that is left lets
  shorter ones behind it go first, as SPEC asks for. So it can wait for as long as its own mini app keeps sending those.
  Requests that have more than 65,536 octets of cookies go one after another for each app. Few services accept so many.

The length and the pace of texts hold for the main document. Its page code cannot get around the packaged script, but
[a frame can](#what-a-mini-app-can-cost-its-host).

One call takes as long as it did without the limits, about 0.8 ms on the emulator, and so do twelve answers of 512 KiB at once, 0.17 seconds. Hundreds of calls at once
take longer, because six run at a time and nothing is prepared for the engine while it reads: 900 took 0.67 seconds instead of 0.44.

A15 and P13 have the evidence.

### What a mini app can cost its host

Android gives each app a Java heap of a fixed size, and ends an app that needs more. So the library keeps what mini apps send outside of it
([ADR 0063](../../docs/adr/0063-keep-what-mini-apps-send-out-of-the-java-heap.md)). A host app has to do nothing for that, but should know what is left:

- **In use in the heap,** with what the app itself has: up to 13 MB for a mini app that does all that it can, and up to 21 MB for three at a time, also while
  services answer them with headers full of cookies.
- **Outside of it:** up to 80 MB for one and 230 MB for three. This memory has no fixed limit for an app.
- **In the process of the kernels,** which is not the host app's own: up to 0.7 GB while one mini app sends the longest texts without pause, and 1 GB for three. Most of
  that is free already, as the engine collects late where there is room. Where there is not, the system can end that process, and with it
  [every Portal](#t46-lost-processes-and-hidden-portals).
- **Files and images that a page asks for and does not read:** about 2 MB of memory outside of the heap for each. WebView has no way to limit that.
- **Cookies** lie in the heap too: up to 12 MB for an app with 1,000 of the longest, and 8 MB more while a request sends all of them. A response can bring
  many more, or other things in its header. What the library makes of those is free again at once. So that it is also collected soon, the
  responses of all mini apps take turns, each time with a thousand cookies.
- **Free memory that is not collected yet** can fill the rest of the heap for a moment while mini apps do all that they can. Whoever needs memory then waits for
  the collector, and nothing fails.
- **A service** that the host has approved can send a chunked response with an endless line before a part of it. OkHttp keeps that line in the heap until the
  request is over, after two minutes at most. So approve only services that you trust with this.

All of it but the cookies is free again once the Portals have closed. What an app stores in its own providers is the host's own matter.

**Not limited yet: what a hostile page sends from a frame.** WebView gives the channel to every document of the app's origin, also in a frame. A page
can reach into the window of its frame before the packaged script runs there, and take the channel. The host drops all that comes from a frame
(G07), but only after WebView has put it into the heap and into the queue of the UI thread. So a page that is made for this can fill the heap with one huge text
or keep the UI thread busy with many. No script in a page can prevent that. Since version 1.16, androidx.webkit can keep the channel in a script world
that no page code reaches, if the WebView has the feature `JS_INJECTION_IN_FRAME_AND_WORLD`. The library does not use it yet.

**Not limited: what WebView itself takes from a page.** Its browser part runs in the process of the host app and makes strings in the heap of what a page gives
it: each message for the console, each uncaught error, the text of a `prompt`, the address and the header fields of each request for a file of the package, and
the text of a field that has the focus. 48 MB of such text took 48 MB of the heap, and a page that changed its title 50,000 times kept the UI thread busy for 0.9
seconds. No interface of WebView limits that, and no script of the library can, because each frame has a console of its own. So a page that is made for it can fill the
heap of any app with a WebView. The limits here are for mini apps that send too much by mistake, and for all that goes through the bridge.

`PortalWeb.warmUp(context)` and an early `MoonpoolHostEngine.connect` let the first mini app start sooner. Call both while the user still looks at something
else. Neither is needed, and neither opens anything.

| Case | Required evidence |
| --- | --- |
| E10 | The longest text in each direction, with letters that have one to four octets in UTF-8 or six characters in JSON, arrives whole. All that is made of one in the heap has room there, also if nothing of it were collected. |
| E11 | One, two and three hostile mini apps do all that they can for three seconds: the longest requests, one that runs and others that wait, the longest answers and the largest stored values. Others let 575 shorter requests wait, or 290 with an address of 4,000 parts and 1,700 header fields, or read 180 of the longest cookies while each response brings as many new ones, attributes, fields or codings as a header has room for, or send texts with 1.4 million empty objects. No call fails, the heap and the process of the kernels have room, the UI thread is free, and an ordinary mini app goes on. |
| E12 | A page sends 50,000 tiny texts, 20,000 of 16,400 letters or 200 of a million without pause. The UI thread stays free and an ordinary mini app goes on. 32 long texts that are sent while the UI thread is busy take no more of the heap than a few. |
| E13 | 16 files of 4 MiB that a page asks for and does not read cost about 2 MB each, until the Portal closes. |
| E14 | After the Portals of E11 have closed only the requests that still run keep what they send. Once those have ended, nothing but the cookies of the mini apps is left in memory. |
| E15 | With both calls before, the first mini app of a process opens and answers sooner. Five starts each. |

Limits: one device with 192 MB of heap. The numbers of other devices differ, and T59 has to look at the smallest that is supported.

## Build, collect and verify

Run from the workspace root with Node 22.19.0 and pnpm 11.1.3. The build uses
the Android Studio JBR and the Android SDK found by the Gradle wrapper.

```sh
python3 native/android/build.py               # offline; --online resolves new dependencies
node --test native/android/host-adapter.test.mjs
python3 native/android/run_t36.py --run first --install
python3 native/android/run_t36.py --run repeat
python3 native/android/verify_t36.py
python3 native/android/build_t38.py           # offline; --online resolves new dependencies
python3 native/android/run_t38.py --run first --install
python3 native/android/run_t38.py --run repeat
python3 native/android/run_t38_stores.py --run first   # clears the app's data, so after run_t38.py
python3 native/android/run_t38_stores.py --run repeat
python3 native/android/verify_t38.py
node --test native/android/guest-adapter.test.mjs
python3 native/android/build_t40.py           # offline; --online resolves new dependencies
python3 native/android/run_t40.py --run first      # installs the debug build
python3 native/android/run_t40.py --run repeat     # installs the release build
python3 native/android/verify_t40.py
python3 native/android/run_t42.py --run first  # the app of build_t40.py
python3 native/android/run_t42.py --run repeat
python3 native/android/verify_t42.py
python3 native/android/check_calls.py         # how texts reach the engine; no device
python3 native/android/check_cookies.py       # the cookie jar alone; no device
python3 native/android/run_t42_services.py --run first  # the app of build_t40.py
python3 native/android/run_t42_services.py --run repeat
python3 native/android/verify_t42_services.py
python3 native/android/run_t44.py --run first  # the app of build_t40.py
python3 native/android/run_t44.py --run repeat
python3 native/android/verify_t44.py
python3 native/android/run_t46.py --run first  # the app of build_t40.py
python3 native/android/run_t46.py --run repeat
python3 native/android/verify_t46.py
python3 native/android/run_t54.py --run first  # the app of build_t40.py
python3 native/android/run_t54.py --run repeat
python3 native/android/verify_t54.py
python3 native/android/check_limits.py        # what a Portal holds and how many calls run; no device
python3 native/android/run_t54_load.py --run first  # the app of build_t40.py; clears its data each time
python3 native/android/run_t54_load.py --run repeat
python3 native/android/verify_t54_load.py
python3 native/android/check_sessions.py      # cookie files, bodies and what a waiting call keeps; no device
python3 native/android/run_t49.py --run first  # the app of build_t40.py; clears its data each time
python3 native/android/run_t49.py --run repeat
python3 native/android/verify_t49.py
python3 native/android/run_t51.py --run first  # the app of build_t40.py; clears its data each time
python3 native/android/run_t51.py --run repeat
python3 native/android/verify_t51.py
```

`build.py` rebuilds the native bundles, assembles and lints both modules and
checks that the APK's packaged scripts equal their sources. `run_t36.py` needs
an ignored `local-results/android-ownership.json` that names an emulator this
task booted; it refuses any other device. Verifying the retained
`results/android-*.json` needs no device. `run_t38.py` uses the same record;
its first run clears only the loader app's data, and its repeat run keeps it.
`run_t38_stores.py` runs the four processes of L27 with cleared data each time, and stops the
app as the system would. Verifying `results/loader-*.json` and `results/stores-*.json` also
needs no device. `run_t38.py` starts the
part 3 fixture itself; `build_t38.py` creates its certificates in the ignored
`local-results/t38-tls`, valid for 30 days, so a build and its runs must use
the same ones. `run_t40.py` also uses the record, and its first run clears only
the bridge app's data. Verifying `results/bridge-*.json` needs no device. T42
uses the same app, build record and device; `run_t42.py` exports
`results/providers-*.json` and `run_t42_services.py` `results/services-*.json`. So does T44, with
`run_t44.py` and `results/navigation-*.json`, T46, with `run_t46.py` and `results/processes-*.json`, T49, with `run_t49.py` and
`results/durability-*.json`, T51, with `run_t51.py` and `results/security-*.json`, and T54, with `run_t54.py` and
`results/pool-*.json` and with `run_t54_load.py` and `results/load-*.json`.
Since T51 the first run of each of them uses the debug build and the repeat run a release build of the same sources, minified by R8 and
signed with the debug key. `bridge-app/names-for-tests.pro` keeps the names that the scenarios look up. The collectors
read the files of the app as root, which only a test image allows.
`run_t42_services.py`, `run_t49.py` and `run_t54_load.py` start the service of `t42_fixture.py` themselves. `check_calls.py`, `check_cookies.py`,
`check_limits.py` and `check_sessions.py` need the Kotlin compiler of Android Studio and a JDK.

Results: [T36 verification](../../docs/android-host-runtime-verification.md),
[T38 part 1](../../docs/android-loader-verification.md),
[T38 part 2](../../docs/android-store-gate-verification.md),
[T38 part 3](../../docs/android-image-routes-verification.md),
[first registrations](../../docs/android-first-registration-verification.md),
[T40](../../docs/android-guest-bridge-verification.md),
[T42 providers](../../docs/android-provider-verification.md),
[T42 services](../../docs/android-service-verification.md),
[T44](../../docs/android-navigation-verification.md),
[T46](../../docs/android-process-loss-verification.md),
[T49](../../docs/android-storage-verification.md),
[T51](../../docs/android-security-verification.md),
[T54](../../docs/android-capacity-verification.md).
Design: [ADR 0035](../../docs/adr/0035-run-the-android-host-runtime-through-a-hash-checked-adapter.md),
[ADR 0037](../../docs/adr/0037-serve-android-packages-through-an-exact-origin-asset-loader.md),
[ADR 0038](../../docs/adr/0038-gate-android-guest-stores-on-a-recorded-rule-and-a-fresh-cookie-check.md),
[ADR 0039](../../docs/adr/0039-fetch-registered-android-images-through-a-checked-native-client.md),
[ADR 0043](../../docs/adr/0043-bind-the-android-guest-channel-to-one-documents-reply-object.md),
[ADR 0045](../../docs/adr/0045-start-android-providers-from-the-kernels-calls.md),
[ADR 0046](../../docs/adr/0046-send-a-mini-apps-requests-from-a-session-of-its-own.md),
[ADR 0048](../../docs/adr/0048-complete-an-android-store-in-a-later-process.md),
[ADR 0049](../../docs/adr/0049-end-an-android-portal-that-tries-to-leave.md),
[ADR 0051](../../docs/adr/0051-end-the-android-portals-of-a-lost-process.md),
[ADR 0053](../../docs/adr/0053-keep-what-a-mini-app-was-told-is-stored.md),
[ADR 0054](../../docs/adr/0054-keep-one-accounts-data-from-the-next.md),
[ADR 0055](../../docs/adr/0055-erase-an-android-store-after-its-last-page.md),
[ADR 0057](../../docs/adr/0057-read-deeply-nested-texts-without-the-engines-parser.md),
[ADR 0060](../../docs/adr/0060-end-hidden-portals-first-and-keep-three.md),
[ADR 0061](../../docs/adr/0061-limit-what-a-mini-app-can-send-and-leave-waiting.md),
[ADR 0062](../../docs/adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md),
[ADR 0063](../../docs/adr/0063-keep-what-mini-apps-send-out-of-the-java-heap.md),
[ADR 0064](../../docs/adr/0064-look-at-large-values-without-copying-them.md).
