# iOS reference host runtime

T37 boots the shared T35 host bundle in the Portal's private iOS runtime, the
counterpart of the [Android reference runtime](../android/README.md). This is
reference PoC code for the M2 milestone, not a published SDK. The
`MoonpoolHostRuntime` Swift package gives each Portal runtime its own
`JSVirtualMachine`, `JSContext` and serial dispatch queue (ADR 0025). The
reference app drives the T37 scenarios and writes a report for the verifier.

No guest WebView, loader, transport or capability provider exists yet. T39
adds the loader, T41 the authenticated guest transport and T43 the providers.

## T37 criteria

The criteria below were written before the implementation. They follow the
Android criteria A01–A12; differences come from JavaScriptCore and Swift. The
verifier checks the retained reports against them and against the vectors
shared with T36.

| Case | Required evidence |
| --- | --- |
| I01 | The app packages the exact `native-runtime/dist/host/host.js` built by `pnpm run build:native`. The library reads its scripts only from the app's own signed bundle and refuses a script whose SHA-256 differs from the compiled digest. The library and the app build in the Swift 6 language mode with no warnings. |
| I02 | JavaScriptCore ships with iOS, so there is no engine feature negotiation. The load check requires what the adapter relies on: Promise jobs that finish before the evaluating call returns, and `String.prototype.isWellFormed`. A runtime without them fails closed with no fallback realm. |
| I03 | One live engine per process. A second connection while one is live is refused. |
| I04 | Before the adapter installs anything, the context's own globals are recorded under the same names as A04. |
| I05 | The adapter and host bundle evaluate in the runtime's private context, on its own virtual machine. The load check reports protocol `0.2`, the endpoint factory, the well-formed text check, microtask order and one captured host-only diagnostic, all settled when the call returns. No endpoint exists after loading. |
| I06 | Before configuration, native delivery of guest text is refused without evaluating anything, and no host text leaves the runtime. |
| I07 | Configuration with an invalid document generation fails and retires the runtime. Later deliveries are dropped. |
| I08 | For the same input text, the configured runtime emits exactly the vector outputs that Node VM produces from the same adapter and bundle, in order. A wrong-generation frame emits nothing. |
| I09 | Two live runtimes keep separate app ids and outputs. Retiring A leaves B able to answer. B's host name carries an astral character and an unpaired surrogate into the runtime and back out. |
| I10 | Retirement is terminal: deliveries are dropped, the runtime's work stream ends, and its context and virtual machine are released. A runtime retired from inside a host-text callback delivers no later text, and the deliveries still queued behind it are dropped without evaluation. |
| I11 | Five sequential create, configure, handshake and retire cycles each start from fresh state, so request id 1 is accepted every time. Each retired runtime object is released. |
| I12 | Every listener callback runs on its own runtime's serial queue, never the main thread. Closing the engine retires live runtimes before the engine gives up its process slot, then refuses new runtimes, and a new engine can connect afterwards. |

Limits: these are reference-app observations on one simulator configuration.
They do not establish guest transport security (T41), native providers (T43),
navigation containment (T45), resource limits (T53) or physical-device
behavior. JavaScriptCore has no public way to stop a running script, so a
script that never returns is outside this task. The refusals for a tampered
packaged script and for a runtime missing a required language feature are
implemented but not exercised on the simulator: neither can be produced
without a separate build or another iOS version. A Node test covers the
adapter's half of the second one.

## Threads, ordering and text

Each `PortalHostRuntime` is a Swift actor whose executor is its own
`DispatchSerialQueue`. The compiler therefore rejects any use of the
`JSContext` outside that queue. Public entry points are synchronous and
`nonisolated`: they check the phase and append work to one `AsyncStream`,
which the actor consumes in order. A separate `Task` per message would not keep
guest messages in order.

JavaScriptCore runs Promise jobs before an evaluating call returns. Host text
therefore reaches the native side during the call that caused it. The runtime
collects it and then hands it to the listener, one text at a time, after the
call returns. No listener code runs inside JavaScript.

Listener callbacks run under the runtime's fence, so `retire()` and the
engine's `close()` wait for a callback already running. A callback may retire
its own runtime. It must not retire another runtime, close the engine or wait
for its own runtime's work, or the runtimes involved stall or deadlock.

Guest text enters as a function argument, never as source code, so no escaping
or string building is involved. Swift strings cannot hold an unpaired
surrogate, and Kotlin strings can. The adapter therefore passes a host text to
Swift only if `isWellFormed()` accepts it. Otherwise it retires the runtime.
Host text is JSON, which escapes unpaired surrogates, so this does not happen
with the shared kernel.

## Differences from Android

- JavaScriptCore is part of iOS, so there is no engine feature negotiation and
  no `UNSUPPORTED` or `MISSING_FEATURE` refusal. The load check covers the
  language features instead.
- Swift cannot catch a trap, so there is no `LISTENER_FAILED` cause. A failing
  callback ends the process instead of retiring its runtime.
- Evaluation is synchronous on the runtime's queue. `lateTextsDropped` counts
  host text that arrives after retirement began. There is no late-completion
  count, and releasing a context cannot fail, so there is no close-failure
  count.
- `connect()` is synchronous and hashes both scripts on the calling thread.
- Runtime ids are unique in the process rather than per engine, so a queue
  label names exactly one runtime.
- Swift strings cannot hold an unpaired surrogate, in either direction. T41
  must check guest text before it becomes a Swift string and refuse ill-formed
  text, because SPEC §4.8 forbids replacement decoding. A text frame in strict
  UTF-8 cannot carry one, and the reference client escapes it.

## Build, collect and verify

Run from the workspace root with Node 22.19.0 and pnpm 11.1.3. The build uses
the selected Xcode toolchain and needs no downloads.

```sh
python3 native/ios/build.py
node --test native/ios/host-adapter.test.mjs
python3 native/ios/run_t37.py --run first --install
python3 native/ios/run_t37.py --run repeat
python3 native/ios/verify_t37.py
```

`build.py` rebuilds the native bundles and copies `host.js` into the package.
It generates the compiled script digests and builds the package for the iOS
simulator with SwiftPM. It then links the reference app against that library,
signs the app ad hoc and records the hashes of everything it packages. The
package needs that generated code, so run `build.py` before building it any
other way. `run_t37.py` needs an ignored `local-results/ios-ownership.json`
that names the simulator this task booted; it refuses any other device.
Verifying the retained `results/ios-*.json` needs no simulator.
