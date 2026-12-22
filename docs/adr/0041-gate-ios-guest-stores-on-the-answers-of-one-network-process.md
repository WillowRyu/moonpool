# 41. Gate iOS guest stores on the answers of one network process

Date: 2026-12-22
Status: Accepted by the maintainer on 2026-12-22 for T39 part 2. The choices
below change no SPEC rule. They carry out §8.2.2 and §8.4 and the retirement
order of §9.2, and leave §9 as it is.

## Context

ADR 0038 settled the store gate on Android. On iOS, SPEC §8.2.2 asks for more:
after cookie deny has completed for the store, WebKit's website data records and
its cookie list must both show that no cookie is there, "in the same process".
Measurements on iOS 26.4.1 showed what that takes:

- WebKit's network process answers every question about cookies. If it dies, the
  pending question gets a default answer: no cookies, or a policy that allows
  them. Killed at the right moment, it made both sources miss a stored cookie in
  six of six trials, and the policy still read as deny afterwards. WebKit also
  ends the process itself when it hangs while a new page needs it. When no page
  does, WebKit does not answer at all.
- A persistent store keeps deny when that process dies, and also when the app is
  restarted. A nonpersistent store loses it with the process.
- The data records leave out cookies of the app's own host. The cookie list names
  them, but its first answer in a new session or process is empty unless a call
  about the policy or the records came before.
- No public call ends a page. Its scripts keep running after `stopLoading()` and
  after its view leaves the screen. Another document ends them, unless the page
  calls `window.stop()` all the time. Releasing the WebView always does.

## Decision

- **As on Android:** the recorded loader rule decides eligibility (§8.4). Every
  opening runs the whole check. The library writes no cookies. A refusal from the
  binding on retires every live Portal of the store, whichever `PortalWeb` opened
  it, and deletes nothing. A refusal of the id or the package retires nothing.
- **Check:** with a live Portal, the store must still deny (`policyLost`). Install
  deny and read it back (`policyUnverified`), ask both sources (`cookiesPresent`),
  and read deny once more (`policyUnverified`). A cookie that only one source names
  counts, because WebKit's default answers hide cookies and never invent one.
- **At once:** the first answer that rules the store out ends the check, because
  §8.2.2 lets live Portals continue only while the policy remains verified.
- **Mark of the process:** just before it installs deny, the gate denies cookies in
  a new nonpersistent store, whose policy exists only in the memory of the network
  process. It reads that policy last. If it is gone, another process may have given
  some of the answers, and "no cookies" proves nothing: `cookieCheckFailed`.
- **Time limit:** without an answer in ten seconds the opening is refused as
  `cookieCheckFailed`. They are counted in short steps, so that the time in which
  the app is suspended does not count. A later answer is ignored.
- **One opening at a time per store:** WebKit answers asynchronously, so the gate
  keeps the openings of one store in a queue, each up to its load. The checks of
  other apps do not wait; only bindings are made one at a time for all apps, as in
  part 1. An opening whose task is cancelled loads nothing. That alone retires
  nothing, but a cookie that its check finds still does.
- **`Portal` is the view:** it keeps its WebView private, so that the page ends
  when the Portal lets go of it. `close()`, a retirement and the release of the
  Portal all do that. A blank document replaces the page first, in case something
  else holds the WebView, which nothing should.
- **Retirement order:** all Portals become inactive, then all are cleaned up, and
  only then the host hears of each through `onRetire`. Android reports before each
  cleanup. Here a host callback cannot delay the end of a page.

## Consequences

- The mark proves what §8.2.2 asks for with public API only. Reading the
  store's own policy twice would not: two deaths in a row fooled that variant.
- If the network process dies during an opening, the app's live Portals are
  retired although their store may be in order. §8.2.2 leaves no other choice for
  an unknown result. The host can open the app again. A refusal names what WebKit
  answered: a death during a question about the policy reads as `policyLost` or
  `policyUnverified`.
- If a later iOS version lets a nonpersistent policy survive the process, the
  mark no longer shows its death. IL18 kills the process to find that out.
- As on Android, a breach between two openings is found by the next one. Nothing
  polls in between, and host code that reaches a store itself breaks a rule that
  the library cannot enforce.
- An opening can take ten seconds to be refused, and the next opening of the same
  app waits for it.
- T41 must not keep a Portal's WebView alive through pending calls, and T45's
  navigation guard must let the blank document through.
- A partitioned cookie needs an HTTPS page. Part 3 tests one. Meanwhile the T28
  measurement stands, in which both sources named it.

Evidence: [T39 part 2 verification](../ios-store-gate-verification.md).
