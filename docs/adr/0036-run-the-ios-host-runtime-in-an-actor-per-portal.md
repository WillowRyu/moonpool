# 36. Run the iOS host runtime in an actor per Portal

Date: 2026-12-16
Status: Accepted by the maintainer on 2026-12-16 for the T37 reference
library. The maintainer also chose a Swift package in `native/ios/`, an actor
per runtime on its own serial queue, and the dedicated `Moonpool C10
Retirement` simulator. The choices below are internal to the iOS library and
change no SPEC rule.

## Context

ADR 0025 gives each iOS Portal runtime its own JavaScriptCore virtual machine,
context and serial queue. ADR 0035 settled the Android side: a hash-checked
adapter, an outbound message port and a fence for retirement. T37 needs the
matching iOS runtime with explicit actor and thread handling.

JavaScriptCore differs from JavaScriptSandbox in four ways that matter here.
Calls are synchronous and run on the calling thread. Native code can hand
JavaScript a Swift block as a function. The engine runs Promise jobs before
the outermost call returns. There is no public way to stop a running script.
Swift strings also cannot hold an unpaired surrogate, while Kotlin strings can.

## Decision

`native/ios/` is a Swift package with one static library target,
`MoonpoolHostRuntime`, built in the Swift 6 language mode. A reference app is
compiled and linked against SwiftPM's archive by `build.py`, without an Xcode
project.

- **Ownership:** `PortalHostRuntime` is an actor whose executor is its own
  `DispatchSerialQueue`, so the compiler confines the `JSContext` to that
  queue. Each runtime has its own `JSVirtualMachine`. One engine is live per
  process; it holds the verified scripts and the runtime registry.
- **Ordering:** public entry points are synchronous and `nonisolated`. They
  check the phase and append to one `AsyncStream` that the actor consumes in
  order. A `Task` per message would not keep messages in order.
- **Scripts:** the library reads `host-adapter.js` and the shared `host.js`
  only from its resource bundle inside the app bundle. Both must match
  digests that `build.py` generates into the library. SwiftPM's
  `Bundle.module` is not used, because it falls back to an absolute path on
  the build machine.
- **Inbound:** guest text is a function argument to the adapter's `receive`,
  never part of evaluated source, so no escaping is involved.
- **Outbound:** `configure` hands the adapter a Swift block as its sink. Only
  the adapter's closure holds it; no global exposes it. Host text is collected
  during the JavaScript call and given to the listener after the call returns,
  one text at a time, so no listener code runs inside JavaScript. The adapter
  sends only well-formed text and otherwise retires the runtime.
- **Authority and retirement:** as on Android, no endpoint exists before
  configuration and native code refuses guest text until then. Retirement is
  terminal, waits for a running callback through a recursive fence, drops the
  queued work and releases the context and virtual machine. Runtime ids are
  unique in the process, so a queue label names exactly one runtime.

The load check requires Promise jobs to finish within the call and
`String.prototype.isWellFormed`. A runtime without them is refused; there is
no polling or guest-realm fallback.

## Consequences

The kernel and vectors are shared with Android, and both platforms emit
identical host text for the same input. The adapters differ only in how text
leaves the runtime.

Evaluation is synchronous on the runtime queue. When a runtime retires inside
a callback, the deliveries queued behind it are dropped before evaluation.
When `retire()` comes from another thread during an evaluation, that
evaluation finishes first and the fence drops its host text. As with ADR 0035,
T43 providers must check the native phase before starting work (SPEC §5.2).

Swift cannot catch a trap, so unlike Android a failing listener callback
ends the process instead of retiring its runtime. A callback holds its
runtime's fence; one that closes the engine, retires another runtime or waits
for its own runtime's work can stall or deadlock, as on Android. Swift strings
also cannot hold an unpaired surrogate in the inbound direction. T41 must
refuse ill-formed guest text before it becomes a Swift string, because SPEC
§4.8 forbids replacement decoding.

A script that never returns cannot be stopped, because JavaScriptCore has no
public termination API. Resource limits stay with T53. The actor's executor
needs iOS 17, the deployment target of the earlier probes; product minimums
are decided at T59/T60. The package builds only after `build.py` has generated
the digests. The private contexts keep JavaScriptCore's default of not being
inspectable.
