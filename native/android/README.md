# Android reference host runtime

T36 boots the shared T35 host bundle in the Portal's private Android runtime.
This is reference PoC code for the M2 milestone, not a published SDK. The
`host-runtime` library owns one app-wide `JavaScriptSandbox` connection and one
`JavaScriptIsolate` per Portal runtime (ADR 0025). The `reference-app` module
drives the T36 scenarios and writes a report for the verifier.

T38 adds the guest WebView side in two more modules: the `portal-web` library
binds each registered app to its origin and WebView Profile and serves its
package from APK assets, and the `loader-app` module drives the T38 scenarios.
T40 adds the authenticated guest transport and T42 the providers.

## T36 criteria

The criteria below were written before the implementation. The verifier checks
the retained reports against them and against the shared vectors.

| Case | Required evidence |
| --- | --- |
| A01 | The APK packages the exact `native-runtime/dist/host/host.js` built by `pnpm run build:native`. The library refuses an asset whose SHA-256 differs from the compiled hash. Debug build and lint pass. |
| A02 | `JavaScriptSandbox.isSupported()` is checked first. `JS_FEATURE_PROMISE_RETURN` and `JS_FEATURE_MESSAGE_PORTS` are required; other features are recorded. An unsupported runtime fails closed with no fallback realm. |
| A03 | One live engine per process. A second connection request while one is live is refused without creating another sandbox connection. |
| A04 | Before the adapter installs anything, the isolate's own globals are recorded: `queueMicrotask`, timers, `console`, `TextEncoder`, `structuredClone`, `window` and `document`. |
| A05 | The adapter and host bundle evaluate in the private isolate. The load check reports protocol `0.2`, the endpoint factory, microtask order and one captured host-only diagnostic. No endpoint exists after loading. |
| A06 | Before configuration, native delivery of guest text is refused without evaluating anything in the isolate, and no host text leaves the runtime. |
| A07 | Configuration with an invalid document generation fails and retires the runtime. Later deliveries are dropped. |
| A08 | For the same input text, the configured runtime emits exactly the vector outputs that Node VM produces from the same adapter and bundle, in order. A wrong-generation frame emits nothing. |
| A09 | Two live runtimes keep separate app ids and outputs. Retiring A leaves B able to answer. B's host name carries an astral character and an unpaired surrogate through the inbound literal and back out through the port. |
| A10 | Retirement is terminal: deliveries are dropped, host text arriving after retirement is dropped, the message port and isolate are closed and the runtime executor terminates. A runtime retired from inside a host-text callback delivers no later text, and a closed isolate refuses evaluation. |
| A11 | Five sequential create, configure, handshake and retire cycles each start from fresh state, so request id 1 is accepted every time. |
| A12 | Every listener callback runs on its own runtime's executor thread, never the main thread. Closing the engine retires live runtimes before the sandbox closes, then refuses new runtimes, and a new engine can connect afterwards. |

Limits: these are reference-app observations on one emulator configuration.
They do not establish guest transport security (T40), native providers (T42),
navigation containment (T44), sandbox-process loss handling (T46) or resource
limits (T53). Intentional crash controls are excluded. The refusals for a
tampered packaged script and for a missing required feature are implemented
but not exercised: neither can be produced on this device without a separate
build or another WebView.

## Outbound channel and primitives

Host text leaves the isolate through one named message channel
(`JS_FEATURE_MESSAGE_PORTS`, JavaScriptEngine 1.1.0). Kotlin creates the channel
before configuration, and the adapter looks up its end during `configure`. The
engine documents ordered, reliable delivery once the channel exists, so no timer
or polling is involved. Port strings must be valid Unicode, so each host text
travels as an escaped JSON string value with only ASCII characters.

Kotlin delivers guest text by evaluating `receive` with an ASCII-only
JavaScript string literal. Every other UTF-16 code unit is escaped, so building
the source cannot change the code units, including an unpaired surrogate.

The host kernel calls `queueMicrotask` to report provider failures on the host.
The adapter always installs its own `queueMicrotask`. It runs callbacks as
Promise jobs and counts thrown errors in a host-only diagnostic counter. Error
messages are not kept, because a provider error could contain private data.

## T38 local loader, part 1

`PortalWeb.open` runs these steps in order on a fresh WebView, and only the
last one loads guest content, so any refusal leaves the WebView empty:

1. Check the registered id and package root, and derive
   `https://mp-<key>.invalid` and the Profile `moonpool-v1-<key>` (SPEC §8).
2. Read `moonpool.json` from the registered asset directory as strict UTF-8
   JSON. Its `id` must equal the registered id; its `entry` passes SPEC §7.
