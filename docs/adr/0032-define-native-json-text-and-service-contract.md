# 32. Define native JSON text and the initial service contract

Date: 2026-12-07
Status: Accepted by the maintainer. SPEC §4.8 and §6.5 record the contract.
SPEC §5.2 records the `0.2` profile version and migration rules decided in T30.

## Context

The native host baseline now specifies sender binding, bootstrap, store
admission and service authority. The existing TypeScript kernel receives
`JsonValue`, owns staged request validation, and correlates only valid replies.
Native callbacks can carry data as text. Platform object conversion would add
a second interpretation of fields before that shared validation.

## JSON boundary

- Verify the active Portal and document binding before processing payloads.
  Bind the receiving role to guest request ingress or guest response and
  notification delivery using the trusted native channel configuration.
  Carry one JSON text value per transport message and pass it as data to the
  receiving JS boundary. If an adapter receives bytes, decode strict UTF-8
  without replacement. Keep platform object conversion out of RPC routing.
- Use shared JS decoding before the current kernel validation. Reject duplicate
  decoded member names in the native textual profile before recovering an id.
  Keep the existing finite JS number domain and request-id rules. Preserve the
  sign of zero and escaped string code units on the native JSON wire. Arbitrary
  precision numbers are outside the JS number model. Overflow remains invalid
  JSON data under the existing staged rules.
- Encode from a validated, detached data snapshot without running getters or
  `toJSON`. The browser host-only encoder illustrates snapshotting. Its
  whole-value validation is inappropriate for inbound requests, whose id,
  params, initialization and permission checks have their own order.
[RFC 8259, §§4, 6 and 8](https://www.rfc-editor.org/rfc/rfc8259),
[Existing host-only JSON boundary](../../examples/mock-host/src/json-boundary.ts)

| Condition | Required outcome |
| --- | --- |
| Unverified sender, retired context or indeterminate receiving role | Drop before decoding or replying |
| Malformed JSON or invalid text encoding on verified guest request ingress | One fixed `-32700` response with `id: null` through a verified reply binding; otherwise drop |
| Duplicate JSON member | Drop before id consumption or dispatch |
| Decodable frame with invalid envelope or params | Apply SPEC §4.1–§4.2 and its response and notification precedence |
| Malformed text or invalid frame on guest response and notification delivery | Drop without replying; leave pending calls and timers intact |
| Synchronous local send failure | Apply SPEC §4.7; T31 owns asynchronously observed loss and pending work |

Malformed JSON has no recoverable request id. A parse error carrying `null`
cannot settle a numbered client request. [JSON-RPC 2.0, §§5 and 5.1](https://www.jsonrpc.org/specification#response_object)

## Initial public native service profile

Keep the browser-development 0.1 contract. Introduce the native service methods
through the negotiated `0.2` profile in §5.2. The
`http` and `cookies` namespaces use the existing scope gate and app-bound HTTPS
service authorization. Wire validation precedes provider calls.

| Method | Parameters | Result |
| --- | --- | --- |
| `http.request` | `url`, optional `method`, `headers`, UTF-8 `body` text and `credentials` | `{ status, headers, bodyText }` for a completed HTTP response, including 3xx, 4xx and 5xx |
| `http.resetSession` | `{}` | `{}` on completion of the app's reset barrier under T31 |
| `cookies.get` | `url` | `{ cookies }` containing script-readable matches and each entry's `name`, `value`, `domain`, `path`, and `hostOnly` |
| `cookies.set` | `url`, `name`, `value`, optional `path` and `maxAge` | `{}` after the app's serialized host-only mutation |
| `cookies.delete` | `url` and the exact script-visible identity `name`, `domain`, `path`, `hostOnly` | `{}` after exact deletion or confirmed absence |

SPEC §6.5 defines the valid HTTP methods, headers and body shape. It fixes the
lowercase response projection to application fields observed by the broker
fixtures and excludes framing and cookie headers. List fields keep receive
order. A repeated `location` fails the response, and other ambiguous singleton
fields are omitted. The provider must verify those rules on both platforms.
Strict UTF-8 preserves text semantics without silently changing bytes. Cookie
identity follows C04, including `hostOnly`, and an HttpOnly identity stays
protected. [HTTP field rules](https://www.rfc-editor.org/rfc/rfc9110#section-5),
[SPEC §6.5](../../SPEC.md#65-native-service-capability-contract)

Reuse `-32602` for invalid parameters, `-32001` for unavailable providers and
`-32603` for internal faults. The native profile extends `-32000`
to denied service targets and protected cookie mutations, in addition to the
existing scope denial. It uses a fixed denial without echoing the target or
cookie. The native meanings apply only in the separately negotiated profile.
Project expected native HTTP transport or body failures through a typed provider
outcome mapped to `-32007` with fixed nonsecret reason data. T31 specifies reset
disposition and pending-work semantics. Header-time cookie commits remain subject
to the reset fence even when the body later fails. T35 implements typed provider
outcomes without projecting native exception text.
[Cookie and HTTP draft](../native-cookie-http-contract.md),
[C12 body failure evidence](../native-cookie-c04-broker-verification.md#c12-stops-after-a-broker-failure)

## Evidence and next checks

The current package baseline passed 338 JSON, dispatch, response and failure
tests. Node diagnostics confirmed large-number rounding, overflow, signed
zero normalization during ordinary serialization, preserved escaped code units,
and last-wins parsing of duplicates. T34 needs native round-trip and rejection
vectors, including the same malformed text on request and response paths.
A local macOS Foundation control
merged repeated list fields and refused a repeated Location. This supports
testing the header projection through the actual iOS and Android providers.
The paired C12 reports replay 73 live-suite and 76 failure-suite cases on
each platform, with no differences in compared outcomes.
T42/T43 still verify complete and incomplete UTF-8 bodies, projected headers,
cookie effects and real dispatch. T34 covers native JSON round trips and T35
covers typed provider results.
