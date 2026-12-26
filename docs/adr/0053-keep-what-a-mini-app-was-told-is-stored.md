# 53. Keep what a mini app was told is stored

Date: 2026-12-26
Status: Proposed. It needs the maintainer's yes, because it adds a paragraph to SPEC §6.3 and one to §8.2
(below), and T49 and T50 build on it. It touches §9.4: cookies that a service gives a mini app are written to disk.

## Context

SPEC §6.3 separates the stored values of mini apps and says nothing about how long they last. Both reference hosts keep
values and cookies in memory (ADR 0045, 0046), so they end with the host process. A mini app has three places for data:

| Place | Written by | Lost today with the host process |
| --- | --- | --- |
| `storage.*` | the host's provider | yes |
| cookies of `http.*` and `cookies.*` | the library | yes, although the accepted contract keeps those with an expiry |
| `localStorage`, IndexedDB | the browser engine, in the app's store (§8.2) | no, but a value written 0.3 s before WebKit's network process ended was lost (T47) |

What others do: Telegram, WeChat and Alipay keep data for each user and mini app, with 5 or 10 MB each. WeChat and Alipay also limit a
single value, to 1 MB and 200 KB. None of the pages that we read says when a value is safe. SQLite keeps a finished write when the
app dies. After a loss of power Android's default for its write-ahead log can lose the latest ones.

## Decision

**What an answer means.** `{}` for `storage.set` and `storage.delete` says that the change is on the device's storage. It survives the
end of the page, the Portal and the host process, and a loss of power as far as the system can ensure that. The library gets a
provider that does this, on SQLite with the strongest flush that the system offers. A host may bring its own,
under the same rules.

**Order.** The changes of a document take effect in the order of its calls. Each takes effect as a whole or not at all, and every
Portal of the app reads it from then on. There is no transaction over several keys. A call without an answer
may have taken effect or not, and the mini app can read to find out.

**Room.** One entry may have 1 MiB and an app 10 MiB, counted as the UTF-8 bytes of the value's JSON text and two for each code unit of its
key. An entry that can never fit gets `-32602`, as a URL that is too long does (ADR 0046). If the app's room or the device is full, the
answer is `-32007` with `{ "reason": "storageFull" }` and the old value stays. Any other failure is `-32603`. Nothing is removed to make
room. The numbers are provisional until T53.

**Accounts.** The library knows no accounts. The host gives the provider a name for whose data this is, and each name has a database of its own.
A mini app neither learns nor chooses it. The browser store and the cookies exist once for each app (§8.2, §8.7). So before a host
opens an app for another account, it ends the app's Portals and erases these two.

**Cookies.** Those with an expiry are kept in a file for each app, and written before the call that changed them is answered. Session cookies still
end with the host process. `http.resetSession` also deletes the file before it answers. If that fails, the app has no session, as before. A later
reset may try again, and success starts an empty session.

**Erasing.** Only the host can erase an app's data. The library first writes down that the app is being erased and ends its Portals.
Work that is still under way changes nothing any more. Then it deletes, and removes the note once everything is gone. Until then the app does not open, also not in the
next process, which goes on with the erasing. The app's origin, and its record as a known app, stay.

**Backups.** Values and cookies stay out of device backups. Android's backup has room for 25 MB for the whole host app and stops when
there is more, so mini apps could end the host's own backup. Cookies are a sign-in and belong to one device.

**Damage.** A database that cannot be read is neither deleted nor replaced: each call fails until the host erases it. Android would
delete it by default and go on with an empty one.

## Proposed text for the SPEC

For §6.3:

> On a native host, a change by `storage.set` or `storage.delete` MUST be stored durably before the host answers `{}`. It
> MUST survive the end of the Portal and of the host process, and take effect as a whole or not at all. The changes of one document
> MUST take effect in the order of its requests, and a later `storage.get` from any Portal of the app MUST see
> them. The host MAY limit the size of an entry and of an app's data. It MUST reject an entry that exceeds the
> limit for one entry with `-32602`. If there is no room for another reason, it MUST keep the stored value and answer `-32007` with
> `{ "reason": "storageFull" }`. It MUST NOT remove stored data to make room.

For §8.2, which so far knows no way to empty a store on purpose:

> A native host MAY erase the data of an app when the host app asks for it, and never at the request of a guest. It MUST retire
> the app's Portals first and MUST NOT admit a guest of the app until the erasing is complete, also in a later process. It MAY then
> establish the app's store anew.

## Consequences

- Each `storage.set` costs one flush to the device's storage. T49 and T50 measure it. Mini apps should store a state and not every keystroke.
- `localStorage` and IndexedDB promise less, and an erasing for another account empties them. What must last belongs in `storage.*`.
- A page that hangs can write to its store after its Portal has ended (ADR 0050). On iOS the library therefore removes the whole store, which WebKit refuses
  while a page still uses it. That is a second on iOS 27.3. On 26.5.2 to 27.2 it can last until the host app ends, and the app stays closed for so long.
  Android can end the page's process first.
- If the device's storage accepts no change at all, not even a deletion, a failed reset cannot be written down either. The next process would then find
  the old cookies.
- A loss of power is not tried on real devices before T59 and T60.
- Data that should follow the user to another device belongs on a server of the mini app.
- Anyone who can read the host app's private files can read the values and cookies. They have the system's own protection and no further encryption.

## Not chosen

- **An answer before the flush**, as Android's and iOS's own preferences do. It is faster, and "stored" would then mean "probably stored".
- **A browser store for each account.** SPEC §8.2 binds one store to each app. This would change it for a case that erasing covers.
- **`storage.clear`, transactions and a way to ask for the free room.** No mini app needs them yet.
