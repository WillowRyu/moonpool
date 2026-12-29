# T45 — iOS navigation and closing verification

Date: 2026-12-26 (Asia/Seoul)
Status: verified on the simulator. Two collections pass 1,483 checks on iOS 26.4.1. The maintainer put the check on
an iPhone off, because none is at hand. It is open until T60 at the latest.
Design: [ADR 0050](adr/0050-end-an-ios-portal-that-tries-to-leave.md) (proposed). It touches SPEC §9 and changes no
rule of it.
Code and criteria: [native/ios](../native/ios/README.md#t45-navigation-and-closing).

A mini app on iOS can no longer leave its package. A Portal whose guest tries to is ended,
alone (SPEC §9.2). A mini app can ask its host to close it (§6.2). This is the counterpart of
[T44](android-navigation-verification.md), and iOS evidence for the joint M2 gate.

## What was built

- `NavigationGuard` in `PortalWeb`: the navigation and the UI delegate of every guest WebView. The scheme handler
  tells it of what the package's policy has stopped, and of each main document that it has served.
- The two-part policy of ADR 0049, with an absolute address for its reports.
- A kind for each main document: served, given back by the page cache, missing, or made by a script. The bridge
  of T41 admits the first two, in place of its look at the URL.
- `ExternalLinks`, the host's policy for links that the user taps, and a notion of what a tap is.
- `portal.close` through the shared kernel, the host runtime and `BridgedPortals.open`.

The shared TypeScript packages did not change.

## Configuration

As for [T41](ios-guest-bridge-verification.md#configuration): the dedicated simulator "Moonpool C10
Retirement", iPhone 17 Pro, iOS 26.4.1, built with Xcode 27.0.
Two more runs on iOS 27.3 are [not retained](#ios-273).

## What WebKit does

Measured with a probe app on iOS 26.4.1 and 27.3 before anything was decided, in 154 cases, each while the host only
watched, cancelled, or let go of the WebView at once. More cases followed the reviews. The probe is not in the repository. The
retained reports confirm the table, except for the rows marked with a star.

| Question | Observation |
| --- | --- |
| When is `decidePolicyFor navigationAction` asked? | Before every navigation of the main frame that a page or the host starts, whatever the scheme and the method, also for a `POST` and for going back. |
| When is it not asked? | For `javascript:`, for a new window without a tap, for a page that is fetched ahead, and for `pushState`. |
| Can the WebView go in the middle of the question? | Yes, in all cases tried. * |
| What does a cancelled navigation leave behind? | The old document, running, and no request. |
| What does the host learn of a frame or form that the policy stops? | Nothing, unless the policy has a `report-uri`. That must be an absolute address, or WebKit sends nothing. |
| Can a page hide such a report? | Not with the means that work on Android: a page address of 1.9 MB, removing the frame at once, 300 frames, `window.stop()` or a policy of its own. * |
| Which attempt leaves no trace? | A frame that goes before its own navigation has begun, and a navigation that another one overtakes before WebKit asks. Neither requests anything. * |
| What is left of a `javascript:` document? | It has the URL and the origin of the page before it. WebKit reports no new document. The page cache gives it back like any other, and does not say which one it gives back. |
| Does WebKit keep the status of a response with a custom scheme? | No. The handler has to remember what it served. |
| Does WebKit say whether a navigation follows a tap? | No. |
| Can a page make up a tap? | A click that a script gives to a label arrives at the label's input as a trusted click, on iOS 26.4.1. WebKit does not take the user to be active then. |
| In which order does WebKit run the scripts that a host adds? | Those of one script world in the order in which they were added. The order of the worlds changes from process to process. |
| What does a long press on a link do? | It shows the page behind the link in an `SFSafariView` inside the host app, and asks nobody. Without link previews it selects text. |

## Results

Two collections, the second on the data of the first. The ways, the addresses and what each page must have done come from
the sources and not from the reports. The other site is a server inside the test app that writes down each request. For
addresses that it cannot stand in for, such as `other.example` or `tel:`, the evidence is what WebKit asked, and that nothing
followed.

| Case | Result |
| --- | --- |
| IN01 | 14 moves inside the package, each to a second document that starts from nothing. |
| IN02, IN03 | 48 ways of the main document and 21 of frames, embedded pages and forms ended their Portal, once, with `navigationForbidden`. The two Portals next to each went on. The other site was never asked. |
| IN04 | 16 ways left the document and its session as they were. |
| IN05 | Eight kinds of tapped links reached the host once each, after WebKit had its answer, and so did two taps in a row. A refusal, a second address after the same tap, a click that a script made up and 13 other ways ended the Portal. A long press opened nothing. |
| IN06 | Calls that waited when the Portal ended reached no provider, and no answer was sent. A WebView that something still held went nowhere, although its page kept stopping every load. |
| IN07 | A `javascript:` document had the URL of the page and no bridge, whatever the page before it had done. So had every page that the cache gave back after one. The next page that the loader served had a bridge. A made document that tried to leave ended its Portal. |
| IN08 | A missing page and a `POST` to the app showed an empty page without a bridge, and the Portal stayed. |
| IN09 | Seven requests with every kind of reason came through, each after its answer. A page read its answer although the host closed the Portal at once. Two requests of a busy page waited for one second each. |
| IN10 | A foreign page that the host loaded ended the Portal, also when it had passed the first question. |
| IN12 | A new store was empty, also one that was made again after its removal. |

These collections used the final code, also for everything that shares it:

| Task | Checks | Before |
| --- | --- | --- |
| [T37](ios-host-runtime-verification.md) | 331 | 331 |
| [T39](ios-loader-verification.md) | 5,569 | 5,569 |
| [T41](ios-guest-bridge-verification.md) | 823 | 823 |
| [T43 providers](ios-provider-verification.md) | 207 | 207 |
| [T43 services](ios-service-verification.md) | 3,329 | 3,329 |

The reports of Android cover nothing that changed.

### iOS 27.3

The same build passed all checks there too, twice, except for two. When a frame goes back to an earlier page, WebKit asks the
loader for it again. That is allowed and changes nothing for the Portal. And the control of the long press, with link
previews switched on, opened an edit menu and no Safari view. So the long press proves nothing on 27.3.

## Defects found and fixed

Two agents reviewed the change without knowing each other's work, one in general and one for security. Neither found a way
to show a document of another origin, to reach the Portal of another app or to use the bridge after its end. The first two
below were found by the tests, the others by the reviews. Each was a failing check before it was fixed.

- **No document got a bridge.** The guard looked for the status 200, which WebKit does not keep for custom schemes.
- **A reason could end the host app.** Half of a surrogate pair in the `reason` of `portal.close` reached
  the host as a string that Foundation cannot turn into JSON. It now leaves the runtime as a well-formed copy.
- **A page could make up a tap.** With a script's click on a label, a link that nobody had touched was handed to the host. An
  event now counts only while WebKit takes the user to be active, and one tap cannot be made into two.
- **A made document could get a bridge.** The guard counted the start texts of the bridge. A page can spend or keep back its
  own, for example with `<html id="moonpool">` or with `document.open`, and leave its place to the document that
  a script makes next. That one runs code of the same app under the same origin, so no other app was in reach. The library
  now counts documents itself, with a script that a page cannot keep back.
- **That fix was right only half of the time.** The script first ran in a world of its own, and WebKit runs the scripts of
  different worlds in an order that changes from process to process. When the bridge's script came first, a made document
  was admitted and ended again before its first request. The repeated collection showed it. In 5 of 8 further runs a check
  failed, and in none of 12 since both scripts share a world. Until T52 that was the page's, and since then it is the library's.
- **A second request to close waited too little.** All requests shared the timer of the first.
- **The guard left with the Portal.** If something else still held the WebView, its page had no guard any more.
- **Checks that proved less than they said.** Made-up taps were tried only with events that WebKit does not trust. Nothing
  read the answer of a page whose host closes at once, and a long press looked for one class of views only.

The planted defects are 34 changes of the library, such as reports that are ignored, a hand-over without a tap, an
announcement that comes after the bridge's script, or a guard that leaves with the Portal. The reports show 32 of them, one of
these through T41. One was shown only after its test had been corrected. The other two let a frame or a form use a tap. They change nothing that can be observed,
because the package's policy stops both before WebKit asks.

## Not established

- **An iPhone, in the foreground and in the background.** The app for this check is
  [written](../experiments/native-ended-page-probe/README.md#on-an-iphone) and has run on the simulator only. On
  2026-12-26 the maintainer had no iPhone at hand and put the check off. T60 needs iPhones and cannot end without it.
- A link that is opened with a keyboard or VoiceOver. The library counts a click for this, and no such click was made.
- What the system browser does with a link. The tests stand in for the host's answer.
- `mailto:` and `tel:` links, which end the Portal like any other way out. A host may want to open them, and SPEC §9.2
  speaks only of the system browser.
- What WebKit can show without any navigation: the prompts for the camera, the microphone and the motion sensors (refused since [ADR 0059](adr/0059-refuse-the-camera-the-microphone-and-motion-on-ios.md)), video
  in full screen or in a window of its own, and native screens for files, sharing and the location. SPEC leaves the consent for
  these open. The host app's own usage descriptions decide what can be asked for.
- A web process that ends, and a Portal in the background. [T47](ios-process-loss-verification.md) did that later.
- iOS versions other than the two, and a label's click on 26.5 and later.

## Reproduce

```sh
pnpm run build:native
python3 native/ios/build_t41.py
python3 native/ios/run_t45.py --run first
python3 native/ios/run_t45.py --run repeat
python3 native/ios/verify_t45.py
```

The runs need the simulator of `local-results/ios-ownership.json`, as
[described for T41](../native/ios/README.md#build-collect-and-verify-the-bridge-app). Verifying the retained reports
needs no device.