3. Bind the id to its Profile in trusted registration data (SPEC §8.2). A first
   registration records the binding durably before it creates the Profile;
   later opens must find the same record, owner and Profile.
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
frame-src <origin>; worker-src 'none'; object-src 'none'; connect-src <origin>; form-action <origin>
```

`object-src 'none'` closes the other way to show a `data:` or `blob:` document:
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
| L04 | A Profile with no binding, a binding with no Profile, a different stored binding, or a Profile owned by another id (with or without a matching record) is refused, leaving the record and the Profile unchanged. No `MULTI_PROFILE` and a failed durable write create nothing. An invalid id or package root, or a missing, invalid or foreign manifest, is refused before binding. A and B are created in the first run and verified in the repeat, each in its own Profile. |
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
- Before loading, the host checks only `manifestVersion`, `id` and `entry`.
  Names, versions and permission scopes are validated by the kernel, which T42
  must run before the guest loads.
- The policy leaves other subresources, such as remote images and scripts, to
  the WebView. SPEC §8.6 names only the five connection APIs and forms.
- An entry outside the media type table opens the Portal, but its document
  fails with 415, so no guest code runs. The native reader also refuses JSON
  nested deeper than 512 levels, which `JSON.parse` would accept.
- In the part 1 and 2 stages a test sink answers every request the loader
  leaves to the network, so they observe no network behavior. L08 and L10 rest
  on the interception record and the policy reports of WebView 145.
- If the process dies after a binding is recorded but before its Profile
  exists, the app is refused as `STORE_MISSING`; nothing repairs it
  automatically. The same happens if backup restores the registration
  preferences without the Profiles, so a host must exclude them from backup.

## T38 store gate, part 2

Part 2 puts the store gate between binding and loading. `PortalWeb.open` now
runs these steps after step 3 above, still on the UI thread and without
returning to it before the load:

3a. **Eligibility (SPEC §8.4).** The binding record must carry the loader's
    store rule `worker-src-none/1`. Only a first registration writes it, before
    the Profile exists, so every document the loader has given the store
    carried `worker-src 'none'`, and no service worker for the app's origin
    can have been registered through it. That holds while host code never
    loads the Profile outside `PortalWeb` and client subclasses keep the
    loader's answers. A record without the rule is refused as
    `STORE_INELIGIBLE`. Android cannot list a Profile's service workers, and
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
| L12 | Every created binding records `worker-src-none/1`. A record without it, with its Profile present, is refused as `STORE_INELIGIBLE` and left unchanged. A legacy Profile seeded without the policy keeps a service worker that controls and serves its cached page while every native answer is a 404 and the worker's own loads are blocked; at most the cold navigation reaches the client. The gate refuses that store with no request and no document, in both runs. |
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
  `INVALID_IMAGE_REGISTRATION`, and a path the package already has as a file or
  directory with `IMAGE_ROUTE_CONFLICT`.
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
  in the same Portal and in other apps' Portals. Nothing caps this yet; T53
  decides resource limits. A mini app should load its own files first.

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
| L19 | Each malformed registration is refused as `INVALID_IMAGE_REGISTRATION` and each path the package has as `IMAGE_ROUTE_CONFLICT`, before binding: no record, no Profile, no document. |
| L20 | Read directly from the loader, every case gives its expected bytes or failure, and the receipts are exactly the approved requests in order. A redirect to another path, host, port, scheme, encoded spelling or user info, or with a `Location` over 8 KiB, sends nothing, also as a second hop. Redirects to registered targets load for 301, 302, 303, 307 and 308. A loop stops after five requests. A `503` that asks for an immediate retry and a `408` are not retried. Another status, a wrong or missing type and a declared oversize give a 502; an undeclared oversize and a cut-off body break off while being read. An image loads again after the server has closed its idle connections. A server that stays silent fails after 10 seconds; a body that trickles and a chain of slow redirects each fail 30 seconds after the image was requested. |
| L21 | Every image request carries only the client's fixed headers with its own values: no cookie, credential, referrer or guest header, even after a redirect that set a cookie and after a `401`. A server that asks for a client certificate gets none, and one that prefers HTTP/2 is answered in HTTP/1.1. The SOCKS proxy is never contacted: an image with no other way fails, and one that may connect directly loads. Control requests show that the host's cookie, credentials and certificate were live: `HttpsURLConnection` sends all three, and a plain Java socket gives the proxy the password. Afterwards the default store holds only the host's cookie. |
| L22 | In a page, the same cases load or fail as in L20 with the same receipts, at the local URL. App B's identical path reaches B's own target. An unregistered path, another spelling of a registered one, and A's paths in B are package 404s with no receipt, and `POST` and `HEAD` are 405. |
| L23 | HTML delivered as `image/png` loads neither as an image nor as script, and runs nothing in a frame, while the same bytes run as package files. Every image response carries the loader's policy and `nosniff`, and none of the upstream headers. |
| L24 | While the server holds one image, the page reads a package file at once. The same read during twelve held images is recorded without a limit, because it depends on the device: for the loader, for a client that defers each download to the body, and for a second Portal of another app. Closing a Portal, or a store refusal that retires it, ends a request that waits for headers and one that waits for its body, and its loader then sends nothing. |
| L25 | A store that holds only a cookie WebView reports as partitioned, set by an HTTPS page while the policy was briefly switched to allow and back, is refused as `COOKIES_PRESENT` in the same process and in a new one. |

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
python3 native/android/verify_t38.py
```

`build.py` rebuilds the native bundles, assembles and lints both modules and
checks that the APK's packaged scripts equal their sources. `run_t36.py` needs
an ignored `local-results/android-ownership.json` that names an emulator this
task booted; it refuses any other device. Verifying the retained
`results/android-*.json` needs no device. `run_t38.py` uses the same record;
its first run clears only the loader app's data, and its repeat run keeps it.
Verifying `results/loader-*.json` also needs no device. `run_t38.py` starts the
part 3 fixture itself; `build_t38.py` creates its certificates in the ignored
`local-results/t38-tls`, valid for 30 days, so a build and its runs must use
the same ones.

Results: [T36 verification](../../docs/android-host-runtime-verification.md),
[T38 part 1](../../docs/android-loader-verification.md),
[T38 part 2](../../docs/android-store-gate-verification.md),
[T38 part 3](../../docs/android-image-routes-verification.md).
Design: [ADR 0035](../../docs/adr/0035-run-the-android-host-runtime-through-a-hash-checked-adapter.md),
[ADR 0037](../../docs/adr/0037-serve-android-packages-through-an-exact-origin-asset-loader.md),
[ADR 0038](../../docs/adr/0038-gate-android-guest-stores-on-a-recorded-rule-and-a-fresh-cookie-check.md),
[ADR 0039](../../docs/adr/0039-fetch-registered-android-images-through-a-checked-native-client.md).
