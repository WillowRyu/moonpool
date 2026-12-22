# iOS reference host

T37 boots the shared T35 host bundle in the Portal's private iOS runtime, the
counterpart of the [Android reference runtime](../android/README.md). This is
reference PoC code for the M2 milestone, not a published SDK. The
`MoonpoolHostRuntime` Swift package gives each Portal runtime its own
`JSVirtualMachine`, `JSContext` and serial dispatch queue (ADR 0025). The
reference app drives the T37 scenarios and writes a report for the verifier.

T39 adds the [`MoonpoolPortalWeb` library](PortalWeb/) with its own reference
app, described [below](#t39-local-loader-part-1). The two libraries are not
connected yet: T41 adds the authenticated guest transport and T43 the
providers.

## T37 criteria

The criteria below were written before the implementation. They follow the
Android criteria A01–A12; differences come from JavaScriptCore and Swift. The
verifier checks the retained reports against them and against the vectors
shared with T36.

| Case | Required evidence |
| --- | --- |
| I01 | The app packages the exact `native-runtime/dist/host/host.js` built by `pnpm run build:native`. The library reads its scripts only from the app's own signed bundle and refuses a script whose SHA-256 differs from the compiled digest. The library and the app build in the Swift 6 language mode with no warnings. |
| I02 | JavaScriptCore ships with iOS, so there is no engine feature negotiation. The load check requires what the adapter relies on: Promise jobs that finish before the evaluating call returns, and `String.prototype.isWellFormed`. A runtime without them fails closed with no fallback realm. |
| I03 | One live engine per process. A second connection while one is live is refused. |
| I04 | Before the adapter installs anything, the context's own globals are recorded under the same names as A04. |
| I05 | The adapter and host bundle evaluate in the runtime's private context, on its own virtual machine. The load check reports protocol `0.2`, the endpoint factory, the well-formed text check, microtask order and one captured host-only diagnostic, all settled when the call returns. No endpoint exists after loading. |
| I06 | Before configuration, native delivery of guest text is refused without evaluating anything, and no host text leaves the runtime. |
| I07 | Configuration with an invalid document generation fails and retires the runtime. Later deliveries are dropped. |
| I08 | For the same input text, the configured runtime emits exactly the vector outputs that Node VM produces from the same adapter and bundle, in order. A wrong-generation frame emits nothing. |
| I09 | Two live runtimes keep separate app ids and outputs. Retiring A leaves B able to answer. B's host name carries an astral character and an unpaired surrogate into the runtime and back out. |
| I10 | Retirement is terminal: deliveries are dropped, the runtime's work stream ends, and its context and virtual machine are released. A runtime retired from inside a host-text callback delivers no later text, and the deliveries still queued behind it are dropped without evaluation. |
| I11 | Five sequential create, configure, handshake and retire cycles each start from fresh state, so request id 1 is accepted every time. Each retired runtime object is released. |
| I12 | Every listener callback runs on its own runtime's serial queue, never the main thread. Closing the engine retires live runtimes before the engine gives up its process slot, then refuses new runtimes, and a new engine can connect afterwards. |

Limits: these are reference-app observations on one simulator configuration.
They do not establish guest transport security (T41), native providers (T43),
navigation containment (T45), resource limits (T53) or physical-device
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
- Swift strings cannot hold an unpaired surrogate, in either direction. T41
  must check guest text before it becomes a Swift string and refuse ill-formed
  text, because SPEC §4.8 forbids replacement decoding. A text frame in strict
  UTF-8 cannot carry one, and the reference client escapes it.

## Build, collect and verify T37

Run from the workspace root with Node 22.19.0 and pnpm 11.1.3. The build uses
the selected Xcode toolchain and needs no downloads.

```sh
python3 native/ios/build.py
node --test native/ios/host-adapter.test.mjs
python3 native/ios/run_t37.py --run first --install
python3 native/ios/run_t37.py --run repeat
python3 native/ios/verify_t37.py
```

`build.py` rebuilds the native bundles and copies `host.js` into the package.
It generates the compiled script digests and builds the package for the iOS
simulator with SwiftPM. It then links the reference app against that library,
signs the app ad hoc and records the hashes of everything it packages. The
package needs that generated code, so run `build.py` before building it any
other way. `run_t37.py` needs an ignored `local-results/ios-ownership.json`
that names the simulator this task booted; it refuses any other device.
Verifying the retained `results/ios-*.json` needs no simulator.

## T39 local loader, part 1

T39 follows the three parts of the [Android loader](../android/README.md):
this first part serves the package, part 2 adds the cookie gate of SPEC §8.2.2
and part 3 the registered remote images of SPEC §8.5.

`PortalWeb.open` runs these steps in order. The host gets a WebView only after
the last one, so a refusal leaves nothing behind that could show a guest:

1. Check the registered id and package directory, and derive the origin
   `moonpool://<id>` and the store UUID (SPEC §8, §8.2).
2. Read `moonpool.json` from that directory as strict UTF-8 JSON. Its `id` must
   equal the registered id; its `entry` passes SPEC §7.
3. Start WebKit without a guest, then list the app's identified stores
   (SPEC §8.2.1). Bind the id to its store in trusted registration data: a first
   registration records the binding durably before it creates the store, and
   later openings must find the same record and the store itself.
4. Configure a new WebView with that store and the package's scheme handler,
   read the store back from the view and load the normalized entry.

`PackageLoader` answers every request that WebKit hands to the Portal's scheme
handler, and iOS never sends a `moonpool` request to the network. Only `GET`
and `HEAD` at the exact origin are served. The checks run in this order:

| Check | Answer |
| --- | --- |
| The URL starts with exactly `moonpool://<id>`, followed by its path, query or fragment or by nothing | 403 |
| The method is `GET` or `HEAD` | 405 |
| Each path segment decodes once as strict UTF-8, without a separator or control character | 400 |
| Dot segments stay inside the package | 403 |
| The process has a free file descriptor | 503 |
| The path names a regular file and passes no symbolic link | 404 |
| The file's extension is in the media type table | 415 |

Every response carries `X-Content-Type-Options: nosniff` and the same enforcing
policy as on Android:

```
frame-src <origin>; worker-src 'none'; object-src 'none'; connect-src <origin>; form-action <origin>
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
| IL04 | A store without a record, a record without its store, a different or duplicate record, a store recorded for another id, a record under another loader rule and an unreadable record file are refused, leaving the records and the stores unchanged. A failed durable write creates no store and leaves no record, also when only the records' folder cannot be opened. A store that never appears in WebKit's list is not used. Neither the record file nor the store's folder is excluded from device backups. Two first openings of one app at the same time make one record and one store. An invalid id or package directory, or a missing, linked-outside, non-UTF-8, invalid or foreign manifest, is refused before binding. A and B are created in the first run and verified in the repeat, each in its own identified persistent store, and a second Portal for A gets A's store. |
| IL05 | All direct loader vectors: methods, exact origin (scheme, host, port, user information), strict decoding of the raw URL text, traversal, directories, media types, `HEAD` without a body, the same policy headers on every response, and bodies equal to the packaged files. |
| IL06 | The entry `pages/../index.html` loads as `/index.html` through exactly one main-frame request, answered by the loader, at the exact origin WebKit reports to the page. B loads likewise. |
| IL07 | `fetch` from the page reaches the same loader with the same statuses, media types, headers and bodies. Escapes that Foundation would silently repair are refused. A document that names no encoding is read as UTF-8. |
| IL08 | Every `moonpool` request in either Portal was answered by its own loader, and each one outside the exact origin was refused. `file:` images, frames and fetches from the page load nothing. |
| IL09 | A same-origin frame and a `srcdoc` frame run at the exact origin, and their workers are refused by the inherited policy. `data:`, `blob:`, remote and other-app frames never run, and neither do `data:` and `blob:` documents in `<object>` and `<embed>`. Dedicated and shared workers are refused and no worker script is requested. The same page without the policy header runs all six embedded documents and both workers. |
| IL10 | Remote `fetch`, XHR, `sendBeacon`, `EventSource`, WebSocket and an off-origin form are refused in all seven document paths of L10, and the fixture server receives none of them. It does receive the image control, and it receives all six from every path of the same page without the policy header. A WebSocket to the app's own id is refused. |
| IL11 | A and B each read back only their own stored value, and it survives the process restart between the runs. The same page at A's origin in another store reads nothing. |
| IL12 | A file of the package is served, also when the registered path itself is a link, when the request spells its name in another Unicode normalization and while another thread keeps opening the same file under a second name outside. A path with a symbolic link below the package gets the answer of a missing file wherever the link leads: inside, outside, to a sibling whose name starts with the package's, nowhere, to itself, or out through a directory and back in, whether or not that directory exists. A FIFO, a directory with a file's name and an unreadable file also fail, without blocking. While another thread keeps exchanging a file, or a directory, with a link to one outside, no response carries outside bytes. A directory that replaces the package after registration is never served. A lack of free descriptors gives 503, for an existing and a missing file. |
| IL13 | A stopped scheme task receives no further call, whether the stop comes before the response, after it, between chunks or while the request waits. A request stopped while it waits is released at once, and the others are answered in their order. A `fetch` the page aborts, a Portal the host closes and a WebView the host releases without closing, with more requests than are answered at once, each end the reading of a large file: no later call reaches a task, no descriptor stays open and the handler and WebView are released. Closing fails a running and a waiting task once, and a request after closing is failed without reading. |
| IL14 | Neither a page nor a package takes from the host what other apps need. A page makes 1,000 requests at once: at most 16 files are open at any time, every request gets the whole file, and another app opens before the last request ends. The main actor keeps running while a manifest that takes long to parse is read. |

Limits:

- Part 1 alone does not cover cookie admission or the check of a reopened store
  (part 2), image routes (part 3), the guest bridge (T41) or navigation
  containment (T45). It is not a conforming admission yet.
- Before loading, the host checks only `manifestVersion`, `id` and `entry`. The
  kernel validates the rest, which T43 must run before the guest loads.
- The policy leaves other subresources, such as remote images and scripts, to
  the WebView. SPEC §8.6 names only the five connection APIs and forms.
- An entry outside the media type table opens the Portal, but its document
  fails with 415, so no guest code runs.
- If the process dies after a binding is recorded but before its store exists,
  the app is refused as `storeMissing`; nothing repairs it automatically. The
  same follows if the storage itself fails at the last step of recording. What a
  device backup restores was not measured.
- A package must be installed with real files: nothing behind a symbolic link is
  served.
- SPEC §7 sets no size limit for `moonpool.json`. A very large one no longer
  blocks the main actor, but it is read whole and can exhaust the host's memory.
- WebKit's list of stores is awaited without a time limit.
- `Portal.close()` ends the loader. The page itself ends when the host releases
  the WebView, because iOS has no public call that ends it.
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
  has stopped, and it does not stop the tasks of a WebView that is released. The
  handler checks for both directly before each call.
- **Main actor.** WebKit calls the scheme handler on the main thread. Reading and
  parsing happen elsewhere, so a slow or large file does not freeze the host.

### Build, collect and verify T39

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
page with the policy and its control really send. Verifying the retained
`results/loader-*.json` needs no simulator.
