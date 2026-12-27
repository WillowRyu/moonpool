# 55. Erase an Android store after its last page

Date: 2026-12-27
Status: Proposed. It carries out [ADR 0053](0053-keep-what-a-mini-app-was-told-is-stored.md) and
[ADR 0054](0054-keep-one-accounts-data-from-the-next.md) on Android. No SPEC rule changes.
It touches §9.4, as ADR 0054 does: cookies of a mini app are written to disk.

## Context

A mini app opens for another account only after everything of the last one is gone. WebView deletes the data of a Profile and
reports the end. But a page that has just been destroyed can still have writes on their way, and they arrive in the empty store.
Measured on WebView 145 (Android 17, two cores):

- A page that stored without pause was destroyed and its Profile emptied in the same UI task. In 8 of 41 runs something was left.
- The page's process was ended first, its end awaited, and then the Profile emptied: 40 of 40 runs were empty. The end took 11 ms
  at most and the deletion 73 ms.
- After the end of the page the last write arrived after 11 ms at most, and after 54 ms on a busy device.
- The process of a page ends with its last view, but not at once (ADR 0051).

ADR 0054 also needs an answer to who finishes an erasing that an earlier process has begun, and to what happens if an opening and an erasing meet.

## Decision

- **First the process, then half a second, then the deletion.** The library ends the process of the app's pages itself and waits until WebView has none
  left. Then it waits until 500 ms after the last page, ten times the longest delay that was measured.
- **An opening holds the app for its account from the beginning.** `PortalWeb.reserve` comes before the store is prepared, and the reservation ends
  with the Portal. So there is no gap in which another account or an erasing could come between the check and the page. An erasing ends
  reservations as it ends Portals.
- **The record says whose data is still there,** and not who comes next. It changes to `NEW` before anything is deleted, and names the new
  account only after WebView has reported the end. Whatever stops between the two, the next opening deletes again, for either account.
- **Erasings run one after another.** One for the same app or account that comes meanwhile shares the result. An opening that is concerned waits. All
  others go on.
- **`BridgedPortals` takes the storage provider when it is created,** and no longer with each app. So it can finish an erasing of an earlier
  process at once, and tries again with every `prepare`. The host needs to do nothing.
- **The native sessions belong to the registry,** so nobody can forget them in an erasing.
- **After an erasing the store is made anew:** the next opening empties the Profile once more. That costs some 20 ms and does not rely on a
  report of an earlier process.
- **Values are stored as octets, like the keys (ADR 0053).** When SQLite reads a text from a file in UTF-8 as UTF-16, it changes
  U+FFFE and U+FFFF to U+FFFD. Android always reads texts that way.
- **The files are in `noBackupFilesDir/moonpool`,** with digests as names: `values/<app>-<account>.db` and `cookies/<app>`.

## Consequences

- A change of account takes about 0.6 seconds more, and so does an erasing. Opening an app again for the same account takes no longer than before.
- If WebView never reports the end of a deletion, that app stays closed until the host app starts again, and later erasings of this process wait too.
- `terminate()` ends a page without telling it. It has been closed or erased by then, and its handlers get no `pagehide`.
- On a device where WebView runs its pages in the host's own process there is no process to end. Only the half second is left. T59 has to look at
  `isMultiProcessEnabled`, as ADR 0051 says.
- A host with several processes may use the library in one of them only. Nothing checks that. WebView refuses a second process for the same directory anyway.
- A host that passes no storage provider does not erase values. It must do so only if it never had one.

## Not chosen

- **Loading an empty page before the deletion.** The old document ends, but its writes are on their way in the same manner.
- **Emptying twice.** The second one can be too early as well, and nothing says so.
- **Deleting the Profile.** WebView refuses while the process has used it, and that is the usual case.
