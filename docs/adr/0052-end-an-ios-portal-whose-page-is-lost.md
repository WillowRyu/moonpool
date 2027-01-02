# 52. End an iOS Portal whose page is lost

Date: 2026-12-26
Status: Proposed. It carries out ADR 0002 and SPEC §4.9 and §6.4 on iOS, as ADR 0051 does on Android. No SPEC rule
changes. It touches §9.2: a Portal whose page has been lost is never used again.

## Context

WebKit runs pages in processes of their own. The system can end such a process when it needs memory, and a page can use up its own.
The private host runtimes run inside the host app, so on iOS there is no process of theirs to lose. Measured on iOS
26.4.1 and 27.3 in the simulator:

- Until now nobody handled the loss. WebKit then loads the page again by itself once it is on screen. If
  that process ends soon after, the view stays empty for good. The host hears of neither.
- With `webViewWebContentProcessDidTerminate` WebKit does nothing by itself. Before the call it has stopped the page's
  requests and failed the questions of the app. In 9 trials with up to 18,000 texts no message came after it.
- Four pages had four processes, also two of one app. WebKit does not promise that.
- All pages of the host app share a network process and a GPU process. The loss of either ends no page. But when the GPU
  process had ended three times within seconds, WebKit ended all pages, also the host's own. By its source, it counts for half
  a minute.
- A WebView can be created and loaded during the call. A blank document for the lost one starts a new process.
- A page that hangs is not reported. Other pages go on.
- A view outside its window is hidden for its page: timers run about once a second, answers still arrive.
  `isHidden` changes nothing. No value of `inactiveSchedulingPolicy` made a difference.

## Decision

- **A lost page ends its Portal, as `rendererGone`.** The Portal goes the way of every other end (ADR 0050): inactive, bridge
  and runtime retired, view gone, then the host is told, once. The app's store is not refused, so the
  app can be opened again at once, even while the host is being told.
- **The library's own guard hears of it,** the delegate that already watches the page. A host cannot switch it off by accident.
- **No blank document replaces a page that is known to be lost.** It is there for a page that may still run, and would only
  start a process while the system is short of memory.
- **Nothing starts again by itself.** The library says what has ended. Whether to open the app again, how often, and what to
  show meanwhile is the host's decision (ADR 0002). A silent new page would have lost its session and its calls, and the
  user's work with them, without anybody knowing.
- **`notifyLifecycle` does not touch the view.** WebKit hides a page whose view leaves the window, and UIKit takes it out when
  a full-screen one covers it. On Android WebView needs to be told, so the library does it there. The name
  and the message to the page are the same on both.
- **WebKit's default for hidden pages stays.** The values made no difference here, and T60 has to look at a real iPhone.

## Consequences

- **A page can end its Portal this way whenever it likes, and as often as the host opens the app.** The host has to limit that.
  The refusal says what has happened, not who is to blame.
- **One mini app may be able to end the Portals of all apps**, if it can make the GPU process end three times. Whether a page can
  do that was not tried. WebKit tells the library no reason, so all of them end as `rendererGone`. T53 looks into it.
  *Since T53:* open until T60.
- The last calls of a lost page may or may not have been carried out. The page is not there to hear. Requests to services
  that were under way go on (ADR 0046), and the app's next Portal can meet their cookies or wait for its turn behind them.
- A Portal that stays in its window while something covers it goes on at full speed, unless the host takes it out.
- The library does not find out that a page hangs. A host needs its own way to close a Portal at any time.
- If WebKit puts two pages into one process, each of the two Portals ends and each host is told. If WebKit ever calls the
  delegate for the process of a frame alone, the Portal ends too, although its page still runs. T60 has to look at that.
- The loss of WebKit's network process ends no Portal, but it does harm to a page. What it has written to `localStorage` in the
  last half second or so can be lost, and its open IndexedDB connections are closed. On 26.4.1 it could not open a
  new one before it was loaded again. [ADR 0053](0053-keep-what-a-mini-app-was-told-is-stored.md) says what the capability of the host promises.
- By the code, a mini app that uses up the memory of its private runtime ends the host app. That was so before, was not
  tried, and stays open until T53. *Since T55:* SPEC §4.8.1 limits what a mini app can leave there
  ([ADR 0065](0065-bound-what-a-page-leaves-in-its-ios-host.md)).
- The simulator suspends the host app in the background, but never a page. How an answer reaches a hidden page on an iPhone
  belongs to T60.
