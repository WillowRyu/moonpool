# 52. End an iOS Portal whose page is lost

Date: 2026-12-26
Status: Proposed. It carries out ADR 0002 and SPEC §4.9 and §6.4 on iOS, as ADR 0051 does on Android. No SPEC rule
changes. It touches §9.2: a Portal whose page has been lost is never used again.

## Context

WebKit runs pages in processes of their own. The system can end such a process when it needs memory, and a page can use up its own.
The private host runtimes run inside the host app, so on iOS there is no second process to lose. Measured on iOS
26.4.1 and 27.3 in the simulator:

- Until now nobody handled the loss. WebKit then loads the page again by itself once it is on screen. If
  that process ends soon after, the view stays empty for good. The host hears of neither.
- With `webViewWebContentProcessDidTerminate` WebKit does nothing by itself. Before the call it has stopped the page's
  requests and failed the questions of the app. In 9 trials with up to 18,000 texts no message came after it.
- Four pages had four processes, also two of one app. WebKit does not promise that.
- A WebView can be created and loaded during the call. A blank document for the lost one starts a new process.
- A page that hangs is not reported. Other pages go on.
- A view outside its window is hidden for its page: timers run about once a second, answers still arrive.
  `isHidden` changes nothing. The four values of `inactiveSchedulingPolicy` made no difference.

## Decision

- **A lost page ends its Portal, as `rendererGone`.** The Portal goes the way of every other end (ADR 0050): inactive, bridge
  and runtime retired, view gone, then the host is told, once. The app's store is not refused, so the
  app can be opened again at once, even while the host is being told.
- **The library's own guard hears of it,** the delegate that already watches the page. A host cannot switch it off by accident.
- **No blank document replaces a lost page.** It is there for a page that may still run, and would only start a process
  while the system is short of memory.
- **Nothing starts again by itself.** The library says what has ended. Whether to open the app again, how often, and what to
  show meanwhile is the host's decision (ADR 0002). A silent new page would have lost its session and its calls, and the
  user's work with them, without anybody knowing.
- **`notifyLifecycle` does not touch the view.** WebKit hides a page whose view leaves the window, and UIKit takes it out when
  another screen covers it. On Android WebView needs to be told, so the library does it there. The name
  and the message to the page are the same on both.
- **WebKit's default for hidden pages stays.** The values made no difference here, and T60 has to look at a real iPhone.

## Consequences

- The last calls of a lost page may or may not have been carried out. The page is not there to hear.
- A Portal that stays in its window while something covers it goes on at full speed, unless the host takes it out.
- The library does not find out that a page hangs. A host needs its own way to close a Portal at any time.
- If WebKit puts two pages into one process, each of the two Portals ends and each host is told.
- The loss of WebKit's network process ends no Portal. What a page has written to its storage in the last half second or so
  can be lost with it. T48 decides what the capability of the host promises.
- By the code, a mini app that uses up the memory of its private runtime ends the host app. That was so before, was not
  tried, and stays open until T53.
- A simulator never suspends an app or its pages. How an answer reaches a hidden page on an iPhone belongs to T60.
