# 40. Serve iOS packages from checked file descriptors

Date: 2026-12-22
Status: Accepted by the maintainer on 2026-12-22 for T39 part 1. T39 follows the
three parts of T38: loader, store gate, image routes. The choices below change no
SPEC rule and touch none of §9. Two of them interpret §8.3 and are marked.

## Context

SPEC §8 fixes the iOS origin `moonpool://<id>/`, served by a
`WKURLSchemeHandler`, and one persistent identified store per app, whose nonzero
UUID the host records (§8.2). ADR 0037 settled the same loader for Android. iOS
differs in ways that matter here:

- A package is a directory, which can hold symbolic links.
- A request arrives as a Foundation `URL`, whose accessors repair a malformed
  escape that SPEC §8.3 tells the loader to refuse.
- WebKit starts every request of a page at once, raises an exception for a call
  to a scheme task it has stopped, and does not stop the tasks of a WebView that
  is released.
- A new identified store is missing from WebKit's list for a moment, and listing
  stores as a process's first WebKit operation crashes (§8.2.1).
- Swift compares and splits text by grapheme cluster.

## Decision

- **As on Android:** the order of checks, the refusal statuses, the media type
  table, the response headers, the manifest fields read before binding, and the
  rule that a refusal repairs, replaces and deletes nothing.
- **Library:** `native/ios/PortalWeb` is its own Swift package. It does not
  depend on the host runtime of ADR 0036; T41 connects the two. `PortalWeb.open`
  creates the WebView itself, so a refusal gives the host no view.
- **URL text (reading of §8.3):** WebKit is the "platform URL parser". The loader
  reads that parser's exact output with `CFURLGetBytes`, then splits and decodes
  it once. The origin must match byte for byte.
- **Files (reading of §8.3):** the registered directory is opened once. The
  kernel opens each file relative to it with `O_NOFOLLOW_ANY`, which refuses any
  path with a symbolic link below the package. So the file actually read is
  inside, with no check that could go stale. Every link gets the 404 of a missing
  file, also one that stays inside: a link can lead out through a directory and
  back in, and its success would tell that the directory exists.
- **Manifest:** JavaScriptCore's `JSON.parse` reads the text, as in the iOS host
  runtime, off the main actor. The rules work on code points. An entry with an
  unpaired surrogate is refused, because no Swift string or URL can hold it.
- **Store UUID:** the first 16 bytes of SHA-256 over `moonpool-v1-<id>`, marked
  as an RFC 9562 version 8 UUID. SPEC allows a random one. A derived one lets the
  host still recognize the store of an app whose record was lost, and refuse it,
  instead of creating a second store and hiding the app's data.
- **Binding:** list the stores after an empty nonpersistent WebView has started
  WebKit, read the records, write the new record durably, create the store and
  wait up to two seconds until it is listed. The record holds id, origin, UUID
  and the loader rule `worker-src-none/1`, which part 2 needs (ADR 0038).
  Bindings run one at a time per process.
- **Requests:** a Portal answers 16 at a time and lets the others wait, because
  each holds a file open and the whole process shares its descriptors. File access
  runs off the main actor in 256 KiB chunks. Directly before each call, the
  handler checks that the request was not stopped and the WebView still exists.
  Closing a Portal fails each unfinished request once and refuses later ones.

## Consequences

- Packages must be installed with real files. A second hard link is not a
  symbolic link: whoever unpacks a package must not link files from outside.
- An open Portal keeps the directory it was opened with, even if the host moves
  it. An app update takes effect when the Portal is opened again.
- The file system decides which names are equal. APFS finds a file whose name
  uses another Unicode normalization, so two URLs can name one file.
- A process death between the record and its store leaves the app refused as
  `storeMissing`, as on Android. No guest code has run by then. Recovery needs
  an explicit host procedure ([ADR 0054](0054-keep-one-accounts-data-from-the-next.md)).
- WebKit does not exclude a store's folder from device backups, so the record
  file is not excluded either. A restore was not measured.
- T53 reviews the number 16 and decides whether `moonpool.json` needs a maximum
  size, which SPEC §7 does not set. *Since T53:* 16 stays, and there is no maximum
  as long as packages come with the host app
  ([ADR 0062](0062-keep-no-more-of-a-mini-app-than-it-uses.md)).
- Part 1 is not a conforming admission. Part 2 adds the cookie gate (§8.2.2)
  and store eligibility (§8.4), part 3 the image routes (§8.5), T41 the bridge
  and T45 the navigation guard.

Evidence: [T39 part 1 verification](../ios-loader-verification.md).
