# T51 — A hostile mini app on Android

Date: 2026-12-29 (Asia/Seoul)
Status: verified. Two collections pass 860 checks on Android 17 / WebView 145.0.7632.218.
Design: [ADR 0057](adr/0057-read-deeply-nested-texts-without-the-engines-parser.md) (proposed). It touches SPEC §9.6; no rule of SPEC changed.
Code and criteria: [native/android](../native/android/README.md#t51-a-hostile-mini-app).

A mini app that lies about itself, breaks the format of the bridge, or asks for files outside of its package gets nothing for it. Two
texts and one address cost far more than they should, one of them every open Portal. All three are fixed.

## What was built

- A release build of the bridge app: minified by R8 and not debuggable. All Android tasks since T40 now run the debug build first and this one
  second. Until T51 nothing had run in a release build.
- A hostile mini app, a second one next to it that it wants to harm, and one with a manifest of 500 levels.
- In the shared kernel, a parser for texts with more than 100 levels, and a check for duplicate names that no choice of names slows down.
- In the loader, `414` for paths of more than 8,192 characters.

What earlier tasks had tried already was not repeated: wrong frames, origins and documents (T40), stale traffic (T36, T40, T46), stores and
cookies (T38, T42) and navigation (T44). Those cases now also run in the release build.

## Configuration

As for [T40](android-guest-bridge-verification.md#configuration): the dedicated `Moonpool_C10_Retirement_API37` AVD, Android 17, WebView
145.0.7632.218, `javascriptengine` 1.1.1. Its system is a `userdebug` image.

## What the platform does

| Question | Observation |
| --- | --- |
| Does the engine's parser survive any depth? | No. One text of a million opening brackets ended the process that all private runtimes share. V8 changes to a parser that needs no stack only at a limit that lies too near the end of the stacks of this process. Node reads the same text. |
| Can a page choose names that a `Set` is slow with? | Yes, if the names are array indices. V8 gives those a hash without its secret. |
| Does a busy runtime hold up the others? | No. While one checked names for 7.6 seconds, another answered within 2 ms. |
| Can web debugging be off in a release build? | Not on this image. On a `userdebug` or `eng` system [Chromium](https://github.com/chromium/chromium/tree/main/android_webview) turns it on for every app and ignores the call that turns it off. So S02 looks for that call in the code of the packages instead. |
| Which ways to other machines does the policy of SPEC §8.6 leave? | Images, scripts, styles, `prefetch`, `preconnect` and WebRTC. A second trial removed `RTCPeerConnection` from the page with a script at the start of each document. The empty document of a new frame had it again. |
| What does Android add to the permissions of the app? | `ACCESS_LOCAL_NETWORK`, because the app uses the network and targets Android 16. |
| Does R8 break the library? | No. It needs no rules. Only the test app looks classes up by name. |

## Results

Two collections, the first with the debug build and the second with the release build, each from cleared data.

| Case | Result |
| --- | --- |
| S01 | As packaged. The release build has 0.9 MB and the debug build 8.8 MB. |
| S02 | All settings as wanted. Neither package names the method for web debugging. |
| S03 | All 46 texts got what SPEC says, and no other answer came. Five calls reached a provider. The other mini app kept its session and its entry. 65,000 names with alike hashes took 0.15 seconds. |
| S04 | 96 requests: the page got its own six files, with and without a query, and nothing else. A path of a million characters was refused after 17 ms. |
| S05 | The five APIs of SPEC §8.6 reached nobody. Eight of the eleven others did. |
| S06 | Of 26 features, a page got MIDI, motion, orientation, acceleration, the wake lock and writing to the clipboard. |
| S07 | The page got the fixed texts. Of the four private texts only that of the host's own listener was in the log. |

These collections used the final code, also for everything that shares it:

| Task | Checks | Before |
| --- | --- | --- |
| [T36](android-host-runtime-verification.md) | 322 | 322 |
| [T38](android-loader-verification.md) | 3,431 | 3,431 |
| [T40](android-guest-bridge-verification.md) | 698 | 658 |
| [T42 part 1](android-provider-verification.md) | 464 | 424 |
| [T42 part 2](android-service-verification.md) | 2,792 | 2,752 |
| [T44](android-navigation-verification.md) | 1,218 | 1,178 |
| [T46](android-process-loss-verification.md) | 484 | 444 |
| [T49](android-storage-verification.md) | 922 | 882 |
| [T37](ios-host-runtime-verification.md) on iOS | 331 | 331 |
| [T39](ios-loader-verification.md) | 5,693 | 5,693 |
| [T41](ios-guest-bridge-verification.md) | 823 | 823 |
| [T43 part 1](ios-provider-verification.md) | 207 | 207 |
| [T43 part 2](ios-service-verification.md) | 3,329 | 3,329 |
| [T45](ios-navigation-verification.md) | 1,486 | 1,486 |
| [T47](ios-process-loss-verification.md) | 342 | 342 |
| [T50](ios-storage-verification.md) | 656 | 656 |

`pnpm run check` passes with 1,514 tests. The new parser gave the same result as `JSON.parse` for 30,000 generated texts, and a reviewer
found no difference in 4.4 million comparisons of their own.

## Defects found and fixed

- **One text ended every Portal** (S03, [ADR 0057](adr/0057-read-deeply-nested-texts-without-the-engines-parser.md)). It needed no grant and no handshake.
- **A path of a million characters kept the loader busy** for 1.6 seconds in the debug build and 0.5 in the release build (S04).
- **A megabyte of chosen names kept the app's own runtime busy** for 7.6 seconds, before the text was even compared with the document it named
  (S03). The security review found this.

Two independent agents reviewed the change, one of them only for security. Neither found a way to the data, the grants, the session or the
messages of another app, account or document. What else they changed:

- S05 had used a WebView client of the tests that answers what the library leaves to the network. So it said that images and scripts reach nobody.
- S06 had counted every error as a refusal, and asked without a tap. Now each outcome is pinned and follows a tap.
- S04 had looked for files with telling names in one directory only, and had no content provider with something to find.
- The new parser took three times the memory of the engine's for many small arrays. Now it takes the same.

Planted defects: nine, among them a missing `connect-src`, an encoded slash that is decoded, file access, a provider's exception in the log
and a release build that is debuggable. All were noticed, each by the criterion that names it.

## Open for the maintainer

- **A page can send what it knows to any server,** with the address of an image for example. SPEC §8.6 names only five APIs. Whether it should
  also limit images, scripts and styles has been open since T38. For WebRTC there is no means on Android at present.
- **One long text can end the host app.** By the code, each control character of a text becomes six on the way to the kernel, and several copies
  exist at once. With a copy of the code on a Mac, 4.5 million characters filled a heap of 192 MB, and 6 million one of 256 MB. Nothing
  catches that. It was not tried on a device, so as not to crash the app. A limit for a text, and what the page hears of it, is a rule for all mini
  apps, so it belongs to SPEC and to T53. If mini apps that nobody has looked at are to run before T53, it has to come earlier.
- **Autofill** is on in a Portal, as in every WebView. Whether a password manager offers the logins of the host app to a form of a mini app was not
  tried.
- **MIDI, motion and the wake lock** are open to a page without a grant.

## Not established

- A release build on a device for users, and with it web debugging there (T59).
- Many texts, and texts of many megabytes (T53). The same goes for keys of `storage.get` and `storage.delete`, which have no limit of their own,
  and for a very large `moonpool.json`, which only the host can package.
- What a page gets in a host app with permissions for the camera, the microphone or the location.
- Ways to other machines that need an answer from there, and names that a page only looks up (`dns-prefetch`).
- Other WebView versions and physical devices (T59), and the same cases on iOS (T52).

## Reproduce

```bash
pnpm run build:native
python3 native/android/build_t40.py
python3 native/android/run_t51.py --run first
python3 native/android/run_t51.py --run repeat
python3 native/android/verify_t51.py
```

The runs need the emulator of `local-results/android-ownership.json`, as
[described for T40](../native/android/README.md#build-collect-and-verify). Each starts from cleared data. Verifying the retained reports needs no device.
