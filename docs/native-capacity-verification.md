# T53 — How much a host app can carry

Date: 2026-12-29 (Asia/Seoul)
Status: complete. Measured on both platforms, two collections each. The maintainer approved the limits that follow from it on 2027-01-01. T54 builds them on
Android and T55 on iOS.
Design: [ADR 0060](adr/0060-end-hidden-portals-first-and-keep-three.md) (Portals) and [ADR 0061](adr/0061-limit-what-a-mini-app-can-send-and-leave-waiting.md)
(texts and calls) and [ADR 0062](adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md) (cookies, files and databases).
Code, criteria and results: [the probe](../experiments/native-capacity-probe/README.md).

A host app can keep several Portals open, and a mini app can send it as much as it likes. SPEC and ADR 0002 left the numbers for both open until they could be
measured. In short: a Portal that nobody sees costs memory and next to nothing else, opening one again is quick, and what really needs limits is what a mini
app sends and asks for.

## Configuration

Release builds of a small app with the real libraries. iOS 26.4.1 on the simulator `Moonpool C10 Retirement` (iPhone18,1), and Android 17 (API 37) with
WebView 145 on the emulator `Moonpool_C10_Retirement_API37` with 4 GB of memory and a heap of 192 MB for each app. The library was that of `04e16b2`.

Memory is the footprint on iOS and the proportional share (PSS) on Android. "Host" on Android includes the process of the kernels. Numbers of the two runs
that differ by more than a fifth are given as a range.

## Portals

Each Portal belongs to another mini app and shows a list of 60 lines.

| Open | iOS: host app | iOS: all processes | Android: host and kernels | Android: all processes |
| --- | --- | --- | --- | --- |
| 1 | +2 MB | +47 MB | +82 MB | +153 MB |
| 2 | +6 MB | +68 MB | +85 MB | +173 MB |
| 4 | +10 MB | +106 MB | +89 MB | +224 MB |
| 8 | +20 MB | +183 MB | +103 MB | +321 MB |
| 12 | +30 MB | +265 MB | +118 MB | +417 MB |

So one more costs about 20 MB on iOS and 25 MB on Android. Each had a page process of its own, and all of these were gone ten seconds after the end. On
Android the host app and the kernels had not cleaned up by then: they held up to 25 MB more than while the Portals were open. A kernel alone takes 1.9 and 1.3
MB.

| Until the page shows its list | iOS | Android |
| --- | --- | --- |
| The first Portal of a process | 629 ms | 174 ms |
| The next, of another app | 271 ms, 13 of them until `open` returns | 89 ms, 10 of them until `open` returns |
| The same app again after its end | 292 ms | 107 ms |
| An app that was never opened on this device before | 945 to 1,030 ms, but 327 and 380 in 2 of 22 cases | 109 to 276 ms |
| Both the first of a process and never opened before | 1,244 to 1,282 ms | 347 to 358 ms |
| The first of a process, with an empty view made before | 420 ms | 131 ms |
| The same, with the engine connected as well | 422 ms | 112 ms |

Except in the two rows that say so, the app had been opened on the device before. Why the very first time takes a second on iOS was not looked into. It is
probably the store that is made then.

- **Hidden Portals.** A page with an animation and a timer of 50 ms used 9 % of a core on iOS and 3 to 5 % on Android while it was seen. Hidden it used 0.2 %
  at most, got no frame, and its timer ran three or four times in three seconds, whether the page had been told or not. Hidden means that its view was taken
  off the screen. Other work, such as calls, sound or the network, was not tried.
