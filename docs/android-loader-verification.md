# T38 part 1 — Android local loader verification

Date: 2026-12-17 (Asia/Seoul)
Status: T38 part 1 criteria pass in two collections on one emulator
configuration. [Part 2](android-store-gate-verification.md) adds cookie
admission, store eligibility and writer exclusion, and
[part 3](android-image-routes-verification.md) the image routes.
[ADR 0048](adr/0048-complete-an-android-store-in-a-later-process.md) later changed the first
registration, and the reports were collected again
([evidence](android-first-registration-verification.md)). The numbers below are those
of part 1.
Design: [ADR 0037](adr/0037-serve-android-packages-through-an-exact-origin-asset-loader.md) (accepted).
Code and criteria: [native/android](../native/android/README.md#t38-local-loader-part-1).

## What was built

The maintainer chose on 2026-12-17 to split T38 into two parts, to package
mini apps as APK assets under `assets/moonpool-apps/<id>/`, and to use the
dedicated `Moonpool_C10_Retirement_API37` AVD. Two modules join the
`native/android/` Gradle project:

- `portal-web`: the reference library.
  - `MiniAppIdentity` derives the origin and Profile.
  - `PackageManifest` reads the three fields that select native authority.
  - `PortalRegistry` binds an app to its Profile.
  - `PackageLoader` serves the package.
  - `PortalWeb.open` runs these in order before any guest load.
- `loader-app`: a driver activity that runs the scenarios and writes a report.
  It had no `INTERNET` permission until part 3. A test sink answers every
  request the loader leaves unanswered, so nothing leaves the device.

Fixtures: apps A and B, a sibling package, a file outside every package, and
a package whose manifest has `manifestVersion` 2. Shared vectors in
`loader-app/src/main/assets/t38-vectors.json` hold 10 identities, 58 manifests
and 42 loader requests. Their expectations come from SPEC §7, §8 and §8.3.

## Configuration

| Item | Value |
| --- | --- |
| Device | Dedicated `Moonpool_C10_Retirement_API37` AVD, headless, snapshot not saved |
| OS | Android 17, API 37, `sdk_gphone16k_arm64` |
| WebView | 145.0.7632.218, `MULTI_PROFILE` supported |
| Library | androidx.webkit 1.14.0 |
| Build | Gradle 9.6.1 offline, AGP 9.3.1 built-in Kotlin 2.2.10, compile/target SDK 36, min SDK 31 |

## Results

The first collection follows `pm clear` of the loader app, so the registry
takes its creation path. The repeat collection keeps that data and takes the
verification path. `verify_t38.py` passes 1,060 checks over both reports. It
recomputes keys, origins, policies and file digests from the sources. The TS
`parseManifest` passes the same 58 manifest vectors in Vitest.

| Case | Result |
| --- | --- |
| L01 | Offline build and lint pass with no lint error; all 21 assets are packaged byte for byte. The installed APK is the recorded build. |
| L02 | All 10 identities match the independent computation; invalid ids are refused. |
| L03 | All 58 manifest vectors match, including the refusing field for each invalid one. |
| L04 | The orphan Profile, lost Profile, conflicting record, claimed Profile and foreign owner are refused with record and Profile unchanged. No `MULTI_PROFILE` and a failed write create nothing. An invalid id or root and a missing, invalid or foreign manifest are refused before binding. A and B are `CREATED`, then `VERIFIED`. |
| L05 | All 42 direct requests return the vector status, media type, headers and body. Eight requests for a `.invalid` host outside the exact origin, including another app's origin and both trailing-dot hosts, get 403, as do three traversals above the root. |
| L06 | A loads `pages/../index.html` as `/index.html` through one main-frame request. A and B report their exact origins. |
| L07 | Page `fetch` results equal the direct loader results. Chromium removes `%2e%2e` and backslash segments before the request, which stays inside the origin (404). |
| L08 | Every `.invalid` request in both Portals was answered locally. Only the remote image control reached the sink. |
| L09 | A same-origin frame and a `srcdoc` frame ran at A's origin, and their workers were refused. `data:`, `blob:`, remote and B frames failed with `ERR_BLOCKED_BY_CSP`. Four `<object>`/`<embed>` documents produced `object-src` reports. Dedicated and service workers produced `worker-src` reports, and no worker script was requested. |
| L10 | In all seven document paths, the five remote channels produced `connect-src` reports and the form produced a `form-action` report. No refused request reached interception. A WebSocket to A's own host was also refused. |
| L11 | Each page read back only its own value after the restart. Each cookie was only in its own Profile, never in the other or the default, and was expired afterwards. Part 2 replaces the cookie half: the gate refuses guest cookie writes. |

Two observations shape the verifier. Chromium reports a blocked `data:`
frame with an empty `blockedURI` and a cross-origin frame by origin only. The
frame checks therefore use `onReceivedError` with `ERR_BLOCKED_BY_CSP`.
`location.origin` is `"null"` in `about:srcdoc`, so frames report
`self.origin`, and the message sender is checked too.

## Defects found and fixed

Collection and review found these, all fixed before the retained runs:

- A trailing-dot host (`mp-<key>.invalid.`) bypassed the `.invalid` check and
  would have reached the network. The loader now refuses it locally.
- `<object>` and `<embed>` could show `data:` and `blob:` documents because
  the policy had no `object-src`. It now sets `object-src 'none'`.
- The verifier accepted a failed service worker registration without a
  `worker-src` report. It now requires the report.
- An invalid package root threw after binding had started. It is now refused
  before binding as `INVALID_PACKAGE_ROOT`.
- Loader responses read the whole file, even for `HEAD`. They now stream.
- The manifest parity test accepted a refusal for any reason. Both sides now
  report the refusing field.
- Profile separation rested only on the reported Profile name, since
  `localStorage` is already per origin. The cookie observation in L11 adds
  evidence that does not depend on the origin.
- The probe checked connections only in the main document. It now covers the
  seven paths T28 measured, as SPEC §8.4 requires.
- Scripts now read and write UTF-8 explicitly, detect files added after the
  build, and require a single installed APK path.

The review also asked whether T36 had been recollected. It had been. Its
reports were rewritten from the device on 2026-12-17, and only the two
changed source hashes differ.

## Not established

- Cookie admission (§8.2.2), store eligibility including a retained service
  worker (§8.4) and writer exclusion: [part 2](android-store-gate-verification.md).
  Image routes (§8.5): [part 3](android-image-routes-verification.md).
- Navigation containment (§9.2, [T44](android-navigation-verification.md)), the guest bridge (T40) and the providers
  (T42). The full manifest is validated before the load since
  [T42](android-provider-verification.md).
- Remote images, scripts and other subresources load through the WebView,
  because SPEC §8.6 names only the five connection APIs and forms.
- Network behavior: the app had no `INTERNET` permission until
  [part 3](android-image-routes-verification.md).
- Devices other than this emulator, and other WebView versions.

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
pnpm exec vitest run packages/host/test/native-manifest-vectors.test.ts
python3 native/android/build_t38.py
python3 native/android/verify_t38.py
```

`run_t38.py --run first --install` and `--run repeat` collect new reports.
They need the ownership record in the ignored `native/android/local-results/`
naming an emulator this task booted. Verifying the retained reports needs no
device.
