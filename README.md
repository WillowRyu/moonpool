# Moonpool

An MIT runtime for isolated web mini apps behind an asynchronous, permissioned
bridge. Moonpool targets embedding inside native apps; its current implementation
proves the protocol in a browser reference host.

**Status:** the browser v0.1 milestone is complete (2026-10-26). See the
[completion and conformance record](docs/v0.1-conformance.md) for requirements,
evidence and scope. Protocol 0.1 remains draft/unstable. The deliverable is the
source workspace; its packages are private and export TypeScript source.

## What it does

A moonpool is a controlled opening in a ship's hull. Here, that opening is a
small bridge through which an isolated mini app can request host capabilities.

- Each mini app has a stable, distinct origin. One host page can contain Portals
  with different origins.
- JSON-RPC 2.0 carries every request/response. The host checks initialization,
  granted scope and input before invoking a capability.
- All capability calls return Promises. The kernel owns protocol logic; the
  embedder supplies asynchronous profile/storage implementations and UI lifetime.
- The reference browser host uses one trusted served wrapper per Portal, each
  with its own enforcing CSP and bound connection. Host-held app data survives
  Portal recreation while the memory provider remains alive.

## Run the browser example

Use the tested Node 22.19.0 / pnpm 11.1.3 environment and run from the workspace root:

```sh
pnpm install
pnpm run dev
```

