# T55 — Limits for open Portals and for what a mini app sends, on iOS

Date: 2027-01-02 (Asia/Seoul)
Status: verified. Two collections pass 348 checks, 68 of the pool and 280 of the load, on iOS 26.4.1, one of a debug build and one of a release build. One more run on iOS 27.3 passes too.
Design: [ADR 0060](adr/0060-end-hidden-portals-first-and-keep-three.md), [ADR 0061](adr/0061-limit-what-a-mini-app-can-send-and-leave-waiting.md)
and [ADR 0062](adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md) (accepted), and [ADR 0065](adr/0065-bound-what-a-page-leaves-in-its-ios-host.md) (proposed). It carries
out SPEC §4.8.1 and touches §9.1, §9.2 and §9.6.
Code and criteria: [native/ios](../native/ios/README.md#t55-open-portals).

The same limits as on [Android](android-capacity-verification.md). What is different is the place: on iOS the kernels run inside the host app, so what a mini app
makes them hold counts for the host app, and the system ends an app that needs too much.

## What was built

- **The pool.** `OpenPortals`, by the rules of Android. The warning is `didReceiveMemoryWarning`.
- **The limits of SPEC §4.8.1** for what a Portal holds and for the calls that run at a time.
- **A slower page.** The relay of the library passes 128 texts with 2,097,152 units ahead at most, or one longer text, and nothing longer than a text may be.
- **A window for files and images.** At most 32 MiB are on their way to a page, in whole memory pages, and an image that nobody reads stops after one MiB.
- **One long answer at a time** leaves the kernel.
- **Memory of an idle kernel** is given back. Each virtual machine has a thread for that.
- **The body of a request or a response travels beside the JSON text,** and the header of a service's answer has a limit, both as on Android.
- **Databases** close with the last Portal of their app (ID16 of [T50](ios-storage-verification.md)).
- `PortalWeb.warmUp`, which a host app can call before its first Portal.

The number of cookies came with [T54](android-capacity-verification.md), for both platforms.

## Configuration

As for [T41](ios-guest-bridge-verification.md#configuration): the owned simulator "Moonpool C10 Retirement" with iOS 26.4.1. Memory is the footprint of the host app, which is
what the system judges an app by. A simulator has the memory of the Mac and ends nobody.

- **Without JavaScriptCore's compiler.** An app on a device does not get it, and on the simulator it does. The suites of T55 start the bridge app with `JSC_useJIT=0` in its
  environment. IE01 checks with a loop that the compiler is off. The pages are other processes and keep theirs, as on a device.
- **Each kind of load in a process of its own.** The system does not count memory that JavaScriptCore has given back and uses again (see below). In one process for
  everything, the last text of 1.4 million objects seemed to take 7 MB. It takes up to 228.
- **iOS 27.3.** All eleven iOS suites ran once more with the debug build in the simulator "Moonpool iOS 27.3". That run is not retained. Every check of T55 passes there. Of
  the 7,042 checks of all suites 41 fail. Two name the simulator. 37 fail in the same way with the library from before T55, because iOS itself does something else there:
  see the [loader](ios-image-routes-verification.md#not-established), the [bridge](ios-guest-bridge-verification.md#not-established), [navigation](ios-navigation-verification.md#ios-273) and
  [security](ios-security-verification.md#configuration). The last two came in one of two runs: WebKit tried a `blob:` object twice, and it was refused twice.

## What the platform does

Measured with trials on the same simulator and, where it says so, on the Mac. They are not in the repository.

| Question | Observation |
| --- | --- |
| Where are the files that a page does not read? | In the host app. 100 files of 4 MiB took 392 MB there while the page was busy, and 20,000 files of 64 KiB took 1,252. |
| What does a request for a file cost until it has ended? | 3 KB in the host app, and for each Mi of letters that the page puts into it: 1 MB for a header field or a body, and 3 for the address. |
| What does a small file cost that a page does not read? | From 4,096 bytes on a whole memory page of 16 KiB or more. |
| And an answer without a body? | Hardly anything. A page that was busy for 12 seconds asked for 100,000 missing files. The host app grew by 1 MB and the process of the page by 1 GB. |
| What of a page that stops for a file, with an `XMLHttpRequest` that is not asynchronous? | It takes nothing else meanwhile and asks nothing. WebKit collects the file in the host app and hands it over as a whole. It gives these requests, and no others, a `timeoutInterval` of ten seconds, on iOS 26.4.1 and 27.3 and on macOS 27. In its sources iOS 17 does the same. |
| Does WebKit say when a page has got something? | No. But everything reaches its process in order, also the answers to its messages. |
| Can an empty script ask? | Yes, but WebKit takes each script of the host for an action of the user. `navigator.userActivation.hasBeenActive` was true from the first one on, and never with a message that the page keeps open. |
| When does JavaScriptCore give memory back? | With timers on the thread that has made the virtual machine, if that has a run loop. On a dispatch queue up to 125 MB of one text stayed, and `JSGarbageCollect` did not help. |
| What does one text of 4,194,304 units cost in a kernel? | What it is made of decides. 1.4 million empty objects took up to 228 MB for five seconds, one long string 24 MB at most. |
| Does the system count memory that JavaScriptCore uses for the second time? | No. 1.4 million objects took 104 MB in a new process on the Mac. Once they had been given back, the next 1.4 million took nothing while they were in use. |
| Does `URLSession` read an image that nobody wants? | Yes, all of it. Suspending the request stops it after 1.3 MB more. The time limit without progress goes on, other than the documentation says. |
| How long can the header of a response be? | As long as the server likes (ADR 0042). 262,144 octets with 43,913 cookies are read in 0.1 seconds. |
| How often is the longest `Cookie` field in memory? | Once in the library and up to twice in `URLSession`: six requests with 4 MB each held up to 52 MB there. |

## Results

Two collections of the pool and two of the load, each from cleared data. Numbers of the two runs that differ are given as a range.

| Case | Result |
| --- | --- |
| IE02, IE03 | Three Portals of two apps stayed, and one more ended the one that had been hidden first. Five visible ones stayed until they were hidden. |
| IE04, IE05 | Each document heard once that it was hidden, also right before its end. One with a busy kernel or a busy page ended after 1.0 seconds. One that was shown again in time stayed. |
| IE06, IE07 | The number can change at any time. A warning ended the hidden Portals, and no visible one. |
| IE08 | A Portal that its host had just let go of was gone and took up no place. |
| IE09 | The empty view of `warmUp` left nothing. |
| IE10 | Every text arrived whole. One took 24 MB at most (a text of halves of pairs), and the main thread was away for 4 ms at most. |
| IE11, IE14 | See the next table. |
| IE14, idle | One text of 1.4 million objects took 217 to 219 MB. Nothing of that was left five seconds later, while the Portal stayed open. |
| IE12 | The main thread was away for 3 ms at most, and the host app grew by 4 MB at most. After three seconds the kernel had read all of the 50,000 tiny texts and 6,718 to 6,763 of the 20,032 middle ones. The others waited in the page. In front of a busy main thread 32 long ones took 4 MB, 5,120 shorter ones of 40 elements in one window 4, and as many of 40 windows one after the other 4, because the host took only the 128 of the first. Twelve of the longest answers took 21 to 25 MB while their page was busy. |
| IE13 | 32 MB for 100 files of 4 MiB, 43 to 46 MB for 16 images of 10 MiB, 40 to 41 MB for small files, and 1 to 2 MB after the end. Then the page read all of them, and each was whole. The requests that a busy page made besides held 32 MB at most (100 with a long address). Those beyond 16 MiB failed: 97 of 100 long addresses and 16,246 of 20,000 plain ones. The long addresses kept the main thread busy for 0.4 seconds in the release build, about as long as WebKit alone needs for them, and for 5.1 in the debug build. A page that stopped for twelve files in turn, with 24 others on their way, had all 36 within 0.1 seconds. The host app grew by 34 MB. |
| IE15 | The first mini app opened after 560 to 562 ms and had its first answer after 594 to 596 ms. After `warmUp` it was 463 to 469 and 494 to 500 ms. Medians of five, a debug build and a release build. |

**All that hostile mini apps can do at once** (IE11, IE14). Megabytes of the host app at the worst moment, above what it had before.

| Hostile mini apps, and what they do | At the worst moment | Main thread away | A call of an ordinary mini app | Once all had ended |
| --- | --- | --- | --- | --- |
| 1, the longest texts and 8 MiB waiting | 66 to 69 MB | 1 to 4 ms | 3 to 5 ms at most, 0 to 1 ms usually | 13 MB |
| 2, the longest texts and 8 MiB waiting | 110 to 118 MB | 7 to 9 ms | 6 to 10 ms at most, 0 to 1 ms usually | 26 MB |
| 3, the longest texts and 8 MiB waiting | 151 to 156 MB | 8 to 13 ms | 18 to 42 ms at most, 1 ms usually | 38 to 39 MB |
| 3, 575 short requests waiting | 119 to 128 MB | 3 to 6 ms | 6 ms at most, 0 to 1 ms usually | 42 to 45 MB |
| 3, 290 requests with 4,000 parts waiting | 129 to 131 MB | 2 ms | 1 to 2 ms at most, 0 ms usually | 37 to 38 MB |
| 3, the longest cookies, and headers full of new ones | 80 to 81 MB | 1 to 3 ms | 1 to 2 ms at most, 0 ms usually | 5 MB |
| 1, texts of 1.4 million objects | 197 to 228 MB | 2 to 3 ms | 16 to 19 ms at most, 0 ms usually | -3 MB |
| 2, texts of 1.4 million objects | 413 to 452 MB | 2 to 3 ms | 18 to 19 ms at most, 0 ms usually | -3 MB |
| 3, texts of 1.4 million objects | 558 to 610 MB | 0 to 2 ms | 18 to 19 ms at most, 1 ms usually | -4 MB |

**Before and after.**

| What a page does | Before | Now |
| --- | --- | --- |
| 100 files of 4 MiB, while it is busy | +392 | +32 |
| 20,000 files of 64 KiB | +1,252 | +31 |
| 8,192 files of 4 KiB, while it is busy | +119 | +41 |
| 16 images of 10 MiB, while it is busy | +257 | +46 |
| Twelve of the longest answers, while it is busy | +119 | +25 |
| 5,120 texts of 16,000 letters on 40 elements, while the main thread is busy | +160 | +4 |
| 100 requests with an address of 1 Mi, while files wait for it | +301 | +32 |
| One text of 4 Mi units, five seconds later | up to +125 | +0 |

### What is let go, and what comes back later

These are two things. **The library lets go of everything at once:** a Portal that ends gives up its view, its virtual machine with its context and its thread, its
channel and all that waited (I10, IG18 and IE08 look at that with weak references). In one more trial the tool `heap` looked into the process right after three hostile mini
apps had closed, and found none of these objects, only what belongs to the app: the sessions of its mini apps and the list of their stores.

**The memory comes back when the system takes it back.** At that moment the app was still 38 MB larger than before. Most of that were the bodies of three requests
that their service had not answered yet, because a request that has begun goes on without its page (SPEC §5.2). The others were 73 instances of `URLSession` that were ending, and pages that
the allocators keep for a while. 20 seconds later the app was as large as before. So a host app that is short of memory cannot count on having it in the moment in which
a Portal ends. The table above shows what was left five seconds later.

### What WebKit itself takes from a page

One page at a time in an app without the library, as a release build, each in a process of its own, in two runs. The code of the trial is not in the repository.
Megabytes of the host app above before, and how long its main thread was away. Mi stands for 1,048,576 ASCII letters.

| What the page does | At the worst moment | While the page is there | Main thread |
| --- | --- | --- | --- |
| A request for a file of the package with a header field of 48 Mi | +113 | +48 | 0.2 s |
| The same with a body of 48 Mi | +163 | up to +48 | 0.0 s |
| The same with an address of 16 Mi | +82 | +32 | 0.1 s |
| 1,000 requests at once, each with a header field of 1 Mi, and answered at once | +492 | nothing | 3.3 s |
| The same with an address of 1 Mi each | +432 | +4 | 3.8 s |
| 1,000 times another address of 1 Mi for a frame, by its `location.hash` | +225 | +209 | 0.0 s |
| `prompt` or `alert` with 48 Mi | +77 | +48 | 0.0 s |
| `document.title` of 48 Mi | +60 | nothing | 0.0 s |
| `history.replaceState` with an address of 16 Mi | +112 | +32 | 0.1 s |
| 50 calls of `history.pushState` with a state of 1 Mi. WebKit allows 64 Mi in all | +100 | +100 | 0.0 s |
| A frame with a name of 16 Mi | +80 | +64 | 0.1 s |
| A text field of 16 Mi that has the focus and is selected | +109 | +61 | **4.0 s** |
| 50,000 elements with a layer of their own | +162 | +80 | 0.7 s |
| 500 frames | +9 | +6 | 0.2 s |
| The console, and uncaught errors | nothing | nothing | 0.0 s |

50,000 changes of `document.title` and 50,000 calls of `prompt` kept the main thread busy for less than 0.01 seconds at a time. Four seconds after the page and
all that could hold it had gone, 10 MB of the text field were left, and at most 4 of anything else.

So a page that is made for it can still make any app large that shows it in a WebView, or hold up its main thread. Nothing in the interface of WebKit limits that.

## Defects found and fixed

By the measurements:

- **A page could keep as much in its host app as it asked for.** What nobody had read stayed there, 1,252 MB for 20,000 small files.
- **The garbage of a long text stayed** until the next one came.
- **The requests that had run stayed in an array of the session** with their bodies, until the last one of them was done.
- **Requests for files had no limit.** Files wait for a page that is busy, and so did all requests behind them. 100 with an address of 1 Mi characters took 301 MB,
  and 20,000 that the page had given up 94.

By two independent reviews of the code, one of them for security:

- **A page that wrote its document anew got room for 128 more texts on their way each time.** `document.open` keeps the window, and WebKit starts the relay again. Elements from before keep
  the earlier one, with a count of its own. 48,640 texts from 380 elements took 785 MB while the main thread was busy, in a trial of the library's own channel on the Mac. The same went with one document after
  the other that a script made. Now the window counts, and one that the host has not admitted yet sends nothing but the text that asks for it (IE12).
- **Small files took more than they counted for.** WebKit keeps whole memory pages. 8,192 files of 4 KiB are 32 MiB by their length, and took 119 MB (IE13).
- **More units than 2,097,152 could be on their way,** because a text only counted for those after it, and because any text could go past the others as the request for the host's texts. Only a text of the length of a key can now.
- **Requests for files had no limit,** which the measurements had shown too. That review saw 4,060 MB for 200 requests with a body of 10 MB.
- **A page could stand still for ever.** With 32 MiB of files on their way it read one more with an `XMLHttpRequest` that is not asynchronous. That file waited for room, and the page for the
  file. Such a file passes all others now (IE13).
- **One answer counted twice** among those that nobody hears, if it was there before its call had a place and the document ended then (I17). Only a number of the diagnostics was wrong.
- The reference of `onRetire` did not say that it also hears of Portals that have made room for others, which a host must not open again right there.

Planted defects, one at a time in a copy of the code:

- 26 in the classes that count what a Portal holds and which calls run. `check_t55_limits.py` noticed 25. It has one more case since then, in which an answer of the kernel is one of the
  1,100 texts as well, and notices all.
- Three in the closing of databases. `check_t50_storage.py` notices all.
- 32 in the rest of the library, in real Portals: 14 in the pool, and 18 in what waits for a page or for the host. The first round missed seven. One of them was in code that nobody needed, which is gone.
  The other six showed checks that were too blunt. The process of an idle page takes all that it is given, also what no script reads, so the scenes about files, images and long answers have a busy page now.
  And some limits were far above what the library takes. The suites of T55 notice all of them now.

## Not established

- **Physical iPhones,** and when the system sends a warning or ends an app there (T60). What an app may have depends on the device and on what else runs.
- **Memory of the pages.** They are processes of their own, and what a page does there does not count against the host app.
- **A limit for what WebKit itself takes from a page** ([above](#what-webkit-itself-takes-from-a-page)). Nothing in its interface offers one.
- **A service that sends a header without an end.** `URLSession` reads it until the request is over, two minutes at most.
- iOS 17 to 26.3 (T60).

## For the maintainer to decide

None of this holds up T56.

| Question | Recommendation |
| --- | --- |
| **How many values may one text have?** SPEC §4.8.1 limits the length of a text and the members of each object, but not how many objects, arrays, strings and numbers there are in all. 1.4 million empty objects fit into one text. The kernel needs 228 MB and five seconds for them, inside of the host app on iOS. | A limit in §4.8.1: a guest text has at most 262,144 values. The client refuses a longer request in the page, and the host drops such a text before it builds a value from it. Then one text takes 70 MB at most. A stored value of 1 MiB can still have one value for every four characters. |
| **How long may all cookies of a mini app be together?** This is [the question of T54](android-capacity-verification.md#for-the-maintainer-to-decide). On iOS six requests with the longest `Cookie` field that is possible hold up to 52 MB in `URLSession`. | 393,216 octets, as there. Then it is 5 MB. |

## Reproduce

```bash
pnpm run build:native
python3 native/ios/check_t55_limits.py        # what a Portal holds and runs; no simulator
python3 native/ios/check_t50_sessions.py      # bodies, cookies and what a waiting call keeps; no simulator
python3 native/ios/check_t50_storage.py       # databases that close; no simulator
python3 native/ios/build_t41.py
python3 native/ios/run_t55.py --run first
python3 native/ios/run_t55.py --run repeat
python3 native/ios/verify_t55.py
python3 native/ios/run_t55_load.py --run first
python3 native/ios/run_t55_load.py --run repeat
python3 native/ios/verify_t55_load.py
```

The runs need the simulator of `local-results/ios-ownership.json`, as [described for T41](../native/ios/README.md#build-collect-and-verify-the-bridge-app). Those of the load
install the app without any data. Verifying the retained reports needs no simulator.
