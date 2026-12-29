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
| `members` | objects with 1,000 to 16,000 ordinary and chosen names | time in the kernel | the number of names, together with T51 and T52 |

A case counts only if its control holds: every page has answered a call before it is measured and after it, except those that are closed. A number is retained
from two collections, and one that differs by more than a fifth between them is given as a range.

**Where it stops.** Nothing is run until an app ends. The largest text has 16 MiB and the largest number of waiting calls is 10,000. A case stops early once
the host app holds 1 GB or the page's process 1 GB, and records that it did. No value of a page other than a text is sent, and nothing is planted.

**What it cannot say.** A simulator has the memory of the Mac and no limit for an app, and an emulator is slower than a phone. So these runs give costs and
how they grow. How much a phone allows comes from the platforms' own figures, and from T59 and T60.
