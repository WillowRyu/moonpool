# 56. Remove an iOS store until it stays away

Date: 2026-12-27
Status: Proposed. It carries out [ADR 0053](0053-keep-what-a-mini-app-was-told-is-stored.md) and
[ADR 0054](0054-keep-one-accounts-data-from-the-next.md) on iOS, as [ADR 0055](0055-erase-an-android-store-after-its-last-page.md) does
on Android. No SPEC rule changes. It touches §9.4, as ADR 0054 does: cookies of a mini app are written to disk.

## Context

WebKit can remove an identified website data store as a whole. It refuses while anybody in the process uses the store. After that it deletes the
directory at once and does not wait for the queue on which the network process still writes for the last page. Measured on the simulators of iOS 26.4.1
and 27.3 with pages that were closed in the middle of their work:

- Removed as soon as WebKit allowed it, after 2,000 unanswered requests for new databases: the directory came back with 1,188 files on iOS 26.4.1
  and 628 on 27.3. No later page found anything of them, but the data of the last account was on the disk.
- Removed, looked at again after 500 ms and removed again if it was listed: always empty in the end. It took up to 17 rounds.
- A question to the store about its records is answered after the writes that were asked for before it, if the store is held until then. With
  that first, one to three rounds were enough on iOS 26.4.1. On 27.3 the hardest pages still needed up to eight.
- An ordinary page's store is gone in some 30 ms. The worst page of the measurements asked for 20,000 databases and kept its own app closed for
  up to 84 seconds.
- A page that never returns from its script keeps the store in use for a second on iOS 27.3. On 27.0 it does so until the host app ends (ADR 0054).
- WebKit has no error for its list of stores. In a process that can open no more files the list is empty, although the stores are there. The removal of a store fails
  then. With files it succeeds, also for an identifier that never had a store. Both are so on iOS 26.4.1 and 27.3.

SQLite on Apple's systems never asks the device to write its cache to the medium, also not with `PRAGMA fullfsync` (3.54.0 on macOS, and iOS 26.4.1).
The setting only makes it ask for the order of the writes. So a change that was answered could be lost with the power.

## Decision

- **The question, the removal, half a second, and again if the store is listed.** The question follows when a page is let go of, because only
  then somebody still holds its store. Only a round that finds nothing ends the work.
- **An empty list counts only if WebKit can remove a store that never was.** Otherwise nobody knows which stores there are, and an app is refused instead of getting the
  store of the last account as a new one. The same holds for the records: a question that fails never means that there is nothing.
- **The store is removed and not emptied.** WebKit offers both. To empty it, a host names the kinds of data, and whatever is of no such kind would stay. A guest
  of the next account gets a store that was made after the old one had gone.
- **The record has two stages, `new` and `ready`.** Android needs a third one because WebView does not say whether a new Profile is on the disk. iOS lists its stores from there.
- **The library flushes SQLite's log after each change,** through a descriptor of its own, before the mini app gets its answer. That takes some 4 ms. If the
  file system does not know `F_FULLFSYNC`, `fsync` has to do. After any other failure the mini app hears that the change may have taken effect.
- **Everything else is as on Android** (ADR 0055): a reservation holds the app for its account from the beginning, the record names whose data is still
  there, an erasing is noted first and ends what it concerns, each app ends its own part, one removal serves everybody who waits for it, and the native
  sessions belong to the registry. `BridgedPortals` goes on with an erasing of an earlier process when it is created and with every `open`.
- **An opening gives up after ten seconds of waiting for a removal.** The removal goes on after that, and a later opening finds it done.
- **While an account is being erased, no app opens for it,** as on Android. So one app that holds up its own part holds up the others for this account, but not for another
  one. The sentence in ADR 0054 that no other app stays closed is about a change of account.
- **The files are in `Application Support/Moonpool`,** with digests as names: `values/<app>-<account>.db` and `cookies/<app>`. Both folders are excluded from
  backups. The record of the stores is not, because WebKit's own folder is in the backup too. The library sets no protection class.
  iOS gives them one with which they can be read from the first unlocking after a start on, and a host app that wants a stronger one for its files gets it here too.

## Consequences

- A change of account takes some 0.6 seconds more, and so does an erasing. Opening an app again for the same account takes no longer than before.
- As long as the host app keeps the `WKWebView` of a Portal that has ended, WebKit does not let go of the store, and the app does not open for anybody
  else (`storeUnavailable`). The library lets go of its own reference at once.
- WebKit's cookie file of the store goes with it. Nothing of a mini app is in it, because its pages cannot store cookies (SPEC §8.2.2).
- An installation of an earlier version is not read: `portal-registrations.json` has another form now. Nothing was released with the old one.
- An app extension, or a second process, must not use the library with the same container. Nothing checks that.

## Not chosen

- **`removeData(ofTypes:modifiedSince:)`.** It also reports its end while an old page still writes (measured on iOS 27.0), and see above.
- **A new identifier for each account.** The store of an app has an identifier that follows from its id (ADR 0040), so that a host app can check it. With new
  ones the old directory would have to be removed just the same.
- **To wait longer once.** No time was long enough for every page, and most pages need none.
