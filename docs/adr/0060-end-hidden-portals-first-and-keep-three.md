# 60. End hidden Portals first, and keep three

Date: 2026-12-29
Status: Accepted. The maintainer approved it on 2027-01-01. It chooses the defaults that [ADR 0002](0002-lifecycle-is-ours-memory-budget-is-the-apps.md)
left open. No rule of SPEC changes: §4.9 already has the planned end of a Portal. T54 (Android) and T55 (iOS) build it.

## Context

A host app can keep Portals that nobody sees, so that a user finds a mini app as it was left. Each of them costs memory, and only the host app knows how much
it has. ADR 0002 decided that Moonpool brings the mechanism and a default. The [measurements of T53](../native-capacity-verification.md) say what the default
is about:

- One more open Portal costs about 20 MB on iOS and 25 MB on Android, with a page that shows a short list. The weight of a real page comes on top.
- Opening an app again takes about 0.3 seconds on iOS and 0.1 on the emulator until its page shows something. The first one of a process takes twice as long.
  On iOS the very first time that an app is opened on a device takes about a second, whatever the pool does.
- A page that has been taken off the screen uses next to no processor time, even with an animation and a fast timer. It gets no frames, and its timers run
  once per second.
- Neither platform takes a page away at a memory warning. Android 14 to 17 tell an app in the foreground nothing at all.
- What Portals have used does not add up after their end.

## Decision

- **At most three Portals stay open, unless more are visible.** That is the one in use and two to go back to, which cost about 40 to 50 MB. The host can
  choose another number. Opening one more ends the one that has been hidden longest.
- **A visible Portal is never ended for another,** and opening never fails because of the number. A screen may well show five components. `notifyLifecycle`
  says what is hidden.
- **A Portal is told `paused` when it is hidden,** so it has time to store what it needs before it is ended. §4.9 asks for that. One whose document was not
  there yet, or that is hidden and ended at once, is told right before the end, and has no time. The host hears of the end like of any other, with a reason of
  its own.
- **A memory warning ends every hidden Portal.** If none is visible, the one that was seen last stays, because an app that goes to the background hides it
  too. On iOS that is `didReceiveMemoryWarning`. On Android it is `onTrimMemory` with `RUNNING_LOW`, `RUNNING_CRITICAL`, `MODERATE` or `COMPLETE`. Android 14
  to 17 send none of them, and its documentation announces the first two again for later versions. `UI_HIDDEN` and `BACKGROUND` are no warnings: they come
  when the user leaves the app, perhaps only to take a picture.
- **On Android the system may take the process of a hidden page before the host app:** `setRendererPriorityPolicy(RENDERER_PRIORITY_IMPORTANT, true)`. It is
  the only answer to a shortage of which the app is not told. Measured, with `RENDERER_PRIORITY_BOUND`: the system's score of a hidden page is then 900, among
  the first to go. Without it, it is 1, next to the host app's 0. While the app is in the background this includes the Portal that was seen last. Portals of
  one app can share a process, which stays as important as the most visible of them. A Portal that is lost this way ends as `RENDERER_GONE` (ADR 0051).
- **Nothing is prepared ahead by default,** unlike in the sketch of ADR 0002, which this list replaces. A host can call `warmUp()`, which starts the engine's
  processes with an empty view. That view belongs to no mini app, has no bridge and is thrown away. It saves about 0.2 seconds on iOS and 0.05 on the
  emulator, for the first Portal of a process only. *Since T55:* about 0.1 on iOS, because the library's view uses a store that
  keeps nothing, and not the one of the host app.
- **No view, runtime or channel is used twice,** not even for the same app.

## Consequences

- A user who returns to a mini app that was ended waits for about 0.3 seconds and sees its first page, unless it has stored where it was.
- A host with much memory, or with heavy mini apps, should choose its own number. Moonpool does not measure what they use (ADR 0002).
- A mini app in front can use so much memory that the system warns, and so end the hidden ones. They lose what they had not stored. Nothing prevents that, but
  it can end nobody who is visible, and it learns nothing about the others.
- A host that never calls `notifyLifecycle` gets no protection, because nothing counts as hidden. The guide for hosts has to say so.
- The number is for one host process and all mini apps together. The library has to keep a list of open Portals and of what is hidden, which it does not have
  today.
- A host with five mini apps as tabs often loads one again when the tab changes, unless it raises the number.

## Not chosen

- **An end after some time.** WeChat [ends a mini program](https://developers.weixin.qq.com/miniprogram/en/dev/framework/runtime/operating-mechanism.html)
  after some time in the background. A hidden page costs memory and hardly anything else, so the number and the warnings are enough. A host can still close
  one whenever it likes.
- **Refusing to open.** The user asked for the new one.
- **Using a view again.** What it would save was not measured. Every reuse would have to prove that no grant, callback or data of the last app is left.
- **Counting megabytes.** Neither platform says what one page uses, and ADR 0002 leaves budgets to the app.
