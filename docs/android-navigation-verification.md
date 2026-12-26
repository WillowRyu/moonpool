# T44 — Android navigation and closing verification

Date: 2026-12-26 (Asia/Seoul)
Status: verified. Two collections pass 1,140 checks on Android 17 / WebView 145.0.7632.218.
Design: [ADR 0049](adr/0049-end-an-android-portal-that-tries-to-leave.md) (proposed). It touches SPEC §9 and added two
sentences to §9.2, which the maintainer approved.
Code and criteria: [native/android](../native/android/README.md#t44-navigation-and-closing).

A mini app on Android can no longer leave its package. A Portal whose guest tries to is ended,
alone (SPEC §9.2). A mini app can ask its host to close it (§6.2). With this, the
Android library has guards for everything that §9.1 and §9.2 ask before a guest loads.

## What was built

- `NavigationGuard` in `portal-web`. Three places report to it: WebView's question about a
  navigation, each request of a main document, and the reports of the package's own policy.
- A second policy in every response of the package loader, so that a blocked frame or form is reported
  and a blocked `fetch` or worker is not.
- A ticket for each main document that the loader serves. The bridge of T40 admits a document only
  with one, in place of its look at the URL.
- `ExternalLinks`, the host's policy for links that the user taps.
- `portal.close` through the shared kernel, the host runtime and `BridgedPortals.prepare`.

The shared TypeScript packages did not change: the kernel had `portal.close` since v0.1, and the
Android adapter now gives it a handler.

## Configuration

As for [T40](android-guest-bridge-verification.md#configuration): the dedicated
`Moonpool_C10_Retirement_API37` AVD, Android 17, WebView 145.0.7632.218.

## What WebView does

Measured with a probe app, in 178 cases: 116 ways to leave a document, each while the host only
watched, cancelled or destroyed the WebView at once, 16 for the ticket, and 46 after the reviews. The
probe is not in the repository. The retained reports confirm the table, except for the rows marked with a star.

| Question | Observation |
| --- | --- |
| When is `shouldOverrideUrlLoading` asked? | Before every `GET` of the main frame that a page starts, with any scheme, also from a frame, for a form and for a new window. Before a navigation of a frame only if its scheme is not HTTP, `about:` or `javascript:`. |
| When is it not asked? | For a `POST`, for a page that the host loads, for a page that is fetched ahead, and for `javascript:`. Nor for back and forward. * |
| Can the WebView be destroyed in the middle of the question? | Yes, in all cases tried. * |
| What does `true` leave behind? | The old document, running, and no request. |
| What does the host learn of a frame or form that the policy stops? | Nothing, unless the policy has a `report-uri`. Then a `POST` to it arrives as an ordinary request, also for a sandboxed frame without scripts. |
| Can a page weaken that policy with one of its own? | No. Policies only add up. * |
| When does that report not arrive? | If it would hold more than 64 KiB. It contains the page's address, which `history.replaceState` can make that long. And if the frame around the frame that was stopped is removed at once. * |
| What is a tap? | `hasGesture` stays true for about five seconds after it, for one navigation. Of 400 that followed a tap, only the first had it. |
| What does Chromium refuse by itself? | A new window without a tap, and `data:`, `file:`, `content:`, `chrome:`, `view-source:` and `filesystem:` in the main frame. It tells the page's console and not the host. |
| Which document can read the `Server-Timing` header of its response? | Only the one made from it, already in a start script. A `javascript:`, `blob:` or `about:blank` document has no response. |
| What follows an own page that is missing? | A page at `chrome-error://chromewebdata/`, without the channel. |

## Results

Two collections, the second on the data of the first. The ways, the addresses and what each page
must have done come from the sources and not from the reports.

| Case | Result |
| --- | --- |
| N01 | 13 moves inside the package, each to a second document that starts from nothing. |
| N02, N03 | 35 ways of the main document and 18 of frames, embedded pages and forms ended their Portal, once, with `NAVIGATION_FORBIDDEN`. The two Portals next to each went on. The only request for another origin was that of the page fetched ahead. The loader answered it with 403. |
| N04 | 21 ways left the document and its session as they were. |
| N05 | Five kinds of tapped links reached the host once each, after WebView had its answer. A refusal, an exception, a second address after the same tap and eleven other ways ended the Portal. |
| N06 | Calls that waited when the Portal ended reached no provider, and no answer was sent. |
| N07, N08 | A `javascript:` document had the URL of the page and no bridge. The next page had one. So had the first page after an error page, once the host loaded it. |
| N09 | Six requests with every kind of reason came through exactly, each after its answer. A dismissal that came late closed the Portal that had asked, while a newer one of the same app went on. |
| N10 | A foreign page that the host loaded ended the Portal. The three settings were off. |

These collections used the final code, also for everything that shares it:

| Task | Checks | Before |
| --- | --- | --- |
| [T36](android-host-runtime-verification.md) | 320 | 320 |
| [T38](android-loader-verification.md) | 3,139 | 3,089 |
| [T40](android-guest-bridge-verification.md) | 620 | 616 |
| [T42 part 1](android-provider-verification.md) | 384 | 374 |
| [T42 part 2](android-service-verification.md) | 2,712 | 2,702 |

T38 counts the header of the policy twice, once for each part. The reports of iOS cover nothing that
changed.

## Defects found and fixed

Two agents reviewed the change without knowing each other's work, one in general and one for
security. Neither found a way to show a document of another origin, to get a bridge for a document that the
loader did not serve, or to end a Portal of another app.

- **A host's exception could end the host app.** Kotlin does not say which checked exceptions a function
  throws, and the library caught only `RuntimeException`. A mini app chooses the address, so one that makes the host's
  handler throw an `IOException` was enough. The changed test ended the app before the fix. Every exception is
  caught now, for links and for close requests, and logged.
- **WebView can pass by the guard on managed devices.** Chromium opens addresses that an administrator has
  listed in other apps, without a tap and without asking. The setting is on by default and off now. The
  back/forward cache was off by default only.
- **User info in an address.** `https://bank.example@other.example/` would have reached the host's link handler.
- **A ticket after the end.** `Portal.redeem` did not look at the Portal. The bridge did, so nothing was open.
- **A blocked attempt can be hidden,** see the row on reports above. SPEC §9.2 now says so.
- **Checks that proved less than they said.** N04 did not ask whether the page had done anything. With that
  added, one way turned out never to have gone back in its frame. N06 counted the answers only after the host had
  given them, and nothing asked for an image of another mini app.

One suspicion was wrong. A page cannot open many browser pages with one tap: only the first of 400 navigations
counted as tapped.

The planted defects are 15 changes of the library, such as reports that are ignored, a hand-over without a tap or
with user info, a ticket for every response, or a shared client. The reports show each of them.

## Not established

- The same on iOS, which is [T45](ios-navigation-verification.md).
- `mailto:` and `tel:` links, which end the Portal like any other way out. A host may want to open
  them, and SPEC §9.2 speaks only of the system browser.
- What the system browser does with a link. The tests stand in for the host's answer.
- Attempts that Chromium refuses by itself, and those whose report a page suppresses with a long
  address. Nothing loads, the Portal stays, and nobody hears of them.
- Links that a device's administrator sends to other apps. The library switches this off, and the
  setting is checked, but no managed device was tried.
- A `portal.close` with a reason that is too long for the port to Kotlin: 20 MiB, in which a Korean character
  takes six bytes. The page has its answer by then, and the host does not hear of the request.
- A renderer that dies, and a Portal in the background ([T46](android-process-loss-verification.md)).
- Other WebView versions and physical devices. If one stops giving the header to the document, no
  document gets a bridge.

## Reproduce

```bash
pnpm run build:native
python3 native/android/build_t40.py
python3 native/android/run_t44.py --run first --install
python3 native/android/run_t44.py --run repeat
python3 native/android/verify_t44.py
```

The runs need the emulator of `local-results/android-ownership.json`, as
[described for T40](../native/android/README.md#build-collect-and-verify). Verifying the retained
reports needs no device.
