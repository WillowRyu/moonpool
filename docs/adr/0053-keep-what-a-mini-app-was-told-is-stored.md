# 53. Keep what a mini app was told is stored

Date: 2026-12-26
Status: Proposed. It needs the maintainer's yes: it adds a rule to SPEC §6.3 (below), and T49 (Android) and T50 (iOS)
build on it. [ADR 0054](0054-keep-one-accounts-data-from-the-next.md) says whose data it is and how it is erased.

## Context

SPEC §6.3 separates the values that mini apps store with `storage.*`. It does not say how long they last. In both reference
hosts they are in memory and end with the host process (ADR 0045).

A mini app also has `localStorage` and IndexedDB of its browser store. The engine writes them when it likes. In a
simulator, a value written 0.3 seconds before WebKit's network process ended was lost (T47).

Mini apps of [WeChat](https://developers.weixin.qq.com/miniprogram/en/dev/framework/ability/storage.html) and
[Alipay](https://miniprogram.alipay.com/docs/miniprogram/mpdev/API_Storage_setStorage) can store 10 MB for each user, those of
[Telegram](https://core.telegram.org/bots/webapps) 5 MB on the device. Alipay limits a value to 200 KB. None of these pages
says when a value is safe. [SQLite](https://www.sqlite.org/pragma.html#pragma_synchronous) keeps a finished write when the app dies. Whether it
also survives a loss of power depends on a setting, and Android's usual one does
[not promise it](https://developer.android.com/topic/performance/sqlite-performance-best-practices).

Tried on the emulator (Android 17, SQLite 3.50.6) before this was written:

- With the flush of `synchronous=FULL`, a change of 100 bytes took 0.5 ms and one of 1 MiB 7 ms in the median. The slowest took 0.4 seconds.
- The host app was stopped eight times while it wrote without pause. No answered change was missing and none was half there.
- With a limit for the file, a change that did not fit left the old value, and values could still be deleted. The limit of SQLite holds only for the
  connection that sets it, and Android opens several. The first try set it on one of them, and the file grew until the device was full.
- On a full device SQLite refused even a deletion.

## Decision

- **"Stored" means stored.** `{}` for `storage.set` and `storage.delete` says that the change has been flushed to the device. It survives the
  end of the page, the Portal and the host process, and a loss of power as far as the system can ensure that.
- **The library brings a provider that does this,** on the SQLite of the system, with a write-ahead log, `synchronous=FULL`, and
  `fullfsync` on iOS. A host may use one of its own under the same rules.
- **Each app has a database file of its own,** one for each account. An app that writes without pause, or whose file is
  damaged, does not hold up another one.
- **One queue for each file.** Reads and changes run in the order of the calls. A change happens as a whole or not at all. One that has
  reached the provider is carried out even if its document has ended (§5.2). There is no transaction over several keys.
- **No answer, or `-32603`, leaves open what happened.** The mini app can read to find out, because the read waits its turn.
- **An entry may have 1 MiB:** its value as JSON in UTF-8, plus two bytes for each UTF-16 unit of its key. The shared kernel
  refuses a larger one with `-32602`, as it does with a long URL (ADR 0046).
- **A file may have 10 MiB.** If the file or the device is full, the answer is `-32007` with `{ "reason": "storageFull" }`, and
  the old value stays. Nothing is removed to make room. Both numbers are provisional until T53 sets the limits.
- **Keys are kept as their UTF-16 units,** in bytes. As text, SQLite could make two keys the same (ADR 0047).
- **A damaged file is neither deleted nor replaced.** Android would delete it by default and go on with an empty one. Each call
  fails, the host is told, and only the host can erase the data.

## Proposed text for SPEC §6.3

> On a native host, `{}` for `storage.set` or `storage.delete` means that the change is stored. Before that answer the host MUST flush the
> change to the device with the strongest means that the platform offers its apps. The change MUST survive the end of the Portal and of
> the host process, until another change replaces it or the host erases it (§8.2). It MUST take effect as a whole or not at all.
>
> The host MUST carry out the storage requests of one document in their order. A `storage.get` that any Portal of the app sends after
> that answer MUST see the change. After `-32603`, or without an answer, the change may have taken effect.
>
> The host MAY limit the size of an entry and of all entries of an app. It MUST reject an entry above the first limit with
> `-32602`. If there is no room for a change, in the app's limit or on the device, it MUST keep what was stored and answer `-32007` with
> `{ "reason": "storageFull" }`. It MUST NOT remove stored data to make room.
>
> If the host serves several accounts, all of this holds for each account separately.

## Consequences

- Each change costs one flush. T49 and T50 measure it with the library. Mini apps should store a state and not every keystroke.
- On a device without any room, `storage.delete` can also get `storageFull`. The mini app cannot help itself then, only the user can.
- Today every failure of a provider becomes `-32603`. T49 changes the shared adapter and both provider interfaces, so that a
  provider can say `storageFull`. Tests that store more than 1 MiB have to change (P08, IP08).
- `localStorage` and IndexedDB still promise less. What must last belongs in `storage.*`.
- A mini app can still let many calls wait. They hold up only itself, and their number is part of T53.
- A loss of power is not tried on real devices before T59 and T60.
- Data that should follow the user to another device belongs on a server of the mini app.

## Not chosen

- **An answer before the flush,** like `SharedPreferences.apply()` and `UserDefaults`. It is faster, and "stored" would mean "probably stored".
- **One database for all apps.** Fewer files, but one app could slow down or damage the data of all.
- **`storage.clear`, transactions and a question for the free room.** No mini app needs them yet.
