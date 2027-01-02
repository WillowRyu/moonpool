# T50 — Lasting data, accounts and erasing on iOS

Date: 2026-12-29 (Asia/Seoul)
Status: verified. Two collections pass 659 checks on iOS 26.4.1.
Design: [ADR 0053](adr/0053-keep-what-a-mini-app-was-told-is-stored.md) and
[ADR 0054](adr/0054-keep-one-accounts-data-from-the-next.md) (accepted),
[ADR 0056](adr/0056-remove-an-ios-store-until-it-stays-away.md) (proposed). It carries out SPEC §6.3 and §8.2 and touches §9.4.
Code and criteria: [native/ios](../native/ios/README.md#t50-storage-and-accounts).

The same promises as on [Android](android-storage-verification.md): what a mini app was told is stored is there after the host app was
killed, the next account finds nothing of the last one, and the host can erase an app or an account, also over the end of its process.

## What was built

- `DeviceStorage`, the library's own storage provider: SQLite, one file for each app and account, flushed to the medium with each change.
- `HostAccount`, which every `open` needs, and the change to another account.
- `BridgedPortals.erase` for one app or one account. It also repairs an app that is refused because of its store.
- Cookies with an expiry in one file for each app.

The kernel's limit of 1 MiB for an entry and the error `storageFull` came with T49. The names in Swift follow those in Kotlin.

## Configuration

As for [T41](ios-guest-bridge-verification.md#configuration): the owned simulator "Moonpool C10 Retirement" with iOS 26.4.1. Its SQLite is part of iOS. A trial
on the iOS 27.3 simulator passes the same checks, apart from those of the retained reports themselves.

## What the platform does

Measured with probe apps on the simulators of iOS 26.4.1 and 27.3. They are not in the repository.

| Question | Observation |
| --- | --- |
| Is a change on the device when SQLite says so? | No. With `synchronous = FULL` and `fullfsync = 1` it never asked for `F_FULLFSYNC`. The library's own flush takes some 4 ms on this Mac. |
| Can a store be removed while a page uses it? | No, WebKit refuses. It also does so as long as the app holds the view of a closed page. |
| Is a store gone once WebKit has removed it? | Not if its last page had asked for much. After 2,000 requests for databases the directory came back with 1,188 files on iOS 26.4.1 and 628 on 27.3. No later page found anything of them. |
| Does it stay away in the end? | Always, if it is removed again half a second later: after up to 17 rounds. With a question to the store before the first removal it took up to three on iOS 26.4.1 and up to eight on 27.3. |
| How long does the worst page take? | 84 seconds, after requests for 20,000 databases. An ordinary store is gone after some 30 ms. |
| Can WebKit say that it does not know its stores? | No. If the process can open no more files, the list is empty. A removal fails then. With files it succeeds, also for an identifier that never had a store. |

## Results

Two collections, each over eight processes that were ended from outside, and each from an app without data.

| Case | Result |
| --- | --- |
| ID02, ID03 | Every value and name came back as it was, for another Portal and in the next process. |
| ID04 | Nine entries of exactly 1 MiB fit into the 10 MiB. The tenth got `storageFull` and changed nothing. |
| ID05, ID08 | The data of the pages, the values and the cookies with an expiry were there after the end, in files with digests as names. |
| ID06 | Eight ends while a page stored without pause, after 101 to 525 answered changes. Each time every answered change was there and whole. |
| ID07 | Three to five files had the mark of a page that stored until its end, and none had it afterwards. The next account found nothing. With the view of a closed Portal held, the app did not open. A store that came back right after its removal was removed once more. While the process could open no file, WebKit named no store, and the library went on until the store was gone. |
| ID09, ID10 | An open or reserved Portal of one account kept the app from another. A process that ended before the removal did left the record `new anna`, and the next one removed first. |
| ID11 | All that belonged to the app or the account ended once as `dataErased`, also an opening that had just asked WebKit for its stores, and nothing of it was left. With one store that never got empty, the other app of the account opened for the next one. |
| ID12, ID13 | An erasing that failed, and one whose process ended, were finished without a request from the host, and before the app opened. |
| ID14, ID15 | A damaged file was left as it was, and each unusable store was refused. All were repaired by an erasing. With unreadable records nothing opened and nothing was replaced. |
| ID16 | The file closed with the last Portal of its app and account, also when a page lost its process and when the next account came, and the next call opened it. All 500 changes asked for before the end were stored. This came with T55. |

These collections used the final code, also for everything that shares it:

| Task | Checks | Before |
| --- | --- | --- |
| [T37](ios-host-runtime-verification.md) | 331 | 331 |
| [T39](ios-loader-verification.md), with the steps of accounts and erasings (IL29) | 5,693 | 5,569 |
| [T41](ios-guest-bridge-verification.md) | 823 | 823 |
| [T43 part 1](ios-provider-verification.md) | 207 | 207 |
| [T43 part 2](ios-service-verification.md) | 3,329 | 3,329 |
| [T45](ios-navigation-verification.md) | 1,486 | 1,486 |
| [T47](ios-process-loss-verification.md) | 342 | 342 |

On the Mac, `check_t50_storage.py` passes 453 checks and `check_t50_sessions.py` 505, both with the library's own sources. A full disk, a device
that does not write its cache and files that cannot be read are cases there. The Android library did not change.
`pnpm run check` passes with 1,443 tests.

## Defects found and fixed

By two independent reviews of the code. Neither found a way for a mini app to read what belongs to another app or account.

- If WebKit named no store because the process had too many files open, the store of the last account counted as removed, and the next account's guest would
  have got it. An empty list has to be confirmed now (ID07).
- If the records could not be read at one moment, the erasing of an account succeeded without the browser stores and cookies. Now it goes on later (IL29).
- After a failed flush on an almost full device a mini app heard `storageFull`, although the change showed (`check_t50_storage.py`).
- An erasing failed until the end of the process if the directory of the values could not be made before (`check_t50_storage.py`).
- Cookies that could not be read once were not read again in that process (`check_t50_sessions.py`).
- Directories above the container of an app would have been opened if the host app chose its own place for the cookies. A device may refuse that (both checks).
- The half second of waiting passed at once if the app was suspended meanwhile. By reading only.
- Two cases of `check_t50_sessions.py` could not fail, and nothing looked at the flushes of the cookie file.

While the scenarios were built, the test itself held closed views, and accounts could not change. That is a rule for host apps now, with a case of its own (ID07).

45 defects were planted one at a time, 27 for the two checks on the Mac and 18 for the simulator. The checks notice 44 of them now:

- Without another look at the stores after a removal, everything passed at first. A page brings its store back only now and then. A case of its own does it
  each time now (ID07).
- With one, `check_t50_sessions.py` never ended. Every wait of the two checks has an end now.
- Without the question to the store of a closed page (ADR 0056) nothing fails. The store is removed all the same, only after more rounds. No check
  counts them.

## Not established

- A loss of power, and a real device at all: protection classes, a locked device and the time that a flush takes there (T60).
- That WebKit has removed everything. The files of the store were searched for the marks of the pages, and its directory for new files.
- An end of the process in the middle of a removal. A store directory that never reports the end stands for it.
- That an app which was suspended while a store is being removed waits long enough afterwards.
- What the host app can afford in open files. Each app and account keeps four open once it has used `storage.*`, and since [T55](ios-capacity-verification.md) only while it has a Portal. If they run out while a cookie changes, that app has no
  session until the process ends.
- iOS 17 to 26.3. Everything here ran on iOS 26.4.1 and 27.3, although the library allows iOS 17 (T60).
- The time on the main thread. An erasing of an account writes one record for each app there, with two flushes each (T60).
- An erasing on a full device. It needs room for its record and says `notRecorded` without it.
- The limits of 1 MiB for an entry and 10 MiB for a file. T53 kept both (ADR 0061).

## Reproduce

```bash
pnpm run build:native
python3 native/ios/check_t50_storage.py       # the values alone, on the Mac; no simulator
python3 native/ios/check_t50_sessions.py      # the cookie files alone
python3 native/ios/build_t41.py
python3 native/ios/run_t50.py --run first
python3 native/ios/run_t50.py --run repeat
python3 native/ios/verify_t50.py
```

The runs need the simulator of `local-results/ios-ownership.json`, as [described for T41](../native/ios/README.md#build-collect-and-verify-the-bridge-app).
Both remove the app with its data first. Verifying the retained reports needs no simulator.
