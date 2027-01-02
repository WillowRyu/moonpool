# 62. Keep no more of a mini app than it uses

Date: 2026-12-29
Status: Accepted. The maintainer approved it on 2027-01-01, with the limit for cookies that it adds to
[SPEC §6.5](../../SPEC.md#65-native-service-capability-contract). That touches §9.4. The rest changes no rule of SPEC. T54 (Android) and T55 (iOS) build it.

## Context

Earlier tasks left some things to T53 that a mini app makes its host keep, besides texts and calls (ADR 0061):

- **Cookies.** `cookies.set` and the answers of services can store as many as they like, up to 4 KiB each, in memory and on the device (ADR 0027).
- **Files that the page has asked for and does not read.** On iOS they wait in the host app, because WebKit takes them at once and does not say when the page
  has them. 100 images of 4 MiB held 430 MB, and 20,000 requests for a file of 64 KiB 1.1 GB, within two seconds (T39).
- **Databases.** On iOS `storage.*` keeps four files open for each app and account, until the process ends (T50).

## Decision

- **A jar holds up to 180 cookies for one domain and 1,000 in all.** A jar belongs to one app and account. RFC 6265bis asks a browser for at least 50 and
  3,000, and Chrome keeps 180 for a domain. As in its section 5.7, expired cookies go first, then those of a domain that has too many, then any, and among
  equals the one that was not used for longest. [D10 of the cookie profile](../native-cookie-c04-profile.md#d10--how-many-cookies-a-jar-holds) has the details.
- **`cookies.set` never removes a protected cookie for this.** §9.4 forbids a script to delete `HttpOnly` cookies. If only those are left, it fails with
  `-32007` and `{ "reason": "storageFull" }`.
- **On iOS no more than 32 MiB of files and images are on their way to a page.** The next ones wait. Messages to a page's process arrive in order, so once an
  empty script of the library has been answered there, everything sent before has arrived as well. A page that blocks its own thread then waits for its own
  files. *Since T55:* a message that the page keeps open asks instead of a script, which WebKit would take for an action of the user.
  A file for which a page stops its thread does not wait ([ADR 0065](0065-bound-what-a-page-leaves-in-its-ios-host.md)).
- **A database closes with the last Portal of its app,** when its queue is empty.

## Consequences

- A mini app with more than 180 cookies for a service loses the oldest, as in a browser.
- The window for files is a design from the documentation and source of WebKit, and was not tried. T55 begins with a test that a page which does not read
  holds no more than that. If the answer to a script does not show it, the design has to change. *Since T55:* it does, and the limit holds.
- On Android the web view reads files from a stream, piece by piece. T54 checks that nothing piles up there.
- To open a closed database SQLite makes another file beside it. On a device without any room a mini app that is opened again cannot even read its
  values until there is some. Nothing is lost, and every call says `storageFull`. Until now that was so once after each start of the host app.

## Not chosen

- **An error for the 181st cookie from a service.** A log-in would fail, and no browser does so.
- **Fewer files at a time.** 16 stay. The number does not help, because a file counts as done before the page has it.
- **A limit for images at a time on Android.** WebView answers all its views on a few threads, so slow images of one app can hold up the files of others, for
  up to 30 seconds. But the images beyond a limit could not wait without such a thread and would fail, also those of an honest page with many pictures. The
  guide for hosts says so instead.
- **A largest size for `moonpool.json`.** It comes with the host app itself. Packages from elsewhere are out of scope for v0.
