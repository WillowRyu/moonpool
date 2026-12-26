# T47 — Lost processes and hidden Portals on iOS

Date: 2026-12-26 (Asia/Seoul)
Status: STATUS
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

The tests end WebKit's processes with `SIGKILL` from inside the app. The simulator allows this, and nothing crashes. The process
numbers come from WebKit's private `_webProcessIdentifier` and `_networkProcessIdentifier`, in test code only.

## What WebKit does

Measured with a probe app before the change, on iOS 26.4.1 and 27.3 with the same results. The probe is not in the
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
| What does WebKit say of a page that hangs? | Nothing within 8 seconds. * Other pages go on, also of the same app. |
| When is a page hidden? | When its view is outside the window, or the app is in the background. Not with `isHidden`. |
| What does a hidden page still do? | It runs, its timers fire about once a second, and messages arrive in both directions. |
| Does `inactiveSchedulingPolicy` matter? | All four settings behaved alike for 12 seconds. The default was `none`, not `suspend`. * |

## Results

Two collections, the second on the data of the first.

RESULTS

These collections used the final code, also for everything that shares it:

| Task | Checks | Before |
| --- | --- | --- |
SHARED

## Defects found and fixed

FOUND

## Not established

- An end by the system for lack of memory, and a page that really crashes. The signal ends the process in the same
  way for WebKit.
- **The host app's own memory.** The private runtimes run in the host app. By the code, a mini app that sends enough can use
  up that memory, and then the host app ends. Nothing prevents it before T53.
- What an iPhone does with hidden pages and with an app in the background. A simulator never suspends either. Whether an answer
  reaches a hidden page at once or when it is shown again belongs to T60.
- A page that hangs is not noticed. The host's user has to close it. What becomes of its process differs between the
  versions of iOS ([measurements](ios-ended-page-verification.md)).
- What a page has written to its storage right before a loss. Writes about 0.3 seconds before the end of the network process were lost,
  those a second before were kept. T48 decides what the host's own storage promises.
- Two pages in one process. WebKit then tells every view, and each Portal would end. It did not happen here.
- How many Portals a device carries, and which hidden ones the system ends first (T53).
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
[described for T41](../native/ios/README.md#build-collect-and-verify-t41-t43-t45-and-t47). Verifying the retained reports needs no device.
