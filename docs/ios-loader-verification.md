# T39 part 1 — iOS local loader verification

Date: 2026-12-22 (Asia/Seoul)
Status: T39 part 1 criteria pass in two collections on one simulator
configuration. [Part 2](ios-store-gate-verification.md) adds cookie admission
and store eligibility, [part 3](ios-image-routes-verification.md) the image routes
and new collections of all three parts with Xcode 27.0.
Design: [ADR 0040](adr/0040-serve-ios-packages-from-checked-file-descriptors.md) (accepted).
Code and criteria: [native/ios](../native/ios/README.md#t39-local-loader-part-1).

## What was built

- `native/ios/PortalWeb`: the reference library, a Swift package of its own.
  - `MiniAppIdentity` derives the origin and the store UUID.
  - `PackageManifest` reads the three fields that select native authority.
  - `PackageRoot` opens the package's files without following any link.
  - `PackageLoader` answers requests, and `PortalSchemeHandler` hands the
    answers to WebKit, 16 at a time.
  - `PortalRegistry` binds an app to its store, with `FileRegistrationStore` and
    `WebKitStores` as its platform parts.
  - `PortalWeb.open` runs these in order before any guest load.
- `native/ios/LoaderApp`: a driver app that runs the scenarios and writes a
  report. The apps of the Android loader are its fixtures, with pages for this
  platform. `build_t39.py`, `run_t39.py`, `t39_fixture.py` and `verify_t39.py`
  build, collect and check.

The app reads the identities and manifests of the Android `t38-vectors.json`.
Its own `t39-vectors.json` adds 15 identities, 11 manifests and 70 loader
requests. Their expectations come from SPEC §7, §8 and §8.3.

## Configuration

| Item | Value |
| --- | --- |
| Device | Dedicated `Moonpool C10 Retirement` simulator (iPhone18,1), booted by this task |
| OS | iOS 26.4.1, arm64 simulator |
| Build | Xcode 26.4.1 (17E202), Swift 6.3.1, simulator SDK 26.4, target `arm64-apple-ios17.0-simulator`, Swift 6 language mode |
| Network | Two loopback HTTP servers on the Mac, one for the page with the policy and one for its control |

## Results

The first collection follows a reinstallation of the loader app, so the registry
takes its creation path. The repeat collection keeps that data and takes the
verification path. `verify_t39.py` passes 937 checks over both reports. It
recomputes origins, store UUIDs, policies and file digests from the sources, and
it requires the exact set of requests, answers, policy reports and loaded
documents, not only that the expected ones are among them. The TS
`parseManifest` passes the same 69 manifest vectors in Vitest.

These are the numbers of part 1, whose reports are in commit `e423181`. Part 2
collected both parts again and replaced the retained reports.

| Case | Result |
| --- | --- |
| IL01 | Clean build without a warning in the Swift 6 language mode; all 23 fixture files are packaged byte for byte. The installed app is the recorded build. The reports hold no path of the Mac. |
| IL02 | All 25 identities match the independent computation: 11 valid, 14 refused. The nine unusual valid ids, among them `1.2`, `127.0.0.1`, `com.xn--` and one of 1,018 characters, each opened a Portal whose page reported exactly that origin. |
| IL03 | All 69 manifest vectors match, including the refusing field. The entry with an unpaired surrogate is refused as unrepresentable. |
| IL04 | Nine broken bindings are refused with the record file and the store list unchanged, among them a records' folder that cannot be opened. A failed write creates nothing, a store that never appears is not used, and two simultaneous first openings make one record and one store. Ten invalid registrations or packages are refused before binding. A and B are created, then verified. A second Portal for A shares A's store. Neither the record file nor the folder of A's store is excluded from backups. |
| IL05 | All 70 direct requests return the vector status, headers and body. |
| IL06 | A loads `pages/../index.html` as `/index.html` through one main-frame request. A and B report their exact origins. |
| IL07 | Page `fetch` results equal the direct loader results. `%zz`, `100%.txt` and `%4` get 400. The page without the policy header gets the same answers but for that header. |
| IL08 | A's page sent 37 `moonpool` requests, and exactly the expected ones. The nine outside its origin got 403. A `file:` image, frame and `fetch` loaded nothing, even without the policy. |
| IL09 | A same-origin frame and a `srcdoc` frame ran at A's origin without a worker. No other document loaded. Without the policy, all six `data:` and `blob:` documents and both workers ran, and the `blob:` ones ran at A's own origin. |
| IL10 | In all seven document paths, all six channels were refused and reported. The fixture server received one connection: the image control. From the page without the policy it received all 42 requests. |
| IL11 | Each page read back only its own value after the restart. The page without the policy, at A's origin in a store of its own, read nothing. |
| IL12 | Files were served through a linked root, under a decomposed name and, in all 5,000 requests, while another thread kept opening them under a second name outside. All eleven kinds of link, a FIFO, a directory and an unreadable file got the answer of a missing file. While a file and a directory kept being exchanged with links, the package file was served 63,135 and 42,044 times in the two runs and the link refused 108,901 and 76,976 times. No answer held the outside bytes. A replaced package directory was not served. Without a free descriptor, both an existing and a missing file got 503. |
| IL13 | Stopped while waiting, before the response, after it or after the first chunk, a task got no further call, and the one stopped while waiting was released at once. The other waiting requests were answered in their order. An aborted `fetch`, a closed Portal and a WebView released with 20 requests each ended the reading of a 512 MiB file early, closed its descriptor and released the handler, WebView and Portal. |
| IL14 | A page sent 1,000 requests at once. Up to 970 of them were unfinished, never more than 16 files were open, and all got the whole file. When another app had opened, 938 and 617 of them were still unfinished. Reading a manifest with 16 MiB of spaces took about half a second, in which the main actor never paused for more than 2 ms. |

Platform observations that shape the design and the checks:

- WebKit did not call `stop` for the task of a released WebView. The handler's
  own check of the WebView ended it. In part 2 a released Portal ends its requests
  before it lets go of the WebView, which replaced that check.
- `sendBeacon` returned true for a beacon the policy refused. Only the server's
  record shows that nothing was sent.
- For a custom scheme, `WKNavigationResponse` carries no HTTP status. The
  statuses in IL06 and IL08 are those the handler gave WebKit.
- WebKit started all 1,000 requests of the page at once. Nothing below the
  handler limits them.
- A new store was missing from WebKit's list in 3 of 25 probes, for at most
  80 ms.

## Defects found and fixed

The first collection found the first of these, a test of the verifier with
changed reports the one about the verifier, and an independent review the others.
Each defect of the library was reproduced as a failing check before its fix. The
reviewer then looked at the fixes and found the last two.

- A WebView released without closing its Portal left its requests running, and
  they kept the handler alive. Every request now ends in one place, which also
  checks that the WebView still exists.
- A page could open as many package files as it liked. With 1,000 requests, 775
  were open at once. In a test outside the simulator, more requests than the
  process has descriptors made package files look missing and refused other apps.
  A Portal now answers 16 requests at a time, and a lack of descriptors is a 503.
- The loader followed a link and then asked the opened file where it is. That
  kept outside bytes inside, but a link out through a directory and back in
  worked only if the directory existed, which told the package what the host has.
  The kernel now refuses every link. SPEC §8.3 does not require serving them.
- That question has two answers for a file with a second name outside the
  package. Such a file was refused at random, in 1,159 of 5,000 requests.
- A registration could fail after its record had become visible. The app was then
  refused as `storeMissing` for good. What can fail now fails before that, except
  for an error of the storage itself.
- `moonpool.json` was read and parsed on the main actor. A manifest of 16 MiB
  stopped it for half a second.
- The verifier accepted changes to 1,014 of 4,392 values in the reports. It now
  requires the exact requests, answers, reports and documents.
- The new limit kept a request that the page had aborted while it waited until
  its turn came. In a test outside the simulator, 100,000 aborted requests held
  more than 200 MB. Waiting requests are now plain entries that a stop removes.
- The check that another app can open during a page's 1,000 requests looked at
  their number before the opening, and they had all ended when it was done. It now
  looks afterwards.

In the retained reports, changing any one of 4,486 values makes the verifier
fail, except for 26 counts, times and random `blob:` addresses. 23 defects
planted in the library were all caught, 22 at the intended criterion and one
because the scenario could not finish. Answering the newest waiting request first
went unnoticed until a check was added.

## Not established

- Cookie admission (§8.2.2) and the eligibility of a reopened store (§8.4):
  [part 2](ios-store-gate-verification.md). Registered image routes (§8.5):
  [part 3](ios-image-routes-verification.md).
- The guest bridge (T41), navigation containment (§9.2,
  [T45](ios-navigation-verification.md)) and the providers
  (T43). Full manifest validation before the load is a T43 requirement.
- Remote images, scripts and other subresources load through the WebView,
  because SPEC §8.6 names only the five connection APIs and forms.
- Physical devices and other iOS versions. In particular, a device's file system
  and its behavior under a power loss were not measured, nor was what a backup
  restores.
- `O_NOFOLLOW_ANY` on iOS 17, the lowest version the library supports. Apple's
  published kernel source has the flag since macOS 11, three years earlier. Only
  the kernel of the Mac (Darwin 25.6), which the simulator uses, was measured.
- A maximum size for `moonpool.json`. SPEC §7 sets none, and neither loader
  limits it. T53 left that and the number 16 of IL14 as they are
  ([ADR 0062](adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md)).

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
pnpm exec vitest run packages/host/test/native-manifest-vectors.test.ts
python3 native/ios/build_t39.py
python3 native/ios/verify_t39.py
```

`run_t39.py --run first` and `--run repeat` collect new reports. They need the
ownership record in the ignored `native/ios/local-results/` naming a simulator
this task booted. Verifying the retained reports needs no simulator.
