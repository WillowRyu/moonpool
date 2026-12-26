# 54. Keep one account's data from the next

Date: 2026-12-26
Status: Proposed. It needs the maintainer's yes: it adds a rule to SPEC §8.2 (below), and T49 (Android) and T50 (iOS) build on
it. It touches §9.4: cookies that a service has given a mini app are written to disk.

## Context

A host app often has accounts, and people share devices. A mini app has data in three places: its `storage.*` values
([ADR 0053](0053-keep-what-a-mini-app-was-told-is-stored.md)), its browser store (§8.2) and the cookies of its native session (§8.7).
The last two exist once for each app, whoever is signed in. If the host signs one person out and another in, the
second one meets the first one's `localStorage` and is signed in as the first one at the mini app's service.

Until now a restart of the host app ended the session, because cookies are only in memory (ADR 0046). The accepted
[cookie contract](../native-cookie-http-contract.md) keeps those with an expiry over a restart. That would make the mistake last.

SPEC knows no way to erase an app's data on purpose. ADR 0040 left the repair of an app whose store is missing to T48.

## Decision

**The host says for whom it opens an app.** Opening takes a name for the account, or the explicit word that the host has no accounts.
There is no default. The mini app neither learns nor chooses the name. The library compares its digest with the one in the app's
record, and gives it to the storage provider together with the app id.

**Another name erases first.** The library erases the app's browser store and native session, records the new name and only then loads the
page. The host cannot forget it. The stored values of the first account stay in their own file, and are
there again when it comes back. While a Portal of the app is open or being prepared for one name, opening it for another is refused.

**The host can also erase** all data of an app, for example when it no longer offers it, or all data of an account that leaves the
device. This also repairs an app that is refused because its store is missing, unsuitable or holds cookies.

**An erasing cannot be half done.**

1. The app's record says durably what is to be erased. From here on the app does not open, also not in a later process,
   which goes on where this one stopped.
2. All Portals of the app end, also those that are only being prepared. What its requests bring back is dropped.
3. The data goes. On Android the page's process is ended first. On iOS the whole store is removed, which WebKit refuses while a page still
   uses it. Clearing it is not enough there ([measured](../ios-ended-page-verification.md)).
4. In one durable step the record becomes that of an app whose store has not been made yet (ADR 0048).

**Cookies with an expiry are in one file for each app,** with all their attributes. Every change writes the whole file anew, also when a session
cookie replaces one of them.

- A call that changed cookies is answered after the flush. Writing happens in order and outside the locks that the end of a Portal waits for.
- `http.resetSession` waits for a write in progress, deletes the file, flushes the deletion and then answers. If the deletion fails, a mark says that
  the session has ended, and there is none until the process ends, as before. The next process finds the mark and starts empty.
- If the file cannot be written or would pass 1 MiB, it is deleted, and the cookies last until the host process ends. If that
  fails too, it counts as a failed reset.
- A file that cannot be read gives no session until a reset or an erasing. It is never taken for an empty one.

**Stored values and cookies stay out of backups,** as far as the system allows. Android backs up 25 MB for a whole app and
[stops when there is more](https://developer.android.com/identity/data/autobackup), so mini apps could stop the backup of the host app. Cookies
are a sign-in and belong to one device.

## Proposed text for SPEC §8.2

> The host app says for which of its accounts it opens an app. A native host MUST NOT admit a guest for one account while the app's store or
> native service session may hold data of another. A guest MUST NOT be able to choose the account.
>
> When the host app asks for it, and never at the request of a guest, a native host MAY erase an app's store, native service
> session and `storage.*` data. It MUST first record this durably and retire the app's Portals. It MUST NOT admit a guest of the app, also in a
> later process, until the platform has reported the end of the deletion. The app keeps its origin. The host MAY then create its store
> again, under the rule above for a store that it has created.

## Consequences

- A person who comes back after another account has to sign in again at the mini app's service, and `localStorage` is empty.
- One app cannot be open for two accounts at the same time.
- On iOS an app can open again at once. Tried in simulators with iOS 26.4.1 and 27.3: a store was removed within 0.03 seconds after its last page,
  and one with the same identifier was empty and kept what was stored next. WebKit refuses while anybody holds an object of the old store, so the
  library has to let go of its own first. T50 repeats this with the library.
- A page that hangs can delay an erasing: a second on iOS 27.3, and until the host app ends on 27.0. By WebKit's source that is so
  from about 26.5.2 to 27.2. The app stays closed for so long, and no other.
- Android reports the end of a deletion and not whether every part succeeded (ADR 0048). The library cannot find out more.
- If the device accepts neither the deletion nor the mark after a failed reset, the next process finds the old cookies. SPEC §6.5 forbids
  that, and no program can prevent it.
- Names become file names only as SHA-256 digests. A host must not give one name to two people, also not one after the other.
- Whoever can read the host app's private files can read values and cookies. The system protects them, on iOS from the first unlock
  after a start, and the library adds no encryption.
- On iOS the browser stores and the app's records are in backups, as before (ADR 0040). The record has the account's digest, so a
  restored store cannot reach another account. On Android the host has to exclude both.

## Not chosen

- **A browser store and a session for each account.** Nobody would lose anything on a change. But §8.2 binds one store to each app, and the
  number of stores would grow with each account. This can be added later if a host needs it.
- **Leaving the erasing to the host,** with a note in the documentation. One forgotten step signs the next person in as the last one.
