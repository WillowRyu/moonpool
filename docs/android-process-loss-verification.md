# T46 — Lost processes and hidden Portals on Android

Date: 2026-12-26 (Asia/Seoul)
Status: verified. Two collections pass 412 checks on Android 17 / WebView 145.0.7632.218.
Design: [ADR 0051](adr/0051-end-the-android-portals-of-a-lost-process.md) (proposed). It carries out SPEC §4.9, §6.4 and
§9.2 and changes no rule.
Code and criteria: [native/android](../native/android/README.md#t46-lost-processes-and-hidden-portals).

The host app survives when the process of a mini app's pages or of the private runtimes ends. The Portals
concerned end like any other, and the host can open the app again at once. A hidden Portal rests.

## What was built

- `PortalWebViewClient.onRenderProcessGone`, which ends the Portal as `RENDERER_GONE` and which no host can
  replace. A WebView that is bound to a store has the same answer before and without a Portal.
- A runtime hears of the end of its isolate, also when it has nothing to do. `MoonpoolHostEngine` closes when its
  process has ended, and `isClosed` says so to whoever is told of it. A runtime that used up its memory, which ends
  the engine for all, ends its Portal as `HOST_MEMORY_EXCEEDED`, so the host knows which app it was.
- `BridgedPortal.notifyLifecycle` pauses and resumes the WebView, besides telling the page.
- The steps of an end go on after any exception, also a checked one.

The shared TypeScript packages did not change.

## Configuration

As for [T40](android-guest-bridge-verification.md#configuration): the dedicated
`Moonpool_C10_Retirement_API37` AVD, Android 17, WebView 145.0.7632.218, `javascriptengine` 1.1.1.

## What WebView does

Measured with a probe app before the change. The probe is not in the repository. The retained reports confirm the
table, except for the rows marked with a star.

| Question | Observation |
| --- | --- |
| Which views share a process? | All of one Profile, so all Portals of one app. The host's own WebViews have another. |
| Who hears of its end? | Every view of the process, on the UI thread, one after the other. By WebView's documentation, the app ends unless all answer true. A view that was destroyed meanwhile hears nothing. * |
| What is allowed while it asks? | To destroy the view and its siblings, and to open a new one of the same app. |
| What is left of the view? | It can load again, in a new process. * Messages that the page had sent can still arrive. * |
| Does a view without a page have a process? | Yes. In the first 20 to 60 ms after it was made there is none to end. * |
| What does WebView say of a page that hangs? | Nothing within 13 seconds, also after a touch or a navigation. * The other pages of the app hang too. |
| When does that process end? | Soon after its last view was destroyed. A view made in the same UI task joins it and never loads. One made in the next task loads. * |
| Does the page know that it is hidden? | If the app goes to the background or the view is detached. Not if the view is only `GONE`. * After `onPause` it does. |
| What does a hidden page still do? | It runs, its timers fire once a second, and messages arrive in both directions. |

By the code of `javascriptengine` 1.1.1, an isolate that uses too much memory ends the process of all isolates. It is
told of the memory, and the others that the process is gone.

## Results

Two collections, the second on the data of the first.

| Case | Result |
| --- | --- |
| Q02 | Two Portals of one app, each with a call under way, ended once each. The runtime was retired and the WebView still there when the host was told. The provider of the first had been called twice in one collection and six times in the other, and was not called again. The Portal of the other app and a page of the host went on. |
| Q03 | The host prepared the app in the listener of the first loss. The new Portal started from generation 1, had to initialize, and found what the app and the page had stored. A Portal prepared earlier opened in the listener itself. |
| Q04 | The process ended while the first document was still being served, and that document was never admitted. It also ended under two views that got no Portal, one because its bridge failed and one because its store was refused. The host app went on. |
| Q05 | A listener threw an `IOException` for both Portals, and so did both bridges and their hosts. Both ended completely. A runtime whose listener threw one retired. |
| Q06 | One page hung, then one with a second Portal beside it, which hung as well. After the Portals had closed, the app opened again and answered. |
| Q07 | The hidden page counted three ticks of a timer of 50 ms in three seconds. Its pending call got its answer and its session went on. The next document of the Portal was hidden from the start. The other Portal of the app heard nothing. |
| Q08 | The same with the whole app in the background. An app whose process ended there was opened again there and was visible once the app came back. |
| Q09 | An idle Portal ended when its isolate did. The engine started another runtime afterwards. |
| Q10 | The engine ended five times. Its Portals ended, one of them while the provider of an older one still blocked that one's runtime, and a prepared one did not open. From the first listener the host connected a new engine, which opened both apps with their data. After a report of too much memory only the Portal concerned ended as `HOST_MEMORY_EXCEEDED`. An engine whose last Portal was just closing answered `close`, and one without Portals was found lost by the next preparation. |

These collections used the final code, also for everything that shares it:

| Task | Checks | Before |
| --- | --- | --- |
| [T36](android-host-runtime-verification.md) | 320 | 320 |
| [T38](android-loader-verification.md) | 3,139 | 3,139 |
| [T40](android-guest-bridge-verification.md) | 626 | 620 |
| [T42 part 1](android-provider-verification.md) | 390 | 384 |
| [T42 part 2](android-service-verification.md) | 2,718 | 2,712 |
| [T44](android-navigation-verification.md) | 1,146 | 1,140 |

## Defects found and fixed

Two agents reviewed the first version independently, one of them for security only. Neither found a way for a mini app
to go on after the end of its Portal, nor for the end of an old engine to harm a new one. They found:

- **The host could not tell who had ended the engine.** One mini app can use up the memory of its runtime and so end the
  Portals of all apps. All ended as `HOST_RUNTIME_FAILED`, so a host would have opened them all again, that one
  too. Now that one ends as `HOST_MEMORY_EXCEEDED`. At that time nothing prevented it. [T54](android-capacity-verification.md) has set limits since.
- **One Portal could hold up the others.** After the loss of the engine each runtime first retired all of them in turn.
  One whose provider blocked kept the others alive on the screen. Now each hears of the end by itself.
- **`engine.close { … }` could stay without an answer**, if the last runtime had closed just before the news of the end
  came. The new round of Q10 failed before the correction.
- **`prepare` could answer twice**, if the engine ended while a runtime was being started. Starting now happens under the
  engine's lock. No case shows this moment.
- **Checked exceptions** ended the work in three more places: in the bridge, in a runtime's listener, and in a bridge that
  cannot be installed. A listener of the host that fails is now also logged.
- **Cases that proved less than they said.** Q03 never opened a Portal while the host was told, Q04 did not show that no
  document had been admitted, the exception of a bridge in Q05 never reached the library, and in Q10 no
  provider held a runtime. A round of Q10 could also hear a runtime of the round before.
- **Words.** The README spoke of a refused WebView as if it could not end the app.

Found before the reviews: too much memory in one isolate was first taken for the end of that one only, and a failed
evaluation could bring the news before the engine was closed. The host could then connect no new one.

The planted defects are 14 changes of the library, such as a loss that is ignored, an engine that is not released, a
view that is never resumed, or a host that is told too early. The cases notice all of them. Three were left out,
because WebView or the exception would end the host app: another answer than true, no answer for a view without a Portal,
and catching only unchecked exceptions.

## Not established

- A crash, or an end by the system for lack of memory. The process of the pages was ended with WebView's own
  `terminate()`, and the engine's by the code that its library runs when Android reports the process as gone. The
  maintainer had reported repeated crash dialogs, so nothing was killed or made to fail.
- That a mini app can really use up the memory of its runtime. By the code, texts that are large enough do it, and
  then every Portal of the host ends. The cases report this end to the runtime in place of the engine: once as
  the engine's own callback, once as a failed evaluation. Within the limits of T54 three mini apps did not get that far.
- The host app's own memory. Nothing catches an `OutOfMemoryError`. T54 has limited what a page can make the host app hold.
- A device on which WebView runs its pages in the host's process. There, no answer to a lost page can help (T59).
- What a page still does after a long time in hiding. Chromium slows its timers further after some minutes.
- What a host app without this code suffers. That is known from WebView's documentation and was not tried.
- A page that hangs is not noticed. The host's user has to close it.
- How many Portals a device carries, and which hidden ones the system ends first. T53 and T54 have measured that.
- The same on iOS. [T47](ios-process-loss-verification.md) did that later.
- Other WebView versions and physical devices (T59).

## Reproduce

```bash
pnpm run build:native
python3 native/android/build_t40.py
python3 native/android/run_t46.py --run first
python3 native/android/run_t46.py --run repeat
python3 native/android/verify_t46.py
```

The runs need the emulator of `local-results/android-ownership.json`, as
[described for T40](../native/android/README.md#build-collect-and-verify). The script brings the app back from the
background, because Android does not let it return by itself. Verifying the retained reports needs no device.
