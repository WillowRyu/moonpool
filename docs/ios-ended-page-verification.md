# Before T45 — what stays of a page after its Portal has ended on iOS

Date: 2026-12-24 (Asia/Seoul)
Status: The simulator part of the
[maintainer's check](native-implementation-plan.md#before-t45-the-ios-27-check) is
complete, on iOS 26.4.1, 27.0 and 27.3. No iPhone was measured. The check concerns the
end of a Portal (SPEC §9.2). It changes neither the SPEC nor the library.

## Result

On iOS 27.0 a page whose script does not return outlives its Portal until the host app
ends. This is a bug in WebKit, and iOS 27.3 fixes it: there such a page ends one second
after its Portal. By the source, the bug reaches from about iOS 26.5.2 to 27.2.

| Question of the plan | Answer |
| --- | --- |
| Does the newest iOS 27 still do this? | No. On iOS 27.3 every such page was gone 1.00 to 1.03 seconds after the end. For iOS 27.3.1 of 21 December, Apple's list has no simulator. |
| Does an iPhone? | Not measured. The cause is in WebKit's own code, which iPhones run as well, so each version should behave the same there. A simulator cannot answer for the background: it does not stop a hung page whose Portal is still open either. |
| Do such processes add up? | On iOS 27.0, yes. Five Portals of one app left five processes, which together used more than three processor cores and about 82 MB. On iOS 27.3 none was left three seconds later. |
| Can the script still write to its app's store? | On iOS 27.0, yes, ten times a second in this test. It overwrites what the app's next page writes. On iOS 27.3 only for that second. |

Nothing that an ended page sent reached the host app on any of the three versions, so
the end of the bridge (§9.2) holds.

## What was measured

The [probe](../experiments/native-ended-page-probe/README.md) opens and closes real
Portals of the reference library. One build of its app ran on all three versions, twice
on each. The two runs agree, except for small differences in the numbers. "Ends" means
that the page's process was gone within 0.1 seconds after `Portal.close()`. "Stays" means
that it was still there after three seconds and still wrote to the store when the app's
next page looked.

| The page's script | iOS 26.4.1 | iOS 27.0 | iOS 27.3 |
| --- | --- | --- | --- |
| Returns after every step | Ends | Ends | Ends |
| Returns after five seconds | Ends | Ends when it returns | Ends after one second |
| Hangs only when its page is closed (`pagehide`) | Ends | Stays | Ends after one second |
| Never returns | Ends | Stays, and uses more than 0.9 of a processor core after 35 seconds. Ends with the host app | Ends after one second |

So a page can also stay on purpose: until its Portal ends, it behaves like any other.
On iOS 27.0 the page that stays also has these effects on its own app:

- **Next page.** It hears the ended page on a `BroadcastChannel`, and what it writes to
  `localStorage` is overwritten. If the ended page holds an unfinished IndexedDB
  transaction, the next page cannot write there. A Web Lock of the ended page is free.
- **Deleting the app's data.** `removeData` completes, but the page goes on writing, so
  there is data again a second later.
- **Removing the app's store.** `WKWebsiteDataStore.remove(forIdentifier:)` fails with
  "Data store is in use". In the next process of the host app it works.

Other apps have a store and an origin of their own (§8.2), so this does not reach them.
With five such processes the next Portal opened as fast as before on this Mac.

### The second that iOS 27.3 leaves

Once the second is over, the page is gone on iOS 27.3. The next page can then read, write
and take the lock, and the host can clear the app's data and remove its store. During the
second, the ended page goes on as on iOS 27.0: it wrote ten more times, and its image
requests still reached a server, which they did on neither of the older versions. A host
that goes on right after `Portal.close()` can therefore meet the ended page. This was
tried three times each on iOS 27.3, outside the retained runs:

| What the host does at once | What happened |
| --- | --- |
| Opens the app's next page | The ended page overwrote its `localStorage` value and was heard on the `BroadcastChannel`. |
| Clears the app's data | The ended page wrote again, and **that data stayed** after the page had ended. |
| Removes the app's store | Refused as "in use". A second try after the page's end worked. |

With a page that returns, none of this happened.

## Why

`WebPageProxy::close()` asks the page's process to close the page. Until May 2026,
WebKit let go of the process at once. A
[change](https://github.com/WebKit/WebKit/commit/2a91836e951396786de2ad74935db4ac1e43ac34)
then made it wait for the answer, so that a closing page can still send its last
requests. A script that does not return never answers, and nothing limited the wait.
WebKit calls this a regression
([bug 325090](https://bugs.webkit.org/show_bug.cgi?id=325090)). The
[fix](https://github.com/WebKit/WebKit/commit/3aaae9b46e75fd597240aef4cb9f9ac5c3fdad93)
of 28 September 2026 ends the wait after one second.

The system logs of a hung page show the same. When its WebView is released, WebKit asks
twice whether it may end the process, and may not, because the closing still holds it. On
iOS 26.4.1 it asks a third time a millisecond later and may. On 27.0 the third time never
comes.

This table compares that function in the published source. Apple names the WebKit
version of a release in the [Safari release notes](https://developer.apple.com/documentation/safari-release-notes)
and its date in the [list of security releases](https://support.apple.com/en-us/100100).
Rows marked * are assigned by date, because the notes do not name them. The simulators
that were measured carry the WebKit of `7624.1.16.10.6`, `7625.1.29.10.29` and
`7626.1.17.10.7`.

| iOS | Released | Source read (tag) | Wait for the page |
| --- | --- | --- | --- |
| 26.4, 26.4.1 | 24 March, 8 April | `7624.1.16.10.6` | None. Measured on 26.4.1 |
| 26.5 | 11 May | `7624.2.5.18.2` | None |
| 26.5.2 * | 29 June | `7624.2.5.10.6` | No limit |
| 26.6 | 27 July | `7624.4.5.10.1` | No limit |
| 26.7 and later * | from 14 September | `7624.5.3.10.4` | No limit in the newest tag, of 20 October |
| 27.0, 27.1 | 14 September, 23 October | `7625.1.29.10.29`, `7625.1.29.18.27` | No limit. Measured on 27.0 |
| 27.2 | 26 October | `7625.2.8.10.7`, `7625.2.8.18.3` | No limit |
| 27.3 | 14 December | all nine from `7626.1.17` to `7626.1.17.10.8` | One second. Measured on 27.3 |

iOS 27.3.1 (21 December) builds on 27.3. Whether iOS 26.7.5 of the same day has the fix
is unknown: its source is not published yet.

## What a host can do

Nothing with public API. None of these ended the page on iOS 27.0, or ended it sooner on
27.3, when the host did it before it closed the Portal: `stopLoading()`, loading a blank
document, a `data:` URL, another site or a simulated page of another site, and an
`inactiveSchedulingPolicy` that suspends hidden pages. A hung page does not even leave for
another site, on any of the three versions. The iOS 27.0 SDK declares no call that ends a
web process. A private WebKit call ended the page at once, but it has no place in an app
that others embed.

## What this means for T45

These were proposals for T45. [ADR 0050](adr/0050-end-an-ios-portal-that-tries-to-leave.md) (proposed) takes up the first.

- **Promise less where WebKit does.** On all three versions the page of an ended Portal is
  off the screen and cannot reach the host app any more. That its script has stopped is
  another promise. It holds at once on iOS 26.4.1, a second later on 27.3 and not at all
  on 27.0.
- **Next Portal of the same app.** On iOS 27.3 one that opens within the second can lose
  what it writes first. Waiting for a second would slow down every quick return to an app,
  because the host cannot see whether the page has ended. An app can only harm its own
  data this way, so stating this limit seems enough.
- **Deleting an app's data ([ADR 0054](adr/0054-keep-one-accounts-data-from-the-next.md)).** Clearing it right after the end is not enough, not
  even on iOS 27.3. A host that must be sure removes the store and looks at the answer. If
  that is refused, it tries again after a second or, on the affected versions, when it
  starts the next time.
- **Minimum version (T60).** This speaks against supporting iOS 26.5.2 to 27.2. Asking for
  27.3 costs no iPhone its support: by Apple's list, 26.4 and 27.3 both run on the iPhone
  11 and later. Some iPads stay on iOS 26.
- **Comment in the library.** `Portal` said that once it lets go of the WebView, "the page
  is gone, whatever its scripts do". That is wrong on the affected versions, and early by
  a second on 27.3. It was corrected when T39 and T41, whose reports pin that file, were
  collected again for T42.

[T47](ios-process-loss-verification.md) does not notice a page that hangs. The limits for what a mini app uses came with [T55](ios-capacity-verification.md).

## Not established

- iOS 27.3.1 and later, and every version that the table judges from its source alone.
- An iPhone, in the foreground and in the background. iOS may stop or end such a process
  itself for its use of the processor or in the background. The simulator applies no such
  limits.
- An app that is built with the SDK of iOS 27.3. The probe's was built with that of 27.0.
- Requests other than images after the end, and why the images arrive only on iOS 27.3.
- A page that needs much memory. The one of the probe used 16 MB.
- WebViews that the library does not own.

## Environment, verification and cleanup

Xcode 27.0 (27A266a), Swift 6.4, deployment target 17.0. iPhone 17 Pro simulators with
iOS 26.4.1 (23E254a), 27.0 (24A434) and 27.3 (24C64) on one Mac with 14 cores.

The iOS 27.0 simulator was made for this check and deleted afterwards. The runtime of iOS
27.3 was downloaded from Apple for it, and stays with its simulator for T45. The third one
is the simulator of the earlier tasks. The probe's app was removed from both that stay, and
they were shut down. No other simulator was used.

Retained: [iOS 26.4.1](../experiments/native-ended-page-probe/results/ios-26.4.1.json),
[iOS 27.0](../experiments/native-ended-page-probe/results/ios-27.0.json) and
[iOS 27.3](../experiments/native-ended-page-probe/results/ios-27.3.json), two runs each.
The criteria were written after a first exploration and before these runs.
`verify_results.py` checks the controls and prints the findings:

```sh
python3 -B experiments/native-ended-page-probe/verify_results.py
```
