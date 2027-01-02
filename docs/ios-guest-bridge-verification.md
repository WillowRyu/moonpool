# T41 — iOS guest bridge verification

Date: 2026-12-23 (Asia/Seoul)
Status: T41 criteria pass in two collections on one simulator configuration.
T42 changed the shared host bundle, so its reports and those of T37 were collected
again, with Xcode 27.0 ([T42 evidence](android-service-verification.md#results)). T43
connected providers and native services to this bridge and collected them once more
([T43 evidence](ios-service-verification.md#results)). The numbers below are those of T41.
[T52](ios-security-verification.md) moved the message handler out of the page's script world. What that changed is marked below.
Design: [ADR 0044](adr/0044-bind-the-ios-guest-channel-to-one-documents-key.md) (accepted).
Code and criteria: [native/ios](../native/ios/README.md#t41-guest-bridge).

A mini app's page and the shared kernel now exchange real messages on iOS too, and
the page finds the same `window.moonpool` as on Android. The bridge does not
contain navigation by itself. SPEC §9.2 is met since [T45](ios-navigation-verification.md).

## What was built

- `MoonpoolGuestBridge`, a new Swift package. `BridgedPortals` opens a Portal with
  its private runtime. `GuestChannel` checks every message against WebKit's own
  metadata and binds the traffic to one document. `guest-adapter.js` runs before the
  page and gives it `window.moonpool.connect()`.
- `MoonpoolHostRuntime` (T37) served one document. It now serves one after another,
  ends each before the next, numbers them itself and can send notifications.
- `MoonpoolPortalWeb` (T39) can check a package without opening it, requires a
  manifest for protocol `0.2`, installs a bridge between the store gate and the load,
  reports every new document to it, and ends it before the WebView.
- The bridge app runs the scenarios in real WebViews. Where a case needs a host that
  answers late or never, a recording host stands in for the runtime.

The shared TypeScript packages did not change.

## Configuration

| Item | Value |
| --- | --- |
| Device | Dedicated `Moonpool C10 Retirement` simulator (iPhone18,1), booted only for the runs |
| OS | iOS 26.4.1 (23E254a), arm64 simulator |
| Build | Xcode 26.4.1 (17E202), Swift 6.3.1, simulator SDK 26.4, target `arm64-apple-ios17.0-simulator`, Swift 6 language mode |

## What WebKit does

Measured on this configuration. The retained reports confirm all of it except the
sentences marked with a star, which only a probe app or a run of a changed copy
showed.

| Question | Observation |
| --- | --- |
| Who gets the handler? | Every frame of the page, also a sandboxed one, and every document that the WebView shows later. This is so for a handler in the page's script world, where it was until T52. |
| What names a document? | Nothing. A message brings its frame, that frame's origin and its URL. Only the answer belongs to the document that sent it. A script that the host evaluates runs in whatever document the frame has by then. * |
| Does the order of messages separate two documents? | Only if both run in one process: then the last message of the old one comes before `didCommit`, and the first of the new one after it. WebKit changed the process after a `blob:` document and with `history.go(-2)`. Then messages of the old document arrived after the new one had started, also when both had the same URL. |
| What does the page cache give back? | The same window, without running the start script again. `didCommit` comes before anything that the document sends. The page is told `visibilitychange`, then `pageshow`; answers that were given meanwhile settle after that. |
| Which documents does WebKit not report? | The result of a `javascript:` address. It has a new window at the package's URL and origin. The navigation delegate is not asked about it either. * |
| Can a replaced page still speak? | Yes, while its process ends its work. A package page that kept saying the start text did so after WebKit had reported the `blob:` document that replaced it. |
| Does the origin name the package? | No. A `blob:` document has the package's origin and another URL. A main `about:blank` has no origin. |
| Does the URL? | Not once the app's code has worked on it. A package frame inside a `blob:` document opened that document, which gave it the frame's URL, and `history.replaceState` then chose another one. The page cache gave it back with that URL, and `didCommit` reported it. * |
| What does `document.open` do? | It keeps the window, the client and the pending calls, removes every listener, and runs the start script again. * |
| What happens to a message whose handler has gone? | A later one is refused by WebKit. One that is on its way is answered with `undefined`. * |
| How large can a text be? | 4 MiB passed in both directions. No larger one was tried. |

## Results

The first collection installs the app anew, so its Portals create their stores.
The repeat collection keeps that data and runs in a new process. `verify_t41.py`
passes 823 checks over both reports, and 830 since T52.

| Case | Result |
| --- | --- |
| IG01 | The three libraries and the app built without warnings in the Swift 6 language mode, and no source changed meanwhile. The client and host bundles and both adapters are packaged byte for byte. The installed app is the recorded build. |
| IG02 | A manifest for `0.1` and one without a version gave `protocolUnsupported`, an unusable configuration and a closed engine `hostRuntimeFailed`. No record or store existed before or afterwards, and no scheme handler was made. |
| IG03 | The initial empty document and a page at `other.example` had the handler but no API, and what they sent was refused. The first script of a package page found `window.moonpool` with `connect` and nothing else. It was the only global that the same page lacked without a bridge. The runtime was configured before the page was requested. Since T52 no page has the handler. |
| IG04 | The page connected, initialized and pinged, and pinged again after a garbage collection. Its session was exactly the registered one, with a quote, a backslash and an emoji in the host's name. Every start text was answered with a generation and a key that no other document had. |
| IG05 | All 65,536 code units from the page and every Unicode scalar from the host arrived unchanged, and so did 1,000 texts in order and one text of 4 MiB in both directions. The T34 and T36 vectors gave their exact answers. The request that names its `id` twice gave none, and the one whose names differ only in an unpaired surrogate gave one. 500 calls and then a request of 4 MiB were answered in order. Since T54 a hundred of them are pings and the others ask for a profile, because the client lets a page have no more than 100 pings unanswered, and the last has exactly the 4,194,304 code units that a text may have. |
| IG06 | A text, a request for host text and a start text were each repeated with one of 17 details changed: the WebView, the scheme, the host, the port, the frame or the type. Every one was refused and counted under its own reason, and the unchanged one was accepted. The keys of a second Portal of the app, of another app's Portal, of a replaced document and of an ended Portal opened nothing. A start text without a new document ended the admitted one. Since T52 the changed types do not get to the host. |
| IG07 | Five subframes had the handler: a package document, `srcdoc`, a loaded and an initial `about:blank`, and a sandboxed one. All that they sent was refused, also with the key of the main document, and none had the API. Since T52 none of them has a way to send anything. |
| IG08 | Seven documents followed each other: the entry, a reload, a link, `location.replace`, a form, history and a load by the host. Each got the next generation, was uninitialized and could use id 1 again. The six that were left had 50 calls each under way; no later document received an answer to them. `pushState`, a fragment and `document.open` kept the generation, the client and a pending call. |
| IG09 | `blob:` and `about:blank` got no generation, also while the next package document was loading, and the kernel then had no document. A page that went on saying its start text did so 80 times while the `blob:` document was shown, and got nothing. The next package document got the next generation. The `javascript:` document got none, and the generation before it ended. |
| IG10 | A text that the document had not asked for yet, one that the host sent after the replacement, and one that the kernel had spoken before it were dropped on the main thread. |
| IG11 | Three Portals, two of them of one app, had their own runtimes, keys and answers. Closing one left the others answering. |
| IG12 | The pending call and a later one rejected with `-32008`, and a text that the host had sent just before was still received. A later document in that WebView had neither the handler nor the API. |
| IG13 | In every ending all Portals concerned were inactive first, and their WebViews still showed the page when their bridges ended. The runtime ended with a Portal that was closed, let go, refused, retired by its store or cancelled while it opened. |
| IG14 | A runtime that ended by itself ended its Portal once, as `hostRuntimeFailed`, while the other Portal kept answering. A document that started after its host side had ended got no generation. |
| IG15 | Three documents each heard exactly the notifications that were sent after they had initialized, and none for a generation that had ended. Each handshake answered every change until then. |
| IG16 | `history.back()` gave the first document back with its window. When the page's own `pageshow` listener ran, its old client was closed and `connect()` gave another. The call that had been pending rejected with `-32008`. The new client began with id 1 in the third generation. |
| IG17 | After a change of the process, 78 to 81 texts of the old document, and as many requests, came after the new one had started, with the same URL and with another one. All were refused. |
| IG18 | With a request open and a call unanswered, a Portal that was closed and one that was only let go were released with their WebViews, bridges and hosts. With a real runtime behind it, that one was released too. |

T37 and T39 changed with T41 and were collected again. `verify_t37.py` now passes 331
checks, with the new cases I13 and I14. `verify_t39.py` passes 5,569. That is 102
fewer than before, because the digests of all sources are one check now and no longer
one each.

## Defects found and fixed

Two reviews, one of the library and one of the tests, looked at a state that had
passed all its checks. The reviewers were separate agents that read the code and the
specification without knowing how the work had gone. They ran the same model as the
author, so they can share its blind spots. What they found in the library was first
reproduced as a failing check, on the simulator where the behavior is WebKit's.

- **A replaced page could still get a generation.** Every commit opened a place for
  one start text, and the URL was checked only when that text came. So a package
  page that went on saying it was admitted after a `blob:` document had taken its
  place. The retained reports show such texts arriving. The bridge now decides at the
  commit whether it expects a document.
- **A `javascript:` document left the old generation alive.** WebKit does not report
  that document. The bridge refused its start text and did nothing else, so the
  document it had replaced stayed the admitted one. Such a start text now ends it.
- **A made-up event closed a healthy client.** Page code can dispatch a `pageshow`
  event that claims to come from the page cache. The adapter believed it, and
  `connect()` then waited forever. Only an event of the browser counts now.
- **The texts promised a check that nobody makes.** They said that the kernel checks
  the whole manifest before the guest loads. The packaged host bundle does not
  contain that parser, on neither platform. The texts say so now, and the plan gives
  the task to T42 and T43.
- **The tests were weaker than the library.** Changes to the library that would have
  gone unnoticed: guest text whose unpaired surrogates are replaced on the way to the
  kernel, a host name that is put into the configuration without JSON escaping, a
  decision about a `blob:` document while the next one is loading, a bridge that
  outlives its Portal, an adapter that knows only the first return from the page
  cache, and a refused environment change while a document is there. The verifier
  could not tell the first collection from the repeated one, and a source that
  changed during the build was recorded as built. The criteria name what was added.

The final collection found one more flaw of the tests. On the busy computer the app
once read a new document before the answer to its start text had reached the page, so
a check failed although the bridge was right. With that answer held back for 0.4
seconds the same check failed again. The app now waits for the answer, and with it
held back as long every stage passes.

Apart from the first two, and from what is said below about earlier iOS versions, the
review of the library found no way for a foreign, subframe, replaced or ended sender
to reach the kernel, and none for host text to reach another document.

Two tests of the tests followed:

- 70 defects were planted in a copy of the three libraries and switched on one at a
  time on the simulator, and 52 in the two adapters, run by the Node tests. All but
  two failed a check. Those two change nothing that can be observed here: a strong
  reference to the WebView in a bridge that the Portal lets go of anyway, and a Swift
  task of its own for each host text, whose order Swift does not promise but kept.
- 3,952 single changes were made to a report: each value changed once and each
  member removed once, with 40 samples from every long list. The verifier noticed all
  but 65: how often a page asked for host text, which depends on timing; the numbers of
  the runtimes, which only have to differ between Portals; how many texts were dropped
  after a document had been left, as long as they become more; the count of the page's
  global names; whether a `blob:` document came from the page cache; and the recorded
  versions of the tools.

## Not established

- Validation of the whole manifest (§7) before the guest loads. The host checks
  `manifestVersion`, `id`, `entry` and `protocolVersion`. An unknown permission scope,
  for example, is not refused yet. T43 has to run the kernel's parser, which the
  shared host bundle contains since [T42](android-provider-verification.md).
- Navigation containment (§9.2). Since [T45](ios-navigation-verification.md) a forbidden navigation ends
  the Portal, so no `blob:` document can take the place of a page any more.
- Provider calls (T43). Text that the runtime already has when its document ends is
  dropped before it is evaluated, but the one that is being evaluated is not. T43 has
  to compare the document again where a call enters Swift.
- A web process that ends, and a Portal in the background. [T47](ios-process-loss-verification.md) did that later.
- Limits on the size, the number and the rate of messages. [T55](ios-capacity-verification.md) added them.
- A package script that was altered or is missing. The refusal is implemented but
  needs a build of its own.
- Other iOS versions and physical devices. The origin that a message brings is that of
  the document that is in the frame by then. WebKit's source shows that iOS 26.4
  refuses a sender of another origin and that earlier versions do not, so the minimum
  version (T60) matters here. And an iOS 27.0 simulator let the script of a closed
  WebView run on ([cause and extent](ios-ended-page-verification.md)). On iOS 27.3, where
  [T55](ios-capacity-verification.md#configuration) ran the suite once more, IG17 differs: WebKit keeps the
  page that is gone back to, so the same document returns instead of a new one in a
  process of its own. It gets a new generation, and the late texts of the page in between
  reach nothing there either.

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
pnpm run test:native-bundle
python3 native/ios/build_t41.py
python3 native/ios/verify_t41.py
```

`verify_t41.py` compares the retained reports with the current sources, so it fails
after any of them changed. To collect new reports, see the
[README](../native/ios/README.md#build-collect-and-verify-the-bridge-app).
