# 61. Limit what a mini app can send and leave waiting

Date: 2026-12-29
Status: Proposed. **It needs new rules in SPEC §4.8 and small changes in §4.2, §6.5 and §11**, whose text is in [the results of
T53](../native-capacity-verification.md#text-for-spec). It is about what a guest can do to its host, the subject of §9. T54 (Android) and T55 (iOS) build it
after the maintainer's yes.

## Context

A mini app needs no grant to send a text, and SPEC limits neither its size nor the number of calls that wait. The host app holds them:

- On Android the kernels of all Portals share one process. One that uses it up ends the Portals of every mini app (ADR 0051). Each text also goes through the
  heap of the host app, which has a fixed size. Whoever fills it ends the host app. On iOS the kernels run inside the host app.
- **Short calls can ask for long answers.** A thousand reads of an entry of 1 MiB fit into 100 KB, and ask for 1 GB.
- **A new document starts from nothing,** but what the host still does for the last one goes on. So does a call that the client has given up after 30 seconds
  (§4.5).
- JavaScriptCore has no secret in the hash of its strings. So a page can choose member names that are slow to tell apart (T52).

[Measured](../native-capacity-verification.md), with 192 MB of heap on Android: one text of 4 MiB in ASCII took up to 53 MB there and 20 on iOS. Half as many
Korean letters took up to 120 MB on Android, because each becomes six characters on its way to the engine. Six answers of 2 MiB at once took 64 and 49 MB, and
1,000 calls of 16 KiB without an answer 130 and 42 MB. 4,000 chosen names took a kernel 82 ms, and 16,000 a second.

## Decision

| What | Limit | Beyond it |
| --- | --- | --- |
| One text, in either direction | 4,194,304 UTF-16 code units | `-32602` for a call |
| Members of one object | 4,096 | `-32602` |
| Calls of a document without an answer | 1,000, and 8,388,608 code units together | `-32006` |
| Calls of a Portal that run at a time | six, and six `http.request` besides them, each group with 8,388,608 code units | the others wait |
| What the host holds for a Portal besides them | 1,100 texts, and 9,437,184 code units together | dropped |

- **The client refuses a call before it sends anything,** so a developer sees the error at once. That is no protection, because a page can go around its
  client. A call that was given up still counts until its answer is there. `portal.*` counts separately, 100 at most, so that a full app can still close
  itself.
- **The host drops what gets past,** without an answer, like a text with the same name twice (§4.8). Its limit is exactly what the client lets pass, so no
  client of the library sends such a text. Native code compares the length before it copies or queues anything, and counts texts that the kernel has not read,
  calls that wait, and answers of the kernel itself. The last step of the library in the page (Android's adapter, iOS's relay) also passes on nothing but
  strings of the right length, because native code only sees what is already in the host's memory. The kernel counts names before `JSON.parse`.
- **The host starts few calls at a time.** That is what limits the answers. A call keeps its place until its answer was handed to the web view, on iOS when
  the page fetches it. What waits is dropped with its document, but places are counted for the Portal, so a page gains nothing by loading again. Calls start
  in their order. Only an `http.request` that waits for a place holds up nobody, so uploads do not block the storage.
- **An answer that is too long fails its call only:** as `network` for `http.request` and `-32603` for others. Native code knows the length of a service's
  answer as JSON before it builds that text.
- **No limit for calls per second.** Nothing measured asks for one. `-32006` stays free for it.
- **The limits of ADR 0046 and 0053 stay** and are no longer provisional: 8,192 characters for a URL, 64 KiB of header fields, 2 MiB for the body of a
  response, 40 and 120 seconds, 1 MiB for an entry and 10 MiB for an app and account.

The numbers of the table are fixed and no setting, so that a mini app which works in one native host works in every other.

## Consequences

- **Android has to hand letters outside ASCII to the engine as they are,** except single surrogates. T54 began with it. 4 Mi Korean letters then took 40 MB,
  and the worst text, 4 Mi control characters or single surrogates, which stay six each, took 76 MB. These are single trials, which the final measurement of
  T54 replaces. Above about 100 MB the limit would have to come down.
- **One text at a time goes to the engine.** Otherwise several of the worst ones could be in the host's memory as scripts together.
- One Portal can then make its host hold about 25 Mi units of calls and 30 Mi units of answers. That is a calculation. T54 and T55 measure it, with several
  hostile Portals, and look at what piles up between a page and the host's main thread, which is up to the web views.
- Native code has to learn which answer belongs to which call, and on Android that a request ends with its worker and not with a reset.
- An upload has to fit into one text: about 3 MB of a picture in Base64. Larger ones need another way, which v0 does not have.
- An object with more than 4,096 names, such as a long list by id, has to be stored in parts or as an array.
- A provider that never answers keeps a place until the Portal ends, and six of them stop the app's other calls. So a provider that asks the user something
  needs an end of its own.
- A service's answer of 2 MiB of control characters no longer arrives, because JSON writes each of them with six characters. T42 had made it work.
- Chosen names in one text can keep the app's own kernel busy for about nine seconds, by calculation. The end of the Portal waits for it.
- Retained tests of T36, T40 to T43, T51 and T52 send more than this, or let a provider hold 500 calls. They change with the limits.

## Not chosen

- **Limits for calls only.** That was the first draft. Its review showed that short calls with long answers, and new documents, get around it.
- **`-32006` from the host.** It would need a second count that a developer cannot see. Waiting does the same without an error.
- **A limit for the memory of a kernel.** Android's engine then ends the process with all kernels, and JavaScriptCore has no such setting.
- **Ending the Portal at a text that is too long.** Dropping it is enough, and ends no app by mistake.
- **`-32603` with `phase: send`** (§4.7). It says that sending failed and not why.
