# 35. Run the Android host runtime through a hash-checked adapter

Date: 2026-12-16
Status: Accepted by the maintainer on 2026-12-16 for the T36 reference
library. The maintainer also chose the `native/android/` location and Kotlin.
The bridge choices below are internal to the Android library and change no
SPEC rule.

## Context

ADR 0025 places each Portal's host kernel in its own JavaScriptSandbox isolate,
with one sandbox connection per app. T35 produced the shared host bundle and
its native entry, but left two Android questions open. The kernel calls
`queueMicrotask`, which a bare isolate may not have. And JavaScriptSandbox
offers no direct function call from JavaScript back into Kotlin, so host text
needs a defined way out of the isolate. T27's polling scheduler was a probe
only and is not adopted.

JavaScriptEngine 1.1.0 added named message channels
(`JS_FEATURE_MESSAGE_PORTS`). The documentation promises ordered, reliable
delivery after the JavaScript side has its port. It does not say whether a
pending Promise evaluation lets later evaluations run.

## Decision

The `host-runtime` library evaluates exactly two packaged scripts in each
isolate: a small Android adapter, then the shared host bundle. Both must match
SHA-256 values compiled into the library, or the engine refuses to connect.

- **Outbound:** Kotlin creates one named message channel per runtime before
  configuration. The adapter posts each host text as a JSON string value,
  because port strings must be valid Unicode.
- **Inbound:** Kotlin evaluates `receive` with a string literal that escapes
  what UTF-8 or a literal cannot hold, so code units survive exactly. Until T54
  both directions were ASCII only, and a Korean letter took six characters.
- **Microtasks:** the adapter always installs its own `queueMicrotask` using
  Promise jobs. Thrown errors only increment a host-only counter. Messages are
  not kept, because a provider error may contain private data.
- **Authority:** no host endpoint exists until `configure` succeeds, and
  native code refuses guest text before then without evaluating anything.
  A failed load or configuration retires the runtime.
- **Ownership:** one engine per process and one serial executor per runtime.
  Every listener callback runs on that executor. Retirement is terminal and
  waits for a callback already running, so no other callback starts after
  `retire()` returns. Closing the engine retires its runtimes first and
  closes the sandbox after the last one.

`JS_FEATURE_PROMISE_RETURN` and `JS_FEATURE_MESSAGE_PORTS` are required. A
device without them is refused; there is no polling or guest-realm fallback.

## Consequences

The kernel stays unchanged, and the same vectors run in Node VM and on the
device, so a difference points at the adapter or engine. The Node test covers
the adapter's states before any device run.

The minimum WebView must support message ports. That limit is recorded at
T36 and decided with the product minimums at T59/T60. T40 replaces the
vector-driven guest text with the authenticated WebView transport. T42 adds
providers, which will need their own channel from the isolate to Kotlin.
Sandbox-process loss (T46) and resource limits (T53) stay open.

Native retirement fences the runtime's own executor at once, but an
evaluation already submitted to the isolate can still run until the isolate
closes. Today that can only produce host text, which is dropped. Before T42
adds providers, each provider call must check the native runtime phase, so a
retired generation starts no queued work (SPEC §5.2).
