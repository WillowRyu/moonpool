# T39 part 2 — iOS store gate verification

Date: 2026-12-22 (Asia/Seoul)
Status: T39 part 2 criteria pass in two collections on one simulator
configuration. [Part 3](ios-image-routes-verification.md) adds the registered image
routes of SPEC §8.5 and new collections of all three parts with Xcode 27.0.
Design: [ADR 0041](adr/0041-gate-ios-guest-stores-on-the-answers-of-one-network-process.md) (accepted).
Code and criteria: [native/ios](../native/ios/README.md#t39-store-gate-part-2).
Part 1: [iOS local loader](ios-loader-verification.md).
Android: [store gate](android-store-gate-verification.md).

## What was built

`PortalWeb.open` passes a store gate between binding the store and loading the
page:

- `StoreGate` keeps one state per store for the whole process: the queue of its
  openings and its live Portals. It installs cookie deny, checks the store and
  retires the live Portals if the check fails.
- `StoreCookies` names the operations a gate needs, none of which writes a
  cookie. `WebKitCookies` carries them out on the app's store. It marks WebKit's
  network process through a second, nonpersistent store, which shows at the end
  of a check whether the process was replaced.
- `Portal` is now a view that keeps its WebView to itself. `close()`, a
  retirement and the release of the Portal end the page.
- The eligibility rule of SPEC §8.4 was already recorded and checked in part 1
  (IL04, `storeIneligible`). Part 2 adds that this refusal retires the live
  Portals too.

`LoaderApp` adds `AdmissionScenario` with 17 apps. Each of its twelve stages
keeps one journal of every gate operation, result, page request and retirement,
and the verifier compares it line by line. The scenario writes cookies, switches
the policy and ends WebKit's network process itself, outside the library, to
stand in for a breach or a failure. It also reads what a store holds and removes
its own cookies.

## What WebKit does

A scratch app measured these on the same simulator before the design was chosen.
None of it is documented, so support is claimed for this iOS version only.

| Question | Observation |
| --- | --- |
| Who answers questions about cookies? | One network process for all stores of the app. |
| What if it dies while a question is pending? | The question gets a default: policy "allow", no records, no cookies. Killed at the first source in the order deny, policy, records, cookies, policy, it made both sources miss a stored cookie in 6 of 6 trials, while the policy read as deny. A policy read between the sources caught one death in all trials, but not two (6 of 6 missed). |
| Can that happen without a kill? | Yes. When the process hangs and a new page needs it, WebKit ends it after 6.4 to 6.7 s and answered "no cookies" for a store with one, in 3 of 3 trials. If no new page needs it, no answer came within 14 s. |
| What outlives the process? | The deny of a persistent store, also across an app restart (3 of 3) and when a new store's process dies directly after it was set (12 of 12). The deny of a nonpersistent store never did (8 of 8, and 6 of 6 with two deaths). |
| Is one source enough? | No. The data records leave out cookies of the app's own host, and the list can be empty as described in the next row. Every wrong answer was "none": no source named a cookie that its store did not hold. |
| What does a new session or process answer first? | An empty cookie list although a cookie is there (5 of 5 each). A native deletion does nothing either (5 of 5). After a call that reads or sets the policy or asks for the data records, both work (5 of 5 each). |
| How long does a check take? | 9 to 22 ms. |
| What ends a page? | Releasing its WebView, also during a script that never returns or refuses to unload. Loading another document does too, unless the page calls `window.stop()` in a loop: then none of six ways to replace it worked, in 4 of 4 trials each. Not `stopLoading()`, and not removing the view. |
| Can a page at `moonpool://` store cookies? | `document.cookie` has no effect under any policy. `cookieStore.set` stores one unless the store denies it, and resolves in both cases. Only the native list tells them apart. |

With processes killed at random moments (169 deaths), the check without the mark
admitted a cookie-bearing store once in 305 openings, and never in 138 with it.

## Configuration

| Item | Value |
| --- | --- |
| Device | Dedicated `Moonpool C10 Retirement` simulator (iPhone18,1), booted by this task |
| OS | iOS 26.4.1, arm64 simulator |
| Build | Xcode 26.4.1 (17E202), Swift 6.3.1, simulator SDK 26.4, target `arm64-apple-ios17.0-simulator`, Swift 6 language mode |

## Results

The first collection follows a reinstallation of the loader app. The repeat
collection keeps its data and runs in a new process. `verify_t39.py` passes
1,808 checks over both reports, parts 1 and 2 together. It compares each stage's
journal with the expected one event by event, so an additional request, a
missing question and a changed order all fail.

| Case | Result |
| --- | --- |
| IL15 | Every opening ran the whole check and then sent its one request, in new, live and reopened stores. C1's page made no request while the last answer of its check was held back, and D1 opened meanwhile. C2, asked for during that check, began only after C1's opening was complete. K3 came during K2's check and waited, and both were cancelled at the last question of that check. K2 finished it and sent no request, K3 asked nothing, and K1 stayed active. After K4 had opened and closed, K5 found a cookie and was refused as `cookiesPresent` although it was cancelled, and K1 was retired. |
| IL16 | The page in a store without the gate stored a cookie through the Cookie Store API; the page behind the gate stored none. The same after the network process was killed under both pages and E2 had opened. When the test then made the app's store accept cookies, the same page stored one there too, and the test's reader found it. The default store still accepted cookies after all openings, and a host page in it read back its own. No source of the library names a function that writes a cookie or deletes data. |
| IL17 | X2 was refused as `cookiesPresent` for a cookie of `unrelated.example`, which the data records named, and for an `HttpOnly` cookie at the app's own host, which only the list named. In the repeat run each app's first opening in the new process was refused in the same way. Both cookies and both markers were unchanged. |
| IL18 | An ignored deny and a policy switched off during the check gave `policyUnverified`, and the latter retired W1. With the network process killed at the first source, both sources answered "none" for a store with a cookie and its policy still read as deny. Only the mark showed the change of process, although O1 had passed its check in the new process before: `cookieCheckFailed`. Killed at the question about a live app, the policy read as "allow". That was refused as `policyLost`, and N3 was retired. Answers that took more than ten seconds together were given up after ten. When the last one came, nothing loaded, and the app opened again. |
| IL19 | A3 was refused through a third `PortalWeb`. When A1 was cleaned up, neither A1 nor A2 was active, and when A1 was reported, neither showed a page any more. A2 had never been on the screen. The first instance reported A1, the second A2, the third nothing. Both WebViews were released. A4, asked for during A3's check, was refused by its own. B1's document went on and sent 28 and 21 more messages in the two runs, and B2 opened. |
| IL20 | After the policy switch P2 was refused as `policyLost` at the first question and P1 retired. P3 opened. A missing record, a missing store, another store's identifier, unreadable records and a record without the loader rule were refused as `unverifiedStore`, `storeMissing`, `bindingConflict`, `recordsUnreadable` and `storeIneligible`, and each retired the live Portal without a question about cookies. The foreign manifest refused M2 and left M1 active. |
| IL21 | The page filled its Portal on the screen. A closed Portal that was still shown, one whose script never returned and one the host released all let go of their WebView and scheme handler within a second. The pages of the first and the last sent nothing more, and the web process of the endless script ended. WebViews that the test kept showed a blank document without a way back after a close, a release and a retirement. The app opened again, and the later refusal retired none of the ended Portals. |

## Defects found and fixed

Measurements before the implementation led to the mark: a check that reads the
store's own policy twice admitted a store with a cookie. Three independent
reviews, of the library, of the tests and of the corrected state, found the
following. Each defect of the library was reproduced as a failing check before
its fix.

- A page could outlive its Portal. If something else held the WebView, a Portal
  that the host released without closing left the page running, and no later
  refusal reached it. A released Portal now ends its page like a closed one.
- A live Portal ran on after its store had been found unsafe, until the rest of
  the questions was answered. That takes up to ten seconds if the network process
  hangs, and §8.2.2 does not allow it. A correction after the first review had
  made this worse: every refusal waited for the mark, so that a dead process was
  never reported as a lost policy. Now the first answer that rules the store out
  ends the check, and a refusal names what WebKit answered.
- An opening that was cancelled while it waited still took its turn, and could
  make the binding and store of an app that nobody opened any more.
- An ended Portal that the host kept held its scheme handler, and with it an open
  directory of the package.
- Comments, the README and the ADR called the library the only native writer and
  said that nothing reaches the store and that no other app waits. This document
  said that the cookie list leaves out partitioned cookies, while T28 had
  [measured the opposite](native-cookie-first-question-verification.md). All of
  them now say what holds.
- 13 of 26 gates that the reviewer damaged passed the verifier. Among them were
  gates that loaded the page before the last two answers, that did not retire
  after some refusals, that forgot live Portals after a cancelled opening, that
  shared one mark between all apps and that ended a closed page almost a second
  later. IL15, IL16, IL18, IL20 and IL21 were extended for these.
- Four steps of the scenario did not do what they said. A cookie written into a
  session that ended at once was sometimes lost. A list and a deletion were the
  first operation of a session and therefore found and did nothing. One stage
  depended on which of two openings was faster.

Two tests of the tests followed the corrections:

- 57 defects were planted in copies of the library: 52 in the gate, the opening
  and the Portal, and five in the handling of requests. Each made the verifier
  fail. Among them are 19 changes of the check itself or of the moment the page
  loads, eight refusals that retire nothing, and retirements in another order.
- 7,180 single changes were made to the two reports: a changed value, a dropped
  event or two neighbouring events swapped. The verifier noticed 7,140. The
  others are values that only inform, such as counts of messages, and pairs of
  events of different openings, whose order is free.

## Not established

- Registered image routes (§8.5) and a partitioned cookie, which needs an HTTPS
  page: [part 3](ios-image-routes-verification.md). T28 measured that both sources
  name such a cookie.
- That the time in which the app is suspended does not count towards the ten
  seconds is not part of the retained reports. It was measured once in a copy of
  the app that was stopped for twelve seconds during a check: the app opened.
  With one sleep of ten seconds instead of the short steps it was refused.
- Anything between two openings. The gate looks when an app is opened. A policy
  that is switched off and on again in between goes unnoticed, but a cookie
  stored in the meantime is found.
- Exclusion of writers in the host's own code. The library has none, but
  `WKWebsiteDataStore(forIdentifier:)` opens any store of the app. T56 reviews the
  actual host.
- The end of a page that calls `window.stop()` all the time while something other
  than its Portal holds the WebView. Only the release of the WebView ends it.
- The guest bridge (T41), the providers (T43) and navigation containment (§9.2,
  [T45](ios-navigation-verification.md)).
- Physical devices and other iOS versions. Part 3 ran the same app on an iOS 27.0
  simulator, without retained reports. Two things differed. When the network
  process died during the check, WebKit still named the cookie, so the app was
  refused as `cookiesPresent`. And a page whose script never returns outlived its
  Portal: IL21 fails there. Its process used a processor core for the four minutes
  until the app ended, although its WebView was released. On iOS 26.4.1 such a
  process ended within 22 ms. Loading a blank document, another site or a `data:`
  URL first changed nothing, and neither did an `inactiveSchedulingPolicy` that
  suspends hidden pages. A device may treat such a process differently. The
  [check before T45](ios-ended-page-verification.md) found the cause since: a bug in
  WebKit that iOS 27.3 fixes.

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
python3 native/ios/build_t39.py
python3 native/ios/verify_t39.py
```

`run_t39.py --run first` and `--run repeat` collect new reports with the
ownership record described in part 1. Verifying the retained reports needs no
simulator.
