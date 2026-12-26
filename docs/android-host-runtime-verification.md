# T36 — Android host runtime verification

Date: 2026-12-16 (Asia/Seoul)
Status: T36 criteria pass in two collections on one emulator configuration.
T40 changed this runtime so that it serves one guest document after another, T42
connected providers, and both collected the reports again
([T40 evidence](android-guest-bridge-verification.md),
[T42 evidence](android-service-verification.md#results)).
The numbers and cases below are those of T36.
Design: [ADR 0035](adr/0035-run-the-android-host-runtime-through-a-hash-checked-adapter.md).
Code: [native/android](../native/android/README.md).

## What was built

The maintainer chose a new `native/android/` Gradle project in Kotlin on
2026-12-16. It has two modules:

- `host-runtime`: the reference library. `MoonpoolHostEngine` owns the app's
  single JavaScriptSandbox connection. `PortalHostRuntime` owns one isolate,
  one serial executor and one outbound message channel per Portal.
- `reference-app`: a driver activity that runs the T36 scenarios and writes a
  report. It has no guest WebView and no `INTERNET` permission.

The library packages two scripts. `host-adapter.js` is Android-specific;
`host.js` is the unchanged shared T35 bundle. Both are checked against SHA-256
values compiled into the library before the engine connects.

## Configuration

| Item | Value |
| --- | --- |
| Device | Dedicated `Moonpool_C10_Retirement_API37` AVD, headless, snapshot not saved |
| OS | Android 17, API 37, `sdk_gphone16k_arm64`, arm64-v8a |
| WebView | 145.0.7632.218 |
| Engine | JavaScriptEngine 1.1.1 |
| Build | Gradle 9.6.1, AGP 9.3.1 built-in Kotlin 2.2.10, JBR 21.0.10, compile/target SDK 36, min SDK 31 |

The Kotlin compiler was resolved from the official repositories once, with the
maintainer's approval. Later builds ran offline.

## Results

Two collections (`first`, `repeat`) each ran ten runtimes in a fresh app
process. `verify_t36.py` passes 246 checks over both reports, the shared
vectors, the current source hashes and the recorded lint counts.

| Case | Result |
| --- | --- |
| A01 | The APK's `host.js` equals `native-runtime/dist/host/host.js`. The adapter and vectors also match their sources. Debug build passes; lint reports no errors (two and four version or backup warnings). |
| A02 | Supported. All nine known features report true, including the two required ones. |
| A03 | A second connection while the first is live is refused as `ALREADY_CONNECTED`. |
| A04 | Before the adapter: `console` and `android` are objects. `queueMicrotask`, timers, `TextEncoder`, `structuredClone`, `window` and `document` are undefined. |
| A05 | The load check reports `0.2`, the endpoint factory and named ports. Microtask order is 1, 2, 3 with one captured diagnostic. No endpoint or port exists after loading. |
| A06 | Guest text before configuration is refused, with zero receive evaluations and zero host text. |
| A07 | Generation `"0"` fails configuration with `EvaluationFailedException`. The runtime retires and later text is dropped. |
| A08 | All ten A vectors are queued. The nine host texts equal the Node VM outputs exactly, including non-ASCII, the unpaired surrogate input and the silent wrong-generation frame. |
| A09 | B answers with its own app id and grants. Its host name, with an astral character and an unpaired surrogate, returns exactly as Node VM encodes it. After A retires, B still answers id 3. |
| A10 | Runtimes retire on request, executors terminate and closing raises nothing. A closed isolate refuses evaluation with `IllegalStateException`. A delivery after retirement is dropped. A runtime retired inside its first host-text callback delivered no later text; all eight later outputs arrived as port messages and were dropped. |
| A11 | Five cycles each accept request id 1 again and retire cleanly. |
| A12 | Every callback ran on its own `MoonpoolPortalHost-<id>` thread. Closing the engine retired a live runtime (`ENGINE_CLOSED`) and closed the sandbox on that runtime's thread after it closed. A closed engine refuses new runtimes, and a new engine connects afterwards. |

Posting to a closed message port does not throw in JavaScriptEngine 1.1.1.
The absence of host text after retirement is therefore the port evidence.

The busy-retirement case holds the runtime's executor for 500 ms before
retiring, so the later outputs are queued first. Without the hold, a trial
run on the same build found no port message in that window, so the drop path
went unexercised. The hold makes the case repeatable.

## Defects found and fixed

Device collection found three defects:

- `readState` lost its callback after retirement. The executor had stopped,
  so the task was silently dropped and the driver waited 20 seconds. The
  library now answers `null` on the caller's thread in that case. A thread dump
  from the owned emulator located the wait.
- The run driver tried to parse the error text that `cat` prints before the
  report exists. It now waits for valid JSON, as the T27 driver did.
- The driver recorded a failed configuration as configured, because a future
  completed with an exception also counts as done. It now records only a
  normal completion.

An independent review then found these, all fixed before the retained runs:

- A binder failure while creating the message channel could leave a runtime
  in `CONFIGURING` forever. Any runtime exception there now retires it.
- A throwing listener could crash the process, or skip the executor shutdown
  during retirement. Listener failures now retire the runtime and are counted,
  and retirement always releases the runtime.
- The adapter's `queueMicrotask` adopted a returned thenable. It now ignores
  the result, as the standard does; a Node test covers this.
- A host-text callback could start after `retire()` returned. A fence now
  makes retirement wait for a running callback.
- Closing the engine closed the sandbox before its runtimes closed their
  isolates, and an unexpected connect failure kept the engine reservation.
- Kotlin now checks the load check's protocol and endpoint itself.
- The first vectors could not detect inbound corruption, because no output
  echoed non-ASCII input. B's host name now crosses both directions. The
  report escapes non-ASCII code units, so writing it cannot replace them.

## Not established

- The refusals for a tampered packaged script and for a missing required
  feature. Both are implemented, but this device cannot produce them without
  a separate build or another WebView.
- Native retirement does not interrupt an evaluation already submitted to the
  isolate. Host text that it still produces is dropped, and since
  [T42](android-provider-verification.md) a provider call is compared with the
  phase and the document again before it starts anything (SPEC §5.2, ADR 0035).

- Guest transport and sender checks (T40), loader and origins (T38),
  [providers](android-provider-verification.md) (T42) and navigation containment
  ([T44](android-navigation-verification.md)).
- Sandbox-process loss and isolate termination callbacks ([T46](android-process-loss-verification.md)). Intentional
  crash controls were not run.
- Timing, memory and pool limits (T53), and devices other than this emulator.
- Whether iOS JavaScriptCore needs the same adapter. T37 measures that.

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
pnpm run test:native-bundle
python3 native/android/build.py
python3 native/android/verify_t36.py
```

`build.py` builds offline unless given `--online`. `run_t36.py --run first
--install` and `--run repeat` collect new reports. They need an ownership
record in the ignored `native/android/local-results/` naming an emulator this
task booted. Verifying the retained reports needs no device.
