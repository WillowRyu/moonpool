# T37 — iOS host runtime verification

Date: 2026-12-16 (Asia/Seoul)
Status: T37 criteria pass in two collections on one simulator configuration.
T41 changed this runtime so that it serves one guest document after another, and
collected the reports again ([T41 evidence](ios-guest-bridge-verification.md)). So did T42,
which changed the shared host bundle ([T42 evidence](android-service-verification.md#results)),
and T43, which connected providers ([T43 evidence](ios-service-verification.md#results)).
The numbers and cases below are those of T37.
Design: [ADR 0036](adr/0036-run-the-ios-host-runtime-in-an-actor-per-portal.md).
Code: [native/ios](../native/ios/README.md).

## What was built

The maintainer chose a Swift package in `native/ios/` on 2026-12-16:

- `MoonpoolHostRuntime`: the reference library, a static SwiftPM target in the
  Swift 6 language mode. `MoonpoolHostEngine` holds the verified scripts and
  the runtime registry. `PortalHostRuntime` is an actor that owns one
  `JSVirtualMachine`, one `JSContext` and one serial dispatch queue per
  Portal.
- `ReferenceApp`: a UIKit driver that runs the T37 scenarios and writes a
  report. `build.py` links it against SwiftPM's archive and signs it ad hoc.
  It has no guest WebView.

The library packages two scripts. `host-adapter.js` is iOS-specific; `host.js`
is the unchanged shared T35 bundle. Both are read from the app bundle and
checked against digests compiled into the library. The app also packages the
vectors T36 retained, unchanged.

## Configuration

| Item | Value |
| --- | --- |
| Device | Dedicated `Moonpool C10 Retirement` simulator (iPhone18,1), booted by this task |
| OS | iOS 26.4.1 (23E254a), arm64 simulator |
| Engine | JavaScriptCore of that iOS release |
| Build | Xcode 26.4.1 (17E202), Swift 6.3.1, simulator SDK 26.4, target `arm64-apple-ios17.0-simulator`, Swift 6 language mode |

No download was needed. The twelve other simulators were never started.

## Results

Two collections (`first`, `repeat`) each ran ten runtimes in a fresh app
process. `verify_t37.py` passes 265 checks over both reports, the shared
vectors, the current source hashes, the recorded warnings and Android's
retained T36 report.

| Case | Result |
| --- | --- |
| I01 | The app's `host.js` equals `native-runtime/dist/host/host.js`. The adapter and vectors also match their sources. The library and the app build in the Swift 6 language mode with no warnings, and the app is signed. |
| I02 | The engine connects. The load check reports that Promise jobs settled within the call and that `isWellFormed` exists. |
| I03 | A second connection while the first is live is refused as `ALREADY_CONNECTED`. |
| I04 | Before the adapter, `console` is an object. `queueMicrotask`, timers, `TextEncoder`, `structuredClone`, `window`, `document` and `android` are undefined. |
| I05 | The load check reports `0.2`, the endpoint factory, microtask order 1, 2, 3 and one captured diagnostic. No endpoint or sink exists after loading. A's virtual machine was freed while B was still live, so they did not share one. |
| I06 | Guest text before configuration is refused, with zero receive evaluations and zero host text. |
| I07 | Generation `"0"` fails configuration with a `TypeError`. The runtime retires and later text is dropped. |
| I08 | All ten A vectors are queued. The nine host texts equal the Node VM outputs and Android's T36 outputs exactly, including non-ASCII, the unpaired surrogate input and the silent wrong-generation frame. |
| I09 | B answers with its own app id and grants. Its host name, with an astral character and an unpaired surrogate, returns exactly as Node VM encodes it. After A retires, B still answers id 3. |
| I10 | Runtimes retire on request, their work streams end, and the context and virtual machine of every runtime are released. A delivery after retirement is dropped. A runtime retired inside its first host-text callback evaluated nothing more: the nine deliveries queued behind it were dropped unevaluated. |
| I11 | Five cycles each accept request id 1 again, retire cleanly and release the runtime object. |
| I12 | Every callback ran on its own `org.moonpool.host.portal.<id>` queue, never on the main thread. Closing the engine retired a live runtime (`ENGINE_CLOSED`) and finished on that runtime's queue. A closed engine refuses new runtimes, and a new engine connects afterwards. |

The busy-retirement case holds the runtime's queue for 500 ms inside the first
callback, as T36 does. On Android the isolate had already produced the later
outputs, and they were dropped as messages. On iOS evaluation shares the
runtime's queue, so the later deliveries had not run yet and were dropped
before evaluation. Both deliver no text after retirement.

## Defects found and fixed

The Swift 6 compiler rejected the first sink, which captured a `JSValue` in a
closure that may run on another thread. The sink now converts the value to a
`String?` before taking the lock. The verifier compared the recorded
primitive names in order, but the report writer sorts keys; it now compares
them as a set. Device collection found no runtime defect.

An independent review found no defect in the runtime's ordering, locking or
release. It found these, all fixed or documented before the retained runs:

- The verifier accepted a copy of the first report as the repeat run. It now
  requires each report's run name. Android's `verify_t36.py` has the same gap.
- `readState` could answer a configured state after `retire()` returned. It
  now runs under the retirement fence, like listener callbacks.
- A delivery that lost the race with retirement reported `QUEUED`. It now
  reports `DROPPED_RETIRED`.
- Release evidence was trivially true for a runtime that never created a
  context. It is now absent in that case. A failure name could be stale, and
  reading an exception's `name` could leave a new pending exception.
- Queue labels restarted at 1 for each engine, so a label did not name one
  runtime. Runtime ids are now unique in the process.
- An engine dropped without `close()` kept the process slot forever. It now
  gives the slot up when freed.
- The build's warning count missed SwiftPM's own warnings. The package
  declared tools 6.0 but uses `weak let`, which needs 6.2. `pnpm run check`
  failed on the Node test's formatting.
- I05's private virtual machine had no evidence, and one I02 check compared a
  constant. The Node test now also covers the adapter's half of the
  missing-feature refusal.

Two findings are documented rather than changed. A listener callback that
closes the engine, retires another runtime or waits for its own runtime's
work can stall or deadlock, as on Android. Swift strings cannot hold an
unpaired surrogate, so T41 must refuse ill-formed guest text before it
becomes a Swift string (SPEC §4.8).

## Not established

- The refusals for a tampered packaged script and for a runtime missing a
  required language feature. Both are implemented, but neither can be
  produced without a separate build or another iOS version.
- A script that never returns. JavaScriptCore has no public termination API,
  so a runaway host script would hold its runtime's queue. Only the library's own
  scripts run there.
- When `retire()` comes from another thread during an evaluation, that
  evaluation finishes first and its host text is dropped. The scenarios do
  not produce this timing; the busy case retires from inside a callback.
  T43 must check the native phase before any provider call (SPEC §5.2, ADR
  0036).
- Guest transport and sender checks (T41), loader and scheme handler (T39),
  providers (T43) and navigation containment ([T45](ios-navigation-verification.md)).
- Physical devices and other iOS versions (T60). Limits and memory pressure came
  with [T55](ios-capacity-verification.md).

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
pnpm run test:native-bundle
python3 native/ios/build.py
python3 native/ios/verify_t37.py
```

`run_t37.py --run first` and `--run repeat` collect new reports. They need an
ownership record in the ignored `native/ios/local-results/` naming a simulator
this task booted. Verifying the retained reports needs no simulator.
