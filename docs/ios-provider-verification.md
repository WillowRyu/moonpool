# T43 — iOS provider verification

Date: 2026-12-26 (Asia/Seoul)
Status: The criteria of the first part pass in two collections on one simulator
configuration: the manifest check, `profile` and `storage`. The native cookie and HTTP
services have [their own document](ios-service-verification.md).
Design: [ADR 0047](adr/0047-give-ios-mini-apps-the-providers-and-sessions-of-android.md).
Code and criteria: [native/ios](../native/ios/README.md#t43-providers).

A mini app on iOS now gets the same things done by its host as on
[Android](android-provider-verification.md), with the same requests and the same answers.
[T45](ios-navigation-verification.md) added the guards of SPEC §9.2 later.

## What was built

- `MoonpoolHostRuntime` has the interfaces that a host app implements, `ProfileProvider`
  and `StorageProvider`. A method returns a `Task`, so its work has begun when it returns.
  `StorageKey` compares keys by their code units.
- `host-adapter.js` gives each provider call of the kernel to Swift, with its document and
  a number of its own. `PortalHostRuntime` starts the provider only for the current
  document and binds its answer to that document.
- `MoonpoolGuestBridge` takes the providers in `open` and passes the registered app id
  along. It lets the kernel's parser check the whole manifest before a store is bound.
- `BridgeApp` has two sample providers, which keep their data in memory, and runs the
  scenarios in real WebViews. The mini apps and the request vectors are those of Android.

The shared TypeScript packages did not change.

## Configuration

| Item | Value |
| --- | --- |
| Device | Dedicated `Moonpool C10 Retirement` simulator (iPhone18,1), booted only for the runs |
| OS | iOS 26.4.1, arm64 simulator |
| Build | Xcode 27.0 (27A266a), Swift 6.4, simulator SDK 27.0, target `arm64-apple-ios17.0-simulator`, Swift 6 language mode |

## Results

The first collection installs the app anew. The repeat collection keeps its data and runs
in a new process. `verify_t43.py` passes 207 checks over both reports.

| Case | Result |
| --- | --- |
| IP01 | The packages and the app built without warnings in the Swift 6 language mode, and no source changed meanwhile. Both bundles, both adapters and every fixture are packaged byte for byte. The installed app is the recorded build. |
| IP02 | The three manifests that only the kernel's parser refuses gave `manifestInvalid`. No record, store or scheme handler existed before or afterwards. The Node test refuses every invalid manifest of the shared vectors in the same way. |
| IP03 | The mini app's own script read the profile, found no note, stored one, read it back, deleted it and found none again. The providers heard exactly these six calls. |
| IP04 | 48 requests in four Portals gave exactly the host texts and the provider calls that they give on Android, in order. Only the name of the platform differs. |
| IP05 | All eight codes that the kernel produces appeared, and no provider heard of a refused request. |
| IP06 | Nine failures each gave the fixed `-32603` of their method. The page saw nothing else of them, and its next call was answered. |
| IP07 | Both late answers for a replaced document were dropped, its write stayed, and the next document read it with its own id 1. A call that the kernel had already made for a replaced document started no provider. A replacement on another thread had to wait for the provider that was starting. Five busy documents made 250 calls as they left: in the first run 95 started, 153 never reached the kernel and 2 were refused just before their provider; in the repeat 91, 159 and none. What had started is exactly what was stored. A provider that finished after its Portal or the whole engine had closed did its work and disturbed nobody. |
| IP08 | All 65,536 code units, as a key and as a value, 4 MiB of ASCII, 1,048,576 wide characters, 20 MiB of ASCII and twelve small JSON values came back unchanged, and the provider got their exact text. `"\u00e9"`, `"e\u0301"`, each half of a surrogate pair and `"\ufffd"` were five keys with a value each. |
| IP09 | Two Portals of one app shared a value. The other app had its own under the same key, and deleting it changed nothing for the first. A write under way when its Portal closed took effect, and a new Portal of the app read it. |
| IP10 | 500 calls reached the provider in order. Answered from the last to the first, each got its own answer. In between, a ping of the same Portal and a read of another one were answered. |
| IP11 | The client ended the call after 30 seconds with `-32003`. The late answer was not shown to the page, and its next call was answered. |

T37, T39 and T41 share the changed code and were collected again:
[the counts](ios-service-verification.md#results).

## Tests of the tests

- 58 changes were planted in the iOS adapter, one at a time, and the Node tests noticed 54.
  The other four change nothing that can be seen: three keep a reference after the runtime
  has retired, and one writes down a number that is always the same. Five of the 54 were
  noticed only after steps had been added to the tests.
- 16 were planted in the Swift code that starts providers and hands their answers over, each
  run in the app on the simulator. The verifier noticed all.
- 1,946 single changes were made to a report: each value changed once and each member
  removed once, with 12 samples from every long list. 1,915 were noticed. Of the other 31,
  26 concern the number of a runtime, which nothing depends on, and five how often a
  document asked for its next text or a message came from an unknown sender.

The [reviews](ios-service-verification.md#reviews) read this part too.

## Not established

- Storage that outlives the process, its quotas and its failures (T48, T49). The sample
  keeps everything in memory.
- Navigation containment and `portal.close`, which came with [T45](ios-navigation-verification.md).
- A provider that blocks or traps. The interface forbids both, and nothing enforces that.
  Swift cannot catch a trap, so it ends the host app.
- Limits on the size and number of messages and stored values. [T55](ios-capacity-verification.md) added those
  for messages. Unlike Android's engine, JavaScriptCore passes texts of any size.
- A web process that ends. [T47](ios-process-loss-verification.md) did that later.
- Other iOS versions and physical devices.

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
pnpm run test:native-bundle
python3 native/ios/build_t41.py
python3 native/ios/verify_t43.py
```

`verify_t43.py` compares the retained reports with the current sources, so it fails after
any of them changed. To collect new reports, see the
[README](../native/ios/README.md#build-collect-and-verify-the-bridge-app).
