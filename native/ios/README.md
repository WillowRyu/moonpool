# iOS reference host

T37 boots the shared T35 host bundle in the Portal's private iOS runtime, the
counterpart of the [Android reference runtime](../android/README.md). This is
reference PoC code for the M2 milestone, not a published SDK. The
`MoonpoolHostRuntime` Swift package gives each Portal runtime its own
`JSVirtualMachine`, `JSContext` and serial dispatch queue (ADR 0025). The
reference app drives the T37 scenarios and writes a report for the verifier.

T39 adds the [`MoonpoolPortalWeb` library](PortalWeb/) with its own reference
app, described [below](#t39-local-loader-part-1). T41 connects the two: the
[`MoonpoolGuestBridge` library](GuestBridge/) gives each admitted guest document
an authenticated channel to its Portal's private runtime, and the
[bridge app](BridgeApp/) drives the [T41 scenarios](#t41-guest-bridge). T43 lets
the host app implement the [providers](#t43-providers), and the bridge app has
sample ones. The [`MoonpoolNativeHTTP` library](NativeHTTP/) sends the requests of a
mini app to its [services](#t43-services). T45 keeps a mini app
[inside its package](#t45-navigation-and-closing) and lets it ask to be closed.

## T37 criteria

The criteria below were written before the implementation. They follow the
Android criteria A01–A14; differences come from JavaScriptCore and Swift. T41
changed the runtime from one document to a sequence of them, as T40 did on
Android: I05 to I07 were reworded and I13 and I14 added. The verifier checks the
retained reports against them and against the vectors shared with T36.

| Case | Required evidence |
| --- | --- |
| I01 | The app packages the exact `native-runtime/dist/host/host.js` built by `pnpm run build:native`. The library reads its scripts only from the app's own signed bundle and refuses a script whose SHA-256 differs from the compiled digest. The library and the app build in the Swift 6 language mode with no warnings. |
| I02 | JavaScriptCore ships with iOS, so there is no engine feature negotiation. The load check requires what the adapter relies on: Promise jobs that finish before the evaluating call returns, and `String.prototype.isWellFormed`. A runtime without them fails closed with no fallback realm. |
| I03 | One live engine per process. A second connection while one is live is refused. |
| I04 | Before the adapter installs anything, the context's own globals are recorded under the same names as A04. |
| I05 | The adapter and host bundle evaluate in the runtime's private context, on its own virtual machine. The load check reports protocol `0.2`, the endpoint factory, the well-formed text check, microtask order and one captured host-only diagnostic, all settled when the call returns. No document is admitted after loading. |
| I06 | Before configuration no document can be admitted, native delivery of guest text is refused without evaluating anything, and no host text leaves the runtime. |
| I07 | A configuration that the kernel refuses fails before any document is admitted and retires the runtime. Later deliveries are dropped. |
| I08 | For the same input text, the configured runtime emits exactly the vector outputs that Node VM produces from the same adapter and bundle, in order. A wrong-generation frame emits nothing. |
| I09 | Two live runtimes keep separate app ids and outputs. Retiring A leaves B able to answer. B's host name carries an astral character and an unpaired surrogate into the runtime and back out. |
| I10 | Retirement is terminal: deliveries are dropped, the runtime's work stream ends, and its context and virtual machine are released. A runtime retired from inside a host-text callback delivers no later text, and the deliveries still queued behind it are dropped without evaluation. |
| I11 | Five sequential create, configure, handshake and retire cycles each start from fresh state, so request id 1 is accepted every time. Each retired runtime object is released. |
| I12 | Every listener callback runs on its own runtime's serial queue, never the main thread. Closing the engine retires live runtimes before the engine gives up its process slot, then refuses new runtimes, and a new engine can connect afterwards. |
| I13 | The runtime numbers its documents itself: `"1"`, then `"2"`. Admitting the second drops the first one's text that has not been evaluated yet, including text queued before the admission. The second starts uninitialized with request id 1 free and gives exactly its vector outputs. If a document is replaced while one of its texts is evaluated, the answer does not reach the listener. |
| I14 | The environment can change only after configuration. A change that the kernel refuses retires the runtime, also when no document is there to hear of it. |
| I15 | As A15: for its document a runtime holds 1,100 texts and 9,437,184 code units, and drops every text beyond (SPEC §4.8.1). An answer takes the room of its text until the page has fetched it. The next document starts with nothing held. A text of 4,194,304 units is answered, and one of a unit more is dropped. |
| I16 | One request to close at a time leaves the host, because its reason can be as long as a text. The next one waits until the host has taken it or its document has ended, and the kernel reads nothing else of the document meanwhile. |
| I17 | A call that waits for its place can have its answer before, from a reset of the app's session. If the document ends before the kernel has read that, it counts as one answer that nobody hears. |

Limits: these are reference-app observations on one simulator configuration.
They do not establish guest transport security (T41), providers in a real page (T43),
navigation containment (T45), resource limits (T55) or physical-device
behavior. JavaScriptCore has no public way to stop a running script, so a
script that never returns is outside this task. The refusals for a tampered
packaged script and for a runtime missing a required language feature are
implemented but not exercised on the simulator: neither can be produced
without a separate build or another iOS version. A Node test covers the
adapter's half of the second one.

## Threads, ordering and text

Each `PortalHostRuntime` is a Swift actor whose executor is its own
`DispatchSerialQueue`. The compiler therefore rejects any use of the
`JSContext` outside that queue. Public entry points are synchronous and
`nonisolated`: they check the phase and append work to one `AsyncStream`,
which the actor consumes in order. A separate `Task` per message would not keep
guest messages in order.

JavaScriptCore runs Promise jobs before an evaluating call returns. Host text
therefore reaches the native side during the call that caused it. The runtime
collects it and then hands it to the listener, one text at a time, after the
call returns. No listener code runs inside JavaScript.

Listener callbacks run under the runtime's fence, so `retire()` and the
engine's `close()` wait for a callback already running. A callback may retire
its own runtime. It must not retire another runtime, close the engine or wait
for its own runtime's work, or the runtimes involved stall or deadlock.

Guest text enters as a function argument, never as source code, so no escaping
or string building is involved. Swift strings cannot hold an unpaired
surrogate, and Kotlin strings can. The adapter therefore passes a host text to
Swift only if `isWellFormed()` accepts it. Otherwise it retires the runtime.
Host text is JSON, which escapes unpaired surrogates, so this does not happen
with the shared kernel.

## Differences from Android

- JavaScriptCore is part of iOS, so there is no engine feature negotiation and
  no `UNSUPPORTED` or `MISSING_FEATURE` refusal. The load check covers the
  language features instead.
- Swift cannot catch a trap, so there is no `LISTENER_FAILED` cause. A failing
  callback ends the process instead of retiring its runtime.
- Evaluation is synchronous on the runtime's queue. `lateTextsDropped` counts
  host text that arrives after retirement began. There is no late-completion
  count, and releasing a context cannot fail, so there is no close-failure
  count.
- `connect()` is synchronous and hashes both scripts on the calling thread.
- Runtime ids are unique in the process rather than per engine, so a queue
  label names exactly one runtime.
- Swift strings cannot hold an unpaired surrogate, in either direction. Guest
  text therefore stays an `NSString` from WebKit to the kernel, which keeps every
  code unit. SPEC §4.8 forbids replacement decoding.

## Build, collect and verify T37

Run from the workspace root with Node 22.19.0 and pnpm 11.1.3. The build uses
the selected Xcode toolchain and needs no downloads.

```sh
python3 native/ios/build.py                   # --jobs 2 leaves the machine more room
node --test native/ios/host-adapter.test.mjs
python3 native/ios/run_t37.py --run first
python3 native/ios/run_t37.py --run repeat
python3 native/ios/verify_t37.py
```

`build.py` rebuilds the native bundles and copies `host.js` into the package.
It generates the compiled script digests and builds the package for the iOS
simulator with SwiftPM. It then links the reference app against that library,
signs the app ad hoc and records the hashes of everything it packages. The
package needs that generated code, so run `build.py` before building it any
other way. `run_t37.py` needs an ignored `local-results/ios-ownership.json`
that names the simulator this task booted; it refuses any other device. Its first
run removes the reference app with its data and installs the build. Verifying the
retained `results/ios-*.json` needs no simulator.

## T39 local loader, part 1

T39 follows the three parts of the [Android loader](../android/README.md):
this first part serves the package, part 2 adds the cookie gate of SPEC §8.2.2
and part 3 the registered remote images of SPEC §8.5.

`PortalWeb.open` runs these steps in order. The host gets a Portal only after
the last one, so a refusal leaves nothing behind that could show a guest:

1. Check the registered id and package directory, and derive the origin
   `moonpool://<id>` and the store UUID (SPEC §8, §8.2).
2. Read `moonpool.json` from that directory as strict UTF-8 JSON. Its `id` must
   equal the registered id; its `entry` passes SPEC §7.
3. Start WebKit without a guest, then list the app's identified stores
   (SPEC §8.2.1). Bind the id to its store in trusted registration data: a first
   registration records the binding durably before it creates the store, and
   later openings must find the same record and the store itself. A store of
   another account is removed and made anew ([T50](#t50-storage-and-accounts)).
4. Configure a new WebView with that store and the package's scheme handler and
   read the store back from the view.
5. Pass the [store gate](#t39-store-gate-part-2) of part 2, then load the
   normalized entry.

`PackageLoader` answers every request that WebKit hands to the Portal's scheme
handler, and iOS never sends a `moonpool` request to the network. Only `GET`
and `HEAD` at the exact origin are served. The checks run in this order:

| Check | Answer |
| --- | --- |
| The URL starts with exactly `moonpool://<id>`, followed by its path, query or fragment or by nothing | 403 |
| The method is `GET` or `HEAD` | 405 |
| The path has at most 8,192 bytes, as it is written in the URL | 414 |
| Each path segment decodes once as strict UTF-8, without a separator or control character | 400 |
| Dot segments stay inside the package | 403 |
| The process has a free file descriptor | 503 |
| The path names a regular file and passes no symbolic link | 404 |
| The file's extension is in the media type table | 415 |

Every response carries `X-Content-Type-Options: nosniff` and the same two enforcing
policies as on Android (ADR 0049). WebKit reports what the first one refuses:

```
frame-src <origin>; object-src <origin>; form-action <origin>; report-uri <origin>/.moonpool/navigation,
worker-src 'none'; object-src 'none'; connect-src <origin>
```

### T39 part 1 criteria

IL01–IL11 follow L01–L11 of the Android loader; the others cover what only iOS
has. IL01–IL13 were written before the implementation. An independent review
then led to a stricter IL12, more cases in IL04, IL11 and IL13, and IL14. The
verifier recomputes origins, store UUIDs, policies and file digests from the
sources and checks the retained first and repeat reports.

| Case | Required evidence |
| --- | --- |
| IL01 | The library and the loader app build in the Swift 6 language mode with no warnings. Every fixture file is packaged byte for byte. The installed app is the recorded build on the owned simulator, every stage completed, and the report holds no path of the host computer. |
| IL02 | For each vector id, SPEC §7 validity. The origin is `moonpool://<id>`, which Foundation reads back as that scheme and exact host with no port or user and the path `/`. The store UUID is the one the verifier derives, and distinct ids have distinct UUIDs. Every unusual valid id opens a real Portal whose page reports exactly that origin and can fetch from it. |
| IL03 | The native reading of the manifest vectors shared with T38, and of those where Swift's text handling could differ, gives the spec-derived results that the shared TypeScript parser also gives. The one entry with an unpaired surrogate, which a Swift string cannot hold, is refused as unrepresentable instead of being repaired. |
| IL04 | A store without a record, a record without its store, a different or duplicate record, a store recorded for another id, a record under another loader rule and an unreadable record file are refused, leaving the records and the stores unchanged. A failed durable write creates no store and leaves no record, also when only the records' folder cannot be opened. A store that never appears in WebKit's list is not used, and the next opening tries again. Neither the record file nor the store's folder is excluded from device backups. Two first openings of one app at the same time make one record and one store. An invalid id or package directory, or a missing, linked-outside, non-UTF-8, invalid or foreign manifest, is refused before binding. A and B are created in the first run and verified in the repeat, each in its own identified persistent store, and a second Portal for A gets A's store. |
| IL05 | All direct loader vectors: methods, exact origin (scheme, host, port, user information), strict decoding of the raw URL text, traversal, directories, media types, `HEAD` without a body, the same policy headers on every response, and bodies equal to the packaged files. |
| IL06 | The entry `pages/../index.html` loads as `/index.html` through exactly one main-frame request, answered by the loader, at the exact origin WebKit reports to the page. B loads likewise. |
| IL07 | `fetch` from the page reaches the same loader with the same statuses, media types, headers and bodies. Escapes that Foundation would silently repair are refused. A document that names no encoding is read as UTF-8. |
| IL08 | Every `moonpool` request in either Portal was answered by its own loader, and each one outside the exact origin was refused. `file:` images, frames and fetches from the page load nothing. |
| IL09 | A same-origin frame and a `srcdoc` frame run at the exact origin, and their workers are refused by the inherited policy. `data:`, `blob:`, remote and other-app frames never run, and neither do `data:` and `blob:` documents in `<object>` and `<embed>`. Dedicated and shared workers are refused and no worker script is requested. The same page without the policy header runs all six embedded documents and both workers. |
| IL10 | Remote `fetch`, XHR, `sendBeacon`, `EventSource`, WebSocket and an off-origin form are refused in all seven document paths of L10, and the fixture server receives none of them. It does receive the image control, and it receives all six from every path of the same page without the policy header. A WebSocket to the app's own id is refused. |
| IL11 | A and B each read back only their own stored value, and it survives the process restart between the runs. The same page at A's origin in another store reads nothing. |
| IL12 | A file of the package is served, also when the registered path itself is a link, when the request spells its name in another Unicode normalization and while another thread keeps opening the same file under a second name outside. A path with a symbolic link below the package gets the answer of a missing file wherever the link leads: inside, outside, to a sibling whose name starts with the package's, nowhere, to itself, or out through a directory and back in, whether or not that directory exists. A FIFO, a directory with a file's name and an unreadable file also fail, without blocking. While another thread keeps exchanging a file, or a directory, with a link to one outside, no response carries outside bytes. A directory that replaces the package after registration is never served. A lack of free descriptors gives 503, for an existing and a missing file. |
| IL13 | A stopped scheme task receives no further call, whether the stop comes before the response, after it, between chunks or while the request waits. A request stopped while it waits is released at once, and the others are answered in their order. A `fetch` the page aborts, a Portal the host closes and one the host releases without closing, with more requests than are answered at once, each end the reading of a large file: no later call reaches a task, no descriptor stays open and the handler and WebView are released. Closing and releasing fail running and waiting tasks once, and a request after closing is failed without reading. |
| IL14 | Neither a page nor a package takes from the host what other apps need. A page makes 1,000 requests at once: at most 16 files are open at any time, every request gets the whole file, and another app opens before the last request ends. The main actor keeps running while a manifest that takes long to parse is read. |

Limits:

- `PortalWeb` itself checks only `manifestVersion`, `id`, `entry` and
  `protocolVersion`. A Portal that is opened through the guest bridge gets the other
  rules of SPEC §7 checked by the kernel's manifest parser, also before the guest
  loads ([T43](#t43-providers)).
- The policy leaves other subresources, such as remote images and scripts, to
  the WebView. SPEC §8.6 names only the five connection APIs and forms.
- An entry outside the media type table opens the Portal, but its document
  fails with 415, so no guest code runs.
- If the process ends after a binding is recorded but before its store is there,
  the next opening makes the store (T50). What a device backup restores was not
  measured.
- A package must be installed with real files: nothing behind a symbolic link is
  served.
- SPEC §7 sets no size limit for `moonpool.json`. A very large one no longer
  blocks the main actor, but it is read whole and can exhaust the host's memory.
- WebKit's list of stores is awaited without a time limit.
- The evidence is one iOS 26.4.1 simulator. A simulator shares the file system
  and the kernel of the Mac; a device's were not measured.

### Details that only iOS has

- **URL text.** WebKit parses the page's URLs, but Foundation then repairs what
  it reads: `URL.absoluteString` turns `%zz` into `%25zz`, and the loader would
  answer a request that SPEC §8.3 tells it to refuse. It therefore reads the
  exact bytes with `CFURLGetBytes`.
- **Text units.** Swift compares and splits strings by grapheme cluster, so a
  `/` followed by a combining mark is not found as a separator. The loader and
  the manifest reader work on bytes and code points instead.
- **Links.** The package is a directory, which can hold symbolic links. The
  loader opens that directory once. The kernel then opens each file relative to it
  and, with `O_NOFOLLOW_ANY`, refuses a path with a link in the same call, so
  nothing can change between a check and the opening. Links that stay inside are
  refused too: one can lead out through a directory and back in, and whether that
  works would tell the package if the directory exists.
- **Shared descriptors.** WebKit starts every request of a page at once, however
  many there are, and each needs an open file. All Portals and the host share one
  limit, so a Portal answers 16 requests at a time and the others wait.
- **Store names.** The store UUID is derived from the id instead of drawn at
  random. If the records are lost, the store of a known app is still recognized
  and refused instead of being replaced by a new one.
- **Store listing.** WebKit creates an identified store in its own time, so a
  new one can be missing from the list for a moment. The registry waits up to
  two seconds for it. Listing stores as a process's first WebKit call crashes
  on this iOS version, so an empty WebView that keeps nothing comes first.
- **Ended requests.** WebKit raises an exception for a call to a scheme task it
  has stopped, so the handler checks for a stop directly before each call. It does
  not stop the tasks of a WebView that is released. A Portal therefore ends its
  requests before it lets go of the WebView, also when the host just releases it.
- **Main actor.** WebKit calls the scheme handler on the main thread. Reading and
  parsing happen elsewhere, so a slow or large file does not freeze the host.

## T39 store gate, part 2

Part 2 follows the [Android store gate](../android/README.md#t38-store-gate-part-2).
Between binding and loading, every opening of an app checks the cookies of its
store (SPEC §8.2.2). The openings of one store run one after the other:

| Step | Refused as |
| --- | --- |
| If a Portal of the app is live, the store still denies cookies | `policyLost` |
| Mark WebKit's network process, which gives all the answers | |
| Install cookie deny and read it back | `policyUnverified` |
| Neither WebKit's website data records nor its cookie list name a cookie | `cookiesPresent` |
| The store still denies cookies | `policyUnverified` |
| The marked process still answers | `cookieCheckFailed` |

The first answer that rules the store out ends the check. Without an answer to
all of it after ten seconds, the opening is refused as `cookieCheckFailed`.

Every refusal from the binding on concerns the store, so it also retires the
app's live Portals, whichever `PortalWeb` opened them. All of them become
inactive before the first is cleaned up. A refusal of the id or the package
concerns no store and retires nothing, and neither does a cancelled opening
whose check finds nothing. Nothing imports cookies or deletes single ones. A store is
only ever removed as a whole (T50).

A `Portal` is a view that keeps its WebView to itself. The host shows it, calls
`close()` or releases it, and hears of a retirement through `onRetire`. Each
Portal keeps that closure. One that holds the Portal's owner would keep a Portal
alive that the host lets go of, and its page with it.

The library writes no cookies, so no writer of its own can disturb a check. Host
code must not reach an app's store itself, be it through
`WKWebsiteDataStore(forIdentifier:)`, a Portal's subviews or the WebView that a
subclass of the scheme handler is given. The reference app does so deliberately,
to stand in for a breach.

### T39 part 2 criteria

IL15–IL21 follow L12–L18 of the Android store gate and were written before the
implementation. Independent reviews then extended or corrected them. What IL04
requires of a record under another loader rule is SPEC §8.4's check of a reopened
store. No refused opening may send a request.

| Case | Required evidence |
| --- | --- |
| IL15 | Every admitted opening runs the whole check after its binding and before the page's first request, which waits for the last answer: also with a live Portal on the store, and for a store reopened in a new process. The openings of one app run one after the other, through any `PortalWeb`. One whose check takes long does not hold up the check of another app. One that is cancelled during its check is refused as `cancelled`, loads nothing and retires nothing; one that is cancelled while it waits for its turn asks nothing either. The gate still knows the live Portals after that and after another has closed: a cookie that a cancelled opening finds refuses it and retires them. |
| IL16 | A page's `document.cookie` and Cookie Store API writes store nothing, also after WebKit's network process has died under the live page and the next one has first heard from the gate. The same page stores a cookie in a store without the gate, and in its own once the test makes that accept cookies. The deny is local: the default store still accepts, and a host page in it stores and reads a cookie. No source of the library calls anything that writes a cookie or deletes website data, except the removal of a whole store (T50). |
| IL17 | A cookie for an unrelated domain, written natively into an admitted app's store, refuses the next opening as `cookiesPresent`. So does an `HttpOnly` cookie at the app's own host, which WebKit's data records leave out. A cookie that the records name ends the check without a question to the list. In the repeat run both refuse the app's first opening in the new process. The cookies and the pages' stored markers survive. |
| IL18 | Each unknown result refuses, and retires a Portal that is live. A deny that does not take and a policy that changes during the check give `policyUnverified`. A network process that dies at the question about cookies makes both sources miss one that is in the store, and gives `cookieCheckFailed`. Another app that passes its check in the next process does not hide the change. If the process dies at the question about a live Portal's policy, the result is `policyLost`. Answers that take longer than ten seconds together give `cookieCheckFailed`. The late answer loads nothing, and the app then opens again. |
| IL19 | With A1 and A2 live on one store through two `PortalWeb`s and B1 on another, a cookie in A's store refuses A3 through a third. A2 is not on the screen. A1 and A2 are both inactive before the cleanup of either, and both are empty before the first is reported. Each is reported by its own `PortalWeb` and none by the third. Both WebViews are released. A4, asked for during A3's check, is refused by its own. B1's document keeps running and B opens again. A's marker and the cookie survive. |
| IL20 | With P1 live, a store switched to accepting cookies refuses P2 as `policyLost` and retires P1, without any further question. P3 installs deny again and opens. Each refusal of an existing binding also retires the live Portal: a store without a record, a record without a store, one with another store's identifier, records that cannot be read and one without the loader rule (`storeIneligible`). A manifest of another app refuses it and retires nothing. |
| IL21 | The page fills its Portal on the screen. `close()` ends it at once although the host still holds and shows the Portal: its messages stop and its WebView and scheme handler are released, also while a script runs that never returns. A Portal the host releases ends its page too. If something else still holds the WebView, a blank document replaces the page, whether the Portal was closed, released or retired. The store stays, the app opens again, and an ended Portal is not retired later. |
| IL29 | With records, stores and values that a test controls and the real files of the native sessions (T50): the steps of a change of account, of an erased app and of an erased account. After each step a copy of what is on the disk stands for the state after the end of the process. The next process then opens the app for either account, and never finds data of the other one or data that was to be erased. Every step fails once: if it is the note at the beginning, nothing has changed, and otherwise nothing opens until a repetition has succeeded. Several openings and erasings at once share their work, and each caller hears its own result. |

Limits:

- The gate looks when an app is opened, not in between. A policy that host code
  switches off and on again between two openings goes unnoticed, but a cookie
  stored in the meantime is found.
- A partitioned cookie needs an HTTPS page, so part 3 tests one (IL28).
- A page that calls `window.stop()` all the time also stops the blank document.
  If something else holds the WebView of such a page, it runs until that lets go.
  Therefore nothing may keep a Portal's WebView.
- When the network process dies during an opening, the app's live Portals are
  retired although their store may be in order. The host can open the app again.
  A refusal names what WebKit answered, not why: a death during a question about
  the policy reads as `policyLost` or `policyUnverified`.
- That the time in which the app is suspended does not count towards the ten
  seconds was measured once, outside the reports.
- As in part 1, the evidence is one iOS 26.4.1 simulator. **On an iOS 27.0
  simulator a script that never returns runs on after its Portal has ended**, and
  uses a processor core until the app ends. No public call was found that stops it.
  It is a bug in WebKit. On iOS 27.3 the page ends one second after its Portal
  ([check before T45](../../docs/ios-ended-page-verification.md)).

### What only iOS has in part 2

- **Network process.** WebKit answers every question about cookies from its
  network process. When that process dies, the pending question gets a default
  answer, whatever the store holds: no cookies, or a policy that allows them.
  WebKit ends the process itself if it hangs while a new page needs it. SPEC
  §8.2.2 therefore requires one process for the policy and the answers. The gate
  marks it by denying cookies in a second store, which exists only in that
  process's memory. If this policy is gone at the end of the check, another
  process may have given some of the answers.
- **No answer.** If the process hangs and no new page needs it, WebKit does not
  answer at all. That is what the time limit is for.
- **Two sources.** Each source alone can miss a cookie: the data records leave out
  those of the app's own host, and the first list of a new session or process is
  empty although a cookie is there. A policy call before it prevents that.
  Neither names a cookie that is not there, so one is enough to refuse.
- **Cookies of a page.** `document.cookie` does nothing at a `moonpool` origin.
  The Cookie Store API does store a cookie there unless the store denies it.
- **Ending a page.** No public call ends a page. Stopping its loads or taking its
  view off the screen leaves its scripts running; only releasing the WebView or
  loading another document ends them. That is why a Portal hands out no WebView.

## T39 image routes, part 3

Part 3 follows the [Android image routes](../android/README.md#t38-image-routes-part-3)
(SPEC §8.5). A registration may add remote images. Each has a fixed path on the
app's exact origin, one HTTPS target and the image type it is delivered as:

```swift
MiniAppRegistration(
    id: "com.example.shop", packageRoot: packages.appending(path: "com.example.shop"),
    images: RemoteImageRegistration(
        images: [RemoteImage(path: "images/banner.png", target: "https://cdn.example.com/a/banner", type: "image/png")],
        redirectTargets: ["https://img.example.net/a/banner-v2"]
    )
)
```

The mini app uses `<img src="/images/banner.png">` and never learns the target.

- **Registration.** `PortalWeb.open` checks the images before it binds anything.
  A path uses only unreserved characters, so it has one spelling. A target is an
  `https` URL without user info or fragment, written in its canonical form, and a
  redirect target has no query either, because it is not checked. The type is
  PNG, JPEG, GIF, WebP or AVIF. A malformed entry or a repeated path refuses with
  `invalidImageRegistration`. A path at which the package has something, that
  passes a symbolic link, or at which the manifest expects the entry refuses with
  `imageRouteConflict`.
- **Route.** Only the exact registered path is an image route, and only for
  `GET`. Every other path stays with the package loader, so an image route never
  answers a package miss.
- **Requests.** Before the first request and each redirect, the scheme, host,
  port and exact encoded path must match a registered target of this app; user
  info and a `Location` over 8 KiB are refused. Each request has a `URLSession` of
  its own ([ADR 0042](../../docs/adr/0042-fetch-each-ios-image-hop-in-its-own-urlsession.md))
  with TLS 1.2 or later and without cookies, stored passwords, client certificates,
  a cache, or the `URLProtocol` classes that monitoring libraries add to every new
  session of an app. The guest's query and headers are never forwarded. A server
  must send its whole certificate chain: the system would fetch a missing issuer
  from the URL that the certificate names, so the client forbids that.
- **Delivery.** The upstream status must be 200 and its type the registered one.
  Any other answer becomes a 502 with the loader's own headers, and
  `LoaderResponse.imageFailure` tells the host why. The body is streamed, so an
  image that turns out too large or incomplete breaks off, which the page sees as
  a failed image. Upstream headers, `Set-Cookie` included, are never passed on.
- **Limits.** Five requests, 10 seconds without progress, and 30 seconds and
  10 MiB for the whole image, counted after unpacking. A Portal answers 16 images
  at a time beside its 16 files, so no image server holds up a package file. 1,000
  more images may wait, and a further one fails at once. The 30 seconds start when
  an image gets its place.
- **End.** An image request is cancelled at once when the page stops it, when its
  Portal is closed, retired or released, and when the host drops the answer unread.
  If a host reads an answer in a task of its own and cancels that task, the body
  ends there without an error, so it must not be taken for a whole image.

### T39 part 3 criteria

IL22–IL27 follow L19–L24 of the Android image routes and IL28 follows L25. They
were written before the implementation, and two independent reviews added to them.
`t39_image_fixture.py` runs the servers of `t38_fixture.py` on the Mac, which the
simulator reaches on loopback, and adds the servers and answers that `URLSession`
treats in its own way. For the whole stage the host app holds a cookie, a password
and a client certificate for these servers in the storage that its other sessions
use, and sets two proxies for its process: one asks for a password that the host
only stored, the other is given it with the setting itself.

| Case | Required evidence |
| --- | --- |
| IL22 | Each registration that L19 refuses is refused as `invalidImageRegistration` or `imageRouteConflict` before binding: no record, no store, no scheme handler. So are those that only Swift or Foundation could let pass: a path that equals an ASCII one by Unicode's rules, a target whose host, port, user or escapes Foundation repairs or drops, and a path at which or below which the package has a symbolic link. So is an image in place of an entry that the package lacks. One such entry after a good one is enough. An app with every allowed form of an entry opens, two paths with one target included. |
| IL23 | Read directly from the loader, every case of L20 gives its expected bytes or failure, and the receipts are exactly the approved requests in order. So do the servers and answers that `URLSession` treats in its own way. A server whose certificate nobody issued, is for another host or comes without its issuer gets no request, and neither does one that speaks only TLS 1.1. The host's own sessions can reach each of them, and only for those does the system fetch the missing issuer. A server that drops the connection, asks for an immediate retry, or answers `401` with `Basic`, `NTLM`, `Negotiate` or `Bearer` gets one request; over TLS 1.2, one that ends its connection properly after a drop or `Negotiate` gets a second. A `206`, a `300`, an empty `Location`, one with an empty user, and two media types fail. A target is requested as it was registered, and a redirect without a query without one. A redirect may name a target with dot segments, with its scheme and host in upper case and in 8 KiB, but not with one byte more, another case in the path, another slash, more characters around the host or no port. The fifth request is checked like the first. Unrequested `gzip` is decoded, and breaks off if it unpacks to more than 10 MiB. A body cut short breaks off, or gives a 502 if none of it was delivered. An answer that is refused or too large ends at the server at once. One with 66,000 header fields does not end the app, and its image arrives. The same image twice is asked for twice, also after a permanent redirect. Its path at another origin is a 403, and another method a 405. A server that falls silent, before its response, within a redirect or within the body, fails after 10 seconds; a body that trickles, one in 200,000 chunks and a chain of slow redirects fail after 30. An image that waits for its place gets its own 30 seconds from then on. |
| IL24 | Every image request carries only the client's own headers: no cookie, credential or referrer, even after a redirect that set a cookie and after a `401`, and none of the headers that a page set and the loader received. It has a connection of its own, which closes with it. A server that asks for a client certificate gets none, and a proxy that asks for a password gets none. A server that advertises HTTP/3 at another port gets nothing there. A `URLProtocol` that the host app adds to every new session is not offered any of these requests. Control requests show that each server would have noticed: the host's own sessions send its cookie and stored password, answer with its certificate and the proxy's password, keep an image server's cookie, answer from their cache, offer a request to the added protocol and follow the advice to use HTTP/3. By itself `URLSession` takes neither the stored certificate nor the stored password of a proxy. Afterwards no cookie of an image server is in the app's shared storage, the default store or either guest store, and neither the address nor the bytes of an image are in the app's shared cache or files. |
| IL25 | In a page, the same cases load or fail as in IL23, at the local URL and with the same receipts for each request that reaches the loader. The page does not learn of a redirect. App B's identical path reaches B's own target, and a redirect to a target that only A registered is refused in B. An unregistered path, another spelling of a registered one, and A's paths in B are package 404s with no receipt, and `POST` and `HEAD` are 405. |
| IL26 | HTML delivered as `image/png` loads neither as an image nor as script, and runs nothing in a frame, while the same bytes run as package files. Every image response carries the loader's policy and `nosniff`, and none of the upstream headers. |
| IL27 | Of 40 images that a page requests at once and the server holds for a second, 16 are at the server at a time, all load, and a package file is answered meanwhile. An image is answered beside 16 files that never end. A file, and an image of another Portal, are answered beside 16 images that the server holds, half of them within the body. Waiting images are answered in their order, 1,000 may wait and a further one fails at once, and one that is stopped while it waits is never sent. A `fetch` the page aborts, a Portal the host closes or releases, one that a store refusal retires and a cancelled call each end the request at the server at once, both before its response and within its body, and so does an answer that the host drops unread. No later call reaches a task, and a closed Portal sends nothing. |
| IL28 | A store that holds only a cookie set as partitioned by an HTTPS page, while the test let the store accept cookies, is refused as `cookiesPresent` in the same process and in a new one. The page's server got the cookie back, and its script did not see it. |

Limits:

- **A registered server can harm the host app.** The client ends the image on
  time, but not what `URLSession` does with the bytes it already has, and no
  setting that is safe to use limits that. A host should register only servers it
  trusts that far.
  - The time to read header fields of the same name grows with the square of their
    number, and meanwhile every session of the process waits, the host's own too.
    66,000 fields took 3 seconds, 264,000 (1.3 MB) took 46, and 1,000,000 more than
    100.
  - A Brotli body is unpacked before the client sees it. 405 bytes took 1 GB of
    memory for a moment, 809 bytes 2 GB.
  - 200,000 chunks of one byte keep one processor core busy for more than 90 seconds.
  - A `gzip` body can begin with a name that never ends. While that name comes, the
    header of a GIF, JPEG or PNG is held back, and nothing public shows that it is
    there. So the request ends only after the 10 seconds without progress. 200 MiB of
    a name took 140 MB of memory on iOS 26.4.1. On macOS 27.0.1, 16 MiB took 1 GB.
- What a page asked for stays in the memory of the host app until it reads it. At
  most 32 MiB are there at a time, [since T55](#t55-limits), and about 3,700 plain
  requests may wait.
- A chunked body that is cut between two chunks reaches the page as a complete
  image. `URLSession` does not tell the difference.
- A host can give a proxy to its whole process, with a password. Image requests
  then use that proxy, and it gets that password. No image server does.
- An image server sees the platform's `User-Agent`, which has the name and version
  of the host app and the versions of CFNetwork and Darwin, and the user's
  `Accept-Language`.
- Code in the host app can still change these requests if it replaces more of
  `URLSession` than the list of protocols. The host app is trusted.
- The path conflict is checked when the app is opened. As in part 1, the package
  must not change after that.
- HTTP/2 was measured outside the reports. A server that resets the stream instead
  of answering can get the request nine times on the same connection. One that
  answers `HTTP_1_1_REQUIRED` fails.
- WebKit has no public way to ask whether a cookie is partitioned. IL28 shows how
  it was set, by a page that was not in a frame, and that the gate finds it.
- As in part 1, the evidence is one iOS 26.4.1 simulator.

### What only iOS has in part 3

- **Repeats.** `URLSession` sends a `GET` again when a server drops the
  connection or answers `401` with `Negotiate`, and no setting turns that off.
  Most repeats open a connection and ask again whether to trust the server. The
  client answers that question once. Over TLS 1.2 a server that ends its connection
  properly can get one repeat all the same, because the next connection resumes the
  first without a question. It is the same checked request.
- **Moved servers.** `Alt-Svc` makes a session use an HTTP/3 port that nobody
  registered: at once in a new session with the default configuration, after about
  a second in one that is kept. A new ephemeral session for each request never does.
- **Two loaders.** `URLSession` has a second loader since iOS 18.4, and a response
  with 65,536 header fields ends the app there. The client asks for the older one.
- **Other code in the app.** Monitoring libraries commonly replace the getter of
  `URLSessionConfiguration.ephemeral` to add a `URLProtocol`, which can answer each
  request or send it in its own way, with cookies and redirects. The client empties
  that list. In the test, such a class saw every image request without this, also
  those for redirect targets that the client refuses.
- **Time.** The time limit of a session waits until it has read what came, which
  200,000 small chunks delayed by more than a minute. The client has its own.
- **Interpreted answers.** Foundation guesses a missing media type, unpacks
  `gzip`, `deflate` and Brotli that nobody asked for and repairs a `Location` that
  is no valid URL. The client therefore reads the received header, counts unpacked
  bytes and writes the next URL itself from what it compared. A GIF, JPEG or PNG
  arrives only after its first 512 bytes or its end, so a shorter one that is cut
  gives a 502 instead of breaking off. A redirect arrives only with the end of its
  own body.
- **Text.** Swift takes some different characters for equal, for example the
  Kelvin sign and `K`. Paths are therefore compared byte by byte, and a target
  holds only ASCII.

## Build, collect and verify T39

```sh
pnpm exec vitest run packages/host/test/native-manifest-vectors.test.ts
python3 native/ios/build_t39.py
python3 native/ios/run_t39.py --run first
python3 native/ios/run_t39.py --run repeat
python3 native/ios/verify_t39.py
```

`run_t39.py --run first` removes the loader app with its data and installs the
build, so every binding is new. It uses the same `ios-ownership.json` as T37.
The app reaches two loopback servers of `t39_fixture.py`, which record what the
page with the policy and its control really send. The image servers of part 3 use
a certificate of the test's own authority, so the script adds this authority to
the owned simulator. Never use that simulator for anything else. The authority
is valid for 30 days and stays trusted there: `simctl keychain <UDID> reset` does
not remove it. `xcrun simctl erase <UDID>` does, with everything else on the
simulator. Verifying the retained `results/loader-*.json` needs no simulator.

## T41 guest bridge

```swift
let web = PortalWeb(onRetire: { portal, refusal in show(refusal) })
let portals = BridgedPortals(engine: engine, web: web, storage: nil)  // T43 and T50 have more
do {
    shop = try await portals.open( // The owner calls shop.close() when it is done.
        MiniAppRegistration(id: "com.example.shop", packageRoot: packages.appending(path: "com.example.shop")),
        for: .noAccounts,  // or HostAccount(user.id), see T50
        HostConfiguration(
            hostName: "Shop", hostVersion: "3.2.0", grantedScopes: ["profile"], locale: "ko-KR", colorScheme: .light
        )
    )
    view.addSubview(shop.portal)
} catch {
    show(error)
}
```

A mini app needs no client of its own. Every main document of its package finds
one, exactly as on Android:

```js
const client = await window.moonpool.connect();
const session = await client.initialize();
```

**Opening.** `open` first checks what needs no store: the registration and the
package, whose manifest must target protocol `0.2` (SPEC §5.2). It then starts the
Portal's private runtime and configures it with that manifest. Only after that does
it bind the store, pass the T39 gate, install the bridge and load the entry. So no
guest code runs before its host side is ready. A refusal ends the runtime too.

**Channel.** The bridge registers one `WKScriptMessageHandlerWithReply`
(SPEC §3.1) and two scripts, which WebKit runs at the start of every main document:
the shared client with `guest-adapter.js` in the page, and `guest-relay.js` in a script
world of the library. Only that world has the handler. The adapter gives its texts to the
relay by events of an element that both know, and the relay passes on text and nothing
else. What tells of a tap has a second such world ([ADR 0058](../../docs/adr/0058-keep-the-ios-message-handler-out-of-the-page.md)).
A text leaves at the page's next `await`, or when its code has ended.
The host never evaluates a script to
send something: it would run in whatever document is there by then. But the answer
to a message can only reach the document that sent it. So the document asks:

| The document posts | It is answered with |
| --- | --- |
| a fixed start text, once | its generation and a key |
| the key alone; one such request is always open | the next host texts, as soon as there are any |
| the key followed by one JSON-RPC text | nothing |

Everything else is refused, always with the same word. A refused request for host
text is the local control on which the adapter closes its client (SPEC §4.9).

**Sender.** For each message the bridge checks, in this order and before it looks
at the text (SPEC §9.1): the Portal is active, the WebView is the Portal's, the
origin is exactly the registered one, the frame is the main frame, and the message
is one string. The text must then begin with the key of the admitted document.
What follows it goes to the runtime unread, with that document's generation. Text
that the runtime already has when its document ends is dropped before it is
evaluated, except for the one that is being evaluated. So a provider call compares
its document again where it enters Swift (SPEC §5.2).

**Documents.** WebKit reports a new main document (`didCommit`), also one that its
page cache gives back. The previous generation ends right then. If the package
loader has served the new one, its start text admits it. The page cache can give back
only such documents, unless a script has made one in this Portal; from then on none
of them is admitted (T45). Any other start text is refused. It also ends the admitted
generation, because it can come from a document that WebKit does not report, like
that of a `javascript:` URL.

**Host text.** The runtime hands each text to the main thread with its generation.
There it is dropped unless that document is still the admitted one. Otherwise it
waits for that document's next request.

**Environment.** Locale and color scheme belong to the Portal, not to a document.
`notifyEnvironment` tells the current document, if it has initialized, and every
later handshake answers the new values.

**Ending.** All Portals that end together become inactive first. Then each bridge
ends: its runtime retires, the document's open request is refused, and the scripts
and the handler are removed. The WebViews are cleaned up last. If a runtime ends on
its own, its Portal ends as `hostRuntimeFailed`. A Portal that its owner just
releases ends in the same order, but nobody is told.

### What only iOS has in the bridge

- **A document has no name.** On Android the reply object names the document that
  sent a message. WebKit names only its frame, its origin and its URL. The key
  stands in for the name. It is needed: when WebKit gives the next document another
  process, the last texts of the old one arrive after the new one has started, and
  both can have the same URL.
- **Page cache.** `history.back()` can bring back a document with its old window,
  whose generation has ended. In `pageshow` the adapter closes the old client and
  starts again (SPEC §4.9), before any `pageshow` listener of the page. The mini
  app then has to call `connect()` and `initialize()` again.
- **Frames.** They have neither the handler nor the scripts of the bridge, which run only
  in main documents. The host refuses messages of a frame all the same.
- **Text.** Guest text stays an `NSString`, so an unpaired surrogate reaches the
  kernel as it was sent, and the kernel decides. Host text is a Swift string,
  because the host adapter has checked it.

### T41 criteria

The criteria were written before the implementation, after two measurements of
WebKit in a probe app. IG01–IG15 follow G01–G15 of the
[Android bridge](../android/README.md#t40-criteria). IG16–IG18 are about what only
WebKit does: it gives a document back from its page cache, it changes the process
between two documents, and it holds an unanswered message for the page.

Where a case needs what the adapter keeps to itself, a test script that runs
before the adapter records it. Where a case needs a host that answers late,
wrongly or never, a recording host stands in for the runtime; the bridge and the
WebView are the real ones.

| Case | Required evidence |
| --- | --- |
| IG01 | The three libraries and the app build without warnings in the Swift 6 language mode, which the packages and `build.py` set. No source changed during the build. The app packages the shared client and host bundles and both adapters and the relay byte for byte. The installed app is the recorded build on the owned simulator, and every stage completed. The first run takes the debug build and the repeat run the release build of the same files, which comes as an update over the data of the first. |
| IG02 | Refused before anything is bound, with no record, store or scheme handler: a manifest for `0.1` or without a version (`protocolUnsupported`), one the kernel refuses (`manifestInvalid` since T43), and a closed engine (`hostRuntimeFailed`). |
| IG03 | The WebView's initial empty document and a main document of another scheme have no API. The first cannot send anything. Of what the second sends, the relay passes on only the start text, and the host drops whatever comes from it, also past the relay. No page finds the message handler. In a package document the API is there before the page's first script and is the one global that the bridge adds; the client bundle is not there. A page may later have classes of its own under the names of what the adapter uses. The runtime was configured before the first guest request. |
| IG04 | The page's own script connects, initializes and pings, and pings again after a garbage collection. The snapshot is exactly the registered app, its version, the host, the granted scopes the manifest also declares, and the environment. The answer to a document's start text is exactly its generation, `"1"` in the first, and a key that no other document has had. Every later text is a kernel frame of that generation. |
| IG05 | From the page to the host the channel keeps each of the 65,536 UTF-16 code units, and from the host to the page every Unicode scalar. In both directions it keeps the order of 1,000 messages and the text of one 4 MiB message. Through the real kernel the T34 text vectors and the T36 vectors give exactly the expected answers, and a request that names its `id` twice, once as an escape, gets none. One with two names that differ only in an unpaired surrogate gets one answer, because nothing on the way has made them equal. 500 requests are answered in order, and so is one of 4,194,304 code units, the longest that a mini app may send. |
| IG06 | A message that is otherwise accepted reaches nothing, starts no document and is counted under its own reason when one detail differs: the Portal has ended, or the WebView, the origin, the frame, the type or the key is another one. This holds for a text, for a request for host text and for the start of a document. A value of a page that is no text does not get to the host app at all. A start text that comes without a new document is refused too, and it ends the admitted document: its open request is refused and its key opens nothing more. A text of 4,194,304 units passes, and one of a unit more is refused under a reason of its own. The library's relay sends none that long. |
| IG07 | No subframe has an API, the message handler or the relay: neither one of the same origin (a package document, `srcdoc`, a loaded `about:blank` and an initial empty document) nor a sandboxed one. A frame that a test gives the handler and the document's key is refused with its text, its request, its start text and a value that is no text, because of where WebKit says it is. |
| IG08 | A reload, a link, `location.replace`, a form, history and a load by the host each give the new document the next generation, uninitialized, with id 1 free and the same grants. Malformed text is answered in that generation. The previous one has ended by then, although each time the host still had calls of its document. The new document gets none of their answers. `pushState`, a fragment and `document.open` keep the generation, the client and a pending call. |
| IG09 | A main document that the loader has not served gets no generation. T45 ends a Portal before it shows one of another address, so a test double without that guard shows `blob:`, `about:blank` and one of another origin. That is also so while WebKit already loads the next package document, and while the replaced page goes on saying the start text from another process, which the report shows. The previous generation ends, and the kernel has no document. The next package document gets the next generation. WebKit does not report the document of a `javascript:` URL as a new one. It gets no generation either, and its start text ends that of the document it replaced. |
| IG10 | Host text for an ended generation is dropped on the main thread even if it was sent while that generation was current, and so is text that its document had not asked for yet. |
| IG11 | With two Portals of one app and one of another live, each has its own runtime, configuration, key, generation and answers. The key of one opens nothing in another, also of the same app. Closing one leaves the others answering. |
| IG12 | When a bridge ends while its document lives, that document's pending call and every later one reject with `-32008`. This holds for a document that waits for host text and for one that has just been given some, which it still receives. No other Portal's document is told, and neither is a document that replaced another one. A later document in the same WebView has neither the handler nor the API. |
| IG13 | Before a bridge is retired its Portal is inactive or, if its owner only let go of it, gone, and its WebView still shows the page; when a store refusal retires two Portals, both are inactive by then. A message after the end reaches nothing. The private runtime ends with a Portal that is closed, released, refused, retired by its store or cancelled while it opens. |
| IG14 | When a runtime ends on its own, its Portal ends as `hostRuntimeFailed` and its host hears of it once. A Portal with another runtime keeps answering. A document that starts after its host side has ended, before the Portal has, gets no generation. |
| IG15 | Lifecycle and environment notifications reach the current document once it is initialized. None is sent before, none reaches a new document before it initializes itself, and one that is meant for an ended generation is dropped. Its handshake answers every environment change until then, whether it was reported before there was a document, before this one initialized or to an earlier one. |
| IG16 | A document that comes back from the page cache gets the next generation and a new key. Before the page's own `pageshow` listener runs, its old client is closed, and `connect()` gives the new one. A call that was pending when the document left rejects with `-32008`. The new client is uninitialized with id 1 free. |
| IG17 | When WebKit changes the process between two documents of the package, texts of the old one arrive after the new one has started, also when both have the same URL. The report shows that they did. They reach nothing, and neither does its request for host text. |
| IG18 | An unanswered request keeps nothing alive: with one open, and with calls that the host never answers, a Portal that is closed or that its owner only lets go of is released with its WebView and its bridge. With a real runtime behind it, that runtime ends and is released too. |

The scenarios ran on one iOS 26.4.1 simulator. Limits of this bridge:

- The end of a web process is handled since [T47](#t47-lost-processes-and-hidden-portals).
- The size and number of messages have limits [since T55](#t55-limits).
- A page that comes back from the page cache is told `visibilitychange` before
  `pageshow`. In that listener it still has its old client, whose generation has
  ended: a call made there rejects with `-32008` as soon as `pageshow` comes. A page
  that has called `document.open` has lost the adapter's `pageshow` listener with
  all its own, so it keeps the old client, which then closes.
- Page code of one app can send texts through the relay on its own, and WebKit may let a
  replaced page run on for a while. Such a page can say the start text in the place
  of its successor or after it, and then the successor has no bridge. The key
  separates documents, not the code of one origin (ADR 0044).
- The origin that WebKit reports is that of the document which is in the sender's
  frame by then. WebKit in iOS 26.4 itself refuses a sender of another origin; its
  earlier versions may not. The product's minimum version (T60) has to consider
  that.
- `bridgeUnsupported` refuses a packaged script whose digest is not the compiled
  one. No scenario alters a script.

## T43 providers

```swift
struct ShopProfile: ProfileProvider {
    let accounts: Accounts

    func get() -> Task<Profile, any Error> {
        Task { Profile(displayName: try await accounts.current().nickname) }
    }
}

let portals = BridgedPortals(engine: engine, web: web, storage: storage)  // DeviceStorage of T50, or a StorageProvider of your own
shop = try await portals.open(registration, for: account, configuration, profile: ShopProfile(accounts: accounts))
```

A host implements the capabilities it has. `HostConfiguration.grantedScopes` says
which of them this mini app may use. What the
[Android providers](../android/README.md#t42-providers) say about decisions,
documents, failures and the manifest holds here too, because the same shared kernel
decides. Swift knows the four provider methods of SPEC §6.3, starts the one that the
kernel names, and takes the app from the trusted registration (§9.1).

**Start.** A provider's method is not `async`: it returns a `Task`, so its work has
begun when it returns. The calls of a document therefore reach the provider in the
kernel's order. The check that this document is still the current one and the start
of the provider run together under the runtime's fence, which a replacement on the
main thread takes too. So no provider starts for a document that has ended (§5.2). An
`async` method would begin later, when nobody holds the document any more.

What a provider's tasks do afterwards has no order of its own. A storage that must
not let a read overtake the write before it needs a queue, or does its work before it
returns.

**Key.** For Swift's `String`, `"\u{e9}"` equals `"e\u{301}"`, and half of a surrogate
pair does not exist. For a mini app these are different keys. So a provider gets a
`StorageKey`, which compares code units. A value is JSON text, in which the kernel has
escaped such halves, so it is a `String`.

### What only iOS has in the providers

- JavaScriptCore passes texts of any size out of a runtime. So a request that is too
  long for Android's engine is answered here, up to the limit of SPEC §4.8.1 for both.
- Swift cannot catch a trap. A provider that traps ends the host app, and one that
  throws gives `-32603`.
- A manifest that breaks a rule of SPEC §7 is thrown by `open` as `manifestInvalid`.

### T43 provider criteria

The criteria were written before the implementation of the scenarios. IP01–IP11
follow [P01–P11](../android/README.md#t42-criteria), with the mini apps and the
request vectors of Android. The bridge app plays the host: its providers write down
every call as they get it.

| Case | Required evidence |
| --- | --- |
| IP01 | The build record of IG01, with the same rules, also covers this report. Every stage completed. |
| IP02 | A manifest with an empty name, a version that is not SemVer or an unknown scope is refused as `manifestInvalid`, with no record, store or scheme handler. The adapter test does the same for every invalid manifest of the shared vectors that is JSON. |
| IP03 | The own script of an ordinary mini app reads the profile, stores a value, reads it back and deletes it. A user without a picture gives a profile without `avatarUrl`. |
| IP04 | One request after the other, the vectors of T42 lead to exactly their host texts and exactly their provider calls, in this order. Only the platform's name differs. Each storage call names the registered app, and each call comes on the Portal runtime's own queue. |
| IP05 | The vectors contain every error the kernel produces: `-32700`, `-32600`, `-32601`, `-32602`, `-32000`, `-32001`, `-32004` and `-32005`. A scope is denied if the manifest does not declare it and if the host does not grant it. No provider hears of a refused request. |
| IP06 | A provider whose task throws or is cancelled, and a stored text that is not JSON, names a member twice or is not finite, each give the fixed `-32603` for their method. Nothing of the failure reaches the page, and the next call is answered. |
| IP07 | A document that is replaced, or a Portal or engine that closes, while a provider works: the answer reaches nobody, what the provider did stays done, and the next document starts from id 1 with only its own answers. A call that the kernel had already made for the replaced document starts no provider, and neither does one that waited for a place. A replacement on another thread waits until a provider that is just starting has returned. When busy documents leave, each of their calls is accounted for. |
| IP08 | Keys and values with every UTF-16 code unit, long texts and an entry of exactly 1 MiB come back unchanged. So do `0`, `-0`, `false`, `""`, empty and nested values, and members named `__proto__` and `toJSON`. The provider gets exactly their JSON text. A larger entry is refused as `-32602`, and no provider hears of it. Keys that are equal for a Swift string stay apart. |
| IP09 | Two Portals of one app share their stored data. Another app with the same key has its own and cannot delete theirs. The data outlives the Portals. |
| IP10 | The provider hears 500 calls in their order, and of six at a time. Each gets its own answer, also if the last of six is answered first. Until then the same Portal and another one are answered as usual. |
| IP11 | A call that its provider does not answer ends in the page with `-32003` after 30 seconds. The late answer changes nothing, and the next call is answered. |
| IP12 | As P13: the limits of SPEC §4.8.1, for a page that goes around the client. The relay of the library refuses a longer text in the page itself, and the kernel drops a larger object without an answer. |

Limits:

- The sample providers keep their data in memory. T50 has the storage that lasts.
- A provider runs on its Portal's runtime queue until it returns its task. One that
  blocks there holds up its own Portal, and the main thread as soon as a document
  starts or ends.
- `portal.close` answers `-32001` without a [close handler](#t45-navigation-and-closing).

## T43 services

```swift
let registration = MiniAppRegistration(
    id: "com.example.shop",
    packageRoot: packages.appending(path: "com.example.shop"),
    services: ["https://api.example.com"]
)
```

A host app registers the services of a mini app and grants the scopes `http` and
`cookies`. It implements nothing. What the
[Android services](../android/README.md#t42-services) say about the session of an
app, its cookies and their number, registrations, turns and a reset holds here too. A service that is
not an HTTPS origin in its canonical spelling is refused as
`invalidServiceRegistration`.

**Exchange.** The client is `URLSession`. Each request has one of its own, like each
image (ADR 0042), without cookies, passwords, client certificates and a cache of the
host app. A mini app gets the same answer as on Android. `URLSession` decides some
things by itself, though, and the next section lists what is left of that.

### What only iOS has in the services

- **Two requests for one `401`.** If a `401` offers `Basic`, `Digest` or `NTLM`,
  `URLSession` asks for a password. It gets none, and then sends the request once more,
  also a `POST` (ADR 0027). The answer to the second request is the result, and the
  cookies are those of the first. A mini app that sends its `Authorization` with the
  first request avoids that.
- **`407`.** `URLSession` takes it for the answer of a proxy, whoever sent it. The request
  fails, and the cookies of that answer do not count.
- **Repeats.** `URLSession` sends a `GET` or `HEAD` again when the connection breaks.
  As for images, the client allows one connection for each request, and a second one
  only after such a `401`. Two repeats are left, both of a `GET` or `HEAD` whose service
  drops the connection: over TLS 1.2, where the next connection resumes the first without
  a question, and one more after a `401` whose connection stayed open. A request of
  another method is sent twice only after a `401`, and never more often.
- **Packed bodies.** `URLSession` unpacks `gzip`, `deflate` and Brotli before anybody
  can count the bytes, and some answers of a few hundred bytes take a gigabyte. So each
  request asks for an unpacked answer, also if the mini app asks for something else.
  Only `gzip` with a `Content-Length` of up to 2 MiB is taken nevertheless.
- **Bodies of parts.** `URLSession` takes a body of the type `multipart/x-mixed-replace`
  apart and hands over several answers. Such a body is refused as well.
- **Header.** It arrives with the first byte of the body, or with the end of an answer
  that has none. A body without a type needs 512 bytes or its end. Cookies are stored
  then, and not before.
- **Repeated fields.** They arrive joined with commas. `Content-Type`, `Date`,
  `Retry-After` and `Server` are left out if they have a comma that one value cannot
  have, and a `Location` that is there twice fails.
- **No status line.** `URLSession` takes an answer without a valid one for the body of a
  `200`, with all its fields, also `Set-Cookie`. It fails here, as on Android.
- **URL.** Foundation escapes `[ ] { } | ^` and a backtick, which OkHttp leaves as they
  are in some places. A cookie's `Path` is compared with the escaped form.
- **Own fields.** `URLSession` adds `Accept`, `Accept-Language` and a `User-Agent` with
  the name and version of the host app, unless the mini app sends its own. To a `POST`
  whose body has no type it would add that of a form, so the client sends an empty
  `Content-Type`.

### T43 service criteria

The criteria were written before the implementation. Later C01 got the first request of a
process, C04 a cookie for two hosts, C06 bodies of parts, bodies that break off, HTTP/2,
another proxy and a redirect to a `file:` URL, and C08 the connections that are left. The steps, the mini apps and the service are those of
[C01–C12 on Android](../android/README.md#t42-service-criteria).
[`t43-services.json`](BridgeApp/t43-services.json) replaces the steps that iOS answers
in another way, each with its reason, and adds cases that only iOS has. The results of
all other steps are the same.

| Case | Required evidence on iOS |
| --- | --- |
| IP01 | The build record also covers these reports. Every stage completed. |
| C01–C05 | As on Android. The first request of a process has to wait for the Public Suffix List, and if its document ends meanwhile, it is not sent. Fields with `only-if-cached` are not sent, and the request fails. The escaped characters arrive as the README says, and cookies follow the path that was sent. A cookie with a `Domain` reaches both hosts that share it, and no other. |
| C06 | As on Android, except for a `407`, a redirect to a `file:` URL, a body of parts and packed bodies whose length the header does not say: these fail. A body that breaks off after the header fails, and the cookies of that header count. The proxies of Android are left out, because iOS uses none for localhost. Another one asks for a password, as if the settings of the device named it: it gets none, and it cannot leave a cookie for the service. A `401` with `Basic`, `Digest` or `NTLM` is one answer to two requests. Both carry the same fields, among them the page's own `Authorization`, and only the cookies of the first answer are stored. With `Bearer`, or after a connection that breaks, one request arrives. An answer in a coding that is not taken ends at the service as soon as its header is there. Over HTTP/2 the answers are the same, and a request whose stream is reset arrives once. |
| C07–C08 | As on Android. A request that a reset has ended is not sent again after its `401`. When all requests have ended, no connection is left except that of a `101`. |
| C09 | As on Android. T39 has the other paths (IL09–IL11). |
| C10 | The host app has a cookie in `HTTPCookieStorage.shared`, a password for the service in `URLCredentialStorage.shared`, and a cookie in its own web view. `URLSession.shared` and that web view send them before and after all other cases. No request of a mini app carries any of them, also not after a `401`, and none of its cookies gets into the shared storage or the web view of a mini app. |
| C11–C12 | As on Android. |

Limits, besides those of Android:

- A `401` that offers `Negotiate` and has a body fails on iOS 26, because its repeat
  looks like that of a broken connection.
- A chunked body that ends between two chunks counts as complete. So does a redirect
  whose body breaks off, and a damaged `gzip` body as far as it could be unpacked.
  `URLSession` does not tell.
- The header of a packed body without a type is held back until 512 bytes are unpacked.
  So a Brotli body has been unpacked before the client can refuse it, and a service can
  fill the memory of the host app in this way. `gzip` with a name that never ends
  is refused only after 40 seconds. T39 has what that takes.
- The header of a `204` that promises chunks never comes. Such a request fails after 40
  seconds.
- Over HTTP/2 a service can make `URLSession` repeat a request on the same connection by
  resetting its stream. A `POST` is repeated only if the service says that it has not
  processed it.
- An answer with two different `Location` fields and a redirect to a `file:` URL fail
  without their cookies. `URLSession` ends such a request by itself and does not show the
  header.
- After a `101`, the request fails, but `URLSession` keeps the connection until the app
  ends. A service can open more of them with each request.
- While a body is sent, `URLSession` notices progress only after each megabyte.
- What the image client says about header fields, chunks, proxies with a password and
  other code in the host app holds here too, and so does what ADR 0042 says about a managed
  device, which might answer `Negotiate` with a ticket. T39 has the evidence for client
  certificates, proxies, added protocols and HTTP/3, with the same settings.

## T45 navigation and closing

```swift
let web = PortalWeb(
    links: { portal, url in await openInBrowser(url) },          // optional; true once it is handed over
    onRetire: { portal, refusal in showUnavailable(portal) }     // .navigationForbidden, among others
)
let portals = BridgedPortals(engine: engine, web: web, storage: storage)
shop = try await portals.open(registration, for: account, configuration, onCloseRequested: { portal, reason in
    dismiss(portal)
})
```

What the [Android library](../android/README.md#t44-navigation-and-closing) says about leaving, about
`links` and about the close handler holds here too. A Portal whose mini app tries to leave its package
ends alone, as `navigationForbidden`
([ADR 0050](../../docs/adr/0050-end-an-ios-portal-that-tries-to-leave.md)).

- **`links`** may take its time. The mini app goes on meanwhile, and `false` ends its Portal. Show the address in an
  `SFSafariViewController`. `UIApplication.open` can start any app that has claimed it, also the host itself with a
  link that the mini app wrote. A page can wait up to five seconds after a tap, so look whether the Portal is still on
  screen. Letting go of the Portal does not end it before `links` returns, so call `close()`.
- **The close handler** runs once the page has taken the answer, or after one second if the page is too busy.
  The host then calls `portal.close()`, at once or later.
- **A document that a script made** (`javascript:`) and the empty page for a missing file have no bridge.
  The Portal stays in both cases.
- **The delegates of the WebView are the library's.** The Portal keeps its WebView to itself.

### What only iOS has here

- **Forms.** WebKit tells a form from a link. One that leads out ends the Portal, also after a tap and with `GET`.
- **Taps.** WebKit does not say whether a navigation follows a tap. With `links` the library listens for
  taps in a script world of its own, which a page cannot reach. Before iOS 26.5 a page can make up a click that WebKit
  marks as trusted, so WebKit must also take the user to be active.
- **Long press.** WebKit would show the page behind a link in a Safari view of the host app. Link previews are off.
- **Documents made by scripts.** WebKit does not report them, so each main document announces itself before any page code
  runs, from a script world that no page can reach. The page cache can give back a made one. After such a document no page from the cache has a bridge in this
  Portal. One that is loaded again has.
- **The end of a page.** When a Portal has ended, its page is off the screen and cannot reach the host. A script that
  does not return can go on for a second on iOS 27.3, and on 26.5.2 to 27.2 until the host app ends
  ([measurements](../../docs/ios-ended-page-verification.md)).

### T45 criteria

IN01–IN11 follow [N01–N11](../android/README.md#t44-criteria). `BridgeApp/t45-ways.json` lists the ways that a
page tries in IN01 to IN04. Each has a Portal of its own, next to one of the same app and one of another. The other site is
a server inside the test app that writes down each request, so its silence is evidence. Taps are made with UIKit's own
touch events.

| Case | Required evidence |
| --- | --- |
| IN01 | Links, `location`, the Navigation API, forms, a refresh, history, `_blank` and `window.open` after a tap, and a frame that moves the page replace the document with another page of the package. It is the second document and starts from nothing. |
| IN02 | The main document tries to leave: by the same means, with another scheme, port, host or user, to another mini app, to `blob:`, `data:`, `about:` or an app, out of a frame, or with a form. Each ends its Portal once: inactive before its WebView goes, and nothing was asked for elsewhere. |
| IN03 | A frame, an embedded page and a form in or out of a frame do the same, also in a sandboxed frame without scripts. |
| IN04 | A fragment, `pushState`, frames of the package, empty and `srcdoc` frames, a remote image, one of another mini app (403), a refused `fetch` or worker, and what WebKit itself refuses change nothing. The page did each of them, its document is the same one and has its host. The remote image is the control: the other site hears of it. |
| IN05 | With `links`, a tapped link, a new window and a move out of a frame are handed over once, after WebKit has its answer. The document and its pending call go on. If the host refuses, at once or later, the Portal ends. A second address after the same tap ends it too. Each of two taps is good for one address. Without a tap, with one that is too old, was in an earlier document or was made up by the page, also with a label, for another scheme or one with user info, for a frame or a form, the host is not asked and the Portal ends. A Portal that has closed meanwhile hands nothing over. A long press opens nothing; with WebKit's link previews it would. |
| IN06 | When a Portal ends with calls under way and others still waiting, no provider is called and no answer is sent afterwards. A new Portal of the app has a new runtime, starts from its first document and finds the stored data. If something still holds the WebView, it goes nowhere. |
| IN07 | A `javascript:` document gets no generation, although it has the URL of the page. The next page does. When the page cache gives the made document back it gets none either. Nor does one that a page made which had no host itself, which has a `moonpool` of its own, or which the page cache had given back without its listeners. Neither a page nor its frames can say that there is a new document. A made document that tries to leave ends its Portal. Without such a document a page from the cache has its host. |
| IN08 | A missing page and a `POST` to the app show an empty page without a bridge. The Portal stays, and the host can load the app again. |
| IN09 | `portal.close` is refused before the handshake (`-32005`), with bad parameters (`-32602`) and without a handler (`-32001`). Otherwise the host gets it once, with its reason, after the page has taken the answer. A page that is too busy to take it delays the host by about a second, for each request anew. A host that closes at once hears nothing of the page's other requests, and the page has its answer. A late dismissal closes the Portal that asked and not a newer one of the same app. A request whose document or Portal has ended is dropped. |
| IN10 | A foreign page that the host itself loads, from an address, a text or data, ends the Portal and is not asked for elsewhere. So does one that has passed the first question. A Portal without a bridge is guarded in the same way. Scripts cannot open windows. |
| IN11 | The build record, the packaged files and the device, as in IG01. |
| IN12 | A new store holds nothing: neither one for an app that was never opened, nor one that is made again after its removal. The store in between keeps its data. |

## T47 lost processes and hidden Portals

```swift
let web = PortalWeb(onRetire: { portal, refusal in
    switch refusal {
    case .rendererGone: offerToOpenAgain(portal)      // the process of this Portal's page has ended
    default: showUnavailable(portal)
    }
})
shop.portal.removeFromSuperview()                     // UIKit does this when another screen covers the whole window
shop.notifyLifecycle(.paused)
```

The system can end the process that runs a page when it needs the memory, and a page can end its own whenever it likes, for
example by using up its memory. The Portal then ends like any other: inactive first, then its bridge and runtime, then the
view, and its host is told once ([ADR 0052](../../docs/adr/0052-end-an-ios-portal-whose-page-is-lost.md)).

- **`rendererGone`** usually ends one Portal. Every page has had a process of its own here, also those of one app, but WebKit
  does not promise that. Nothing opens again by itself. The host may begin to open the app again at once, even in
  `onRetire`. It gets a new Portal that starts from the first page; what was stored is there. Limit the attempts for
  each app, or ask the user: an app that does this once can do it every time.
- **All Portals can end together.** All pages of the host app share WebKit's GPU process. If it ends three times within half a
  minute, WebKit ends every page, whichever was to blame. Each Portal ends as `rendererGone`. So do not count it
  against every app if Portals of several apps end within a moment, and open them again one after the other.
- **The host's own WebViews** lose their pages then too. They need their own `webViewWebContentProcessDidTerminate`.
- **Nothing is told to the page.** It is gone, with its last calls. Some of them may have been carried out, and requests to
  services that are under way go on. A request to close that the host has not heard of yet is dropped.
- **A Portal that is out of the window** is hidden for its page, whose timers slow down. Its calls go on and the document
  stays. WebKit sees to that by itself, also when the whole app goes to the background. This is what the simulator
  shows. An iPhone may suspend such a page until it is seen again (T60). A Portal that
  stays in its window counts as seen, also with `isHidden` or under another view.
- **`notifyLifecycle`** tells the page what the host knows, and nothing else. On Android it also hides the page.
- **A page that hangs** is not noticed. Give the user a native way to close the Portal. Other Portals go on, and the app can
  be opened again at once.
- **The host app's own memory.** The private runtimes run in the host app, so a mini app that used up the memory of its
  runtime would end the host app. [Since T55](#t55-limits) there are limits.

### T47 criteria

IQ01–IQ04 and IQ06–IQ08 follow [Q01–Q08](../android/README.md#t46-criteria). Q05 has no counterpart, because no step of an end can
throw here. Nor have Q09 and Q10: the private runtimes have no process of their own, and IG14 covers a runtime that ends
alone. The test ends WebKit's processes with a signal, as the system does. Nothing crashes.

| Case | Required evidence |
| --- | --- |
| IQ01 | The build record, the packaged files and the device, as in IG01. |
| IQ02 | The process of a page ends while calls, answers and requests are under way. Its Portal ends once as `rendererGone`: inactive, empty and its runtime retired when the host is told. Calls were still waiting then, but no provider starts afterwards, nothing is sent any more, and nothing keeps the WebView. Another Portal of the same app, with a call under way, one of another app and a WebView of the host go on. A WebView that something else still holds, and shows, is empty, and no new process starts for it. |
| IQ03 | A host that begins to open the app again while it is told gets a new Portal with a new runtime. A page of its own that it opens right there loads too. It starts from generation 1 without a session and finds the data stored by the app and by the page. |
| IQ04 | The same for a Portal whose first document has not been served yet, and for one without a bridge. |
| IQ05 | The host hears nothing of a Portal that it closes before WebKit reports the end, that had closed before the process ended, or that it had let go of. The WebView of such a Portal gets no new process, even if something holds and shows it. A host that closes the lost Portal again and another one while it is told hears of one end. When two processes end at once and the host closes both Portals at the first news, it hears of one. Five losses in a row give five new sessions. |
| IQ06 | A page hangs. The other pages of its app and those of another go on. After its Portal is closed the app opens again, and the process ends. |
| IQ07 | A Portal that is taken out of the window is hidden for its page, also for its next document, and its timers slow down. A pending call gets its answer, and the document keeps its session. Back in the window it is visible again. The page hears both notifications. Another Portal of the same app hears nothing. One that is only hidden in its window counts as seen. |
| IQ08 | The whole app goes to the background and comes back: the document and its pending call go on. A process that ends meanwhile ends its Portal there, and the app can be opened again there. If the process ends while the system has suspended the host app, the host is told once it runs again. |
| IQ09 | WebKit's network process ends, which all Portals share. No Portal ends. A pending call gets its answer, the page loads again, the app opens again, and what the page had stored a second before is there. |
| IQ10 | The process ends while the host still owes something: its answer about a link, the end that the page has asked for, or a second Portal of the app whose opening has reached the last question. The Portal ends once, a late answer and the request do nothing to the app's next Portal, and the opening succeeds. |
| IQ11 | WebKit's GPU process ends twice, and every Portal goes on. When it ends for the third time within half a minute, the Portals of all apps end, each once as `rendererGone`. All can be opened again. |

## T50 storage and accounts

```swift
let storage = DeviceStorage { partition, error in report(partition.miniAppId, error) }
let portals = BridgedPortals(engine: engine, web: web, storage: storage)  // goes on with what an earlier process should have erased

shop = try await portals.open(registration, for: HostAccount(user.id)!, configuration, profile: profile)  // or .noAccounts

try await portals.erase(.account(HostAccount(user.id)!))         // everything is gone when this returns
try await portals.erase(.app(MiniAppIdentity("com.example.shop")!))  // also repairs an app that is refused for its store
```

What the [Android library](../android/README.md#t49-storage-and-accounts) says about values, accounts, erasing and cookies
holds here too ([ADR 0053](../../docs/adr/0053-keep-what-a-mini-app-was-told-is-stored.md),
[ADR 0054](../../docs/adr/0054-keep-one-accounts-data-from-the-next.md),
[ADR 0056](../../docs/adr/0056-remove-an-ios-store-until-it-stays-away.md)). The refusals have the names `otherAccountOpen`,
`dataErased`, `erasingUnfinished` and `notRecorded`. An opening holds the app for its account from its first line on. When the user of the host app
changes while `open` still runs, close the Portal that it returns.

### What only iOS has here

- **Let go of the WebView.** WebKit removes no store that somebody uses. A Portal keeps its WebView to itself, but whoever finds it among the
  subviews and holds it after the end keeps the app closed for everybody else (`storeUnavailable`, or `erasingUnfinished`).
- **Removal.** The library removes the whole store and looks again half a second later, because WebKit can bring back files for the last page. A page that asked
  for thousands of databases before its end can make that last for over a minute. Its own app stays closed until then, and no other.
- **Backups.** Values and cookies are in `Application Support/Moonpool` and excluded from backups. The browser stores and the record of them are in the
  backup together.
- **Locked device.** The files have the protection class that the host app has by default. With that of iOS they cannot be read until the first unlocking
  after a restart. A host app that the system starts before that gets errors from `storage.*` and `sessionReset`, and `recordsUnreadable` when it opens an app.
  Nothing is replaced, and the next opening tries again. A host app that asks for `NSFileProtectionComplete` gets the same whenever the device is locked. If a
  service sends a cookie then, the file of that app's cookies is deleted, and the user has to sign in again in the next process.
- **Unreadable records.** The records of all apps are in one file, which the library replaces as a whole. If it still cannot be read, no app opens
  (`recordsUnreadable`) and no erasing begins (`notRecorded`). As a way out the host app can delete `Application Support/Moonpool/portal-registrations.json` and
  erase each mini app. Until then every app that has a store is refused (`unverifiedStore`).
- **A full device.** An erasing has to be noted first, so without room for some kilobytes `erase` fails with `notRecorded` and nothing has begun.
- **One process.** Neither an app extension nor a second process may use the library with the same container.

### T50 criteria

Each run installs the app without any data and goes over eight processes, which `simctl terminate` ends. ID01–ID16 follow
[D01–D16](../android/README.md#t49-criteria), with the same mini apps, page script and service.

| Case | Required evidence |
| --- | --- |
| ID01 | The build record and the packaged files, as in IG01. All eight processes ran. The data of the pages was on the disk when the first, the sixth and the seventh ended. |
| ID02–ID03 | As on Android. |
| ID04 | Entries of exactly 1 MiB fit until the file is full. The next one gets `storageFull`, and every earlier one is still there. A small entry and a replacement still fit, and a deletion makes room for another large one. The full device is a case of `check_t50_storage.py`, because a simulator shares the disk of the Mac. |
| ID05–ID06 | As on Android. |
| ID07 | As on Android: a page stores without pause until its Portal closes, and another one never returns from its script. The next account finds nothing, neither at once nor a second later. No file of the store has the mark that was in several before. While the host app holds the WebView of an ended Portal, the app is refused for another account and its record names the last one. It opens once the view is let go of. Nobody finds data of another account, also not with a host without accounts. A store that is there again right after its removal is removed once more. While the process can open no file, WebKit names no store at all, and a store that is to go does not count as gone. |
| ID08–ID10 | As on Android. |
| ID11 | As on Android. An opening that has just asked WebKit for its stores ends as `dataErased` too. After the erasing of an app no file of its store has the mark of its last account. |
| ID12–ID14 | As on Android. |
| ID15 | As on Android. The lost store is one that WebKit has removed. With records that cannot be read nothing is opened, erased or replaced. Once the host app has deleted them, the app is refused as unverified and an erasing repairs it. |
| ID16 | As on Android. |

`check_t50_storage.py` runs the storage class on the Mac: a full disk, damaged files, files that an interrupted erasing has left, the order of the calls, when a file closes, an
erasing that meets them, that every change is flushed to the medium before its answer, and what happens if that fails. `check_t50_sessions.py` does the same for the cookie files as
`check_sessions.py` for Android, and looks at the flushes too. IL29 of the [loader app](#t39-part-2-criteria) covers the steps of a change of account and of an erasing, and what
the library does if it cannot find out which records or stores there are.

Limits, besides those of Android:

- The processes end with their app, and the Mac goes on. What a loss of power leaves is tried on real devices (T60).
- ID10 and ID13 use a store directory that never reports the end of the removal, because no end of a process hits the right moment reliably.
- Protection classes have no effect in a simulator (T60).
- The records are written on the main actor, two flushes for each. An erasing of an account writes one for each app (T60).
- The evidence is one iOS 26.4.1 simulator.

## T52 a hostile mini app

T52 is [T51](../android/README.md#t51-a-hostile-mini-app) on iOS: the same mini apps send the same texts and ask for the same things, and the
answers have to be the same. An empty text is sent as a space, because on iOS the key alone asks for host texts. T52 found two defects, both fixed:

- WebKit makes objects of whatever a page gives to a message handler, inside the host app. By calculation, an array of about 7,000 levels would have
  ended an app on an iPhone. The handler is out of the page's reach now, and only text gets to it
  ([ADR 0058](../../docs/adr/0058-keep-the-ios-message-handler-out-of-the-page.md)).
- The loader looked up file addresses of any length. A path of more than 8,192 characters now gets `414`, as on Android.

What the library cannot do for a host app:

- **No inspection in a release.** Pages and kernels can be inspected with Safari only if somebody sets `isInspectable`. The library never does.
- **No handler of the host in the page's script world.** `addScriptMessageHandler` on the WebView of a Portal gets past the kernel and its grants, and
  opens the way for nested values again.
- **Usage descriptions count for every page.** The library refuses the camera, the microphone and the motion sensors
  ([ADR 0059](../../docs/adr/0059-refuse-the-camera-the-microphone-and-motion-on-ios.md)). But by WebKit's code iOS asks its own question
  before that, if the host app has a usage description for the camera, the microphone or speech recognition and the user has never answered. The page gets nothing, but a no
  also counts for the host app. So ask the user yourself before you open the first Portal. For the location a page can bring up the question of WebKit, and gets
  the location if the user agrees. The library can refuse that only from iOS 27 on. On iOS 27.3 a page can also ask for the screen, if the host app has a usage description for
  the camera or the microphone. Nothing public refuses that ([open](../../docs/ios-security-verification.md#open-for-the-maintainer)).
- **The delegates of a Portal's WebView.** Never replace them. They keep the page in its package and refuse the features above.
- **One process.** The kernels of all Portals run inside the host app, and what a mini app needs there counts for the host app. [T55](#what-a-mini-app-can-cost-its-host-on-ios)
  says how much that can be.

What a page can still do without its host differs a little from Android: see S05 and S06.

### T52 criteria

S01–S07 follow [those of T51](../android/README.md#t51-criteria).

| Case | Required evidence |
| --- | --- |
| S01 | The build record, the packaged files and the device, as in IG01, for the debug build in the first run and the release build in the repeat run. The app shares no files, claims no addresses, and has usage descriptions for the camera, the microphone and speech recognition, so that not iOS but the library has to refuse them. |
| S02 | The settings of a Portal: no message handler of any name in the page's world, also if the host opens links, no inspection, no windows without a tap, no link previews, no detectors, warnings of fraud on. No code in the app names the method that turns inspection on. |
| S03 | As on Android, with the same texts and answers. A page that asks for the texts of its host itself gets those of its own document. Values that are no text, up to 100,000 levels, do not get to the library, while a handler that a test puts into the page's world does get up to 3,000. A page finds no way into the script world of the handler: not by elements whose methods are hidden, by events without a line or a text, by getters that ask who reads them or by sending where its stack ends. It sees no rejected promise of that world. A careless script that a test runs there does lead a page in, by a promise that it leaves alone and by its name as a caller, though not to the handler of the taps. Thirty texts, each with an object of 4,096 names, get their answers. One of two sets of names, which has alike hashes on this iOS, takes more than five times as long as ordinary names. Objects with 4,097 names and more get no answer (SPEC §4.8.1). Another app that asks meanwhile gets its answer within a second. |
| S04 | As on Android, for the files that iOS has: those of the host app and its package, other origins, also with a port, a user or none, and the spellings that climb out of the package. A path of 8,192 characters is looked up, and longer ones are not. Names of entries that look like paths or statements make no file. Each app has its one database, which the update of the repeat run keeps. |
| S05 | In a Portal with the network open, Fetch, XHR, `sendBeacon`, WebSocket and EventSource do not reach a port of the Mac. Of 13 other ways, images, scripts, styles, fonts, videos, `preconnect` and WebRTC do. The other four do not. |
| S06 | Of 34 features of the device, each asked for right after a tap, a page gets the wake lock, writing to the clipboard and speaking without a question that shows in a window of the app. For choosing a file and sharing the user has to answer first. The rest is refused or not there, and nobody is asked for the camera, the microphone, listening or motion. |
| S07 | As on Android. The log of the device has none of the private texts. |

Limits, besides those of Android:

- No test ends an app on purpose. The 7,000 levels are calculated from what up to 4,000 levels used in a trial.
- What is known of the two script worlds was seen on iOS 26.4.1 and 27.3. The library also runs on iOS 17 (T60).
- The path of an address is limited, but WebKit and the library still read a longer one once on the main thread. A million characters take about 10 ms on a Mac.
- A simulator has no camera, no motion sensors and no AR. It does not show the questions of iOS about the camera, the microphone and
  speech recognition that by WebKit's code come before the library is asked (T60).
- JavaScriptCore has no secret in its hashes, so a page can choose names that are slow to tell apart. SPEC §4.8.1 allows 4,096 in an object. That many
  take about 30 ms, and a text can have many such objects. By calculation the longest text can keep the app's own kernel busy for nine seconds
  ([ADR 0061](../../docs/adr/0061-limit-what-a-mini-app-can-send-and-leave-waiting.md)). Other apps do not wait for it.

## T55 open Portals

```swift
OpenPortals.limit = 5   // for all mini apps of the process together; 3 if the host says nothing
PortalWeb.warmUp()      // optional: the first Portal opens a little sooner
```

An open Portal costs about 20 MB with a small page, also while nobody sees it. So the library ends hidden ones as `evicted`, by the same rules
[as on Android](../android/README.md#t54-open-portals) ([ADR 0060](../../docs/adr/0060-end-hidden-portals-first-and-keep-three.md)): opening one more than the
number ends the one that has been hidden longest, and a visible Portal never ends for another. The mini app hears `paused` first. The end waits for that, but for a
second at most.

What differs on iOS:

- **The warning is `didReceiveMemoryWarning`.** It ends every hidden Portal, but if none is visible, the one that was seen last stays.
- **A Portal that the host just lets go of** needs no `close()`. It is gone and takes up no place.

What the host has to do is the same too: say with `notifyLifecycle` what is hidden, choose a larger number for a screen with more than three Portals, and open the
app again when the user goes back to it. Do not do that in `onRetire`, or the next hidden Portal ends for it at once.

### T55 criteria

| Case | Required evidence |
| --- | --- |
| IE01 | The build record, the packaged files and the device, as in IG01. The app runs without JavaScriptCore's compiler, as on a device. |
| IE02 | As E02: three Portals of two apps stay, and one more ends the one that was hidden first. |
| IE03 | As E03: five visible Portals stay. Each that is hidden then ends, until three are open. |
| IE04 | As E04: a document hears once that it is hidden, and the host never hears of an end inside its own call. |
| IE05 | As E05: one that is hidden and shown again before its end stays. One whose kernel is busy, or whose page is too busy to take its texts, ends after a second. |
| IE06 | As E06: the number is at least one. Five hidden ones stay with five, and three of them end at once with two. |
| IE07 | A memory warning ends every hidden Portal. If none is visible, the one that was seen last stays. |
| IE08 | A Portal that its host has let go of without an end is gone and makes room. |
| IE09 | The empty view of `warmUp` leaves no Portal, also when it is asked for three times, and the next Portal opens as usual. |

Limits: the simulator sends the warning when it is asked to. When a device sends one was not tried (T60).

## T55 limits

The same limits as [on Android](../android/README.md#t54-limits), from [SPEC §4.8.1](../../SPEC.md#481-limits) and
[ADR 0061](../../docs/adr/0061-limit-what-a-mini-app-can-send-and-leave-waiting.md). The client and the shared bundles are the same. What is different is what happens
with a page that goes around its client, because the kernels run inside of the host app here:

- **Texts and their pace.** The relay runs in the library's own script world ([ADR 0058](../../docs/adr/0058-keep-the-ios-message-handler-out-of-the-page.md)),
  where no page code gets to, and no frame has one. It passes on nothing longer than 4,194,304 UTF-16 code units. At most 128 texts with 2,097,152 units, or one
  longer text, are on their way, and the others wait in the page until the kernel has read one. That is for each window, however many elements its page brings and
  however often it writes its document anew. A window that the host has not admitted yet sends nothing but the text that asks for it. The host still checks the
  length of each text.
- **Room and places** are counted as on Android: 1,100 texts with 9,437,184 units, and two groups of six calls with 4,194,304 units each. A call keeps its place until
  its provider has ended and the page has fetched the answer.
- **One long answer at a time.** The kernel does nothing more for a document while an answer of 16,384 units or more, or a request to close, is on its way. So a page
  that fetches nothing gets no second one.
- **Files and images on their way.** WebKit takes what it is given and keeps it in the host app until the page gets to it. So at most 32 MiB for each Portal are on
  their way, in whole memory pages of 16 KiB, and the rest waits on the disk, or on the server ([ADR 0062](../../docs/adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md)). An image that nobody reads
  stops after one MiB, and fails after ten seconds without progress as before (ADR 0042). The requests that have not ended hold up to 16 MiB with
  their addresses and header fields, which is about 3,700 plain ones at a time. The next ones fail. An `XMLHttpRequest` that is not asynchronous waits for none of the
  others, because its page stands still until it has the answer. WebKit keeps such a file in the host app as a whole.
- **The header of a service's answer** has up to 262,144 octets, as with OkHttp. `URLSession` itself has no limit.

### What a mini app can cost its host on iOS

An app has no heap of a fixed size on iOS. The system ends it when it needs more than the device gives it. Developers have seen
[about 2 GB on iPhones with 4 GB of memory](https://developer.apple.com/forums/thread/688973) and
[1.5 GB or less with 3 GB](https://developer.apple.com/forums/thread/826949). Moonpool has not measured that yet (T60). Everything of a mini app but its page counts for
the host app, the kernel too. What the simulator showed, with the same engine and without its compiler, as on a device:

- **One long text:** up to 228 MB for about five seconds, while the kernel reads it. What it is made of decides: 1.4 million empty objects fit into one, and a text that is one long string takes 24 MB.
  Each open Portal has a kernel of its own, so three hostile mini apps took 610 MB together. Hidden ones end when the system warns.
- **Everything else that a mini app can do at the same time:** 69 MB, and 156 for three.
- **Files and images on their way:** up to 32 MiB for each Portal.
- **Cookies:** as on Android. Six requests with the longest `Cookie` field that is possible hold up to 52 MB, because `URLSession` keeps the field too.
- **A service** that the host has approved can send a header without an end. `URLSession` reads it until the request is over, after two minutes at most, and the library sees it only
  then. So approve only services that you trust with this.

All of it but the cookies is free again about 20 seconds after the Portals have closed.

**Not limited: what WebKit itself takes from a page.** A part of WebKit runs in the process of the host app and keeps there what a page gives it: the address and
the header fields of each request until the library can refuse it, the addresses and states of its history, the text of a `prompt` or an `alert`, the name of a
frame, and the text of a field that has the focus. 48 MiB of such text took up to 163 MB for a moment, and a field of 16 MiB whose text is selected kept the main
thread busy for four seconds. Nothing in the interface of WebKit limits that. So a page that is made for it can make any app large that shows it in a `WKWebView`. The
limits here are for mini apps that send too much by mistake, and for all that goes through the bridge and the loader. Once the Portal has closed, all but a few
megabytes are free again.

| Case | Required evidence |
| --- | --- |
| IE10 | As E10: the longest text in each direction arrives whole. Each takes less than 40 MB for a moment, with what the kernel makes of it. |
| IE11 | As E11: one, two and three hostile mini apps do all that they can for three seconds, in the same ways. No call fails but those whose answer names codings that the library does not take, the host app has room, its main thread is free, and an ordinary mini app goes on. |
| IE12 | As E12: a page sends 50,000 tiny texts, 20,000 of 16,400 letters or 200 of a million without pause. What nobody has read waits in the page, and the host drops none of it. 32 long texts that are sent while the main thread is busy take no more memory than a few. Neither do 128 shorter ones on each of 40 elements, for which the relay has started again each time, in one window or in 40 that a script makes. Twelve of the longest answers for a page that is too busy to take them take less than 45 MB. |
| IE13 | A page asks for 100 files of 4 MiB, for 16 images of 10 MiB and for 8,192 files of 4 KiB, and is then busy for two seconds. Not more than 32 MiB are on their way, and a few more of each image, because it pauses only once 1 MiB of it is unread. When it reads them at last, all are whole. What was on its way to one document holds up no file of the next: after a reload, a link, a way back into the page cache, and when a script has written the document anew. A busy page asks for 100 more files with an address of 1 Mi characters, for 100 with a header field and for 100 with a body of that length, and for 20,000 in a plain way. The host app holds 16 MiB of such requests at most, and the others fail. Those that the page gives up make room again. A page that reads twelve files of 4 MiB with requests that stop it gets each of them, while 24 others are on their way. |
| IE14 | As E14: five seconds after the Portals of IE11 have closed, less than 80 MB are left: the cookies of the mini apps, requests that go on without their page, and what the system sets up for connections. A second time adds less than 20 MB. A kernel that has read a text of 1.4 million objects and then has nothing to do gives that memory back. |
| IE15 | As E15: with `warmUp` before, the first mini app of a process opens and answers sooner. Five starts each. |

Limits: one simulator, whose process has the memory of the Mac. What an iPhone gives an app belongs to T60.

## Build, collect and verify the bridge app

```sh
python3 native/ios/build_t41.py
node --test native/ios/guest-adapter.test.mjs
python3 native/ios/run_t41.py --run first
python3 native/ios/run_t41.py --run repeat
python3 native/ios/verify_t41.py
python3 native/ios/run_t43.py --run first      # the app of build_t41.py
python3 native/ios/run_t43.py --run repeat
python3 native/ios/verify_t43.py
python3 native/ios/check_t43_cookies.py        # the cookie jar alone; no simulator
python3 native/ios/run_t43_services.py --run first
python3 native/ios/run_t43_services.py --run repeat
python3 native/ios/verify_t43_services.py
python3 native/ios/run_t45.py --run first      # the app of build_t41.py
python3 native/ios/run_t45.py --run repeat
python3 native/ios/verify_t45.py
python3 native/ios/run_t47.py --run first      # the app of build_t41.py
python3 native/ios/run_t47.py --run repeat
python3 native/ios/verify_t47.py
python3 native/ios/check_t50_storage.py        # the values alone, on the Mac; no simulator
python3 native/ios/check_t50_sessions.py       # the cookie files alone
python3 native/ios/run_t50.py --run first      # the app of build_t41.py
python3 native/ios/run_t50.py --run repeat
python3 native/ios/verify_t50.py
python3 native/ios/run_t52.py --run first      # the app of build_t41.py
python3 native/ios/run_t52.py --run repeat
python3 native/ios/verify_t52.py
python3 native/ios/check_t55_limits.py         # what a Portal holds and how many calls run; no simulator
python3 native/ios/run_t55.py --run first      # the app of build_t41.py
python3 native/ios/run_t55.py --run repeat
python3 native/ios/verify_t55.py
python3 native/ios/run_t55_load.py --run first # the app of build_t41.py; removes it with its data first
python3 native/ios/run_t55_load.py --run repeat
python3 native/ios/verify_t55_load.py
```

`build_t41.py` builds the four packages and the bridge app like the other build
scripts and copies `client.js` into the guest bridge. `run_t41.py --run first`
removes the bridge app with its data and installs the build, so its Portals create
their stores; `--run repeat` finds them again. It uses the same
`ios-ownership.json` as T37. The app drives its stages in WebViews and writes one
report. Verifying the retained `results/bridge-*.json` needs no simulator. T43 uses
the same app, build record and simulator. `run_t43.py` exports
`results/providers-*.json` and `run_t43_services.py` `results/services-*.json`. The
latter starts the service of `t43_services.py` itself, which needs `node`, and lets the
owned simulator trust its certificate authority. The certificates are in the ignored
`local-results/t43-tls`. `run_t45.py` exports `results/navigation-*.json` and `run_t47.py`
`results/processes-*.json`. The latter opens Settings and then the app again, because an app cannot leave the screen
or come back by itself. `run_t50.py` exports `results/durability-*.json`. Both of its runs remove the app with its data first, and it uses the
service of `t43_services.py`. `run_t55.py` exports `results/pool-*.json` and `run_t55_load.py` `results/load-*.json`. Both start the app without
JavaScriptCore's compiler, and the second one starts it anew for each kind of load.

Results: [T41](../../docs/ios-guest-bridge-verification.md),
[T43 providers](../../docs/ios-provider-verification.md),
[T43 services](../../docs/ios-service-verification.md),
[T45](../../docs/ios-navigation-verification.md),
[T47](../../docs/ios-process-loss-verification.md),
[T50](../../docs/ios-storage-verification.md),
[T55](../../docs/ios-capacity-verification.md).
Design: [ADR 0044](../../docs/adr/0044-bind-the-ios-guest-channel-to-one-documents-key.md),
[ADR 0047](../../docs/adr/0047-give-ios-mini-apps-the-providers-and-sessions-of-android.md),
[ADR 0050](../../docs/adr/0050-end-an-ios-portal-that-tries-to-leave.md),
[ADR 0052](../../docs/adr/0052-end-an-ios-portal-whose-page-is-lost.md),
[ADR 0056](../../docs/adr/0056-remove-an-ios-store-until-it-stays-away.md),
[ADR 0065](../../docs/adr/0065-bound-what-a-page-leaves-in-its-ios-host.md).
