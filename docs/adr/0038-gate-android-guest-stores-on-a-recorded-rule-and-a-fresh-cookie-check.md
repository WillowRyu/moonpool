# 38. Gate Android guest stores on a recorded rule and a fresh cookie check

Date: 2026-12-17
Status: Accepted by the maintainer on 2026-12-17 for T38 part 2. The
maintainer also chose to move the registered image routes (SPEC §8.5) to a
part 3, and to give the library no native cookie writer. The choices below change no SPEC rule.
Since 2026-12-26 a new store is also emptied, and the rule is `worker-src-none/2`
([ADR 0048](0048-complete-an-android-store-in-a-later-process.md)).

## Context

SPEC §8.2.2 and §8.4 add conditions that must hold before a guest runs:
verified cookie deny on the assigned store, a verified absence of cookies in
the whole store, exclusive coordination of the store's writers and policy
changes, and eligibility that rules out a retained service worker. A store
that fails retires every Portal bound to it, and refusal preserves its data.
T28 measured the platform pieces on this configuration. `hasCookies()` covers
a whole Profile, including `HttpOnly`, partitioned and other-domain cookies,
in a new process. Deny does not survive a process restart. Native code in the
same process can find the Profile by name, write cookies under deny and switch
the policy. Android has no way to list a Profile's service workers, so a
record made when the store was created stands in for an inventory.
[Admission baseline](../native-cookie-store-admission.md),
[ADR 0030](0030-measure-worker-prevention-on-owned-android-profiles.md),
[restart evidence](../native-cookie-android-restart-verification.md),
[ownership evidence](../android-profile-ownership-verification.md)

## Decision

- **Eligibility.** The binding record carries the loader's store rule,
  `worker-src-none/1`. Only a first registration writes it, together with the
  binding and before the Profile exists. Since every loader response carries
  `worker-src 'none'`, no document the library gave the store could register
  a worker for the app's origin. That holds while host code never loads the
  Profile outside `PortalWeb`. A reopened store must carry the current rule; any other
  record, including part 1's, is refused as `STORE_INELIGIBLE` and left as it
  is. The rule names what the library guarantees, not a WebView version:
  binding the version would refuse every store after a WebView update, with no
  way to establish eligibility again.
- **Gate.** After binding and selecting the Profile, `PortalWeb.open` checks
  the policy and the store, then loads, in one call on the UI thread. If this
  process installed deny on the Profile before, the Profile must still refuse
  cookies (`POLICY_LOST`). Deny is then installed for the Profile and for
  third-party cookies on the WebView, and both are read back
  (`POLICY_UNVERIFIED`). `hasCookies()` must answer false (`COOKIES_PRESENT`,
  or `COOKIE_CHECK_FAILED` if it throws). Each admission runs the whole check;
  no earlier result is reused.
- **Writers.** The library writes no cookies, and its API hands out no Profile
  or cookie manager; the test hook wraps only the cookie operations. The only writer and policy owner it coordinates is
  itself, serialized on the UI thread. Under the accepted baseline a guest
  store must hold no cookies, so a legitimate writer would only get its store
  refused. Host code must not reach a `moonpool-v1-*` Profile through
  `ProfileStore` or `WebViewCompat`; that is an integration rule, which the
  library cannot enforce in its own process.
- **Retirement.** A refusal from the binding or the gate (`retiresStore`)
  retires every live Portal of that store, whichever `PortalWeb` admitted it.
  All handles become inactive first; then, for each Portal, the listener of
  the instance that admitted it is told and the WebView is stopped, detached
  and destroyed, with every step attempted even if one throws. Manifest and
  package refusals concern the package, not the store, and retire nothing.
- **Handles.** An admitted Portal owns its WebView. `close()` ends one Portal
  the same way without touching the store; the host calls it at the latest in
  `onDestroy`. A refused WebView may already be bound to the Profile, so the
  host destroys it instead of reusing it. The gate's state (live Portals and
  whether this process installed deny) lives per Profile name for the whole
  process, so several `PortalWeb` instances cannot each believe they own a store.

## Consequences

- A breach between admissions is found by the next admission, which then
  retires the live Portals; nothing polls in between. A policy switched to
  allow and back to deny between two admissions goes unseen, but a cookie
  written meanwhile is still found.
- Exclusive ownership depends on the host integration. The reference app
  breaks the rule on purpose to show that the next admission catches it.
  WebView ties a data directory to one process, so another process of the
  host app cannot share these stores.
- Stores without the rule stay refused until a separate, explicit migration
  is designed. Nothing deletes or repairs them.
- The failed check and the deny that does not take are simulated by wrapping
  the real cookie operations; the device cannot produce them on demand.
  Partitioned cookies need an HTTPS server and are left to part 3, with the
  T28 measurement standing for them meanwhile.
- WebView stores a new service worker's registration lazily, and a 404 for
  its script during an update check removes it. Both shaped the reference
  app's legacy fixture, not the gate: the gate refuses such a store before
  any load, whatever its workers do.
- The changes concern SPEC §8.2.2 and §8.4 and the bootstrap order of §9.1:
  the gate completes before any guest load and before T40's bridge exists.
