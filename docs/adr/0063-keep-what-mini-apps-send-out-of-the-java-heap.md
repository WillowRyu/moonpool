# 63. Keep what mini apps send out of the Java heap

Date: 2027-01-02
Status: Proposed. It adds no rule to SPEC. It is about how the Android library keeps the limits of [SPEC §4.8.1](../../SPEC.md#481-limits), and about what
a guest can do to its host, the subject of §9. T54 built it.

## Context

ADR 0061 limits what a mini app can send and leave waiting. It left open what that costs the host app on Android. There every app has a Java heap of a fixed
size, 192 MB on the emulator, and an app that needs more ends with all its mini apps. T54 measured what one of them can do within the limits:

- **One text of 4 Mi control characters took 82 MB,** because the whole script for the engine was one string, with six characters for each of them.
- **The body of a request or a response was there several times:** in JSON text, in JSON text inside of that, and decoded.
- **Everything at once took 67 MB:** the largest requests that run and wait, answers of 2 MiB and values of 1 MiB. Two such apps could fill the heap.
- **A waiting request could take ten times its text.** One with an address of 4,000 parts and 1,000 header fields took 322 KB, and hundreds can wait.
- **50,000 tiny texts kept the UI thread busy for 1.4 seconds.** WebView puts each text into the queue of that thread before the library can look at it.
- **Responses with very many cookies filled the heap.** The header of one has room for 262,144 octets. The library made up to 90 MB of them on the way, for
  example of words that could be a date, and three apps can get 18 responses at a time.
- **Six requests held 45 MB of cookies.** An app can have 1,000 cookies of 4,096 octets that all belong to one service, and the HTTP client has the
  `Cookie` field of each request twice while it sends it. A service that does not read keeps them there until the request times out.

## Decision

- **The engine gets its scripts in pieces,** through a pipe. The library never has a whole script.
- **Bodies stay out of the JSON text** between the shared kernel and native code. They cross beside it, as they are.
- **What waits lies in shared memory that only this process knows,** outside of the Java heap: guest texts, bodies and answers from 16 Ki units on, and what a
  waiting call brings from 1 Ki units on. The system has the memory back once nothing refers to a text any more. Without such memory it is the heap.
- **A waiting call is nothing but its text.** The library checks the service when the call arrives, and reads the rest when its turn has come.
- **A long text of a call leaves the engine in pieces,** and a response is decoded while it arrives.
- **One long answer at a time is on its way to the page.** The engine gets the next one when WebView has the one before.
- **Responses take turns when their cookies are read,** those of all mini apps together, a thousand lines each time. Several workers would make objects
  faster than they are collected. Each app has one response among them, so its service hardly holds up those of others. The library also no longer makes objects
  for everything that a header can have very much of. 34 MB is the most for one response now, instead of 90 MB. Nothing of the header is kept while the body
  arrives, and the text of `cookies.get` is written where it stays.
- **One request with more than 65,536 octets of cookies at a time is under way for each app.** The others wait inside of the places that they have, and
  requests with fewer cookies go on. Nothing of the cookies is kept after the request.
- **The calls of a group that run at a time have 4,194,304 units together,** half of what SPEC allows.
- **The library's script in the page sends two batches of texts ahead at most.** A batch is 64 texts or 1,048,576 units. The host says when the kernel has
  read one, and the other texts wait in the page. In the main document page code cannot get around this script, as its channel is taken off the page
  before that code runs (ADR 0043). The script is strict, so its functions show nothing to page code that they call. The checks of §9.1 stay as they
  are, and the host's word about a batch carries no data.

## Consequences

- The same mini app now leaves 11 MB of the heap in use at most, with what the host app itself has, and three of them 21 MB, also while services send them
  headers full of cookies. What is not collected yet comes on top, and can fill the rest of the heap for a moment. An ordinary app beside them goes on. Texts
  that no one has read no longer keep the UI thread busy: 50,000 tiny ones take it for 25 ms at a time.
- The memory outside of the heap has no fixed limit. One hostile app took up to 80 MB of it, and three up to 230 MB. It is free again once the Portals have
  closed. A device without enough ends apps in the background first.
- **Files that a page asks for and does not read cost about 2 MB each.** WebView fills a pipe for every answer, and no interface of it limits that. A page
  of many megabytes of images costs the same. The memory is free when the page has read them or its Portal has closed.
- **A hostile page can still send from a frame.** WebView gives the channel to every document of the app's origin. A page can reach into the window of its
  frame before the library's script runs there, and take it. The host drops what a frame sends, but only once it lies in the heap and in the queue of the
  UI thread. So neither its length nor its pace has a limit.
- **WebView itself takes texts of a page into the heap too.** Its browser part runs in the host app and makes a string there of each message for the console,
  each uncaught error, the text of a `prompt`, and the address and the header fields of each request for a file of the package. 48 MB of such text took
  48 MB, and nothing in its interface limits that. So a page that is made for it can fill the heap of any app with a WebView. This ADR is about mini
  apps that send too much by mistake, and about all that goes through the bridge.
- **An answer of the kernel itself can be a few hundred units longer than the request whose room it takes.** So a Portal can hold slightly more than the
  9,437,184 units of SPEC §4.8.1.
- **OkHttp reads the line before each part of a chunked response without a limit.** A service that the host has approved can fill the heap with such a line
  until its request times out. No page can do it, and only another HTTP client or a change of OkHttp would prevent it.
- A call takes as long as before, about 0.8 ms, and so do a dozen large ones at once. 900 calls at once take 0.67 seconds instead of 0.44.
- Each text that lies outside needs a mapping. Three hostile apps had up to 5,170 of them, and Linux allows 65,530 for a process.
- What a text costs the kernel itself is the subject of [ADR 0064](0064-look-at-large-values-without-copying-them.md).
- On iOS the kernels run inside the host app, which has no heap of a fixed size. T55 measures it and takes over what helps there.

## Not chosen

- **The channel in a script world of its own,** as on iOS (ADR 0058), would close the way through a frame. It needs androidx.webkit 1.16 and a WebView
  with `JS_INJECTION_IN_FRAME_AND_WORLD`. The library has 1.14.0, and the WebView of the emulator, version 145, has no such feature. This is a task of its own.
- **Ending the Portal at the first text from a frame.** One text is enough to fill the heap, and it arrives before any check.
- **Answers of the kernel in pieces.** WebView takes a text as one string. Putting it together again needed more memory than it saved.
- **Fewer calls at a time, or one queue for all mini apps.** An honest app would wait for others, and the large texts are what costs.
- **The cookies of one response at a time for each app,** without a turn for all of them. In five runs of a release build three hostile apps then had 107 to
  192 MB in the heap at the worst moment, most of it not collected yet. With the turns it was 63 to 123 MB in eleven runs, and 175 MB in one. One whole response
  at a time in the process needs as little as the turns, but an honest app would wait for 18 of others.
- **Less room for what waits.** SPEC leaves it to the host to run fewer calls. But it promises the client that 1,000 of them can wait.
- **Waiting bodies inside the kernel.** All kernels share one process, and an app that fills it ends the Portals of all (ADR 0051).
- **Giving the memory back by hand.** A mistake there would let the library read memory that belongs to something else by then. The collector is enough.
