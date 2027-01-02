# T52 — A hostile mini app on iOS

Date: 2026-12-29 (Asia/Seoul)
Status: verified on the simulator. Two collections pass 636 checks on iOS 26.4.1. A check on an iPhone is put off (T60).
Design: [ADR 0058](adr/0058-keep-the-ios-message-handler-out-of-the-page.md) (proposed) and [ADR 0059](adr/0059-refuse-the-camera-the-microphone-and-motion-on-ios.md) (accepted). They touch SPEC §9, §9.1 and §9.6; no rule of SPEC changed.
Code and criteria: [native/ios](../native/ios/README.md#t52-a-hostile-mini-app).

The mini app that attacked the library on [Android](android-security-verification.md) gets nothing for it on iOS either. Every text gets the same answer
on both. But on iOS a page could send something else than a text, and by calculation one such value would have ended the host app on an iPhone.
That is fixed.

## What was built

- A release build of the bridge app. The second collection of T41, T43, T45, T47, T50 and T52 now runs it, as an update over the debug build of the first.
  The apps of T37 and T39 are debug builds as before.
- The mini apps, the texts and the page script of T51, with what only iOS has: message handlers, fonts and videos from other servers, and the prompts of
  the system. The verifier takes the expected answers from the one for Android.
- `guest-relay.js`, a script in a script world of the library. Only it has the message handler, and it passes on nothing but text. What tells of the
  user's taps is in a second such world.
- In the loader, `414` for paths of more than 8,192 characters.

What earlier tasks had tried already was not repeated: wrong frames, origins and documents (T41), stale traffic (T37, T41, T47), stores and
cookies (T39, T43) and navigation (T45). Except for those of T37 and T39 they now also run in the release build.

## Configuration

The dedicated `Moonpool C10 Retirement` simulator (iPhone18,1) with iOS 26.4.1, booted only for the runs. Xcode 27.0, target iOS 17.0.

One more run of T52 with the debug build on iOS 27.3 is not among the retained reports. The same things were refused there. What differed: a module can be loaded
from the app's own address with a user in it, which gives the app its own file; asking for a stored password answers `null` instead of an error; choosing a file shows
no window of the app; and other chosen names are the slow ones. [T55](ios-capacity-verification.md#configuration) ran it again, with the usage descriptions that the test
app has by now. There a page can also ask for [the screen](#open-for-the-maintainer).

## What the platform does

| Question | Observation |
| --- | --- |
| What does a page's value become? | Objects in the host app, on its main thread, before the handler is asked. A test handler in the page's world got arrays of up to 3,000 levels. |
| What does it cost to release them? | 144 bytes of the stack for each level: 14,600 bytes with one level, 158,456 with 1,000, 302,456 with 2,000 and 590,456 with 4,000. The main thread has 8 MB on the simulator and 1 MB on an iPhone, so about 7,000 levels would end an app there. This was calculated and not tried. |
| Does a page see the handlers of another script world? | No. With no handler in its own world a page has no `webkit.messageHandlers` at all. |
| Can a page get into another script world? | Yes, by an object of that world. WebKit shows a page the reason of a promise that is rejected there and that nobody takes. And a getter of the page can ask `caller` who reads it, which names a function of the other world that is not strict. The constructor of either makes functions of that world. Events, what they carry, and errors are copied or left out. |
| Does JavaScriptCore read any depth? | Yes, all texts of T51. The parser of ADR 0057 reads the deep ones before the engine sees them. |
| Can a page choose names that a `Set` is slow with? | Yes, any names: the hash of JavaScriptCore has no secret. 16,000 chosen ones kept the app's own kernel busy for about a second, ordinary ones for 17 ms. The time grows with the square of the number. |
| Does a busy kernel hold up the others? | No. Another app got its answer within 1 ms meanwhile. |
| Which ways to other machines does the policy of SPEC §8.6 leave? | Images, scripts, styles, fonts, videos, `preconnect` and WebRTC. iOS does not prefetch. |
| Who asks the user for a feature? | iOS or WebKit, in the name of the host app and not of the mini app. |
| Does a feature need the host app's usage description? | On an iPhone yes, by [WebKit's code](https://github.com/WebKit/WebKit/blob/main/Source/WebKit/UIProcess/SpeechRecognitionPermissionManager.cpp): without one a page that wants to listen is refused before anybody is asked. The simulator asks all the same. |
| Can a page ask for the camera? | Only if the host app has a usage description for it. Then `navigator.mediaDevices` is there, and WebKit asks the user in the name of the host app, whatever the mini app's scopes are. In a trial with such an app it did. The library refuses since ADR 0059. Without a description there is no `mediaDevices`, as the first collections of T52 showed. |
| Can a page read the clipboard? | A text of the host app was refused. In trials with other contents iOS asked the user, and the page stood still until then. |

## Results

Two collections, the first with the debug build and the second with the release build.

| Case | Result |
| --- | --- |
| S01 | As packaged. The program has 5.9 MB in the debug build and 4.4 MB in the release build. |
| S02 | All settings as wanted. A page finds no message handler, also when the host opens links. |
| S03 | Every text of T51 got the same answer as on Android. No value that is no text got to the host app, and the page found no way into the script worlds of the library. 16,000 chosen names took about a second, and another app got its answer within 1 ms meanwhile. Since T54 the host takes at most 4,096 in an object, and the check sends thirty texts with that many. |
| S04 | 120 requests: the page got its own files and nothing else. A path of 8,192 characters was looked up, and longer ones were refused. |
| S05 | The five APIs of SPEC §8.6 reached nobody. Nine of the 13 other ways did, three of them by WebRTC. |
| S06 | Of 34 features, a page got the wake lock, writing to the clipboard and speaking. For two the user has to answer first. The test app has usage descriptions for the camera, the microphone and speech recognition. No question of WebKit came up for these or for motion, and the page got none of them. |
| S07 | The page got the fixed texts. None of the private ones was in the log, while a line that the test wrote there was found. |

These collections used the final code of the library, also for everything else on iOS:

| Task | Checks | Before |
| --- | --- | --- |
| [T37](ios-host-runtime-verification.md) | 333 | 331 |
| [T39](ios-loader-verification.md) | 5,695 | 5,693 |
| [T41](ios-guest-bridge-verification.md) | 830 | 823 |
| [T43 part 1](ios-provider-verification.md) | 210 | 207 |
| [T43 part 2](ios-service-verification.md) | 3,332 | 3,329 |
| [T45](ios-navigation-verification.md) | 1,483 | 1,486 |
| [T47](ios-process-loss-verification.md) | 345 | 342 |
| [T50](ios-storage-verification.md) | 659 | 656 |

T45 has fewer checks because no page or frame can send the message any more that announces a new document. The Android library did not change, and its retained
reports still pass.

## Defects found and fixed

- **A page could send values that are dangerous to release** (S03, [ADR 0058](adr/0058-keep-the-ios-message-handler-out-of-the-page.md)). It needed no grant and
  no handshake. The library refused such values, but only once they existed in the host app.
- **The loader looked up a path of a million characters** (S04). It kept a thread busy for half a second.

## Reviews

Two independent reviews, one general and one for security, read the change before the final collections. Before the last collection the defects of
the library that they found were put back, and each one failed its test: IG03, IG07, IN05 or S03.

- **The first version of the new channel had a back door** (security review). An element whose own methods are hidden made the relay fail, the failure
  became a rejected promise, and WebKit showed the page an error of the library's world. From there it could reach the handler again, and also make up a
  tap, because both were in one world. While this was reproduced a second way was found, by `caller`. Both are closed (S03, ADR 0058), and the test has a control that
  shows that WebKit still behaves like that.
- **The second way came back once.** The project's formatter takes `'use strict'` for redundant and removed it from the relay. The test on iOS 27.3 noticed. The line
  is now marked and has a test of its own, and the relay reads nothing any more that could run code of a page, so it no longer depends on that line alone.
- **A page with its own class under the name of one that the adapter uses lost its bridge** (general review, new with this change). The adapter keeps the browser's own now (IG03).
- **After `document.open` the library noticed no more taps** (general review, since T45). Its script failed when WebKit ran it again, because a name was taken. Links then
  ended the Portal (IN05).
- **Tests that proved less than they said** (general review): the check of the frame had no real message of a frame any more, the names did not have to be
  slow, the handlers were looked for by name, and changes to the expected answers of T51 did not count as changes. All of them were mended.
- Not changed: a request for a very long address is still read once on the main thread before it is refused. A million characters take about 10 ms on a Mac. T53 left it so.

## Open for the maintainer

- **Chosen names** could hold up an app's own kernel for as long as it liked. The fix of Android does not help here, because no name has a secret in its hash. A
  limit for the number of names is a rule for all mini apps, and SPEC §4.8.1 has one since T53.
- **A mini app that uses up the memory of its kernel ends the host app,** because the kernels run inside of it. On Android it ends all Portals. [T55](ios-capacity-verification.md) limits what a mini app can leave there.
- **A page can send what it knows to any server,** on iOS also with fonts and videos. Open since T38.
- **The location.** If the host app has a usage description for it, WebKit asks the user for any mini app. A library can refuse that only from iOS 27 on.
- **The screen, on iOS 27.** In a host app with a usage description for the camera or the microphone, a page on iOS 27.3 can ask for the screen with `getDisplayMedia`
  after a tap. On 26.4.1 there is no such method. The simulator gives the page a test picture of WebKit and asks nobody, so only an iPhone can show what the user is
  asked and what the page sees then (T60). **The library cannot refuse it.** WebKit does not ask the public delegate about the screen and knows no `Permissions-Policy`
  header, and a page gets around a script that removes the method, because a new `srcdoc` frame still has it for a moment. Tried with a probe that is not in the
  repository.

## Not established

- An iPhone (T60): its stack, its sensors, AR links, a file input that opens the camera, and iOS's own questions about the camera, the microphone and speech recognition. By
  WebKit's code they come before the library can refuse. And what iOS 27 asks before a page sees the screen.
- Many texts, and texts of many megabytes. [T55](ios-capacity-verification.md) looked at them.
- Ways to other machines that need an answer from there, and names that a page only looks up.

## Reproduce

```sh
pnpm run build:native
python3 native/ios/build_t41.py
python3 native/ios/run_t52.py --run first
python3 native/ios/run_t52.py --run repeat
python3 native/ios/verify_t52.py
```

The runs need the simulator of `local-results/ios-ownership.json`, as
[described for T41](../native/ios/README.md#build-collect-and-verify-the-bridge-app). Verifying the retained reports needs no device.
