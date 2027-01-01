# 51. End the Android Portals of a lost process

Date: 2026-12-26
Status: Proposed. It carries out ADR 0002 and SPEC §4.9 and §6.4 on Android. No SPEC rule changes.
It touches §9.2: a Portal whose process has ended is never used again.

## Context

A Portal depends on two processes besides the host app's own. One runs the pages, the other the
private runtimes. The system can end either when it needs memory, and a mini app can exhaust its
own. Until now the loss of a page's process ended the host app, because that is what WebView does
if nobody handles it. The loss of the engine's process was noticed only at the next call. Measured on
WebView 145:

- All pages of one app share a process. Other apps and the host's own WebViews have others.
- After a loss WebView asks every view of that process, one after the other, on the UI thread. The app
  survives only if all of them answer true, also one that has loaded nothing.
- Such a view can load again in a new process. Views can be destroyed and created during the question.
- A page that never comes back from a script stops every page of its app. WebView's callback for
  that (`onRenderProcessUnresponsive`) did not come in 13 seconds. The process ends once its last view is
  destroyed, but not at once: a view made in the same UI task joins it and never loads.
- WebView tells a page that it is hidden when the whole app is, and not when only its view is.
- By the engine's code, one runtime that uses too much memory ends the process of all runtimes.

## Decision

- **A lost page process ends every Portal of its app, as `RENDERER_GONE`.** Each goes the way of every other
  end (ADR 0038): inactive, bridge and runtime retired, host told, view destroyed. The store is not
  refused, so the app can be opened again at once, even while the host is being told.
- **A host cannot lose this by accident.** The answer is final in the client that it may subclass. A view that is
  bound to a store has a client with the same answer before it gets a Portal, and keeps it if it gets none.
- **A lost engine ends every Portal, as `HOST_RUNTIME_FAILED`.** Each runtime listens for the end of its isolate, so
  an idle Portal ends too. The engine closes before anyone hears of it: `isClosed` is true for the first
  listener, and a new engine can connect from there. Any other end of one isolate ends one Portal.
- **A mini app that used up its runtime's memory is named.** Its Portal ends as `HOST_MEMORY_EXCEEDED` and the others as
  `HOST_RUNTIME_FAILED`. Without that the host would open the app again with all others and lose them all again.
- **Nothing starts again by itself.** The library says what has ended. Whether to open the app again, how often, and what to
  show meanwhile is the host's decision (ADR 0002). A new Portal has a new runtime and starts from
  its first document. Only stored data is still there.
- **`notifyLifecycle` also pauses the view.** The page hears `portal.lifecycle`, becomes `hidden`, and its timers slow
  down, at first to one per second. The document, its client and its pending calls go on, and answers still
  arrive (§4.9). Without this the page would believe that it is seen.
- **Every step of the end is attempted, whatever exception is thrown.** This now covers checked exceptions too, which
  Kotlin code of the host can throw without saying so.

## Consequences

- The end of a page's process concerns one app. **The end of the engine concerns all, and any mini app can
  bring it about**, without a scope and before the handshake, with texts that are large enough. This follows from the
  code and was not tried on a device. It was so before. T54 limits the texts and the calls that wait (ADR 0061). A limit
  for each isolate does not help, because the engine then ends the process too. A runtime in a process of its own would, at the
  price of ADR 0025's decision for one connection.
- A page could also send so much that the host app itself runs out of memory. ADR 0061 and 0063 limit that as well.
- The last calls of a lost page may or may not have been carried out. The page is not there to hear.
- A host that wants to reopen a page that hangs must close all Portals of that app and open the new
  one in a later UI task. The library does not find out that a page hangs. A host can offer its
  user a way to close the Portal at any time, and needs one.
- An app that fails again and again does so as often as the host opens it.
- The host's own WebViews need their own answer to `onRenderProcessGone`. Moonpool sees only its own.
- WebView can run its pages in the host's process on some old devices. Nothing here helps there. T59 has to check
  `isMultiProcessEnabled` on the devices that it declares.
- How important the system takes a hidden page's process to be was left at WebView's default here. Since ADR 0060 the system may take it before the
  host app.
- T47 does the same on iOS (ADR 0052).
