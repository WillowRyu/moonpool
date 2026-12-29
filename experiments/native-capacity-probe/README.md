# How much a host app can carry (iOS and Android)

The measurements for T53 ([plan](../../docs/native-implementation-plan.md)). They are to say how many Portals a host app can keep open, what opening one
costs, and how large and how many the texts of a mini app may be. Research only: no library source, protocol or acceptance criterion changes here. The
limits themselves are rules for every mini app, so they need the maintainer's yes before SPEC or the library gets them.

## Questions and criteria, written before collection

Each case starts a new host process. The apps use the real libraries in a release build. The mini app is a small page that connects, initializes and shows
a list, because what a real one costs is its own (ADR 0002).

| Case | What is done | What is recorded | What it decides |
| --- | --- | --- | --- |
| `capacity` | 1, 2, 4, 8 and 12 Portals, each of an app of its own; then all are closed | memory of the host app and of each page's process, and both again ten seconds after the end | the default number of open Portals |
| `kernels` | the same numbers of kernels without a page | memory for each kernel | whether kernels need a number of their own |
| `opening` | the first Portal of a process, the second of another app, the same app again after its end | time until the page is ready, in parts: runtime, store, first document, handshake | whether preparing one ahead is worth its memory, and which part |
| `hidden` | four Portals, three of them out of the window | processor use and memory of the hidden ones, with and without `paused` | whether hidden ones are closed by number or by time |
| `pressure` | the system's memory warning with four Portals open | what the platform releases by itself and what the host is told | the answer to a warning |
| `texts` | one text of 64 KiB, 256 KiB, 1, 4 and 16 MiB from the page to the host and back, of plain letters and of control characters | time on the host's main thread, time until the answer, highest memory of the host | the size of one text |
| `waiting` | 100, 1,000 and 10,000 calls that a provider does not answer, small ones and ones of 16 KiB | memory of the host app and of the kernel, time of another app's call meanwhile | how many calls may wait, and how much they may hold |
| `closing` | five times one after the other: open a Portal, let 1,000 calls of 16 KiB wait, end it | memory five seconds after each end | whether what a Portal has used comes back, or adds up |
| `korean`, `answers` | in [`afterwards.py`](afterwards.py), added after the review of the proposal: a text of Korean letters to the host, and 1 to 48 answers of 1, 2 and 4 MiB at once | highest memory of the host | whether the limits hold for letters outside ASCII, and how many calls may run at a time |
| `members` | objects with 1,000 to 16,000 ordinary and chosen names | time in the kernel | the number of names, together with T51 and T52 |

A case counts only if its control holds: every page has answered a call before it is measured and after it, except those that are closed. A number is retained
from two collections, and one that differs by more than a fifth between them is given as a range.

**Where it stops.** Nothing is run until an app ends. The largest text has 16 MiB and the largest number of waiting calls is 10,000. A case stops early once
the host app holds 1 GB or the page's process 1 GB, and records that it did. No value of a page other than a text is sent, and nothing is planted.

**Changed after trial runs, before the retained ones.** Android ends an app whose Java heap is full, which is 192 MB on the emulator. So a larger text is only
sent if four times the need of the last one fits into three quarters of the room, and waiting calls stop at half of it. `closing` was added, because a trial
showed that the process of Android's kernels stays large after a Portal has ended. `hidden` has a fourth way on Android, which lets the system end the process
of a hidden page earlier, and records how much the system wants to keep each process.

**What it cannot say.** A simulator has the memory of the Mac and no limit for an app, and an emulator is slower than a phone. So these runs give costs and
how they grow. How much a phone allows comes from the platforms' own figures, and from T59 and T60.

## Reproduce

The iOS app is built with the steps of `native/ios`, and the Android app with the Gradle of `native/android`. Both use the page in `page/`. The simulator has to be the
only one that is booted, and the emulator the one that `native/android` owns. Nothing else should keep the Mac busy.

```sh
python3 build_ios.py && python3 run_ios.py <udid> --run first && python3 run_ios.py <udid> --run repeat
python3 build_android.py && python3 run_android.py --run first && python3 run_android.py --run repeat
python3 afterwards.py <udid> --run first && python3 afterwards.py <udid> --run repeat
python3 afterwards.py android --run first && python3 afterwards.py android --run repeat
python3 verify_results.py
```
