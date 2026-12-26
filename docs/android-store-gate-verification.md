# T38 part 2 — Android store gate verification

Date: 2026-12-17 (Asia/Seoul)
Status: T38 part 2 criteria pass in two collections on one emulator
configuration. [Part 3](android-image-routes-verification.md) adds the
registered image routes of SPEC §8.5.
[ADR 0048](adr/0048-complete-an-android-store-in-a-later-process.md) later changed the first
registration, and the reports were collected again
([evidence](android-first-registration-verification.md)). The store rule is
`worker-src-none/2` since then. The numbers below are those of part 2.
Design: [ADR 0038](adr/0038-gate-android-guest-stores-on-a-recorded-rule-and-a-fresh-cookie-check.md) (accepted).
Code and criteria: [native/android](../native/android/README.md#t38-store-gate-part-2).
Part 1: [Android local loader](android-loader-verification.md).

## What was built

The maintainer chose on 2026-12-17 to move image routes to a part 3 and to
give the library no native cookie writer. `portal-web` gains a store gate
between binding and loading:

- `PortalRegistry` records the store rule `worker-src-none/1` in each new
  binding and refuses a record without it as `STORE_INELIGIBLE`.
- `StoreGate` keeps one state per Profile for the whole process: the live
  Portals, and whether this process installed deny. Before each load it checks
  for a lost policy, installs and reads back deny, and checks `hasCookies()`.
- A store refusal retires every live Portal of that store. `Portal` is the
  admitted handle; `close()` ends one Portal and keeps the store.

`loader-app` adds an admission stage with eight new packages. A recording
wrapper logs every cookie operation in order, and can make the presence check
throw or ignore deny. The app writes cookies and switches the policy through
`ProfileStore` itself, outside the library, to stand in for a breach.

## Configuration

As part 1: the dedicated `Moonpool_C10_Retirement_API37` AVD, headless with
no snapshot saved; Android 17, API 37; WebView 145.0.7632.218 with
`MULTI_PROFILE`; androidx.webkit 1.14.0; offline Gradle 9.6.1 and AGP 9.3.1.

## Results

The first collection follows `pm clear` of the loader app; the repeat
collection keeps its data in a new process. `verify_t38.py` passes 1,335
checks over both reports, parts 1 and 2 together. Twenty tampered copies of
the reports, one per criterion clause, each fail at the intended check.

| Case | Result |
| --- | --- |
| L12 | Every created binding records the rule. The legacy record without it is refused as `STORE_INELIGIBLE` with no cookie call, no request and no document, and stays unchanged. The control loads the same store with every native answer a 404 and the worker's loads blocked: the retained worker controls the page and serves its cache, in both runs. |
| L13 | The first admission in a process installs deny, reads it back for the Profile and the WebView, then checks presence. Later admissions first find deny still in place. The repeat process finds both guest Profiles accepting again before its first admission. The pages read back no cookie, and no store holds one for A or B. The default Profile still accepts, a host page in it stores and reads `t38-host=1`, and setting the default policy leaves A, B and P refusing. |
| L14 | An `HttpOnly` cookie at the app's origin and a cookie for `unrelated.example` each refuse the next admission as `COOKIES_PRESENT` with no request. In the repeat run the first admission of the new process is refused. Both cookies and both markers survive. |
| L15 | A throwing presence check gives `COOKIE_CHECK_FAILED` after the policy steps; an ignored deny gives `POLICY_UNVERIFIED` at the read-back. Neither loads anything. |
| L16 | A3 is refused as `COOKIES_PRESENT` through a third `PortalWeb`. A1's report goes to the first instance and A2's to the second, and the third hears nothing. At A1's report both handles are inactive and both WebViews attached; at A2's, A1 is detached and destroyed although its listener threw. A4 is refused. B1 keeps its token while its counter goes from 0 to 42 (2 to 43 in the repeat), and B2 is admitted. |
| L17 | After the policy switch P2 is refused as `POLICY_LOST` at the first read, and P1 is retired. P3 installs deny again, reads it back, checks presence and loads. |
| L18 | A closed Portal is inactive, detached and destroyed, and its app reopens. In the first run the next refusal of that store retires nothing. |

## Defects found and fixed

Collection and an independent review found these, all fixed before the
retained runs:

- Retirement called the listener of the `PortalWeb` that was refused, though
  the live list spans every instance. Each Portal now keeps the listener of
  the instance that admitted it.
- The test hook for cookie operations received the `Profile`, which would
  have given host code a cookie writer. It now wraps only the cookie
  operations, and `ProfileCookies` is internal.
- An exception while opening the cookie operations escaped `open` without
  retiring the store. It is now `POLICY_UNVERIFIED`.
- A Portal joined the live list before `loadUrl`; it now joins after.
- The binding check stopped comparing the stored id. It compares the whole
  record again, apart from the rule.
- The verifier now observes `destroy()`, the deny locality with a host page,
  the loss of deny across the restart, a throwing listener, the reporting
  instance, and the legacy control's requests. Checks that could not fail,
  such as an empty cookie behind `HttpOnly`, were removed.
- The legacy worker seeded late in the first run was not stored before the
  process stopped, so the repeat control found no worker. The app now seeds
  that store first. A 404 for the worker script during the repeat process's
  update check also removed the registration. The control now blocks the
  worker's loads instead, so they are refused rather than answered.

## Not established

- Registered image routes (§8.5) and `hasCookies()` with a partitioned cookie
  in this build: [part 3](android-image-routes-verification.md) covers both.
- A real failure of the presence check or of deny; both are simulated.
- Writer exclusion against code in the same process. The library offers no
  writer, but cannot stop host code from reaching a guest Profile; the next
  admission finds the result, and nothing checks between admissions.
- Navigation containment (§9.2, [T44](android-navigation-verification.md)), the guest bridge (T40) and the
  providers (T42).
- Devices other than this emulator, and other WebView versions.

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
python3 native/android/build_t38.py
python3 native/android/verify_t38.py
```

`run_t38.py --run first --install` and `--run repeat` collect new reports
with the ownership record described in part 1. Verifying the retained reports
needs no device.
