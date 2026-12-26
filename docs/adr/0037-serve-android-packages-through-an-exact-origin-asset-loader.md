# 37. Serve Android packages through an exact-origin asset loader

Date: 2026-12-17
Status: Accepted by the maintainer on 2026-12-17 for T38 part 1. The
maintainer also chose to split T38 into two parts, to package apps as APK
assets under `assets/moonpool-apps/<id>/`, and to verify on the dedicated
`Moonpool_C10_Retirement_API37` AVD. The choices below change no SPEC rule.

## Context

SPEC §8 fixes the Android origin `https://mp-<key>.invalid/` and a persistent
WebView Profile per app. SPEC §8.2 says when a store may be created or must be
refused. SPEC §8.3 says what the local loader may serve, and §8.4 and §8.6 say
which loads the response policy must refuse. Several details are left to the
implementation: where the binding is stored, in what order it is created, how
the native host reads the manifest before the kernel exists, and which status
and headers a refused request gets.

## Decision

- **Registration** is an exact app id plus a fixed asset directory. Both are
  checked before anything else. The origin and Profile name are computed from
  the id alone, never from package content.
- **Manifest:** before binding, the host reads `moonpool.json` as strict UTF-8
  JSON with `JSON.parse` results, including last-wins duplicate names. It checks
  only `manifestVersion`, `id` and `entry`, and the `id` must equal the
  registered id. A refusal names the same field as the TS `ManifestError`.
  Shared vectors keep the two parsers in agreement. The kernel validates the
  rest of the manifest; T42 must run it before the guest loads.
- **Binding:** trusted registration data holds `app/<id>` (origin and Profile)
  and `profile/<name>` (owning id), written with a synchronous commit. A first
  registration writes the record before it creates the Profile. Afterwards
  record, owner and Profile must all agree. Every other state is refused, and
  nothing is ever repaired, replaced or deleted automatically.
- **Loader:** the client answers every request whose host ends in `.invalid`,
  including a trailing-dot form. Only the exact origin is served; another app's
  origin and any other scheme, port or user info get 403. Other failures are
  405 (method), 400 (decoding), 403 (above the root), 404 (missing file or
  directory) and 415 (type outside a fixed table). After single decoding, a
  `..` segment is a dot segment, as the URL parser already treats `%2e%2e`.
  File bodies are streamed, and `HEAD` reads none.
- **Headers:** every loader response, including failures and non-HTML files,
  carries `X-Content-Type-Options: nosniff` and the enforcing policy
  `frame-src <origin>; worker-src 'none'; object-src 'none'; connect-src
  <origin>; form-action <origin>`. `object-src 'none'` is there because
  `<object>` and `<embed>` can also show `data:` and `blob:` documents, which
  §8.4 requires the host to block. The policy names the exact origin instead
  of `'self'`, so the verifier can compare the header byte for byte. On WebView
  145 the explicit `https` source also refuses a WebSocket to the app's own
  host, which never reaches the WebView client.

## Consequences

- A Moonpool-origin request that reaches the WebView client never falls back
  to the network, and only the request policy governs other hosts. Requests
  that bypass the client rely on the policy (WebSockets) or on part 2's store
  eligibility check (a retained service worker). Packages must link to files,
  not directories, and use the media types in the table.
- A process death between writing the record and creating the Profile leaves
  the app refused as `STORE_MISSING`. No guest code has run by then, so no data
  is lost, but recovery needs an explicit host procedure, which v0 omits. A
  backup that restores the registration preferences without the Profiles has
  the same effect, so hosts must exclude those preferences from backup.

  *Correction, 2026-12-24 (T42):* the window is longer, and data can be lost.
  WebView keeps a new Profile in memory. It writes its list of Profiles after ten
  seconds, or once the last visible WebView of the app goes to the background. If
  the host app dies before that, the record remains and WebView forgets the
  Profile. The pages have run by then, so what they stored is gone, and the app
  stays refused. The next new Profile, which may belong to another mini app, gets
  the same directory with the old files in it. Only their origins (§8) then keep
  the two apart. Seen on WebView 145.0.7632.218 after a kill at three seconds and
  not after one at twelve; Chromium's source for that version agrees. A repair
  needs a rule in SPEC §8.2 for when a first registration is complete.

  *Settled, 2026-12-26:* SPEC §8.2 has that rule now, and
  [ADR 0048](0048-complete-an-android-store-in-a-later-process.md) carries it out. The
  app starts again with an empty store, and no other app gets its files.
- Remote subresources other than the five connection APIs and forms, such as
  images and scripts, are left to the WebView. SPEC §8.6 does not cover them,
  so restricting them is a SPEC question, not a loader choice.
- Part 1 is not a conforming admission. Part 2 adds cookie admission (§8.2.2)
  and store eligibility (§8.4) before the load. T44 adds the navigation guard and
  splits the policy in two ([ADR 0049](0049-end-an-android-portal-that-tries-to-leave.md)).
- Two parsers must change together. A manifest rule change needs new shared
  vectors, which the Kotlin reference app and the TS test both read.
