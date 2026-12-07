# 33. Bind native frames to negotiated document generations

Date: 2026-12-07
Status: Accepted by the maintainer. SPEC §5.2 records the T30 contract.

## Context

ADR 0024 selected explicit document generations. SPEC §9.1 establishes native
bootstrap ownership, and ADR 0032 fixes the native text and service profile.
Origin, frame and WebView checks identify the native sender boundary. The
transport also needs to keep messages correlated to one admitted document.

## Profile and bootstrap

Assign `protocolVersion` `0.2` to the generation-bound native profile. It
uses the JSON-RPC 2.0 envelope, the three-method `Transport`, native text
framing and the approved T29 methods. Preserve the browser-development `0.1`
profile. Select the profile from the trusted registration and validated
manifest before load, and refuse an unsupported registered profile before
guest execution. Match it exactly during initialization. A native
Portal selected for `0.2` cannot negotiate an implicit `0.1` fallback.

The host creates a fresh generation when admitting a document into a Portal.
Represent the generation as a top-level `documentGeneration` member on every
`0.2` request, result, error and notification, including initialization. Use
the host's next positive decimal sequence value as a canonical string with
no leading zeroes. Never reuse it within the Portal. It is a correlation
label, and only the trusted native document binding can authorize delivery.
The host supplies the value in public bootstrap data through the verified
recipient binding in SPEC §9.1. If the adapter cannot prove the binding, it
cannot admit that document.

## Admission, initialization and delivery

1. Check the active Portal, authoritative document binding and receiving role
   before decoding. A T29 parse error or a decoded batch rejection on verified
   request ingress carries the generation captured by that reply binding and
   `id: null`.
2. On decoded envelopes, require the own top-level generation string to match
   the authenticated binding before consuming an id, validating a method or
   settling a pending call. A missing, incorrect or retired generation is
   dropped without a reply or state change.
3. Each admitted generation starts uninitialized with a fresh id sequence.
   Its first request is `portal.initialize`. A valid current-generation
   initialize with the wrong version receives `-32004` with that generation
   and consumes its id without initializing. Retry uses a larger id. Once
   initialized, another valid initialize returns the current public snapshot
   without resetting the counter or the document. A failed repeat does not
   clear an established initialization.
4. Capture the binding when accepting asynchronous work. Verify it again
   before dispatch and delivery. A retired generation cannot start queued
   work or receive a late result, error or notification. Emit notifications
   only after that generation initializes. Never stamp an old result with
   the currently active label.

Admitting a replacement document retires the prior generation before enabling
the new one, even for the same URL or a restored page. A continuing document's
in-page navigation keeps its generation. Reentry in an active Portal requires a
fresh binding, while reentry after terminal Portal retirement uses a new
Portal under SPEC §9.2. Keep app grants, rate limits, storage and the native
cookie jar under their existing owners. Accepted
provider effects remain governed by the existing contract. T31 defines the
disposition of pending work on close, retirement or renderer loss.

## Verification gates

T32 implements initialization id consumption, generation checks, stale delivery
rejection, same-generation retries and `0.1` compatibility. T40/T41 must verify
document-bound bootstrap, transition ordering and captured reply/notification
delivery on each claimed native configuration.
The T26 reply measurements and ADR 0025 private-runtime evidence are scoped
inputs to this decision. They do not establish integrated `0.2` support.
[SPEC §5.2](../../SPEC.md#52-native-profile-02-and-document-generations),
[ADR 0024](0024-bind-rpc-work-to-document-generations.md),
[ADR 0032](0032-define-native-json-text-and-service-contract.md),
[Native document lifetime evidence](../native-document-lifetime-comparison.md)
