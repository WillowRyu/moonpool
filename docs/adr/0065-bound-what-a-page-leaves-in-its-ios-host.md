# 65. Bound what a page leaves in its iOS host

Date: 2027-01-02
Status: Proposed. It adds no rule to SPEC. It is about how the iOS library keeps the limits of [SPEC §4.8.1](../../SPEC.md#481-limits) and the one for files of
[ADR 0062](0062-keep-no-more-of-a-mini-app-than-it-uses.md), and about what a guest can do to its host, the subject of §9. T55 built it.

## Context

On iOS the kernels run inside the host app, and so does all that waits for a page. An app that needs too much memory is ended by the system. T55 measured what
can pile up there, also within the limits:

- **WebKit takes whatever it is given at once** and keeps it in the host app until the page gets to it. It does not say when that is. ADR 0062 wanted to ask with
  an empty script. That works, but WebKit takes every script of the host for an action of the user: from the first one on, `navigator.userActivation.hasBeenActive` is
  true. The guard for external links (§9.2) relies on that activation, so a page could then open such a link without a tap.
- **Garbage stays.** JavaScriptCore collects it with timers on the run loop of the thread that has made the virtual machine. A dispatch queue has none. So up to
  125 MB of one long text stayed until the next one came.
- **Long answers wait for the page.** Twelve calls run at a time, and each answer can have 4 Mi code units. A page that fetches none of them held about 120 MB.
- **Texts wait for the main thread.** WebKit puts each into the host app's memory before the host can look at it.
- **Requests wait too.** Once files wait for their page, the requests behind them do as well, and WebKit keeps each of them in the host app: 3 KB for a plain one, and 3 MB for
  one whose address the page has made a million characters long.
- **`URLSession` has no limit** for the header of a response, and it receives an image whether anyone reads it or not: 16 of 10 MiB took 257 MB.

## Decision

- **Each main document keeps a question open.** A script in the library's world (ADR 0058) asks, and the host answers with the number of bytes that it has passed on
  so far. The next question brings that number back. Everything reaches the process of a page in order, so that much has arrived. At most 32 MiB are on their
  way, as ADR 0062 says, in whole memory pages, because WebKit takes no less. No script of the host runs for this, so nothing looks like a tap.
- **A file for which a page stops passes all others.** Until an `XMLHttpRequest` that is not asynchronous has its answer, the page takes nothing and asks nothing. So
  such a file must wait neither for room nor for a place, or that page would stand still for ever. WebKit gives these requests a time limit of ten seconds, and no
  other ones, and nothing else tells them apart. No documentation says so, so IE13 has to show it again on each version of iOS. A page can have one of them at a time.
- **The requests for files and images that have not ended hold 16 MiB at most,** by a simple count: 4 KiB for each, four times its address, and its header fields. The
  next ones fail. So a page can have about 3,700 at a time. A request that could have a body, which is any but GET and HEAD, does not wait. The loader refuses it at once.
- **The relay lets 128 texts with 2,097,152 units go ahead, or one longer text.** Each waits for the kernel to read one before it. The count belongs to the window,
  because WebKit starts the relay again whenever a page writes its document anew. And a page can make one window after the other, so one that the host has not admitted yet
  sends nothing but the text that asks for that.
- **Each virtual machine is made on a thread of its own** that has a run loop and does nothing else. All calls stay on the queue of the runtime.
- **One long answer at a time leaves the kernel,** from 16,384 units on. The kernel does nothing more for the document until the page has fetched it. The same holds
  for a request to close, whose reason can be as long as a text.
- **An image stops while more than 1 MiB of it is unread.** Its time limits go on, so an image that its page does not take for ten seconds fails.
- **The header of a service's answer has up to 262,144 octets,** the number of OkHttp. The cookies in it are read in pieces outside of the session's lock.

## Consequences

- **One hostile mini app can still make the host app about 228 MB larger,** for the five seconds in which its kernel reads a text of 1.4 million empty objects, and three of them 610 MB. Whatever else
  one does at the same time takes 69 MB, and three take 156. An ordinary mini app goes on meanwhile.
- There is one more thread for each open Portal. It sleeps unless there is garbage.
- A page that is busy waits for its own files. Nobody else does.
- A file for which a page stops is in the host app as a whole. WebKit collects it there. So it can be as large as the largest file of the mini app's package.

## Not chosen

- **`evaluateJavaScript` as the question,** for the reason above.
- **One thread for all virtual machines.** JavaScriptCore's timers wait for the lock of their machine. A kernel that is busy for seconds would hold up the opening of
  another Portal.
- **A time limit for files that wait for room,** instead of an exception for those that stop a page. It would also end the files of a page that is busy for long, or that the system
  has suspended.
- **Asking JavaScriptCore to collect.** `JSGarbageCollect` did not give the memory of an idle machine back.
- **Turns for the cookies of responses,** as on Android (ADR 0063). Swift frees at once, and the longest header takes less than 0.1 seconds.
- **One request with many cookies at a time,** as on Android. Six of them hold 31 to 52 MB. With a limit for the size of all cookies, which is
  [a question to the maintainer](../android-capacity-verification.md#for-the-maintainer-to-decide), it would be 5.
- **Turns for the long texts of all kernels.** Three hostile mini apps would take about 300 MB less, but one alone would still take its 228. And a long text of an ordinary mini app would wait for
  seconds behind theirs. A limit for the number of values in one text would help with all of this. It is a rule of SPEC, so it is
  [a question too](../ios-capacity-verification.md#for-the-maintainer-to-decide).
