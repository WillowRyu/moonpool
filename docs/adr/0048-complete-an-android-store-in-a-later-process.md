# 48. Complete an Android store in a later process

Date: 2026-12-26
Status: In force. The maintainer approved the rule on 2026-12-24, with one new sentence in
SPEC §8.2: a store may be made again until the next run of the host app has found it once.
The rest carries out §8.2, §8.2.2 and §8.4 on Android and is open to objection.

## Context

WebView keeps a new Profile in memory. It writes down its list of Profiles after ten
seconds, or once none of its views is shown any more. If the host app dies before that,
two things go wrong ([ADR 0037](0037-serve-android-packages-through-an-exact-origin-asset-loader.md)).

- **The app was refused for ever.** The record of its store remained, the store was gone,
  and §8.2 forbade a replacement. One crash in the first seconds was enough.
- **The next app got the old files.** They stay in a directory that nobody owns, and
  WebView gives it to the next new Profile. In a test, that Profile had the local storage,
  the databases, the caches and the files of the first app, a cookie, and a service worker
  that answered at the origin of the first app. A record that says "only ever ran under the
  loader's policy" (§8.4) was untrue for such a store.

## Decision

- **The record says how far the store has come:** `NEW` while the Profile is made and
  emptied, `UNCONFIRMED` once guests may use it, and `CONFIRMED` when a later process has
  found it. A missing store is made again in the first two stages. After that it is
  refused as `STORE_MISSING`, as before.
- **The process that made a store never confirms it.** In that process WebView lists the
  Profile although it may still forget it.
- **Every new Profile is emptied before a guest can use it,** with
  `WebStorageCompat.deleteBrowsingData`. If the process dies meanwhile, the stage is still
  `NEW` and the next one empties it again. No guest has used it, so nothing is lost.
- **Emptying needs an answer from WebView, so it is a step of its own.**
  `PortalWeb.prepareStore` comes before `open`, and `BridgedPortals.prepare` includes it.
  `open` stays one call from the cookie check to the load (§8.2.2), and refuses an app without a
  prepared store as `STORE_NOT_PREPARED`.
- **Two preparations of one app share one emptying.** A second one could otherwise end
  after the first guest has stored something.
- **Without an answer in ten seconds** the app is refused as `STORE_UNAVAILABLE`.
- **A WebView that cannot empty a Profile is not supported** (`DELETE_BROWSING_DATA`), like
  one without named Profiles. Nobody could tell what a new store holds.
- **A record without a stage counts as confirmed.** That permits the least.
- **iOS stays as it is.** WebKit keeps a new store at once, and the sentence permits a second
  attempt but does not ask for it. What remains there is a death between the record
  and the store, a moment without guest code (ADR 0040).

## Consequences

- What a guest stores in the first seconds of its first start can still be lost with the
  process. WebView offers no way to make it write its list earlier.
- The first start of an app takes longer, by 30 to 330 ms on the emulator.
- `Portal.created` now says that this process made the store, also for a second Portal.
- `BridgedPortals.prepare` makes the store. An app that is prepared and never opened has an
  empty one. An app whose manifest is refused still has none.
- Emptying deletes the files of a Profile that WebView has forgotten, but never those of one
  that it lists: a directory in the list is not given away.
- A Profile that the host app makes itself can still get the files of a mini app that
  was lost. Only their origins keep them apart. A host that uses Profiles of its own
  should empty new ones too.
- A backup that restores confirmed records without the Profiles still leaves the apps
  refused, so hosts must exclude the records from backup.

Evidence: [first registrations on Android](../android-first-registration-verification.md).