Open [http://localhost:5173](http://localhost:5173). The command starts the host
and two fixed mini-app origins on ports 5174 and 5175. Occupied ports fail instead
of drifting. Host buttons select profile-only/storage-enabled grants and open
the second app concurrently. The sample reads a public profile and offers
storage set/get/delete and Portal dismissal. Host reload clears memory storage.

The separate [browser checks](http://localhost:5173/containment-check.html) drive
actual components through the same SDK and demonstrate failure/positive controls.
CSP response headers and the trusted wrapper are required parts of this setup.
Use the served example rather than opening HTML through `file://`.

## Client API

Inside an embedded reference mini app, the immediate parent is its trusted
host wrapper. The host origin is pinned by configuration:

```ts
import { createClient } from '@moonpool/client';
import { createIframeTransport } from '@moonpool/transport-iframe';

const client = createClient({
  transport: createIframeTransport({
    peerWindow: window.parent,
    peerOrigin: 'http://localhost:5173',
  }),
});

await client.initialize();
const profile = await client.call('profile.get');
```

These imports are workspace APIs. Generic call results are unknown; the example
checks the fields it renders. The host connection handle sends `portal.lifecycle`
(`resumed`/`paused`) through `notifyLifecycle`, and `portal.environmentChanged`
(`locale`/`colorScheme`) through `notifyEnvironmentChanged`. The embedder owns
timing. `client.onNotification` registers a subscriber and returns its unsubscribe
function.

## Architecture

The normative contract is [SPEC.md](SPEC.md). Protocol, client and host are pure
TypeScript packages with no third-party runtime dependencies. Their only shared
package dependency is `@moonpool/protocol`. Browser APIs live in the iframe adapter
and embedding example; the kernel typecheck omits the DOM library.

The complete transport boundary has three methods:

```ts
interface Transport {
  send(message: JsonValue): void;
  onMessage(handler: (message: JsonValue) => void): () => void;
  close(): void;
}
```

| Owner | Responsibility |
| --- | --- |
| Outer host | Trusted app/origin/grant registry, Portal lifetime, retained providers and app-partitioned storage |
| Per-Portal trusted wrapper | Narrow CSP, local host kernel/configuration/sender, provider facades and transport |
| Mini app | Client and application UI on its distinct origin |

The kernel supplies storage ownership from the manifest id. A caller selects a
key, never another app's partition. Different apps are separated; instances of
the same app share data and keep separate connections. Cross-realm host data
uses validated JSON snapshots, while guest requests retain staged validation.

## Browser v0.1 completion

- [x] Transport interface and iframe adapter
- [x] Client request encoding, correlation, timeouts and error mapping
- [x] Host dispatcher, manifest parsing and scope enforcement
- [x] Version negotiation and repeat handshake
- [x] `portal.*`, `profile.get` and `storage.*`
- [x] Runnable mock host and hello mini app
- [x] Meaningful client coverage for all 14 error codes and current producer tests

[Requirement-to-evidence map](docs/v0.1-conformance.md) ·
[error-code matrix](docs/error-code-matrix.md) ·
[final browser/security verification](docs/browser-integration-verification.md) ·
[implementation plan](docs/implementation-plan.md) ·
[Korean learning guide](study/index.html)

## Android and iOS follow-up

The [native implementation plan](docs/native-implementation-plan.md) breaks the
next phase into T22–T65, with both Android and iOS required. T27 selected a
framework-neutral Swift/Kotlin SDK model with private host JavaScript runtimes.
The actual consumer app/framework remains a later integration decision.

The plan separates reference-app PoCs, actual-host/device verification and an
evidence-based deployment decision. These are planned milestones, not shipped
native support. Thirty-two of the 44 follow-up tasks are complete. T28–T34 settled the
contract and the shared code, and T35 builds the two bundles that both platforms package. The
libraries for Android (Kotlin) and iOS (Swift) of T36–T55 pass their suites in reference apps, on
an emulator and in a simulator:

| What the libraries do | Android | iOS |
| --- | --- | --- |
| Run the shared kernel in a private runtime, with identical output | [guide](native/android/README.md) · [evidence](docs/android-host-runtime-verification.md) | [guide](native/ios/README.md) · [evidence](docs/ios-host-runtime-verification.md) |
| Load a mini app's package in a store of its own | [guide](native/android/README.md#t38-local-loader-part-1) · [files](docs/android-loader-verification.md), [store](docs/android-store-gate-verification.md), [images](docs/android-image-routes-verification.md) | [guide](native/ios/README.md#t39-local-loader-part-1) · [files](docs/ios-loader-verification.md), [store](docs/ios-store-gate-verification.md), [images](docs/ios-image-routes-verification.md) |
| Connect its page with that kernel | [guide](native/android/README.md#t40-guest-bridge) · [evidence](docs/android-guest-bridge-verification.md) | [guide](native/ios/README.md#t41-guest-bridge) · [evidence](docs/ios-guest-bridge-verification.md) |
| Give it the host app's profile and storage | [guide](native/android/README.md#t42-providers) · [evidence](docs/android-provider-verification.md) | [guide](native/ios/README.md#t43-providers) · [evidence](docs/ios-provider-verification.md) |
| Send its requests from a native session of its own, which keeps its cookies | [guide](native/android/README.md#t42-services) · [evidence](docs/android-service-verification.md) | [guide](native/ios/README.md#t43-services) · [evidence](docs/ios-service-verification.md) |
| End a mini app that tries to leave its package, and let one ask to be closed | [guide](native/android/README.md#t44-navigation-and-closing) · [evidence](docs/android-navigation-verification.md) | [guide](native/ios/README.md#t45-navigation-and-closing) · [evidence](docs/ios-navigation-verification.md) |
| Outlive the process of a page, and on Android that of the kernels | [guide](native/android/README.md#t46-lost-processes-and-hidden-portals) · [evidence](docs/android-process-loss-verification.md) | [guide](native/ios/README.md#t47-lost-processes-and-hidden-portals) · [evidence](docs/ios-process-loss-verification.md) |
| Keep what was stored, keep accounts apart, and erase | [guide](native/android/README.md#t49-storage-and-accounts) · [evidence](docs/android-storage-verification.md) | [guide](native/ios/README.md#t50-storage-and-accounts) · [evidence](docs/ios-storage-verification.md) |
| Hold against a hostile mini app | [guide](native/android/README.md#t51-a-hostile-mini-app) · [evidence](docs/android-security-verification.md) | [guide](native/ios/README.md#t52-a-hostile-mini-app) · [evidence](docs/ios-security-verification.md) |
| Limit open Portals, texts and calls | [guide](native/android/README.md#t54-open-portals) · [evidence](docs/android-capacity-verification.md) | [guide](native/ios/README.md#t55-open-portals) · [evidence](docs/ios-capacity-verification.md) |

An [example host app for Android](examples/android-host/README.md) puts them together for one mini app. No real host app uses them yet (T56–T58), and
no real device has run them (T59, T60).

The research before that: T22's [target/toolchain inventory](docs/native-target-matrix.md)
is complete. T23's [Android probe](docs/android-origin-probe-verification.md)
records an actual emulator run and a custom-origin isolation failure. T24's
[iOS probe](docs/ios-origin-probe-verification.md) records distinct custom origins,
DOM/storage isolation and storage persistence on the tested simulator, with
explicit cookie limitations. T25's [Android message probe](docs/android-message-probe-verification.md)
adds real origin/frame/instance metadata and port handoff, with explicit document
replacement/delegation gaps. T26's [iOS reply/world probe](docs/ios-message-probe-verification.md)
compares captured native reply closures with global/old-frame execution across
document replacement. A [pinned-source comparison](docs/native-document-lifetime-comparison.md)
covers Portals/Capacitor, Tauri and React Native WebView separately from device
evidence.

T27's [runtime/ownership decision](docs/adr/0025-own-native-kernels-in-private-runtimes.md)
keeps the host kernel in private iOS JavaScriptCore / Android JavaScriptSandbox
runtimes. [Paired probes](docs/trusted-runtime-verification.md) execute the same
kernel across 12 owners / 180 checks. Native, RN and Flutter apps can build on
the native facade, but framework bindings and production SDK integration are
not implemented or verified by this experiment.

The maintainer selected [explicit document generations](docs/adr/0024-bind-rpc-work-to-document-generations.md)
as the shared lifetime direction. The versioned bootstrap/wire/retirement contract
T30 defines the separate native `0.2` document binding while preserving the
browser `0.1` contract. T31 records endpoint-local pending-call rules and the
native session-reset fence. T32–T34 implement the shared kernel binding and
text boundary; T35 produces local host/client bundles, and T36/T37 drop a
wrong-generation frame in both engines. The stale-response regression remains
until actual-host integration.
See the [Korean roadmap](study/27-native-roadmap.html).

## Verification

```sh
pnpm test
pnpm run test:probes
pnpm run typecheck
pnpm run lint
pnpm run build
pnpm run check
```

T20 passed 1131 tests across 39 files, both typecheck targets plus the research
lab typecheck, Biome and both example builds. Native browser observations cover
the recorded Chrome 156 configuration, including final built-preview checks.
The conformance record links each requirement to source/tests/browser evidence.

The cleanup checkpoint passes 1134 TypeScript tests plus the Python loopback
tests. `check` runs tests, typechecks, Biome and both builds in order. Probe
tests use standard-library unittest (python3 required), temporary files and free
loopback ports; they do not install an app or start a simulator. See the
[code-quality workflow](docs/code-quality-workflow.md) for review/refactoring rules.

## Scope and retained limits

Browser HTTP origins follow the development profile in SPEC §8.1.1.
[SPEC §8](SPEC.md#8-origin-and-isolation) defines locally intercepted HTTPS
origins on Android and `moonpool://<mini-app-id>/` on iOS. Native cores,
production HTTPS hosting, and support for other browser configurations
have separate verification requirements.

[SPEC §11](SPEC.md#11-open-questions) retains document epochs, peer disconnect,
consent, throttling and other open questions. Multiple-origin Portal composition
works; inter-Portal messaging/broadcast is still unspecified. Four error codes
have receiver coverage without current emitters, as the error matrix records.
The memory provider is development storage, and frame removal is not a GC or
performance guarantee. Distribution, signing and live updates remain out of scope.

## Contributing

Start with SPEC.md, [CLAUDE.md](CLAUDE.md) and the conformance record. Record
non-obvious decisions in docs/adr/, write tests before implementation, and
preserve the pure kernel/platform boundary. Protocol feedback should identify
an existing requirement, observation or explicitly unresolved question.

## License

MIT, except the [Public Suffix List](native/shared/README.md), which is under MPL-2.0.
