# T47 — Lost processes and hidden Portals on iOS

Date: 2026-12-26 (Asia/Seoul)
Status: verified on the simulator. Two collections pass 345 checks on iOS 26.4.1. A check on an iPhone is put off (T60).
Design: [ADR 0052](adr/0052-end-an-ios-portal-whose-page-is-lost.md) (proposed). It carries out SPEC §4.9, §6.4 and §9.2 and
changes no rule.
Code and criteria: [native/ios](../native/ios/README.md#t47-lost-processes-and-hidden-portals).

When the process of a page ends, its Portal ends like any other and its host is told once. The host can open the app
again at once. Until now WebKit loaded the page again by itself, once, and then left an empty view, and the host
heard of neither. This is the iOS side of [T46](android-process-loss-verification.md).

## What was built

- The library's guard, which already watches the page, answers `webViewWebContentProcessDidTerminate`. It ends the Portal
  as `rendererGone`.
- A lost page is not replaced by a blank document, because that would start another process.

Nothing else changed in the library. A hidden Portal needed no code: WebKit hides the page of a view that leaves its window.
The shared TypeScript packages did not change.

## Configuration

As for [T41](ios-guest-bridge-verification.md): Xcode 27.0, the dedicated simulator "Moonpool C10 Retirement", iPhone 17 Pro,
iOS 26.4.1. The same scenarios ran once on iOS 27.3 in another simulator of this project. That run is not retained.

The tests end WebKit's processes with `SIGKILL` from inside the app. The simulator allows this, and nothing crashes. While the
app is suspended, `run_t47.py` does it. The process numbers come from WebKit's private `_webProcessIdentifier`,
`_networkProcessIdentifier` and `_gpuProcessIdentifier`, in test code only.

## What WebKit does

Measured with a probe app, on iOS 26.4.1 and 27.3 with the same results unless the table says otherwise. The probe is not in the
repository. The retained reports confirm the table, except for the rows marked with a star.

| Question | Observation |
| --- | --- |
| Which views share a process? | None of four, also not two of one app. WebKit does not promise that. |
| What does WebKit do if nobody handles the loss? | It loads the page again by itself. If the next process ends within a second or two, the view stays empty. A view outside its window is loaded again once it is back. * |
| What has happened before the callback? | The page's requests to the scheme handler are stopped, and the app's open questions to the page have failed. |
| Can a message of the page still come after it? | None in 9 trials with up to 18,000 messages sent. * |
| What is allowed in the callback? | To let go of the view, and to open another one of the same app. |
| What does a blank document do then? | It starts a new process. * |
| What about a view that has loaded nothing? | It gets a new process with its first load. * |
| What if the network process ends, which all pages share? | No page ends. Open IndexedDB connections are closed. * On 26.4.1 the same document could not open a new one, on 27.3 it could. * `localStorage` works on, but values written about 0.3 seconds before were lost. * |
| What if the GPU process ends, which all pages share? | Nothing at first. When it had ended for the third time within 3 seconds, WebKit ended every page of the host app and gave no reason. By WebKit's source it counts for 30 seconds. |
| What does WebKit say of a page that hangs? | Nothing within 8 seconds. * Other pages go on, also of the same app. |
| When is a page hidden? | When its view is outside the window, or the app is in the background. Not with `isHidden`. |
| What does a hidden page still do? | It runs, its timers fire about once a second, and messages arrive in both directions. |
| Does the simulator suspend anything in the background? | The host app, after two or three seconds. Not a page: its timers went on. * |
| Does `inactiveSchedulingPolicy` matter? | The default and all three values behaved alike for 12 seconds. The default was `none`. * |

## Results

Two collections, the second on the data of the first.

| Case | Result |
| --- | --- |
| IQ02 | The first Portal ended once. Its provider had been called four times and was not called again, although almost all of 200 calls had reached the runtime. WebKit had taken 170 requests back in one collection and 105 in the other. The other Portals and the host's page went on, and four pages had four processes. A WebView that the test still held stayed empty and got no process when it was shown again. |
| IQ03 | The host began to open the app again in the listener of the loss and showed a page of its own there. The new Portal started from generation 1, had to initialize, and found what the app and the page had stored. |
| IQ04 | A process ended while the first document was held back. No document was admitted. A Portal without a bridge ended in the same way. |
| IQ05 | The host heard nothing of Portals that it had closed or let go of. When two processes ended at once and it closed both at the first news, it heard of one. Five losses in a row gave five new sessions. |
| IQ06 | One page hung. Pages of the same app and of another went on, the app opened again, and the process ended. |
| IQ07 | The hidden page counted two or three ticks of a timer of 50 ms in three seconds. Its pending call got its answer, its session went on, and its next document was hidden from the start. A Portal with `isHidden` in its window counted as seen. |
| IQ08 | In the background a pending call was answered, a lost Portal ended and its app opened again. Then the system suspended the host app for five seconds, and a process ended meanwhile. The host heard of it once when the app ran again. |
| IQ09 | The network process ended. A pending call got its answer, the page loaded again, and what it had stored a second before was there. |
| IQ10 | The process ended while the host was asked about a link, while a request to close waited for a page that was too busy, and while another opening of the app was at its last question. Each Portal ended once. The late answer and the request did nothing to the app's next Portal. |
| IQ11 | The GPU process ended three times. After the first two both Portals went on. After the third both ended, though only one had painted. Both apps opened again and could paint. |

These collections used the final code, also for everything that shares it:

| Task | Checks | Before |
| --- | --- | --- |
| [T39](ios-loader-verification.md) | 5,569 | 5,569 |
| [T41](ios-guest-bridge-verification.md) | 823 | 823 |
| [T43 providers](ios-provider-verification.md) | 207 | 207 |
| [T43 services](ios-service-verification.md) | 3,329 | 3,329 |
| [T45](ios-navigation-verification.md) | 1,486 | 1,486 |

## Defects found and fixed

Two agents reviewed the first version independently, one of them for security only. Neither found a defect in the
library, nor a way for a mini app to go on after the end of its Portal. They found:

- **All Portals can end together.** The first ADR said that the loss of a page concerns one Portal, and did not know WebKit's
  GPU process. Measured afterwards, it is as the table says. ADR 0052 and the README now name it and say what a host should
  do. IQ11 is new.
- **A page can cause the refusal at will.** The comments only invited the host to open the app again. They now say that it has
  to limit that.
- **Cases that proved less than they said.** IQ02 did not show that calls were still waiting at the end. IQ05 did not say whether a
  process had really ended, and looked at a WebView out of the window, where WebKit never loads a page again. IQ04
  did not look at the state of the Portal without a bridge.
- **Moments that were missing**: a link, a request to close and another opening under way (IQ10), and a host app that is suspended
  (IQ08).
- **Words.** The ADR said that the simulator never suspends an app. It does.

Found before the reviews: a blank document started a new process for a page that was gone.

The planted defects are 17 changes of the library, such as a loss that is ignored, a page that is loaded again, a runtime that
goes on, a host that is told too early or twice, or a late answer that ends another Portal. The cases notice all of them. One
was planted twice, because its first form did nothing.

## Not established

- An end by the system for lack of memory, and a page that really crashes. The signal ends the process in the same
  way for WebKit.
- **The host app's own memory.** The private runtimes run in the host app. By the code, a mini app that sends enough can use
  up that memory, and then the host app ends. At that time nothing prevented it, and requests to services that waited for their
  turn stayed in memory too, also those of a lost page. [T55](ios-capacity-verification.md) has set limits since.
- **Whether a page can make the GPU process end.** If it can, one mini app ends the Portals of all others (T60).
- What an iPhone does with hidden pages. The simulator never suspends one. Whether an answer reaches a hidden page at once or when
  it is shown again belongs to T60.
- Older versions of iOS. The packages build for iOS 17. The security review read in WebKit's bug tracker (277531) that WebKit may
  not have reported pages that ended because of the GPU process before August 2024. T60 decides the oldest version.
- A page that hangs is not noticed. The host's user has to close it. What becomes of its process differs between the
  versions of iOS ([measurements](ios-ended-page-verification.md)).
- When exactly a page's own storage is safe. [ADR 0053](adr/0053-keep-what-a-mini-app-was-told-is-stored.md) says what the host's storage promises.
- Two pages in one process. WebKit then tells every view, and each Portal would end. It did not happen here.
- How many Portals a device carries (T60). Since [T55](ios-capacity-verification.md) the library ends hidden ones itself.
- Other iOS versions and an iPhone (T60).

## Reproduce

```bash
pnpm run build:native
python3 native/ios/build_t41.py
python3 native/ios/run_t47.py --run first
python3 native/ios/run_t47.py --run repeat
python3 native/ios/verify_t47.py
```

The runs need the simulator of `local-results/ios-ownership.json`, as
[described for T41](../native/ios/README.md#build-collect-and-verify-the-bridge-app). Verifying the retained reports needs no device.
