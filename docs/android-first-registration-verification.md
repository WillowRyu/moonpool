# T38 — Android first registration verification

Date: 2026-12-26 (Asia/Seoul)
Status: L04, L12, L26 and L27 pass in two collections on one emulator configuration.
Design: [ADR 0048](adr/0048-complete-an-android-store-in-a-later-process.md) (in force).
Code and criteria: [native/android](../native/android/README.md#first-registrations).
The rest of T38: [loader](android-loader-verification.md),
[store gate](android-store-gate-verification.md) and
[image routes](android-image-routes-verification.md).

A mini app whose first start was cut short by the end of the host app was refused for
good. Now it starts again with an empty store, and no other app finds its files.
SPEC §8.2 got one sentence for this, which the maintainer approved on 2026-12-24.

## What WebView does

Measured on WebView 145.0.7632.218 and stated here because the design depends on it.

- **A new Profile exists in memory first.** WebView writes its list
  (`app_webview/pref_store`) after ten seconds, or as soon as none of its views is shown
  any more. A process that is killed before that leaves the directory of the Profile
  and no entry in the list.
- **A forgotten directory is given away.** The next process hands out `Profile 1`,
  `Profile 2` and so on again, in the order in which Profiles are made, and deletes
  nothing in them. The next app that starts first gets the first directory.
- **Everything in it works.** A new Profile with an old directory had the local storage,
  the IndexedDB database, the cache, the file of the origin private file system, the
  cookie and the service worker of the app before it. The worker answered at that
  app's origin. The other app cannot read this from its own origin. But the store was
  not empty, a cookie in it would have refused every start (§8.2.2), and the
  record that no worker can be in it was untrue (§8.4).
- **`deleteBrowsingData` removes all of it,** also when the Profile has just been made. It
  answered after 30 to 330 ms in the runs that measured it, which are not retained. No file of
  WebView had the old value afterwards.
- **WebView says when it has finished, not whether it succeeded.** By the sources of
  Chromium 145.0.7632.218, the result of the deletion is dropped on the way to the app.
- **How much survives a kill varies.** The worker, the database and the file were always there.
  Local storage and the worker's cache sometimes had not reached the disk yet.

## What was built

- `PortalRegistry.bind` only verifies. `PortalRegistry.prepare` makes a store: it records
  the stage `NEW`, makes the Profile, empties it and records `UNCONFIRMED`. A later
  process that finds the store records `CONFIRMED`.
- The store rule in the record is now `worker-src-none/2`. Rule 1 did not empty the store, so
  a store with it is refused as `STORE_INELIGIBLE` (§8.4). Apps that a build from before this
  change has registered are refused, too. There was no release.
- `PortalWeb.prepareStore` is the public step before `open`. `BridgedPortals.prepare`
  takes it after the kernel has accepted the manifest. A runtime that ends meanwhile
  is reported once.
- `SharedPreferencesRegistrationStore` puts the earlier record back into memory when a
  write fails. Otherwise the next successful write would have saved the failed one.
- `NativeSession` asks whether the document is still there only once the list of public
  suffixes has been read and the HTTP client has been made. Both take a while for the first
  request of a process, and its Portal can close meanwhile (SPEC §5.2, T42).
- `run_t38_stores.py` runs the app four times and kills it each time. The first kill waits
  until the values of the first process are on the disk and checks afterwards that the
  list of Profiles is not.

## Results

Device, WebView, library and build are those of the
[loader verification](android-loader-verification.md#configuration). Each of the two
collections runs the four processes from cleared app data.

| Case | Result |
| --- | --- |
| L04 | A record with another origin, Profile or owner is refused as `BINDING_CONFLICT` at every stage, with and without its Profile, by `bind` and by `prepare`, and stays as it was. So do a Profile without a record and a confirmed record without its Profile. |
| L26 | 23 sequences of calls on a registry in memory, besides the 18 conflicts of L04, give exactly the expected steps in the expected order. A store is recorded before it is made, and usable only once it is empty. Two preparations at once empty it once. A second process confirms it once, and its loss is final from then on. An emptying without an answer, a WebView that throws, a failed write at each of the three stages and an interrupted process refuse once, and the next attempt goes on. The end of an emptying that was given up does not count for a later one. A callback that has run can be collected at once, although its time limit has not passed. A store under rule 1 is refused. In the real `SharedPreferences`, a failed write is not on the disk after the next successful one, and a record without a readable stage counts as confirmed. |
| L27 | Process 1 was killed after 2.5 seconds in both runs, and WebView had forgotten both Profiles. In process 2 the app "first" was refused until its store was prepared. The app "second" then got the directory `Profile 1`: no value of "first", no cookie, no worker. The Profile of the host, which nobody emptied, had all of it, and its worker answered. "first" got a new store. An app whose store WebView did not call empty was refused, and what the test had put into that store was gone before its first guest ran in process 3. That process found all stores, kept their data and confirmed them. In process 4 the confirmed Profile of "first" was gone: the app was refused as `STORE_MISSING`, nothing was made, and "second" went on. |

In the bridge ([T40](android-guest-bridge-verification.md), G02) an app whose confirmed store is
gone is refused and gets none, and a runtime that ends while the store is being emptied
gives exactly one answer. A refused preparation leaves no runtime behind.

With T42's providers ([P12](../native/android/README.md#t42-providers)) no request left for a
Portal that had closed while the list was read. Before the change there was one.

These collections used the final code, also for everything that shares it:

| Task | Checks | Before |
| --- | --- | --- |
| [T38](android-loader-verification.md) | 3,089 | 2,881 |
| [T40](android-guest-bridge-verification.md) | 616 | 602 |
| [T42 part 1](android-provider-verification.md) | 374 | 360 |
| [T42 part 2](android-service-verification.md) | 2,702 | 2,694 |

T36 shares none of the changed files. iOS packages none of them.

## Defects found and fixed

Two agents reviewed the change without knowing each other's work, one of them for security
only. Neither found a way for a guest to run in a store that was not emptied, or to read
another app's data. What they found was fixed. A test failed for each defect of the library
before its fix:

- **An exception from WebView gave two answers and blocked the app.** The caller got the
  exception and a refusal ten seconds later, and every further attempt in that process waited
  for an emptying that had never begun. In the bridge the exception would have ended the
  host app. No condition is known in which WebView throws here.
- **A process could confirm its own store.** The test for the last defect showed this one: if
  WebView threw after it had made the Profile, the next attempt took the Profile for one of
  an earlier process.
- **The time limit held the caller's callback for ten seconds,** and with it usually a whole
  screen, although the answer had come after a tenth of a second.
- **The first request had a second slow step after the check of its document:** making the HTTP
  client, which reads the trusted certificates.
- **The old name of the store rule stood for a claim that could be untrue.**
- **Two tests were too weak.** One accepted a second connection that could have been the
  forbidden one. None noticed that a refused preparation left its runtime behind.

## Tests of the tests

33 defects were planted one at a time in a copy: 28 in the registry and its records, two in the
bridge and three in the HTTP session. The checks notice every one, and pass without a defect.
Most are noticed by the registry in memory. That a new store is not emptied at all is
noticed only by the four processes, because it takes a real WebView.

One collection failed in L16, an older case: two Portals of one app opened at once, and the
second page was the first to write the marker that they share. Both had the same store, as they
should. The scenario now waits for the first page, and T38 was collected again.

The Profile that nobody empties is the control of L27. In early trials its old worker sometimes
did not answer. The worker was there, but the page that it wanted to answer with had not
reached the disk before the kill. It now also answers without that page.

## Limits

- What a guest stored in the first seconds of its first start can be lost with the
  process. WebView has no call that writes its list at once.
- If WebView fails to delete something, nothing tells the library. The cookie check would
  still find cookies, but not other leftovers. They belong to another origin.
- A Profile that the host app makes itself is not emptied by the library.
- By WebView's sources, a mini app that exhausted its renderer's memory ended the host app, and so could cost
  another app its new store. This was not tried. Since [T46](android-process-loss-verification.md) the host app goes on.
- The kill is that of `am force-stop`. A crash or a kill by the system ends the process in
  the same way, but was not tried here.
- A failed write is produced by making the directory of the records read-only. An
  emptying without an answer is simulated by a replaced call.
- iOS keeps a new store at once. Between its record and its store there is a moment
  without guest code in which a death still refuses the app
  ([ADR 0040](adr/0040-serve-ios-packages-from-checked-file-descriptors.md)).
