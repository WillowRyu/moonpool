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

## Native provider contract

The private host supplies `HostCapabilities.nativeService`. The kernel checks
the initialized document, grant and method parameters before calling
`invoke(appId, method, params)` with the host-selected app id. The native
provider must prepare the exact HTTPS target, verify the trusted service
registration, and apply the request policy before platform I/O.

Return a public JSON `result` or a fixed outcome tag (`invalidParams`, `denied`,
`unavailable`, `network`, `sessionReset`). The kernel maps tags to SPEC §6.5
errors, projects the allowed HTTP result fields, and validates the public
cookie identity. The native provider selects script-visible cookies and keeps
all protected values and native diagnostics in its own authority.
[Native profile and errors](../SPEC.md#65-native-service-capability-contract)

The local smoke test exercises trusted realm separation and the wire entry
contract. T36/T37 verify these artifacts in Android JavaScriptSandbox and
iOS JavaScriptCore. T40–T43 verify actual document ownership, trusted delivery
and native service integration.
