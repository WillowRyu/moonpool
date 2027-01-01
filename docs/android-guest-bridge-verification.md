# T40 — Android guest bridge verification

Date: 2026-12-23 (Asia/Seoul)
Status: T40 criteria pass in two collections on one emulator configuration.
T42 connected providers and native services to this bridge and collected the reports
again ([T42 evidence](android-service-verification.md#results)).
[ADR 0048](adr/0048-complete-an-android-store-in-a-later-process.md) later changed the first
registration, and the reports were collected again
([evidence](android-first-registration-verification.md)). The numbers below are those
of T40. [T44](android-navigation-verification.md) then guarded the navigation, changed what G03 and G09 below describe, and
collected the reports again.
Design: [ADR 0043](adr/0043-bind-the-android-guest-channel-to-one-documents-reply-object.md) (accepted).
Code and criteria: [native/android](../native/android/README.md#t40-guest-bridge).

This is the first time a mini app's page and the shared kernel exchange real
messages on Android. T40 did not contain navigation (SPEC §9.2), so only the reference app
might use the bridge until [T44](android-navigation-verification.md).

## What was built

- `guest-bridge`, a new library. `BridgedPortals` prepares and opens a Portal with
  its private runtime. `GuestChannel` checks every message against the callback's
  own metadata and binds the traffic to one document. `guest-adapter.js` runs
  before the page and gives it `window.moonpool.connect()`.
- `host-runtime` (T36) served one document. It now serves one after another, ends
  each before the next, numbers them itself and can send notifications.
- `portal-web` (T38) can check a package without opening it, requires a manifest
  for protocol `0.2`, installs a bridge between the store gate and the load, and
  ends the bridge before the WebView.
- `bridge-app` runs the scenarios in real WebViews. Where a case needs a host that
  answers late or never, a recording host stands in for the runtime.

The shared TypeScript packages did not change.

## Configuration

The dedicated `Moonpool_C10_Retirement_API37` AVD, headless with no snapshot
saved; Android 17, API 37, arm64; WebView 145.0.7632.218 with
`WEB_MESSAGE_LISTENER`, `DOCUMENT_START_SCRIPT` and `MULTI_PROFILE`;
JavaScriptEngine 1.1.1; androidx.webkit 1.14.0; offline Gradle 9.6.1 and AGP
9.3.1.

## What WebView does

Measured on this configuration. The retained reports confirm all of it except the
sentences marked with a star, which only runs of changed copies showed.

| Question | Observation |
| --- | --- |
| Who gets the channel object? | Every document at the registered origin, in the main frame as well as in a subframe: a package document, `srcdoc` and a loaded `about:blank`. Not the initial empty document of a frame or of the WebView, not a sandboxed frame and not a foreign page. |
| What names a document? | Its reply object. There is one for each document, and every message of that document brings the same one. A text sent through the reply object of a replaced document reaches nobody. |
| Does the origin name the package? | No. A main document that the page makes itself, `blob:` or `about:blank`, has the package's origin and the channel, but another URL. The result of a `javascript:` address keeps even the URL. All three stay under the package's policy. |
| Which URL is the document's? | The current entry of `copyBackForwardList`. `WebView.getUrl` already gives the URL of a load that the host has started and that is not committed yet. |
| What does `document.open` do? | It keeps the window, the client and the pending calls. It runs the start scripts again. * |
| Does the channel need a reference? | Yes. WebView holds the object in the page only weakly. An adapter that forgot it lost it with a garbage collection, and the page's next call failed. * |
| What does a destroyed WebView do? | Opening a Portal in it throws `IllegalStateException`. |
| How large can a text be? | 4 MiB passed in both directions. No larger one was tried. |

## Results

The first collection follows `pm clear` of the bridge app, so its Portals create
their stores. The repeat collection keeps that data and runs in a new process.
`verify_t40.py` passes 498 checks over both reports.

| Case | Result |
| --- | --- |
| G01 | The offline build and lint pass with no lint error. Both bundles, both adapters and every fixture are packaged byte for byte. The installed APK is the recorded build. |
| G02 | Each missing feature gave `BRIDGE_UNSUPPORTED`, the two manifests `PROTOCOL_UNSUPPORTED`, and the unusable configuration and the closed engine `HOST_RUNTIME_FAILED`: once, on the UI thread and after `prepare` had returned. No record, owner or Profile existed before or afterwards. |
| G03 | The initial empty document and a page at `other.example` had neither name. The first script of a package page found `window.moonpool` with `connect` and nothing else. It was the only global that the same page lacked without a bridge. |
| G04 | The page connected, initialized and pinged, and pinged again after a garbage collection. Its session was exactly the registered one. Every document's first text was its generation, and every later one a frame of that generation. |
| G05 | All 65,536 code units, 1,000 texts in order and one text of 4 MiB arrived unchanged in both directions. The T34 and T36 vectors gave their exact answers, and the request that names its `id` twice gave none. 500 calls and then a request of 4 MiB were answered in order. |
| G06 | A text and a start text were each repeated with one of twelve details changed: the WebView, eight other origins, the frame, the type or a port. Every one was dropped and counted under its own reason, and the unchanged one was accepted. So were a buffer and a port that the page itself sent, and the reply objects of another Portal, of a replaced document and of an ended Portal. |
| G07 | Both texts of the three subframes that have a channel were dropped, and no subframe got an answer or the API. |
| G08 | Six documents followed each other: the entry, a reload, a link, `location.replace`, a form and history. Each got the next generation, was uninitialized and could use id 1 again. The five that were left had 50 calls under way; no later document received an answer to them. `pushState`, a fragment and `document.open` kept the generation, the client and the pending call. |
| G09 | `blob:` and `about:blank` got no generation and the kernel then had no document, also when a load of the package's URL was pending. The next package document got the next generation. The `javascript:` document got one too. |
| G10 | Two texts that the host had sent for the replaced document, one before the replacement and one after it, were dropped on the UI thread. |
| G11 | Three Portals, two of them of one app, had three runtimes and their own answers. Closing one left the others answering. |
| G12 | The pending call and a later one rejected with `-32008`. The closed text came last, after a text that the host had sent just before. A later document in that WebView had neither the channel nor the API. With a channel of the same name put back, it still had no API, so the start script was gone. |
| G13 | In every ending all Portals concerned were inactive first and still had their WebViews. The host behind the bridge failed each time, and the closed text, the detaching and the destruction followed all the same. The runtime ended with a Portal that was closed, refused, retired by its store or never opened, and with one whose WebView had been destroyed. |
| G14 | A runtime that ended by itself ended its Portal once, as `HOST_RUNTIME_FAILED`, while the other Portal kept answering. A document that started in between got no generation. |
| G15 | Three documents each heard exactly the notifications sent after they had initialized. Each handshake answered every change until then: one reported before there was a document, one before it initialized and those told to the document before. |

T36 and T38 changed with T40 and were collected again with the same results as
before: `verify_t36.py` now passes 316 checks, with the new cases A13 and A14, and
`verify_t38.py` 2,861, with the new case of the defect below.

## Defects found and fixed

Two independent reviews, one of the library and one of the tests, looked at a
state that had passed all its checks. Each defect of the library was first
reproduced as a failing check.

- **A later document heard an old environment.** After the color scheme had
  changed, a reloaded page was told the one of the start. The kernel endpoint of
  each document got the configuration of `prepare`. The runtime now keeps the
  Portal's current environment, and a change also counts while no document is
  there.
- **A pending load could admit a document.** The bridge compared `WebView.getUrl`,
  which already names a load that the host has only started. A `blob:` document
  that said its start text in that moment would have got a generation. The bridge
  now asks for the committed entry.
- **A failed opening left its runtime alive.** If `open` threw, for example because
  the WebView had been destroyed since `prepare`, nobody could end the private
  runtime any more.
- **An image could stand in for the entry.** The review of T39 had found this in
  T38's library: with an image registered at the path of an entry that the package
  lacks, the Portal opened an image route as its document. `PortalWeb` now refuses
  it as `IMAGE_ROUTE_CONFLICT`.
- **The tests were weaker than the library.** Changes to the library that would
  have gone unnoticed: a start script that stays after the end, malformed text
  answered in the wrong generation, a listener for every origin, and a private
  runtime that outlives its Portal or its document. The page's garbage collection
  was only assumed, and one helper of the Node tests called a finished promise
  pending. The criteria name what was added.

The review of the library found no way for a foreign, replaced or subframe sender
to reach the kernel, or for host text to reach another document.

The reviews of T54 found two ways for page code to get WebView's raw channel, and so
to send texts past the packaged script. The host still checks each of them like any other.
One led over the call stack and is closed: the script is strict now, and G03 has a page
that tries it. The other leads through a frame of the app's own origin and
[stays open](../native/android/README.md#what-a-mini-app-can-cost-its-host). The host drops
what comes through it, as G07 shows.

Two tests of the tests followed:

- 57 defects were planted in copies of the code, often several at a time: 27 in the
  bridge and T38's library and 3 in the host runtime, run on the emulator, and 27 in
  the two adapters, run by the Node tests. Every one failed a check. One of them
  showed that the garbage collection of G04 had proved nothing: it took only young
  objects, and an adapter that had forgotten its channel passed. The page now waits
  until an object as old as the channel is gone.
- 2,493 single changes were made to a report: each value changed once and each member
  removed once, with 40 samples from every long list. The verifier noticed all but 23:
  the numbers of the runtimes, which only have to differ between Portals, the count of
  the page's global names, the number of lint warnings and the hash of the one asset
  that OkHttp packages.

## Not established

- Navigation containment (§9.2). A forbidden navigation was not stopped, and a `javascript:`
  document got a generation. [T44](android-navigation-verification.md) changed both.
- Provider calls: [T42](android-provider-verification.md). Text that the isolate
  already has when its document ends is still evaluated. In T40 that started nothing.
  T42 compares the document again where a call enters Kotlin.
- A renderer that dies or is replaced, a sandbox process that dies, and a Portal in
  the background ([T46](android-process-loss-verification.md)). Here a runtime ended because the test retired it or closed
  the engine.
- Limits on the size and the number of messages. T54 did that later. Nothing limits their rate (ADR 0061).
- A WebView that really lacks a feature, and a package script that was altered or is
  missing. The scenarios deny the feature to the library; the refusal for the script
  is implemented but needs a build of its own.
- Other WebView versions and physical devices.
- iOS (T41).

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
pnpm run test:native-bundle
python3 native/android/build_t40.py
python3 native/android/verify_t40.py
```

`run_t40.py --run first` and `--run repeat` collect new reports. They
need the ownership record described in the
[T36 verification](android-host-runtime-verification.md#reproduce). Verifying the
retained reports needs no device.
