# 61. Limit what a mini app can send and leave waiting

Date: 2026-12-29
Status: Proposed. **It needs new rules in SPEC §4.8 and small changes in §4.2, §6.5 and §11**, whose text is in [the results of
T53](../native-capacity-verification.md#text-for-spec). It is about what a guest can do to its host, the subject of §9. Nothing is built before the
maintainer's yes. T54 (Android) and T55 (iOS) build it.

## Context

A mini app needs no grant to send a text, and SPEC limits neither its size nor the number of calls that wait. The host app holds them:

- On Android the kernels of all Portals share one process. One that uses it up ends the Portals of every mini app (ADR 0051). Each text also goes through the
  heap of the host app, which has a fixed size, 192 MB on the emulator. Whoever fills it ends the host app.
- On iOS the kernels run inside the host app. There a mini app would use up the host app's own memory.
- **Short calls can ask for long answers.** A thousand reads of an entry of 1 MiB fit into 100 KB, and ask for 1 GB.
- **A new document starts from nothing,** but what the host still does for the last one goes on. So does a call that the client has given up after 30 seconds
  (§4.5).
- JavaScriptCore has no secret in the hash of its strings. So a page can choose member names that are slow to tell apart (T52).

[Measured for T53](../native-capacity-verification.md), each as the most that was in use at one moment:

- One text of 4 MiB of plain letters: 53 MB more in the host app on Android and 20 on iOS. On Android, half as many Korean letters took up to 120 MB, because
  each becomes six characters on its way to the engine.
- Six answers of 2 MiB at once: 64 MB on Android and 49 on iOS.
- 1,000 calls of 16 KiB without an answer: 130 MB on Android and 42 on iOS. 10,000 of them held 450 MB on iOS. On Android the probe stopped at 3,000, with
  half of the heap full.
- An object with 4,000 chosen names: 82 ms in the kernel, and a second with 16,000. Ordinary names: 14 ms.

## Decision

| What | Limit | Beyond it |
| --- | --- | --- |
| One text, in either direction | 4,194,304 UTF-16 code units | `-32602` for a call |
| Members of one object | 4,096 | `-32602` |
| Calls of a document without an answer | 1,000 | `-32006` |
| Their texts together | 8,388,608 code units | `-32006` |
| Calls of a Portal that run at a time | six, and six `http.request` besides them | the others wait |
| Texts of the running `http.request` together | 8,388,608 code units | the others wait |
| What the host holds for a Portal besides the running calls | 1,100 texts and 9,437,184 code units | dropped |

- **The client refuses a call before it sends anything,** so a developer sees the error at once. That is no protection, because a page can go around its
  client. A call that was given up still counts until its answer is there, because the host still works on it. `portal.*` does not count, so that a full app
  can still close itself.
- **The host drops what gets past,** without an answer, like a text with the same name twice (§4.8). No client of the library sends such a text. Native code
  compares the length before it copies or queues anything. It counts what it holds: texts that the kernel has not read, calls that wait, and answers of the
  kernel itself, such as errors, that have not left. The limit is a little higher than what the client lets pass, so that `portal.*` has room. The last step
  of the library in the page (Android's adapter, iOS's relay) also passes on nothing but strings of the right length, because native code only sees what is
  already in the host's memory. The kernel counts names before `JSON.parse`.
- **The host starts few calls at a time.** That is what limits the answers. A call keeps its place until its answer has left the host, so a page that does not
  fetch its answers gets no more of them. What waits is dropped with its document, and the places are counted for the Portal, so a page gains nothing by
  loading again. Native code counts them, because it alone hears of every end. Calls start in the order in which they came. Only an `http.request` that waits
  for a place can be overtaken, so that uploads do not hold up the storage.
- **An answer that is too long fails its call only:** as `network` for `http.request` and `-32603` for others. The call may have done its work.
- **No limit for calls per second.** Nothing measured asks for one. `-32006` stays free for it.
- **The limits of ADR 0046 and 0053 stay as they are** and are no longer provisional: 8,192 characters for a URL, 64 KiB of header fields, 2 MiB for the body
  of a response, 40 and 120 seconds, six requests at a time, 1 MiB for an entry and 10 MiB for an app and account.

The numbers of the table are fixed and no setting, so that a mini app which works in one native host works in every other.

## Consequences

- **Android has to hand letters outside ASCII to the engine as they are,** or a text of the full length does not fit into the heap. In a trial that halved the
  need, and 4 Mi Korean letters took 92 MB. T54 begins with it. If one text then costs more than about 100 MB, the limit has to come down before anything is
  released.
- One Portal can then make its host hold about 23 Mi units of calls and 18 MiB of answers. That is a calculation. T54 and T55 measure it, with several hostile
  Portals too. They also look at what piles up between a page and the host's main thread, which is up to the web views. If that matters, the last step in the
  page has to wait until the host has taken the texts before.
- An upload has to fit into one text: about 3 MB of a picture in Base64. Larger ones need another way, which v0 does not have.
- An object with more than 4,096 names, such as a long list by id, has to be stored in parts or as an array.
- A call can wait longer than its client does and run afterwards, as requests already do (ADR 0046).
- A provider that never answers keeps a place until the Portal ends, and six of them stop the app's other calls. So a provider that asks the user something
  needs an end of its own.
- A service's answer of 2 MiB of control characters no longer arrives, because JSON writes each of them with six characters. T42 had made it work.
- Chosen names in one text can keep the app's own kernel busy for about nine seconds, by calculation. That holds up nobody else, but the end of the Portal
  waits for it.
- Retained tests of T36, T40 to T43, T51 and T52 send more than this: requests of 4 MiB and more, 65,000 names, 500 calls that are answered in reverse. They
  change with the limits.
- A server can still fill the host's memory through what comes before a body (ADR 0046, 0047). T59 and T60 weigh a client of our own.

## Not chosen

- **Limits for calls only.** That was the first draft. Its review showed that short calls with long answers, and new documents, get around it.
- **`-32006` from the host.** It would need a second count that a developer cannot see. Waiting does the same without an error.
- **A limit for the memory of a kernel.** Android's engine then ends the process with all kernels (ADR 0051), and JavaScriptCore has no such setting.
- **Ending the Portal at a text that is too long.** Dropping it is enough, and ends no app by mistake.
- **`-32603` with `phase: send`** (§4.7). It says that sending failed and not why, and a developer would look in the wrong place.
- **A limit for the depth.** Any depth is read safely since ADR 0057.
