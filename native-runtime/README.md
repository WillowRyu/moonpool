# T35 native runtime entry

Run `pnpm run build:native` to generate separate ES2022 host and client bundles
in `dist/host/host.js` and `dist/client/client.js`. Each bundle exports
`NATIVE_PROTOCOL_VERSION` and its endpoint factory through the corresponding
`MoonpoolNativeHost` or `MoonpoolNativeClient` global. Generated bundles are
local build outputs and have no source maps. The TypeScript entry files define
the native-facing inputs and outputs. `pnpm run test:native-bundle` builds both
artifacts and checks their bound handshake and typed provider path in separate
Node VM realms.
[Host entry](../packages/host/src/native-entry.ts),
[Client entry](../packages/client/src/native-entry.ts)

## Ownership and calls

Install the host bundle only in the Portal's private trusted runtime. Supply
host-selected `HostConfig` and a `NativeTextBinding` for the admitted document.
The native adapter owns the binding and verifies the actual sender, document
and receiving role before invoking `receiveVerifiedText`. `isActive` rechecks
that captured binding. `sendText` submits text through the matching verified
endpoint. A terminal local observation closes only that endpoint.

The guest receives the `client` facade from its client entry. The native
adapter retains `receiveVerifiedText` as a separate ingress. Only verified
host request ingress can return a fixed parse error. Duplicate members and
malformed guest ingress are discarded at their respective boundaries.

## Configuration and capability providers

`parseNativeHostConfig` reads the JSON text of one Portal's configuration and runs
the shared manifest parser over the whole manifest in it (SPEC §7). It throws that
parser's `ManifestError`. Call it before a guest loads.

`createNativeProviders` makes the kernel's `profile`, `storage` and `nativeService`
providers for a host whose implementations are native code. It takes the names of
the providers that the host has and one function that carries a call into native
code. A call is a method name and strings, and its answer is a string or two:

| Method | Arguments | Answer |
| --- | --- | --- |
| `profile.get` | none | JSON text of the profile |
| `storage.get` | key | JSON text of the value, or `null` if there is none |
| `storage.set` | key, JSON text of the value | an empty string, or `storageFull` if there is no room for it |
| `storage.delete` | key | the same |
| `http.*`, `cookies.*` | JSON text of the checked parameters, and behind it the `body` if there is one | JSON text of the outcome, as below |

The body of a request or a response can be long, and as a part of JSON text it would
have to be written and read once more. So it stays beside that text. The answer to an
`http.request` is then `{ text, bodyText }`, where the result in `text` has no body. One
string with everything in it is a valid answer too.

The kernel has checked the grant and the parameters before a call leaves. A call
names no app: the native side takes the app id from its trusted registration (§9.1)
and compares the calling document again (§5.2). An answer that is not one JSON
value, or not a profile, fails the call.
[Android use](../native/android/README.md#t42-providers)

## Limits

[SPEC §4.8.1](../SPEC.md#481-limits) limits texts and calls
([ADR 0061](../docs/adr/0061-limit-what-a-mini-app-can-send-and-leave-waiting.md)).
The bundles do the part that needs to read a text:

- The client refuses a request that is too large, or one too many, before it
  calls `sendText`. It counts a request until its response arrives.
- The host bundle drops a guest text that is too long or has an object with too
  many members. It answers nothing and builds no value from it.
- A response that would be too long becomes the fixed error of its method.

The native host does the rest, because only it sees texts before they reach the
bundle and answers after they have left it. It compares the length of a guest
text before it copies or queues it, counts what it holds for each Portal, and
runs few calls at a time. When `receiveVerifiedText` returns, the bundle has
either asked for the one provider call of that text, or sent every answer that
it has for it without one. So a host that gives it one text at a time knows
which call and which answer belong to it.

## Native provider contract

The private host supplies `HostCapabilities.nativeService`. The kernel checks
the initialized document, grant and method parameters before calling
`invoke(appId, method, params)` with the host-selected app id. The native
provider must prepare the exact HTTPS target, verify the trusted service
registration, and apply the request policy before platform I/O.

Return a public JSON `result` or a fixed outcome tag (`invalidParams`, `denied`,
`unavailable`, `network`, `sessionReset`, `storageFull`). As text, a result is
`{"kind":"result","result":{…}}`, and every other outcome is its tag alone, such as
`{"kind":"denied"}`. The kernel maps tags to SPEC §6.5 errors, projects the allowed
HTTP result fields, and validates the public cookie identity. The native provider
selects script-visible cookies and keeps all protected values and native
diagnostics in its own authority.
[Native profile and errors](../SPEC.md#65-native-service-capability-contract)

The local smoke test exercises trusted realm separation and the wire entry
contract. T36/T37 verify these artifacts in Android JavaScriptSandbox and
iOS JavaScriptCore. T40–T43 verify actual document ownership, trusted delivery
and native provider and service integration.