- **Memory warnings.** No page went away on either platform, with four Portals open. The iOS app was told once. The Android app got the level 15 that the test
  sent. By [its documentation](https://developer.android.com/reference/android/content/ComponentCallbacks2) Android 14 to 17 do not send such levels
  themselves.
- **What the system would take first.** Android gives the page of a hidden Portal the score 1, next to the 0 of the host app in front. If the view gives up
  its priority while hidden, with `setRendererPriorityPolicy(RENDERER_PRIORITY_BOUND, true)`, it is 900. The scores were read half a minute after the Portals
  had been hidden.
- **One after the other.** Five Portals that each left 1,000 calls of 16 KiB waiting did not add up. The iOS app grew from 23 to 27 MB. On Android host and
  kernels went from 99 to 238 MB with the first, and stayed between 210 and 217 MB.

## Texts

The most that was in use at one moment, above what it was before. That includes what the runtimes had not cleaned up yet, so it is an upper bound.

| Size | iOS: to the host | iOS: back | Android: to the host | Android: back |
| --- | --- | --- | --- | --- |
| 256 KiB | +2 MB | +1 MB | +5 MB | +6 MB |
| 1 MiB | +6 MB | +6 MB | +19 MB | +18 MB |
| 4 MiB | +20 MB | +28 to 35 MB | +53 MB | +46 MB |
| 16 MiB | +65 MB | +128 MB | not sent | not sent |

These are plain letters and control characters, the larger of the two. Both are ASCII in JSON, one or six characters each, and the size is that of the text.
The kernel refused the values of 4 and 16 MiB after it had read them, so they never reached a provider. On Android the numbers are those of the Java heap,
which has 192 MB. The next size could have filled it, so the probe stopped there. The process of the kernels grew from 25 to 67 MB. The main thread was busy
for 5 ms at most on iOS and for up to 33 ms on Android, two frames.

**Korean letters.** Added after the review. On Android this and the next table have only the Java heap, not the process of the kernels. The kernel refused the
values from 1 Mi letters on. JSON keeps them as they are, and Android's library writes six characters for each when it hands a text to the engine.

| Letters | iOS: to the host | Android: to the host | Android, in a trial that kept the letters |
| --- | --- | --- | --- |
| 0.25 Mi | +3 MB | +27 MB | +18 MB |
| 1 Mi | +9 MB | +53 MB | +28 MB |
| 2 Mi | +21 MB | +96 to 120 MB | +56 MB |
| 4 Mi | +42 MB | not sent | +92 MB |

The trial changed one line of the library, ran once and is not retained, so it is only an indication.

**Many answers at once.** Also added after the review. A page asked for them with calls of about a hundred letters each, and read them.

| Answers | iOS | Android |
| --- | --- | --- |
| 1 of 1 MiB | +7 MB | +21 MB |
| 6 of 1 MiB | +18 to 23 MB | +58 MB |
| 12 of 1 MiB | +27 MB | +57 to 100 MB |
| 24 of 1 MiB | +37 MB | +118 MB, only in one run |
| 48 of 1 MiB | +70 MB | not sent |
| 6 of 2 MiB | +49 MB | +64 MB |
| 6 of 4 MiB | +111 MB | +112 MB, only in one run |

By the code nothing limits this today. If a page sends 1,000 such calls, all the answers can be in the host app at once: on iOS until the page asks for them,
on Android while they wait for the kernel.

## Calls that wait

A provider that never answers got them. "Host" on Android is without the kernels here.

| Calls | iOS: host app | Android: host app | Android: kernels |
| --- | --- | --- | --- |
| 1,000 small ones | +8 MB | 0 | +10 MB |
| 10,000 small ones | +60 MB | +9 MB | +48 MB |
| 1,000 of 16 KiB | +42 MB | +39 MB | +93 MB |
| 10,000 of 16 KiB | +447 MB | +103 MB after 3,000, where the probe stopped | +163 MB after 3,000 |

Right after they had been sent, another mini app got its answers within one to three milliseconds, as before. It was not asked while they were being sent.
After the end of the Portal iOS had all but 14 MB back three seconds later. Android cleans up when it needs to.

## Names

One object with this many member names, until the kernel's answer:

| Names | iOS, ordinary | iOS, chosen for its hash | Android, ordinary | Android, numbers |
| --- | --- | --- | --- | --- |
| 4,000 | 4 ms | 82 ms | 10 ms | 6 ms |
| 8,000 | 8 ms | 353 ms | 23 ms | 14 ms |
| 16,000 | 14 ms | 1,052 ms | 39 ms | 25 ms |

The names were chosen for iOS 26. Those for iOS 27 did less on 26.4.1, as they should.

## What is proposed

Approved on 2027-01-01 as it stands here.

1. **At most three open Portals by default.** Hidden ones end first, visible ones never. A memory warning ends the hidden ones. Nothing is prepared ahead or
   used again (ADR 0060). SPEC does not change.
2. **Limits for texts, names, waiting calls and running calls** (ADR 0061). These are rules for every mini app, so they are in SPEC.
3. **Limits for cookies, for files on their way to a page, and for open databases** (ADR 0062). Only the one for cookies needed text in SPEC.
4. **The limits of ADR 0046 and 0053 stay** and stop being provisional.

These also answer what earlier tasks had left to T53:

| Left open by | Subject | Answer |
| --- | --- | --- |
| T36, T37, T40 to T43, T46, T47, T51, T52 | the size and number of texts and calls, and names | ADR 0061 |
| T38 | images at a time on Android | no limit, for the reason in ADR 0062 |
| T39 | 16 requests at a time, and what a page does not read | 16 stay, and a window of 32 MiB on iOS (ADR 0062) |
| T39 | the size of `moonpool.json` | no limit while packages come with the host app |
| T41, T52 | very long addresses | no limit. The library reads one once, and a million characters take about 10 ms |
| T42, T43, C04 profile | the number of cookies and which go first | ADR 0062 |
| T42, T43 | the head of a service's answer, and a client of our own | T59 and T60 weigh it, with real devices |
| T43 | a new TLS connection for each request on iOS | stays |
| T46, T47 | which hidden pages the system ends first | ADR 0060 |
| T47 | whether a page can end the GPU process, and a page that hangs | still open, T60 |
| T48, T50 | 1 MiB for an entry, 10 MiB for a file | stay |
| T50 | open files | ADR 0062 |
| T50 | flushes on the main thread | T60, on a device |

SPEC has the text since 2027-01-01: [§4.8.1](../SPEC.md#481-limits) is new, and §4.2, §6.5 and §11 changed a little. The
[cookie profile](native-cookie-c04-profile.md#d10--how-many-cookies-a-jar-holds) says which cookies go first.

## Not established

- Phones. A simulator has the memory of the Mac and no limit for an app, and the emulator runs on the processor of the Mac. T59 and T60 look at real devices
  and at what happens when memory is short.
- Pages that are heavy themselves. Their weight comes on top, and ADR 0002 leaves it to them.
- Large texts of several mini apps at the same moment, a request of several megabytes that a provider accepts, and pages that send faster than the host reads
  or do not read their answers. Since then [T54](android-capacity-verification.md) and [T55](ios-capacity-verification.md) have measured them with the limits in
  place, and also whether calls of another app are held up while one sends as fast as it can.
- How long the memory of an ended Portal stays in the Java heap when the app needs it.
- Files that stay open for each app and account, flushes on the main thread, and WebKit's GPU process, which had ended three times in earlier runs.
- What fills the memory of the host through the head of a service's answer (ADR 0046, 0047).

## Reproduce

```sh
python3 experiments/native-capacity-probe/verify_results.py
```

It checks the retained collections and prints the numbers above. The probe's README says how to collect them again.
