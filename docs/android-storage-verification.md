# T49 — Lasting data, accounts and erasing on Android

Date: 2026-12-27 (Asia/Seoul)
Status: verified. Two collections pass 980 checks on Android 17 / WebView 145.0.7632.218. The last ones are of 2027-01-02, when databases began to close
([ADR 0062](adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md), T54).
Design: [ADR 0053](adr/0053-keep-what-a-mini-app-was-told-is-stored.md) and
[ADR 0054](adr/0054-keep-one-accounts-data-from-the-next.md) (accepted),
[ADR 0055](adr/0055-erase-an-android-store-after-its-last-page.md) (proposed). It carries out SPEC §6.3 and §8.2 and touches §9.4.
Code and criteria: [native/android](../native/android/README.md#t49-storage-and-accounts).

What a mini app was told is stored is there after the host app was killed. The next account finds nothing of the last one, and
the host can erase an app or an account, also over the end of its process.

## What was built

- `DeviceStorage`, the library's own storage provider: SQLite, one file for each app and account. It is open while a Portal of the app is (T54).
- `HostAccount`, which every `prepare` needs, and the change to another account.
- `BridgedPortals.erase` for one app or one account. It also repairs an app that is refused because of its store.
- Cookies with an expiry in one file for each app.
- In the shared kernel, the limit of 1 MiB for an entry and the error `storageFull`.

A `StorageProvider` of a host app gets a `StoragePartition` with the app and the account, and has two methods for erasing.

## Configuration

As for [T40](android-guest-bridge-verification.md#configuration): the dedicated
`Moonpool_C10_Retirement_API37` AVD, Android 17, WebView 145.0.7632.218, `javascriptengine` 1.1.1. Its SQLite is 3.50.6.

## What the platform does

Measured with probe apps before the change. They are not in the repository.

| Question | Observation |
| --- | --- |
| Is a change on the device when SQLite says so? | Not with the write-ahead log alone: `synchronous` is 1 then. With `SYNC_MODE_FULL` it is 2, which flushes each change. |
| What does it cost? | Half of the changes of 100 octets took less than 0.5 ms and 95 % less than 4 ms, the longest 97 ms. With 1 MiB it was 7, 105 and 361 ms. |
| Does the limit for the size of a file hold? | Only on the connection that sets it, and Android has several. All changes use the first one, which a transaction holds. `execPerConnectionSQL` would set it on each, but by the platform's source it refuses such a statement before Android 13. |
| What does SQLite do on a full device? | A change in an open file or a new one fails with `SQLiteFullException`, also a deletion. Opening a file that is there fails with `SQLiteDiskIOException`, because SQLite makes another one beside it, and a directory cannot be made. |
| What happens to a damaged file? | Android's own handler deletes it. With another one it stays, and each call fails. |
| Does a text come back from SQLite as it was? | Not if it has U+FFFE or U+FFFF: both become U+FFFD. Octets come back unchanged. |
| Is a store empty once WebView has emptied it? | Not if a page had just stored something: in 8 of 41 runs a part of it was there again. With the end of its process first, all 40 were empty. |
| How long is the last write of an ended page under way? | 11 ms at most, and 54 ms on a busy device. |
| And if the page has sent up to 100,000 changes without waiting? | Nothing was left after the deletion in 21 runs with six kinds of storage. WebView carries out what it has received first, so the deletion takes longer: 71 to 81 seconds for 20,000 empty caches. |

## Results

Two collections, each over eight processes that were killed, and each from cleared data.

| Case | Result |
| --- | --- |
| D02, D03 | Every value and name came back as it was, for another Portal and in the next process. |
| D04 | Nine entries of exactly 1 MiB fit into the 10 MiB. The tenth got `storageFull`. With the disk of the emulator filled to the last block every call got `storageFull`, for a file that had been closed, for one that was in use when its process was killed, and for a new one. That includes reading. Once there was room again everything was there, and the same changes succeeded. |
| D05, D08 | The data of the pages, the values and the cookies with an expiry were there after the kill, in files with digests as names. |
| D06 | Eight kills while a page stored without pause, after 54 to 398 answered changes. Each time every answered change was there and whole, and up to four more whose answer had not arrived. |
| D07 | Nothing of the page that stored until its end was there for the next account. The three pages that were watched had no process any more, and 501 to 526 ms had passed since their Portals closed. |
| D09, D10 | An open or prepared Portal of one account kept the app from another. A process that ended before the deletion did left the record `NEW anna`, and the next one deleted first, for either account. |
| D11 | All that belonged to the app or the account ended once as `DATA_ERASED`, and nothing of it was left. Of 5,000 changes that waited, about 1,700 had not been carried out when the erasing began. They failed and left nothing. With one store that never got empty, the other app of the account opened for the next one. |
| D12, D13 | An erasing that failed, and one whose process ended, were finished without a request from the host, and before the app opened. |
| D14, D15 | A damaged file was left as it was, and each unusable store was refused. Both were repaired by an erasing. |
| D16 | The file closed with the last Portal of its app and account, also when a page lost its process and when the next account came, and the next call opened it. All 500 changes asked for before the end were stored. |

On 2026-12-27 these collections used the same code. [T54](android-capacity-verification.md) has their numbers of today.

| Task | Checks | Before |
| --- | --- | --- |
| [T36](android-host-runtime-verification.md) | 322 | 320 |
| [T38](android-loader-verification.md), with the steps of accounts and erasings (L28) | 3,431 | 3,139 |
| [T40](android-guest-bridge-verification.md) | 658 | 626 |
| [T42 part 1](android-provider-verification.md) | 424 | 390 |
| [T42 part 2](android-service-verification.md) | 2,752 | 2,718 |
| [T44](android-navigation-verification.md) | 1,178 | 1,146 |
| [T46](android-process-loss-verification.md) | 444 | 412 |
| [T37](ios-host-runtime-verification.md) on iOS | 331 | 331 |
| [T41](ios-guest-bridge-verification.md) | 823 | 823 |
| [T43 part 1](ios-provider-verification.md) | 207 | 207 |
| [T43 part 2](ios-service-verification.md) | 3,329 | 3,329 |
| [T45](ios-navigation-verification.md) | 1,486 | 1,486 |
| [T47](ios-process-loss-verification.md) | 342 | 342 |

iOS shares the kernel and its new limit for an entry, and still keeps values in memory (T50). `check_sessions.py` passes 538 checks without a device,
and `check_cookies.py` finds no difference in 30,000 cases. `pnpm run check` passes with 1,443 tests.

## Defects found and fixed

While the scenarios were built:

- A stored value with U+FFFE or U+FFFF came back with U+FFFD (D02). Values are octets now, like the keys.

By two independent reviews of the code. Neither found a way for one mini app or account to read what belongs to another.

- Erasings ran one after another, and what they concerned ended only when their turn came. So one mini app could hold up all others: the
  deletion of 20,000 empty caches takes over a minute. Now everything ends at once, and each app ends its own part (D11, L28).
- An erasing of an account did not end the preparation of an app that still had the data of somebody else (D11).
- Changes that a mini app had piled up were carried out before an erasing, and each change of a cookie wrote the file once more
  (D11, `check_sessions.py`).
- On a full device the first change in a file of an earlier process got `-32603` and not `storageFull` (D04).
- The limit of 10 MiB was set with a call that by the platform's source fails before Android 13. It is set in another way now. No Android 12 was at hand.
- If an erasing could not be noted, the documentation promised that it would be tried again. It says now that nothing has begun.
- A directory that could not be read counted as empty, so an erasing could have reported success.
- An opening that joined the emptying for another account was refused once for no reason (L28).
- A new session could resume the TLS session of an earlier one, by which a service can know the client again (C08).

Planted defects: seventeen in the first version and fourteen in the final one. Three went unnoticed at first, and each led to a new check: a cookie that is
sent ten seconds too long, a deletion that does not wait, and a deletion that does not end the page's process. WebView usually ends that process
by itself soon after the last view, so D07 now keeps it alive with another view. All are noticed now, each by the criterion that names it. D16 notices three more: a file that closes before the calls that wait, one that is used after it
has closed, and one that a Portal of another app keeps open.

## Not established

- A loss of power. The processes were killed with `am force-stop`, and the system went on. That each change is flushed follows from the
  settings, which were read back (T59 tries a real device).
- That WebView has deleted everything. It reports the end and no failure. Local storage, IndexedDB, caches and files were checked.
- A kill in the middle of a deletion. A WebView that never reports the end stands for it, so all data was still there.
- Android 12 to 16. Everything here ran on Android 17, although the library allows Android 12. This Mac has no other system image (T59).
- A device on which the pages run in the host's process (T59).
- A host app that uses the library in two processes. The README forbids it.
- What a backup contains. The host app has to exclude the browser stores and the records itself.
- The limits of 1 MiB for an entry and 10 MiB for a file. T53 kept both (ADR 0061).
- Other WebView versions and physical devices (T59).

## Reproduce

```bash
pnpm run build:native
python3 native/android/check_sessions.py      # the cookie files alone; no device
python3 native/android/build_t40.py
python3 native/android/run_t49.py --run first
python3 native/android/run_t49.py --run repeat
python3 native/android/verify_t49.py
```

The runs need the emulator of `local-results/android-ownership.json`, as
[described for T40](../native/android/README.md#build-collect-and-verify). Each starts from cleared data. The run fills the emulator's disk for less than a second (D04). Verifying the retained reports needs no device.
