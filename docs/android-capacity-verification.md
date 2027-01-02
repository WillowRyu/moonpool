# T54 — Limits for open Portals and for what a mini app sends, on Android

Date: 2027-01-02 (Asia/Seoul)
Status: verified. Two collections pass 1,078 checks, 438 of the pool and 640 of the load, on Android 17 / WebView 145.0.7632.218, one of a debug build and one of a release build.
Design: [ADR 0060](adr/0060-end-hidden-portals-first-and-keep-three.md), [ADR 0061](adr/0061-limit-what-a-mini-app-can-send-and-leave-waiting.md)
and [ADR 0062](adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md) (accepted), and [ADR 0063](adr/0063-keep-what-mini-apps-send-out-of-the-java-heap.md)
and [ADR 0064](adr/0064-look-at-large-values-without-copying-them.md) (proposed). It carries out SPEC §4.8.1 and §6.5 and touches §9.1, §9.4 and §9.6.
Code and criteria: [native/android](../native/android/README.md#t54-open-portals).

A host app keeps three Portals open unless it chooses another number. And whatever a mini app sends through the bridge, it does not fill the memory of its host
or hold up the others. WebView itself still lets a page do that ([below](#what-webview-itself-takes-from-a-page)).

## What was built

- **The pool.** `OpenPortals` ends the Portal that has been hidden longest when one more than its number opens, and every hidden one when memory is short.
- **The limits of SPEC §4.8.1,** in the shared kernel, in the client and in the Android library: for a text, for names, for what a Portal holds and for the
  calls that run at a time.
- **A slower page.** The packaged script of the page sends two batches ahead at most, and waits until the kernel has read one of them.
- **Long texts outside of the Java heap,** and in pieces on their way through the engine.
- **Turns for the cookies of responses,** a thousand lines each time for all mini apps together, and no object for everything that a header can have very much of.
- **A kernel that looks at a value without copying it** and keeps nothing of a request while its provider works. iOS uses the same kernel.
- **The number of cookies** of a mini app (rule D10 of the [cookie profile](native-cookie-c04-profile.md)), and databases that close with the last Portal of their
  app (D16 of [T49](android-storage-verification.md)).
- `PortalWeb.warmUp`, which a host app can call before its first Portal.

## Configuration

As for [T40](android-guest-bridge-verification.md#configuration): the dedicated `Moonpool_C10_Retirement_API37` AVD with two cores and 4 GB of memory, Android
17, WebView 145.0.7632.218, `javascriptengine` 1.1.1. Each app has a Java heap of 192 MB there.

## What the platform does

Measured with trials on the same device before the change. They are not in the repository.

| Question | Observation |
| --- | --- |
| Where do texts of a page wait? | In the queue of the host's UI thread, one task for each. WebView has no flow control there. 50,000 tiny texts kept the thread busy for 1.4 seconds. |
| How many octets does a string of the host take? | One for each letter if all are Latin-1, otherwise two. So Korean texts take twice as much as English ones. |
| What does the engine's library do with a script? | A string is copied several times. From a file descriptor the library reads it piece by piece, if it knows the length before. |
| And with a text that comes out of the engine? | It reads all of it into an array and makes a string of that, on its own thread and without flow control. |
| Who reads the files that the loader gives to WebView? | Up to six threads for all web views of the process together. Each file goes into a pipe of about 2 MB, also if the page does not read it. |
| Is the channel of a frame safe from the page around it? | No. WebView keeps the window of the empty first document for the page of the same origin that loads into it. A page that has changed `Object.defineProperty` there gets the channel at the moment when the packaged script takes it away. |
| Does WebView itself bring texts of a page into the host app? | Yes, and without a limit. See [below](#what-webview-itself-takes-from-a-page). |
| What is left right after a collection? | All that was in use when it began, and all that was made while it ran, in use or not. Under three hostile mini apps that was up to 59 MB more. |
| When is shared memory free again? | When the collector has found that nothing refers to it. Each call makes enough other garbage for that: three hostile mini apps never had more than 5,170 texts there, and the system allows 65,530 mappings. |
| What does `View.post` do for a view that is not on the screen? | It never runs. So the library asks the thread itself. |
| Who tells an app that memory is short? | Android 14 to 17 do not send the levels that say so (ADR 0060). `am send-trim-memory` does, but only a level above the last one. |

## Results

Two collections of the pool and two of the load, each from cleared data. Numbers of the two runs that differ are given as a range.

| Case | Result |
| --- | --- |
| E02, E03 | Three Portals of two apps stayed, and one more ended the one that had been hidden first. Five visible ones stayed until they were hidden. |
| E04, E05 | Each document heard once that it was hidden, also right before its end. A runtime that was busy ended after 1.0 seconds. One that was shown again in time stayed. |
| E06, E07 | The number can change at any time. Of six warnings of the system the four of ADR 0060 ended hidden Portals, and no visible one. |
| E08 | The page that was seen had the score 1 and the hidden one 900. |
| E09 | The empty view of `warmUp` left nothing. |
| E10 | Every text arrived whole. All that was made of one in the heap was 101 MB at most, and up to 37 MB of it were there at a time. The UI thread was away for 24 ms at most. |
| E11, E14 | See the next table. |
| E12 | The UI thread was away for 25 ms at most, and the heap grew by 17 MB at most, with what was not collected yet. Of the 50,000 tiny texts the kernel had read 6,397 to 7,613 after three seconds, and the others waited in the page. 32 long ones in front of a busy UI thread took 7 MB. |
| E13 | 34 MB for 16 files, and 0 to 1 MB after the end. |
| E15 | The first mini app opened after 363 to 493 ms and had its first answer after 541 to 659 ms. After both calls it was 26 to 36 and 91 to 108 ms. Medians of five, a debug build and a release build. |

**All that hostile mini apps can do at once** (E11, E14). Megabytes of the Java heap at the worst moment, of 192, and above what it was before outside of it.

| Hostile mini apps, and what they do | Heap in use | With what was not collected yet | Outside of it | UI thread away | A call of an ordinary mini app | Heap once all had ended |
| --- | --- | --- | --- | --- | --- | --- |
| 1, the longest texts and 8 MiB waiting | 8 to 11 MB | 36 to 52 MB | 61 to 78 MB | 22 to 28 ms | 31 to 34 ms at most, 2 ms usually | +0.1 MB at most |
| 2, the longest texts and 8 MiB waiting | 10 to 12 MB | 42 to 48 MB | 122 to 123 MB | 34 to 37 ms | 53 to 54 ms at most, 4 ms usually | +0.4 MB at most |
| 3, the longest texts and 8 MiB waiting | 12 to 13 MB | 93 to 99 MB | 188 to 189 MB | 28 to 40 ms | 50 to 70 ms at most, 4 to 8 ms usually | +0.6 MB at most |
| 3, 575 short requests waiting | 16 to 18 MB | 56 to 61 MB | 189 MB | 25 ms | 40 to 47 ms at most, 3 to 4 ms usually | +0.5 MB at most |
| 3, 290 requests with 4,000 parts waiting | 10 to 13 MB | 42 to 59 MB | 177 to 180 MB | 28 to 43 ms | 57 to 72 ms at most, 2 ms usually | +0.4 MB at most |
| 3, the longest cookies, and headers full of new ones | 15 to 21 MB | 43 to 123 MB | 96 to 211 MB | 35 to 36 ms | 73 to 91 ms at most, 5 to 14 ms usually | +3.2 MB at most |
| 1, texts of 1.4 million objects | 9 to 13 MB | 14 MB | 12 to 24 MB | 21 to 29 ms | 37 to 50 ms at most, 1 ms usually | +0.0 MB at most |
| 2, texts of 1.4 million objects | 10 to 13 MB | 18 MB | 25 MB | 20 to 27 ms | 32 to 49 ms at most, 2 ms usually | +0.0 MB at most |
| 3, texts of 1.4 million objects | 10 MB | 18 to 23 MB | 37 to 44 MB | 33 to 34 ms | 44 to 46 ms at most, 1 to 2 ms usually | +0.0 MB at most |

What was in use is what a collection found and left. What is made while one runs does not count, because the collector looks at that only the next time. The third
column has that too, and differs much from run to run. It can be all of the heap for a moment, and whoever needs memory then waits for the collector. In the row
with cookies 2 MB of the last column are the cookies of three mini apps, which outlive their Portals (SPEC §6.5).

**Before and after.** Single trials of the debug build on the way, with what was fixed in between. Megabytes of the heap above what was in use before.

| What a page does | T53's library | Now |
| --- | --- | --- |
| One text of 4 Mi control characters | +82 | +9 |
| One text of 4 Mi Korean letters | +37 | +9 |
| Six answers of 2 MiB that are longer in JSON | not enough room | +24 |
| All of it at once, one mini app | 68 in all | 16 in all |
| A waiting request with an address of 4,000 parts and 1,000 header fields | 0.32 each | less than 0.002 each |
| 50,000 tiny texts | UI thread away for 1.4 s | for 0.03 s |

These trials still counted what was made while the collector ran, [which was a mistake](#defects-found-and-fixed). So both numbers of the fourth row are somewhat
too high.

**The process of all kernels.** The same trials with the kernel as it was and as it is now. Each page sends texts of 4,194,100 units without pause, and every text is made of
the parts that the first column names. Megabytes of the process at its worst moment, and milliseconds until the slowest answer came. Most of this memory is
free already: V8 collects late where there is room.

| Parts | Before, 1 mini app | Now | Before, 3 mini apps | Now |
| --- | --- | --- | --- | --- |
| One long string | 179 MB | 178 MB | 214 MB | 213 MB |
| Empty objects | 604 MB, 3.4 s | 430 MB, 1.4 s | 1,316 MB, 6.7 s | 879 MB, 3.2 s |
| Numbers | 1,004 MB, 2.5 s | 640 MB, 0.9 s | 1,063 MB, 5.1 s | 995 MB, 2.0 s |
| Short strings | 838 MB, 1.9 s | 669 MB, 0.7 s | 903 MB, 3.5 s | 713 MB, 1.6 s |
| Arrays with a number and the next array, a million levels | 718 MB, 3.7 s | 475 MB, 1.1 s | 1,129 MB, 6.7 s | 585 MB, 2.4 s |
| Arrays in arrays, two million levels | 1,043 MB, 5.0 s | 511 MB, 1.9 s | 1,813 MB, 9.7 s | 670 MB, 3.7 s |
| Objects in objects, 700,000 levels | 1,267 MB, 1.5 s | 500 MB, 0.7 s | 1,406 MB, 3.0 s | 638 MB, 1.5 s |

What one such text needs at least was measured in Node on a Mac, as live memory: 724 MB for the brackets and up to 425 for the others before, 174 MB at most now. The
value itself takes up to 120 of them.

### What WebView itself takes from a page

One page at a time, in two trials with the debug build. The code of the trials is not in the repository. 16 and 48 Mi ASCII letters, in megabytes above before.
WebView makes these strings by itself: the library has no `WebChromeClient`, and its `shouldInterceptRequest` gets the request with all its fields.

| What the page does | Heap with 16 Mi | Heap with 48 Mi | Outside of it with 48 Mi |
| --- | --- | --- | --- |
| `console.log`, also of a frame | +16 | +48 | +204 |
| An uncaught error, or a promise that is rejected | +16 | | |
| `prompt` | +16 | +48 | +276 |
| A header field of `fetch` for a file of the package | +16 | +48 | +238 |
| The text of a field that has the focus, 4 Mi | +4 | | |
| An address of 2,000,000 letters, which is the longest that is sent | +4, and +19 for 16 at a time | | |
| `history.replaceState` with such an address, or an image that has it | +4 | | |
| The text of `alert` or `document.title` | nothing | | |

50,000 messages for the console kept the UI thread busy for 0.3 seconds, 50,000 uncaught errors for 0.3, and 50,000 changes of `document.title` for 0.9. 50,000
calls of `prompt`, 2,000 requests at a time and 5,000 calls of `history.replaceState` kept it busy for less than 0.04.

So a page that is made for it can fill the heap of any app that shows it in a WebView, and the library cannot prevent that. Nothing in the interface of WebView limits
these texts, and a page that finds its own console replaced still has that of a frame. The heap was never filled on purpose.

## Defects found and fixed

By the measurements:

- **A text for the engine was there as one script,** up to six times as long as the text. Two mini apps together could fill the heap.
- **Bodies of requests and responses were in the heap up to three times,** because they were JSON text inside of JSON text.
- **A page could keep the UI thread of its host busy** with many small texts, 1.4 seconds for 50,000.
- **The body of a request that had ended stayed** for up to two minutes, in the timer of the HTTP client.
- **A waiting request could take ten times its text.** OkHttp keeps a string for each part of an address and each header field.
- **One text could need 724 MB in the kernel,** and the kernel kept the request of each call that waited, 51 MB for eight values of 1 MiB.

By two independent reviews of the code, one of them for security:

- **The call stack showed page code the raw channel,** and with it a way past the packaged script. The scripts are strict now, and G03 has a page that tries it.
- **A frame of the app's own origin still shows it.** The host drops what comes from there, but only once it is in its memory. No script in a page can prevent
  that with this version of the WebView library (ADR 0063).
- **`cookies.get` could take several times the memory of its answer,** and its answer had no limit before the kernel saw it.
- **A response with tens of thousands of cookies held up the UI thread,** because reading them kept the lock that the end of a document needs.
- **A script could take protected cookies off the device** (§9.4). With 180 long ones of its own the file of the app became too long, and was deleted.
- **A read with a key that no entry can have ended the Portal** if another call came right behind it. Its answer took the room of that call.
- Eight mistakes that no test noticed, for example another number of texts that may wait. Tests notice them all now.

By the scene with cookies, which the load got after the reviews:

- **The header of one response made up to 90 MB of garbage,** and 18 such headers at a time filled the heap up to its limit of 192 MB. The app went on, but with
  nothing left for itself. Now it is 34 MB at most.
- **One such header of each app at a time was still too much** in the release build, which is twice as fast. Three hostile apps had 107 to 192 MB in the heap at the
  worst moment, in five runs. Now the responses of all apps take turns. Eleven of twelve runs of that build had 63 to 123 MB, and one had 175 MB.

By a last look at what one app can hold with its cookies, on the development machine:

- **Six requests held 45 MB of cookies.** The HTTP client has the `Cookie` field twice while it sends it, and 1,000 cookies of 4,096 octets can all belong to
  one service. A service that did not read kept them there for two minutes. Requests with more than 65,536 octets of cookies now go one after another, and
  hold 7.5 MB. `check_sessions.py` has the case.

Three criteria of the load were wrong, and were changed after a collection had failed:

- **"Nothing is left" had no room for the cookies,** although they are meant to stay. Two heap dumps, of the library before and after the last change, show the same
  rest: 1.8 MB for the three jars.
- **The most heap at any moment had to stay below 160 MB.** But that counts what is free already, and nobody loses anything by it. It is in the reports and in the
  table above, and no criterion any more for hostile mini apps that do all that they can.
- **What was in use had garbage in it as well.** It was the size of the heap right after a collection. But the collector works while the app goes on, and what is
  made meanwhile stays until the next time, in use or not. Three mini apps with short requests had 75 MB that way in one run, with 70 allowed. Those with cookies
  had up to 91, and 100 had been allowed there for this reason. A trial of 32 scenes then looked 2,163 times. In the 1,796 looks with a single collection no more
  than 23 MB had been in use when it began, but up to 59 MB were made while one ran, and 103 MB once. Now what was made meanwhile is taken off, and only looks with
  a single collection count. One, two and three mini apps may have 30, 40 and 50 MB in use, with cookies or without. Before, it was 40, 55 and 70. A single text is
  over too soon for that. What counts for it is all that is made in the heap, and for a flood of texts the most heap at any moment.

And three checks of earlier tasks did not fit the limits any more:

- **Names with alike hashes** (S03 of [T51](android-security-verification.md) and of [T52](ios-security-verification.md)). The client refuses so many names now, so
  they did not get to the host. On iOS the check failed, because it also asks whether such names are slow. On Android it passed and proved nothing. Both now send
  texts past the client, with as many names as SPEC allows and with more. With the defect of T51 put back, Android's took 2.5 seconds instead of 0.1 and failed.
- **The order of 500 calls** (IG05 of [T41](ios-guest-bridge-verification.md)). A call that is refused took one step of a promise more than one with a result, so
  the page wrote them down in another order than the host had answered them.

Planted defects, one at a time in a copy of the code:

- **44 in the shared kernel.** Its tests noticed 35 at once and 40 after five new ones. The other four change how much work is done and no result.
- **26 in the classes that count** what a Portal holds, which calls run and which batches the host has taken. `check_limits.py` notices all.
- **19 in the Android library,** each built into the app and run on the emulator. The runs noticed 16. A Portal that is hidden twice should keep its place, but the
  test hid the last one twice, where no place can change. And the empty view of `warmUp` went away also if nobody destroyed it, once its memory was collected after
  29 seconds; the test waits for ten now. The last defect sends a long call through the engine in one piece, which a test without a device notices.
  The four of the load ran again with the corrected measure, and it notices all of them. With long texts in the heap one mini app has 62 MB in use, and 10 without.
- **Three in the closing of databases** ([T49](android-storage-verification.md)) **and 34 in the limit for cookies.** All are noticed.

## Not established

- **Devices with a smaller heap.** Everything here had 192 MB. For a phone
  [Android 12 requires](https://source.android.com/docs/compatibility/12/android-12-cdd) 80 MB at 320 dpi, 112 at 420 and 128 at 480 (T59).
- **Files that a page does not read.** They cost the host app about 2 MB each, and nothing in the interface of WebView limits that (ADR 0063).
- **What WebView itself takes from a page** has no limit. Whether a host app is better off with its Portals in a process of their own was not tried.
- **A service that never ends a line.** OkHttp reads the line before each part of a chunked response without a limit (ADR 0046, 0063).
- **Memory of the pages.** They are processes of their own, and what a page does there does not count against the host app. The system decides what it ends.
- **A device where the process of the kernels gets less memory.** With 4 GB in all nothing ended it. The system can, and then every Portal ends as
  `HOST_RUNTIME_FAILED` or `HOST_MEMORY_EXCEEDED` ([T46](android-process-loss-verification.md)).
- **Warnings of the system.** The test sent them. Android 14 to 17 send none of the four by themselves.
- Android 12 to 16, other WebView versions and physical devices (T59).

## For the maintainer to decide

None of this holds up T55.

| Question | Recommendation |
| --- | --- |
| **How long may all cookies of a mini app be together?** SPEC §6.5 limits only their number. 1,000 of the longest take 12 MB of the heap for each app until the process ends, and a request can carry 4 MB of them. | A limit in §6.5: the names, values, domains and paths of a jar have at most 393,216 octets together. Then the jar takes 0.4 MB. |
| **An answer that the kernel gives by itself can be a few hundred units longer than its request.** It keeps the room of that request, so a Portal can hold slightly more than §4.8.1 allows. | One sentence in §4.8.1 that allows it. To count the answer anew could end in no room for it, and then the page would wait in vain. |
| **Should the library need androidx.webkit 1.16 or later?** Only from there on it can have a script world of its own, and a page would not get the channel through a frame (ADR 0063). It changes ADR 0043 and needs a newer WebView than the one of the emulator. | Not for this alone, because a page that is made to fill the heap has [other ways](#what-webview-itself-takes-from-a-page). Together with the next reason to raise the version. |
| **A service can fill the heap with a line that never ends.** | Leave it and say so, as the README does. The host app has approved each service by itself. |
| **On a device without any room a closed database cannot be opened again,** so a mini app cannot even read until there is some. | Leave it. SQLite makes another file beside one that it opens, and there is no room for that. |

## Reproduce

```bash
pnpm run build:native
python3 native/android/check_limits.py        # what a Portal holds and runs; no device
python3 native/android/check_calls.py         # the scripts for the engine; no device
python3 native/android/check_sessions.py      # bodies, and what a waiting call keeps; no device
python3 native/android/build_t40.py
python3 native/android/run_t54.py --run first
python3 native/android/run_t54.py --run repeat
python3 native/android/verify_t54.py
python3 native/android/run_t54_load.py --run first
python3 native/android/run_t54_load.py --run repeat
python3 native/android/verify_t54_load.py
```

The runs need the emulator of `local-results/android-ownership.json`, as [described for T40](../native/android/README.md#build-collect-and-verify). Those of
the load clear the data of the app. Verifying the retained reports needs no device.
