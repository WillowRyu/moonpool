# Moonpool Protocol Specification

**Version:** `0.1` (draft — unstable, breaking changes expected)
**Status:** Normative. Implementations MUST conform to this document.

The key words MUST, MUST NOT, SHOULD, SHOULD NOT, and MAY are to be interpreted
as described in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119).

---

## 1. Scope

Moonpool defines how a **host application** embeds a sandboxed **mini app**
(web content) and exposes a controlled set of native **capabilities** to it.

This document specifies:

- the wire protocol between host and mini app
- the handshake and lifecycle
- the capability and permission model
- the mini app manifest format
- security requirements that any conforming host MUST enforce

This document does **not** specify: bundle packaging, distribution, code
signing, or update mechanisms. Those are out of scope for `0.x`.

---

## 2. Terminology

| Term           | Meaning                                                                                |
| -------------- | -------------------------------------------------------------------------------------- |
| **Host**       | The native application embedding mini apps. Owns the runtime, enforces permissions.    |
| **Mini app**   | Web content (HTML/CSS/JS) executed inside an isolated web view.                        |
| **Portal**     | One host-managed instance of a mini app, including its web view and bridge connection. |
| **Bridge**     | The bidirectional message channel between a Portal and the host.                       |
| **Capability** | A single host-provided function callable by a mini app (e.g. `profile.get`).           |
| **Scope**      | A permission unit. Corresponds to a capability namespace.                              |
| **Transport**  | The platform-specific mechanism that moves bytes across the bridge.                    |

---

## 3. Architecture

Moonpool separates a platform-independent **kernel** from platform-specific
**transports**. All protocol logic — encoding, request/response correlation,
dispatch, permission checks — lives in the kernel and MUST NOT depend on any
platform API.

```
┌─────────────────────────── Host ───────────────────────────┐
│  Capability handlers                                        │
│  Dispatcher + permission gate      ← kernel (pure)          │
│  Transport adapter                 ← platform-specific      │
└─────────────────────────────┬───────────────────────────────┘
                              │  JSON-RPC 2.0 messages
┌─────────────────────────────┴───────────────────────────────┐
│  Transport adapter                 ← platform-specific      │
│  Client (promise correlation)      ← kernel (pure)          │
│  Mini app code                                              │
└─────────────────────────────────────────────────────────────┘
```

### 3.1 Transport contract

A transport is the **entire** platform boundary. Both sides implement:

```ts
interface Transport {
  send(message: JsonValue): void;
  onMessage(handler: (message: JsonValue) => void): () => void; // returns unsubscribe
  close(): void;
}
```

A transport MUST deliver messages in order and MUST NOT modify payloads.
A transport MAY serialise to a string; the kernel is agnostic to this.

Known transports:

| Environment           | Mechanism                                                 |
| --------------------- | --------------------------------------------------------- |
| Browser (development) | `iframe` + `window.postMessage`                           |
| React Native          | `react-native-webview` `postMessage` / `injectJavaScript` |
| iOS                   | `WKScriptMessageHandlerWithReply`                         |
| Android               | `WebMessageListener`                                     |

Android hosts MUST register a `WebMessageListener` restricted to the Portal's
exact registered origin (§8) before loading the guest. The host MUST use this
listener for inbound bridge messages and verify each sender under §9.1.

Android implementations MUST NOT use `@JavascriptInterface` for the bridge.
Reflection-based interfaces widen the attack surface and do not match
`postMessage` semantics.

---

## 4. Wire protocol

Moonpool uses [JSON-RPC 2.0](https://www.jsonrpc.org/specification) unmodified.
This section defines only the profile restrictions and Moonpool-specific
semantics layered on top.

### 4.1 Profile restrictions

- Batch requests (top-level arrays) are NOT supported in `0.x`. A receiver
  MUST respond with `-32600` Invalid Request.
- `id` MUST be a positive integer, unique and strictly increasing within a
  document (§5.1). Implementations MUST NOT reuse ids within that document.
- Requests without an `id` are notifications. The receiver MUST NOT reply.

Request-id order is scoped to a document within a connection (§5.1). The host
MUST track the largest consumed positive integer id, initially zero. Gaps are
allowed. A new positive integer id MUST be consumed before envelope/method-name,
params, initialization, permission, or provider validation, even when those
later checks reject the request. This gate follows batch rejection and numeric
id detection; notifications, batches, and nonpositive/noninteger ids do not
advance the counter.

Except for the initialization boundary below, a positive integer id less than
or equal to the counter MUST receive one `-32600` error with `id: null`, without
execution or state changes. Such an id cannot uniquely identify a request in
the current document. Do not echo it and risk settling an earlier in-flight
call. This sequence error takes precedence over other request validation.
The connection remains usable with a larger id; clients ignore the uncorrelated
error and keep existing pending calls and timers. This rule adds no numeric
maximum. Non-finite numeric ids receive -32600 with id null, so responses
remain JSON; other invalid-id handling is unchanged.

A `portal.initialize` with a valid request envelope and object-or-omitted params
establishes a new document boundary before sequence checking. Reset the counter
and consume this initialization's own id, which need not be 1 for a continuing
client's retry. Method-specific field or version failure does not undo this
boundary. Malformed envelopes, malformed method names, and malformed params
containers MUST NOT reset the counter or initialization state. With a new
positive integer id they consume it and receive the existing validation error;
with a reused/backward id they receive the sequence error above.

### 4.2 Request

```json
{ "jsonrpc": "2.0", "id": 1, "method": "profile.get", "params": {} }
```

`params` MUST be an object or omitted. Positional (array) params are not
supported; a receiver MUST respond with `-32602`.

After passing §4.1's request-id sequence gate, a method string that violates
§6.1 MUST be rejected with `-32600`, echoing the numeric request id.
Method-name syntax is part of envelope validation: check it before the params container,
initialization state, and scope enforcement. A malformed name MUST NOT invoke
a capability or change initialization state, including when it resembles
`portal.initialize`. Standalone no-id notifications still receive no reply;
top-level arrays retain their §4.1 rejection. Syntactically valid unknown
methods retain initialization and scope checks before method lookup.

The host MUST inspect inbound values without coercion, serialization, input
mutation, getter evaluation, or toJSON calls. The request envelope MUST be an
ordinary record (Object.prototype or null prototype) with own enumerable data
members. Required routing fields MUST be own data members. Additional envelope
members are allowed when they contain valid JSON values. Accessors, hidden or
symbol members, non-ordinary objects, and recursively non-JSON values outside
params make the envelope invalid. Validate using finite scalars, dense arrays,
and ordinary records; reject cycles and preserve shared acyclic values. This
adds no depth limit, no size limit besides those of §4.8, and no protection
against arbitrary Proxy trap effects.

Recover the id from its own data descriptor without evaluating accessors.
After batch rejection, frames without a recoverable own numeric id remain
unanswered. Apply §4.1 sequencing before ordinary errors. Invalid envelope
syntax or data receives -32600, echoing a finite numeric id or using null for
NaN/infinities. Reflection failures fail closed under the same rules when an
id has been safely recovered, and otherwise remain unanswered.

The optional params member itself MUST also be an enumerable data member.
An own params:undefined is present and invalid, unlike omission. Validate its
object-or-omitted container before initialization and scope gates. Validate
its entire value tree as JSON after those gates but before method lookup,
method-specific field checks, provider availability, or invocation. Invalid
trees receive -32602, including on a syntactically valid unknown method after
its scope is granted. Non-JSON envelope data receives -32600 before the params
container check. Input rejected at any stage MUST NOT reach a provider.
New JSON-validation errors MUST use fixed messages without echoing invalid data.

For a known method, the host MUST reject any top-level member of `params`
that is not defined for that method with `-32602`. This restriction applies
to `params` itself, not to application-defined object keys inside
`storage.set`'s `value`. For scoped methods, this check MUST follow scope
enforcement and precede provider availability checks and invocation.

### 4.3 Response

```json
{ "jsonrpc": "2.0", "id": 1, "result": { "displayName": "Jane" } }
```

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "error": {
    "code": -32000,
    "message": "Permission denied",
    "data": { "scope": "profile" }
  }
}
```

### 4.4 Error codes

Standard JSON-RPC codes apply:

| Code     | Meaning          |
| -------- | ---------------- |
| `-32700` | Parse error      |
| `-32600` | Invalid request  |
| `-32601` | Method not found |
| `-32602` | Invalid params   |
| `-32603` | Internal error   |

Moonpool defines the following in the implementation-defined range:

| Code     | Constant                       | Meaning                                                |
| -------- | ------------------------------ | ------------------------------------------------------ |
| `-32000` | `PERMISSION_DENIED`            | Scope not granted to this mini app                     |
| `-32001` | `CAPABILITY_UNAVAILABLE`       | Method exists but is unavailable on this host/platform |
| `-32002` | `USER_CANCELLED`               | User dismissed a consent or picker UI                  |
| `-32003` | `TIMEOUT`                      | No response within the client timeout                  |
| `-32004` | `PROTOCOL_VERSION_UNSUPPORTED` | Host cannot speak the requested protocol version       |
| `-32005` | `NOT_INITIALIZED`              | Call made before `portal.initialize` resolved          |
| `-32006` | `RATE_LIMITED`                 | Too many calls; retry later                            |
| `-32007` | `HOST_UNAVAILABLE`             | Host cannot service the call in its current state      |
| `-32008` | `CONNECTION_CLOSED`            | Bridge connection closed before the call completed     |

`error.data` SHOULD carry structured context and MUST NOT contain host
credentials, tokens, or data belonging to another mini app.

### 4.5 Timeouts

Clients MUST apply a timeout to every request. Default: 30 000 ms.
On expiry the client MUST reject with `-32003` and discard the pending entry.
A late response for a discarded id MUST be ignored.

### 4.6 Connection teardown

Closing a client closes its transport, after which no response can arrive for
a request already in flight. On close a client MUST discard every pending
entry, clear its §4.5 timer, and reject the caller with `-32008`.
A client MUST NOT leave a request pending across a close.

`-32008` is terminal for the connection it is raised on: a caller MUST NOT
retry the call on that connection. Unlike `-32006` and `-32007` it says
nothing about host health — the host may be perfectly available.

Local client close MUST mark the client closed and drain pending entries and
timers before invoking transport cleanup. Subsequent call and initialize
operations MUST return rejected Promises with -32008 without allocating a
request id, creating a timer, sending, or reopening the connection. Repeated
or reentrant close MUST be a no-op; retained receive callbacks MUST be ignored
after local close.

Unsubscribe and transport.close MUST each be attempted once, even if the other
throws. Cleanup failure MUST NOT undo terminal closure or leave calls pending.
After both attempts, close rethrows the first thrown value synchronously,
including an undefined value. This local lifecycle error is separate from
capability Promise rejections and is not sent over the bridge.

### 4.7 Local client send failures

If transport.send throws synchronously while its request is still pending,
the client MUST discard only that request's entry and clear its timer before
rejecting its Promise with -32603, the fixed message
"failed to send the bridge request", and data `{ "phase": "send" }`.
The raw thrown value, message, and stack MUST NOT be inspected, converted,
or forwarded in this rejection. This error describes a local send failure,
not remote host health or terminal connection closure.

Other pending calls and the connection remain usable. The attempted id stays
consumed and MUST NOT be reused; a later response to the discarded id is ignored.
The client MUST NOT retry automatically: a send exception does not prove the
request was undelivered, so remote side effects may already have occurred.

Register the pending entry before invoking send. If a synchronous response or
local close has already settled that entry during send, a later send exception
MUST NOT replace its outcome or affect another request. The first settlement
wins. Capability APIs continue to return Promises for all these outcomes.

### 4.8 Native text framing

This section defines the text boundary for the native service profile in §6.5.
The receiving role (host request ingress or guest response and notification
ingress) comes from the trusted channel binding. The adapter MUST verify the
sender, document binding, and receiving role before interpreting payload data.
Each frame carries one JSON text value. Byte carriers MUST use strict UTF-8
without a leading byte order mark or replacement decoding. Adapters MUST pass
text as data to the receiving JS boundary. They MUST NOT route on platform
object conversions or interpret text as executable source.

Use shared JS decoding before handing values to the kernel. Syntactically valid
text with duplicate decoded member names within any object MUST be dropped
before id recovery, without an error reply. Preserve finite ECMAScript
numbers, including the sign of zero on encoding, and preserve string code
units using JSON escapes where required. A numeric token decoded to a non-finite value is invalid JSON
data at its existing validation stage. Encode outgoing values from validated
detached data without evaluating getters or calling toJSON.

Malformed text on verified host request ingress MUST produce one fixed `-32700`
response with `id: null` if a verified reply binding is available. The host MUST
drop it otherwise. On guest response and notification ingress, malformed text
and invalid frames MUST be dropped without replying or settling pending calls.
An unverified receiving role MUST NOT allow a reply. Apply §4.1–§4.3 to decoded
frames, including the rule to leave decoded guest notifications unanswered.
Text decoding MUST NOT change request validation precedence or run a whole-value
gate ahead of the staged request checks. Synchronous local send failures continue
to follow §4.7.

#### 4.8.1 Limits

Lengths here are UTF-16 code units of a whole guest or host text. A text MUST
NOT be longer than 4,194,304. No object in a guest text may have more than
4,096 members. A document MUST NOT have more than 1,000 unanswered requests,
and the texts of these MUST NOT be longer than 8,388,608 together. A request
is unanswered until its response arrives, even if the client has given it up
(§4.5). Requests of the `portal` namespace count separately, with at most 100
unanswered and 1,048,576 code units. A request whose sending failed (§4.7)
does not count. This is a limit for a document and no rate limit under §5.1.

The guest side MUST check a request against these limits before it sends it.
It MUST reject the call with `-32602` and the message "the request is too
large" if the request is beyond one of the first two, and otherwise with
`-32006` and "too many requests are waiting" if it is beyond one of the
others. Such a call sends nothing, leaves no timer and is no send failure
(§4.7). A closed client still rejects with `-32008` first (§4.6).

The host MUST NOT rely on the client for this. It MUST drop a guest text that
is too long before it copies, queues or decodes it, and one with a larger
object before it builds a value from it. For each Portal, over all of its
documents, it MUST NOT hold more than 1,100 texts, nor more than 9,437,184
code units, of these kinds: guest texts that it has not decoded, calls that
wait, each with the length of its guest text, and responses that no provider
was called for and that have not left the host. It MUST drop guest texts
beyond that. It sends no reply to a dropped text, even if the text is
malformed as well. This is an exception to the rule above on whole-value
gates. When a document ends, the host MUST at once drop all of these, and stop
counting them.

For each Portal the host MUST NOT run more than six provider calls at a time,
and six of `http.request` besides them. The texts of each of the two groups
MUST NOT be longer than 8,388,608 together. A call runs from the start of its
provider until the provider has ended and the response was dropped or has left
the host, which means that it was handed to the web view. A call that has
passed all checks and finds no place waits. Calls MUST start in the order of
their arrival, except that an `http.request` that waits for a place MUST NOT
hold up other calls. `http.resetSession` MUST first end every `http.request`
of the app that waits, with `-32007` and `{ "reason": "sessionReset" }`.
Running calls keep their places across a repeat handshake and a new document.

If a response would be longer than the limit, the host MUST send a fixed error
in its place: `-32007` with `{ "reason": "network" }` for `http.request` and
`-32603` for any other. The call may have taken effect. An error MUST NOT
repeat a name from the request that is longer than 100 code units.

### 4.9 Native pending calls and terminal loss

In native `0.2`, a trusted adapter that verifies terminal loss for the exact
surviving document endpoint MUST invoke that endpoint's local client close.
Its pending calls follow §4.6 and reject with `-32008`. The indication is a
local teardown control and MUST NOT carry RPC authority or target a successor's
transport. Without a verified local indication, a surviving client follows
§4.5 when its timers can run. A destroyed client realm has no live caller to
settle. First settlement wins on the original client.

The host MUST invalidate the affected generation and any terminal Portal
before cleanup. It MUST attempt all of their owned cleanup steps even if one
fails. A restored realm MUST close its old client facade before enabling a
fresh generation. Terminal Portal retirement requires a new Portal under
§9.2. Pause and resume in a continuing document preserve pending calls.

For `portal.close`, retain the acceptance-before-dismissal order in §6.2.
When acceptance and a local terminal indication share a verified ordered
path to the surviving client, acceptance is delivered first. Teardown does
not wait for an acknowledgement from the client. For planned eviction, submit
`portal.lifecycle` with `paused` to an initialized live binding before
retirement where available. Abrupt loss provides no final delivery guarantee.

---

## 5. Handshake

The mini app initiates. `portal.initialize` MUST be the first request on a
connection.

**Request**

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "portal.initialize",
  "params": { "protocolVersion": "0.1" }
}
```

**Response**

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "protocolVersion": "0.1",
    "miniApp": { "id": "com.example.hello", "version": "1.0.0" },
    "host": {
      "name": "moonpool-dev-host",
      "version": "0.1.0",
      "platform": "browser"
    },
    "grantedScopes": ["profile", "storage"],
    "environment": { "locale": "ko-KR", "colorScheme": "light" }
  }
}
```

Rules:

- `portal.initialize` requires `params.protocolVersion` to be a string.
  Missing `params`, a missing `protocolVersion`, or a non-string
  `protocolVersion` MUST be rejected with `-32602` before version negotiation.
  A string that does not exactly match a protocol version supported by the
  host MUST be rejected with `-32004`.
- Until `portal.initialize` resolves, the host MUST reject every other method
  with `-32005`.
- If the host cannot speak the requested `protocolVersion`, it MUST respond
  with `-32004`. The connection does not initialize, so every method other
  than `portal.initialize` MUST continue to be rejected with `-32005`. A
  failed negotiation is not terminal: a mini app MAY retry
  `portal.initialize` with a different version, and a host MUST answer that
  retry on its merits. `-32004` describes one unsupported version, not a
  poisoned connection.
- `grantedScopes` is the authoritative permission set for the connection. It is
  the intersection of the manifest's declared permissions and what the host
  actually granted. Clients SHOULD use it to hide unavailable features.
- `platform` is one of `browser`, `ios`, `android`.

Version negotiation is exact-match in `0.x`. Semantic compatibility rules will
be defined at `1.0`.

### 5.1 Repeat handshake

A Portal's document can be replaced while the connection's transport stays
alive: a reload, an in-place navigation, or a development server's hot reload.
The replacement is a new client with a fresh id sequence, and the host has to
learn that it happened.

It cannot learn it from the transport. `Transport` (§3.1) carries frames and
nothing else; teaching it to report "the peer was replaced" would widen the
platform boundary every native port must implement, in order to describe an
event only some transports can observe. Nor can it rely on an embedder-level
signal — an iframe's `load` event, a web view's navigation callback. Those are
ordered against an inbound message only by the host's task scheduler, not by
any specification, so a host built on one would be depending on unspecified
ordering for a security-relevant boundary.

The handshake is the one signal ordered correctly by construction: it *is* the
new document's first message.

Therefore:

- A host MUST accept `portal.initialize` on a connection that has already
  completed one, and MUST answer it exactly as it answers a first handshake.
- Receiving a repeat handshake means the previous document is gone.
- `portal.initialize` MUST be the first request a **document** sends. It is
  first per document, not unique per transport.

On a repeat handshake a host MUST reset exactly the following, and MUST NOT
reset anything else:

| Reset — scoped to the document                         |
| ------------------------------------------------------ |
| Initialization state                                    |
| Request-id correlation: a new document restarts at `1`  |

The receiver recognizes this boundary only after the general request envelope
and object-or-omitted params checks pass for the exact `portal.initialize`
method. Reset initialization before method-specific checks as in §5, and reset
the id counter before consuming this initialization's id as in §4.1. A failed
field/version check leaves the new document uninitialized but its id consumed.

Envelope validity here includes all JSON data outside params and the params
member's descriptor (§4.2). Invalid envelope data cannot establish a document
boundary. Deep params validity is checked after the boundary and initialization
reset; an otherwise general-shaped initialize with non-JSON params therefore
starts a new sequence and fails with -32602, leaving initialization false.

Everything a host holds that is not on that list is preserved, including:

| Preserved — scoped to the origin or the user |
| --------------------------------------------- |
| Rate-limit counters (`-32006`)                 |
| Granted permissions, and any record of consent already asked for |
| `storage.*` contents (§8)                      |

The list is closed on purpose. The underlying rule is that state scoped to a
document's lifetime is reset while state scoped to the origin's lifetime
survives — but a host implementer applying that rule by judgement will
occasionally judge wrong, and an open-ended instruction to "reset what belonged
to the document" fails open. Reset only what is enumerated; when in doubt,
preserve.

Two rows carry the security weight:

- **Rate-limit counters.** A mini app able to clear its own counter by
  re-handshaking would make any future `-32006` policy (§11) unenforceable.
  The boundary is normative now, before that policy exists.
- **Consent already asked for.** A repeat handshake MUST NOT re-prompt the
  user for permission, and MUST NOT reset any record of a prompt already
  answered. Repeat handshakes are ordinary traffic — a multi-page mini app
  produces one per navigation — so a host that re-prompted on each would hand
  any mini app an unlimited supply of permission dialogs, and consent obtained
  by repetition is not consent. This binds the runtime-consent design still
  open in §11.

### 5.2 Native profile `0.2` and document generations

The native profile is `protocolVersion` `0.2`. It uses JSON-RPC 2.0, the
Transport interface in §3.1, native text framing under §4.8, and the capability
and notification contracts in §6.2–§6.5. The browser-development `0.1` profile
uses §5.1. A native host MUST select and verify the profile from trusted
registration and the validated manifest before loading the guest. It MUST refuse an unsupported
registered profile before execution. The initialize request MUST exactly
match the selected profile. A native `0.2` Portal MUST NOT fall back to `0.1`.

The host MUST assign a fresh `documentGeneration` when admitting the document.
It is a positive decimal string without leading zeroes, starting at `"1"` and
increasing with each new admission in the Portal. The host MUST never reuse
that value within the Portal. It MUST deliver the value to the admitted
document as public bootstrap data under §9.1. The generation labels a verified
document binding; it does not establish or grant that binding.

Every request, result, error and notification in this profile MUST carry an
own top-level `documentGeneration` string. Verify the active Portal, document
binding and receiving role before decoding under §4.8. An eligible `-32700`
parse error or the `-32600` rejection of a decoded batch uses `id: null` and
the generation captured by the verified reply binding. Neither error consumes
an id. For decoded envelopes, the receiver MUST check the generation against
the authenticated binding before consuming an id, validating the method or
settling a request. It MUST drop a missing, mismatched or retired generation
without replying or changing state.

In this profile, the host's admission establishes the document boundary in
place of the initialize-triggered reset in §4.1 and §5.1. Each admitted
generation starts uninitialized with a fresh request-id sequence and sends
`portal.initialize` first. A failed version negotiation under §5 consumes its
id and leaves the initial generation uninitialized. A retry uses a larger id.
After successful initialization, a valid repeat initialize returns the public
snapshot without resetting identity, initialization or id state. A failed
repeat leaves the established initialization in place.

The host MUST capture the document binding with accepted work and verify it
again before dispatch and delivery. A retired generation MUST NOT start queued
work or receive late results, errors or notifications. The host MUST emit
notifications only for an initialized generation. In-page navigation in a
continuing document retains the binding. Admitting a replacement or restored
document MUST retire the prior generation and establish a fresh one before
execution. Reentry after terminal Portal retirement uses a new Portal (§9.2).
Document retirement retains grants, consent state, rate limits, app storage
and the native session under their existing owners. Accepted provider effects
are preserved. Pending calls follow §4.9.

---

## 6. Capabilities

### 6.1 Naming

Method names MUST take the form `namespace.action`, lowerCamelCase on both
sides. The namespace **is** the permission scope. There is no separate scope
registry — this is deliberate, so a new method cannot silently escape the
permission model.

For this profile, each component MUST start with an ASCII lowercase letter
and continue with zero or more ASCII letters or digits. A method MUST match
the entire expression `[a-z][A-Za-z0-9]*\.[a-z][A-Za-z0-9]*`, with exactly
one dot and no prefix or suffix. Acronym runs after the first letter and
numeric suffixes are permitted, such as `profile.getURL` and `storage2.get2`.
Underscores, hyphens, Unicode letters, whitespace, and additional dots are
not permitted. A receiver MUST NOT trim, lowercase, or otherwise repair a
malformed name to admit it. This does not introduce a length limit.

The `portal` namespace is reserved for protocol methods and requires no scope.

### 6.2 Core methods (`portal`, no scope required)

| Method              | Params                | Result             | Notes                                |
| ------------------- | --------------------- | ------------------ | ------------------------------------ |
| `portal.initialize` | `{ protocolVersion }` | see §5             | MUST be first                        |
| `portal.ping`       | `{}`                  | `{ "pong": true }` | Liveness / smoke test                |
| `portal.close`      | `{ reason? }`         | `{}`               | Requests host to dismiss this Portal |

`portal.close` accepts omitted params, an empty object, or an optional string
`reason`. Preserve the string, including an empty string, without trimming or
coercion. Reject non-string reason and unknown params names with -32602 before
checking handler availability. Existing initialization and JSON-validation
gates still apply; no permission scope is required.

The embedder MAY supply an asynchronous dismissal-request handler bound to
this Portal's connection. If none is supplied, return -32001 without dismissal.
For an accepted request, the host MUST submit one success response with result
{} through transport.send before invoking the handler. Success means acceptance
of the dismissal request, not completed UI teardown or confirmed response
delivery. If response submission throws, do not invoke the handler or submit a
second response; retain receive-side exception reporting.

Invoke the handler once per accepted request and await its completion internally.
A subsequent handler throw/rejection MUST be reported on the host only; do not
send a second response, expose exception details to the mini app, retry, or
replace the accepted outcome. The embedder owns transport/UI teardown, MUST
make dismissal idempotent for the bound Portal, and MUST NOT let a delayed
handler dismiss a replacement Portal. Fresh valid ids remain separate requests
under §4.1; the kernel does not automatically close the transport or introduce
new connection state. Other pending calls retain §4.5 / §4.6 behavior if their
context survives. Peer-disconnect detection remains an open question (§11).

### 6.3 `v0.1` capability set

Deliberately minimal. The goal is to exercise the permission model, not to be
useful.

| Method           | Scope     | Params           | Result                           |
| ---------------- | --------- | ---------------- | -------------------------------- |
| `profile.get`    | `profile` | `{}`             | `{ displayName, avatarUrl? }`    |
| `storage.get`    | `storage` | `{ key }`        | `{ value }` or `{ value: null }` |
| `storage.set`    | `storage` | `{ key, value }` | `{}`                             |
| `storage.delete` | `storage` | `{ key }`        | `{}`                             |

`storage.*` is namespaced per mini app id by the host. A mini app MUST NOT be
able to read another mini app's keys.

`storage.set` MUST reject a missing or top-level `null` value with `-32602`.
Nested `null` values are permitted. `storage.get` returns `{ "value": null }`
only when the key is absent.

`storage.set` MUST reject a value containing data outside the JSON value
model with `-32602`, before invoking its provider. This includes nested
`undefined`, non-finite numbers, non-JSON objects such as `Date` or `Map`,
and circular references. The host MUST NOT remove, coerce, or replace invalid
data to make the value JSON-compatible. Nested `null` and application-defined
object keys remain permitted under the rules above and §4.2. Scope enforcement
MUST precede this validation, which MUST precede provider availability checks
and invocation (§9.3 / §9.6).

On a native host, `{}` for `storage.set` or `storage.delete` means that the
change is stored. Before that answer the host MUST flush the change to the
device with the strongest means that the platform offers its apps. The change
MUST survive the end of the Portal and of the host process, until another
change replaces it or the host erases it (§8.2). It MUST take effect as a
whole or not at all.

The host MUST carry out the storage requests of one document in their order.
A `storage.get` that any Portal of the app sends after that answer MUST see
the change. After `-32603`, or without an answer, the change may have taken
effect.

The host MAY limit the size of an entry and of all entries of an app. It MUST
reject an entry above the first limit with `-32602`. If there is no room for
a change, in the app's limit or on the device, it MUST keep what was stored
and answer `-32007` with `{ "reason": "storageFull" }`. It MUST NOT remove
stored data to make room.

If the host serves several accounts, all of this holds for each account
separately.

### 6.4 Host-initiated notifications

Sent host → mini app as JSON-RPC notifications (no `id`). Mini apps MUST
tolerate unknown notification methods.

| Method                      | Params                               |
| --------------------------- | ------------------------------------ |
| `portal.lifecycle`          | `{ "state": "resumed" \| "paused" }` |
| `portal.environmentChanged` | `{ "colorScheme"?, "locale"? }`      |

### 6.5 Native service capability contract

These capabilities require the negotiated native `0.2` profile (§5.2). The host
MUST apply the existing initialization, scope and parameter validation order
before provider work.
Targeted operations MUST use one validated HTTPS URL string and verify its exact
service origin against the approved registration for the bound app (§8.6–§8.7).
URLs with user information or fragments are invalid parameters.

| Method | Parameters | Result |
| --- | --- | --- |
| `http.request` | `{ url, method?, headers?, body?, credentials? }` | `{ status, headers, bodyText }` |
| `http.resetSession` | `{}` | `{}` after the bound app's reset barrier completes |
| `cookies.get` | `{ url }` | `{ cookies }` |
| `cookies.set` | `{ url, name, value, path?, maxAge? }` | `{}` after the mutation completes |
| `cookies.delete` | `{ url, name, domain, path, hostOnly }` | `{}` after exact deletion or confirmed absence |

`http.request` supports `GET`, `HEAD`, `POST`, `PUT`, `PATCH`, `DELETE`, and
`OPTIONS`, with `GET` as the default. An explicit `body` MUST be a string
encodable as strict UTF-8 and MUST be absent for `GET` and `HEAD`. `credentials`
is `include` by default or `omit` under §8.7. Request `headers` is an object
with case-insensitively distinct HTTP field names and string values containing
only printable ASCII and horizontal tabs. Lowercase field names and remove
surrounding space and horizontal tab from field values before sending. Reject
caller-supplied `Cookie`,
`Cookie2`, `Host`, `Origin`, `Content-Length`, `Transfer-Encoding`, `Connection`,
`TE`, `Upgrade`, `Keep-Alive`, and names starting with `Sec-` or `Proxy-`,
without regard to case. A guest-supplied `Authorization` field remains a
request field in either cookie mode and MUST NOT be populated from host state.

A completed HTTP response returns its integer status from 200 through 599
and strict UTF-8 `bodyText`, including for 3xx, 4xx and 5xx responses. An absent
body returns the empty string. The host MUST NOT select a different character
encoding or replace invalid UTF-8 bytes.
`headers` is a lowercase string map with the supported fields `cache-control`,
`content-type`, `date`, `location`, `retry-after`, `server`, and
`www-authenticate`. Omit absent fields. Combine repeated `cache-control` and
`www-authenticate` values in receive order with a comma and space between
values. Omit ambiguous repeated values of the other fields, except repeated
`location` MUST fail the response. Before claiming native service conformance a
provider MUST verify this projection in its supported configuration.

Return redirects without following them (§8.7). An eligible include-mode
cookie batch is committed at header delivery while the session generation
is current, including for HTTP error statuses. A later body failure does not
undo an accepted commit.

The host MUST advance the app's session generation before clearing its native
jar on `http.resetSession`. The reset completes only after the clear and fence
are in effect. Recheck the fence before cookie writes and result submission.
For older work with an outcome still unsubmitted on a current reply binding,
submit `-32007` with `{ "reason": "sessionReset" }`. Preserve outcomes submitted
before the fence and apply §5.2 to retired document bindings. If the clear fails,
the host MUST keep the app's native HTTP and cookie session unavailable instead
of restoring old credentials. Reset preserves WebView and provider storage.
Portal close preserves the native session, and neither action rolls back
accepted server effects.

The `cookies.get` result contains an array of script-readable matches, with
string `name`, `value`, `domain`, and `path` and boolean `hostOnly`. Use the
app jar's path and creation order, and preserve different matching identities
with the same name. `cookies.set` writes a host-only identity for the validated
URL's canonical host. `path` defaults to `/` and `maxAge` is an optional safe
integer in seconds. Validate cookie names, values, paths, prefixes and expiry
under the [C04 profile](docs/native-cookie-c04-profile.md). A jar MUST NOT
hold more than 180 cookies for one domain, nor more than 1,000 in all. The
host makes room by the C04 profile. `cookies.set` MUST NOT remove a protected
cookie for this. If nothing else can go, it MUST fail with `-32007` and
`{ "reason": "storageFull" }`. `cookies.delete` uses a canonical, explicit
identity within the supplied URL's scope, with the same field types as the
returned identity. No script mutation may affect a protected cookie (§9.4).

The host MAY limit the URL and the header fields of a request, the size of a
response and the time that a request takes. It MUST reject a request beyond
the first two with `-32602` before provider work, and fail one beyond the
others as `network`.

For this native profile, use `-32000` for scope denial, service target denial,
and protected cookie mutation, without exposing the denied target or cookie.
Use `-32602` for invalid parameters, `-32001` for an unavailable provider, and
`-32603` for unexpected internal faults. Native HTTP transport or response
processing failures use `-32007` with `{ "reason": "network" }`. A reset
fence or unavailable native session uses the same code with
`{ "reason": "sessionReset" }` under the session lifetime rules. Providers
MUST project fixed errors without including raw native exceptions or secrets.

---

## 7. Manifest

Every mini app MUST ship a `moonpool.json` at its package root.

```json
{
  "manifestVersion": 1,
  "id": "com.example.hello",
  "name": "Hello",
  "version": "1.0.0",
  "entry": "index.html",
  "protocolVersion": "0.1",
  "permissions": ["profile", "storage"]
}
```

| Field             | Required | Rules                                                                 |
| ----------------- | -------- | --------------------------------------------------------------------- |
| `manifestVersion` | yes      | `1` for this spec                                                     |
| `id`              | yes      | Reverse-DNS. `^[a-z0-9]+(\.[a-z0-9-]+)+$`. Immutable across versions. |
| `name`            | yes      | Display name, 1–40 Unicode code points                                |
| `version`         | yes      | SemVer                                                                |
| `entry`           | yes      | Relative path, MUST NOT escape the package root                       |
| `protocolVersion` | yes      | Protocol version the mini app targets                                 |
| `permissions`     | yes      | Array of scope strings. MAY be empty.                                 |

The length of `name` is measured in Unicode code points. A supplementary-plane
character such as U+1F600 counts as one code point. Combining marks and the
components of multi-code-point emoji count separately; this is not a count of
grapheme clusters.

`entry` is a nonempty, unencoded relative file path using `/` separators:

- It MUST NOT start with `/`, contain `\`, `%`, `:`, `?`, or `#`, contain
  Unicode control characters (U+0000–U+001F or U+007F–U+009F), or have leading
  or trailing whitespace (as defined by ECMAScript `String.prototype.trim`).
- Empty interior segments and `.` segments do not change the path depth.
  Process `..` segments from left to right: each removes one preceding path
  segment and MUST be rejected if it would ascend above the package root,
  even if a later segment would descend into the package again.
- The final segment MUST be nonempty and MUST NOT be `.` or `..`. Directory
  targets such as `pages/` are not valid entries. No file extension is required.
- Hosts MUST preserve accepted entry text during manifest parsing. They MUST
  NOT trim it, decode percent escapes, or replace backslashes to admit it.

For example, `index.html`, `./index.html`, and `pages/../index.html` are valid;
`/index.html`, `../index.html`, and `pages/%2e%2e/index.html` are not.
Literal Unicode and spaces inside the path are permitted. Manifest validation
checks this path syntax without I/O; it does not prove that a file exists.
The loader remains responsible for ensuring actual file resolution, including
symbolic links where applicable, stays inside the package root.
Native registration evaluates platform support independently of manifest syntax
and uses the exact validated `id` under §8.

A host MUST reject a manifest declaring an unknown scope rather than silently
dropping it — silent drops produce mini apps that fail at runtime for
non-obvious reasons.

---

## 8. Origin and isolation

Each native Portal MUST be served from the platform origin for its exact
validated manifest `id` (§7).

- **Android.** The origin is `https://mp-<key>.invalid/` on the default
  HTTPS port. `key` is the full SHA-256 digest of the ASCII bytes of the
  exact `id`, encoded as lowercase RFC 4648 base32 without padding. The
  host MUST serve content at this origin through local WebView request
  interception. Requests to this origin MUST NOT fall back to the network.
- **iOS.** The origin is `moonpool://<mini-app-id>/`, where `mini-app-id`
  is the exact `id`. The host MUST serve content at this origin with a
  `WKURLSchemeHandler`. The origin has no port or user information.

The host MUST retain the exact manifest `id` as the app identity and
verify the assigned origin before loading a guest. The host MUST reject
a registration if the platform cannot represent the exact origin, if
different app ids map to the same origin, or if the registration would
change an existing app's origin. The assigned origin MUST stay stable
across reloads, Portal recreation, host restarts, and app updates. Native
hosts MUST NOT load mini apps from `file://`.

The browser uses origins to isolate origin-scoped storage such as
`localStorage` and IndexedDB. Changing an app's origin re-keys its stored
data and is a breaking change.

### 8.1 Development transports

Browser development transports MUST give each mini app id a unique
origin that stays stable across reloads and sessions.

A development transport MAY substitute per-mini-app `http(s)` origins — for
example, one fixed localhost port per mini app. The mapping from mini app id
to origin MUST be pinned in configuration: origins are storage keys, so an
origin that drifts (such as an auto-incremented dev port) silently re-keys
the mini app's stored data.

The host page and every Portal MUST be served from distinct origins, even in
development. A same-origin Portal would make the §9.1 origin check pass
vacuously, leaving the security path untested precisely where it is
developed.

This subsection applies to development transports only. Native hosts
use the platform mapping in §8.

#### 8.1.1 Browser containment and ownership

A conforming browser-development embedder MUST give each Portal a trusted,
served wrapper document at the host origin, distinct from the mini app origin.
Before loading the guest, its wrapper MUST enforce a host-selected CSP
`frame-src` restricted to that app's exact pinned origin and install its
containment guards. Report-only policies, wildcards, a combined guest-origin
allowlist, and inherited-policy `srcdoc` are not this profile. Multiple Portals
with different app origins MAY coexist in one outer host document.

The wrapper owns its host kernel, HostConfig, HostConnection, provider facades,
and iframe transport in its own JavaScript realm. The outer host owns the
trusted app/origin/grant registry, Portal lifetime, and retained providers.
Host-only bootstrap and subsequent control/provider operations MUST be bound
to the host-created instance, actual wrapper window, expected URL and Document.
A same-URL replacement Document MUST NOT inherit the old binding. Guest ids,
URL claims, and messages MUST NOT select identity, grants, or another policy.
Wrappers are trusted host code, not mutually isolated untrusted apps.

Cross-realm host controls and provider facades MUST be asynchronous and exchange
validated public JSON snapshots as text, parsed and validated in the receiving
realm. Validate before encoding and copy own data descriptors without running
getters/toJSON. Invalid data MUST be rejected, never repaired by serialization.
Do not share live application data or raw wrapper-owned HostConnection objects.
No credentials or executable configuration may cross this data boundary.
The guest bridge and its staged validation (§4.2) remain unchanged.

The host MUST retain storage independently of a disposable wrapper. Storage
identity is the host-selected manifest id (§6.3); facades MUST verify their
binding and the outer gateway MUST independently select that id. Same-app
instances share app data but retain separate connection/scope checks. Closing,
revoking, or explicitly recreating a Portal MUST NOT erase its app partition.
An in-memory provider need not survive its own replacement or host restart.

A browser-generated enforcing `frame-src` violation MUST terminally revoke
only the affected Portal. Explicit close and unauthorized wrapper replacement
also revoke it. Mark the instance inactive and invalidate its host/provider
handles before cleanup. Block new dispatch and late sends/receives, remove
listeners and both guest/wrapper frames, and release owned control/frame
references. All cleanup steps MUST be attempted even if another step fails;
failure MUST NOT reopen the instance. Retired host controls reject locally.
An iframe transport's close MUST be idempotent and terminal: later sends,
subscriptions and retained receive callbacks MUST have no effect.

Returning to an allowed origin MUST NOT revive a revoked instance. Only an
explicit host action may create a fresh one. Already-dispatched provider
effects are not rolled back; remote clients retain their existing timeout
behavior (§4.5 / §11). Allowed inner navigation retains the wrapper and follows
§5.1, preserving grants and storage. Do not use `load` as an origin/epoch signal.

This is prevention plus revocation on an enforced violation, not universal
current-URL observation or synchronous cancellation. Message filtering alone
does not satisfy §9.2. Embedders MUST verify the integrated policy, realm
adapters, storage lifetime, and cleanup in their claimed browser configuration;
unverified configurations MUST NOT claim navigation conformance. This profile
does not define production HTTPS hosting or resolve §11's epoch/disconnect issues.

### 8.2 Native guest website stores

The native host MUST bind each exact validated manifest `id` to one dedicated
persistent guest WebView store. Portals for the same app MUST reuse this
store across Portal recreation, host restarts, and app updates. The store
MUST be separate from the platform default store, other apps' guest stores,
and stores used by host-authenticated WebViews.

- **Android.** The host MUST require WebView `MULTI_PROFILE` support and
  select the named WebView `Profile` `moonpool-v1-<key>`, using the same `key`
  as the Android origin. The host MUST select the Profile before using the
  WebView for the guest.
- **iOS.** The host MUST record a nonzero UUID against the exact app `id`
  and configure the guest WebView with the persistent identified
  `WKWebsiteDataStore` for that UUID before creating the view.

The host MUST persist the binding in trusted registration data and verify it
before loading guest content. A first registration MAY establish a store only
when the host can verify that the app has no prior binding and that its chosen
store is unassigned. Until the host has found that store again in a later
process, the registration is incomplete, and the host MAY create a missing
store again under the same binding. Before loading a guest in a store it has
created, the host MUST ensure that the store holds no data of an earlier
store. If an existing binding is missing,
conflicting, or cannot be verified, or if the required store is unavailable,
the host MUST reject guest loading and preserve existing data. The host MUST
NOT substitute a default, shared, or nonpersistent store or silently create a
replacement for a missing existing binding. Portal teardown MUST preserve the
app's store.

The host app says for which of its accounts it opens an app. A native host
MUST NOT admit a guest for one account while the app's store or native
service session may hold data of another. A guest MUST NOT be able to choose
the account.

When the host app asks for it, and never at the request of a guest, a native
host MAY erase an app's store, native service session and `storage.*` data.
It MUST first record this durably and retire the app's Portals. It MUST NOT
admit a guest of the app, also in a later process, until the platform has
reported the end of the deletion. The app keeps its origin. The host MAY then
create its store again, under the rule above for a store that it has created.

#### 8.2.1 iOS identified-store startup

Before enumerating identified persistent website stores for guest admission,
an iOS host MUST complete a WebKit startup sequence verified for the claimed
configuration. The sequence MUST run without loading guest content or
granting guest authority. If a safe sequence cannot be verified or completed,
the host MUST report a host-local admission failure before enumerating stores
or loading the guest.

#### 8.2.2 Native guest cookie admission

Before admitting a guest, the host MUST install and verify an isolated
cookie-denial policy for its assigned WebView store. Admitted guests MUST run
without engine-managed cookie reads, writes, or transmission. The host MUST
exclusively coordinate the store's policy changes and native cookie writers,
and serialize admission against them through authorization of guest execution.
The current policy and writer exclusion MUST be verified before execution.

A new admission MUST wait for a verified absence of cookies across the entire
assigned store, including cookies invisible to guest scripts. On iOS, both
native website-data records and native cookie enumeration MUST establish
absence after the policy has completed for that store in the same process.
Disagreement, incomplete coverage, or failed verification gives an unknown
result. Existing Portals may continue during a new check only while the policy
and writer exclusion remain verified.

If the check finds cookies or returns unknown, or if verified policy or
ownership is lost, the host MUST refuse admission and retire all Portals bound
to the affected store. It MUST invalidate them before cleanup and preserve the
store and other app data. Refusal MUST NOT delete or import cookies or reset
the separate native service session.

### 8.3 Native local package loader

Before loading a native Portal, the host MUST bind its local loader to the
registered app's exact origin and a single trusted package root. The entry
and all local package resources MUST use that binding. A request MUST NOT
select another app or package root.

The loader MUST accept only `GET` and `HEAD` at the exact registered origin
and serve only regular packaged files. Successful responses MUST carry the
file's appropriate media type. `HEAD` responses MUST omit the body. The
loader MUST NOT list directories, substitute an index file on a miss, serve
package files through `file:` or `content:` URLs, redirect package requests
to the network, or use a wildcard `Access-Control-Allow-Origin` response.

The loader MUST parse resource URLs with the platform URL parser and decode
each escaped path segment once from the encoded path using strict UTF-8.
It MUST reject malformed escapes, decoded separators (including backslashes),
control characters, and traversal above the registered root. A percent sign
produced by decoding is literal. Query and fragment components MUST NOT
select a file. The manifest's accepted entry remains unencoded (§7).

The loader MUST resolve the actual file, including symbolic links where
applicable, and verify that it is inside the registered package root before
reading it. That containment check MUST hold for the file actually read.
APK asset lookup MUST remain within the registered app's package prefix.

Missing, unreadable, unsupported, or denied local package requests MUST fail
locally, including requests for another app's Moonpool package origin. The
host MUST NOT fall back to the network for these requests.

### 8.4 Native frame and worker policy

The trusted native local loader (§8.3) MUST supply an enforcing
`Content-Security-Policy` response header for the entry document and each
local HTML response that can execute guest code. The policy MUST use the exact
registered app origin as the sole `frame-src` source and MUST set
`worker-src 'none'`. The host MUST block `blob:` and `data:` frame documents.

The host MAY allow inherited `about:blank` and `srcdoc` subframes, including
replacement documents, only on paths verified to retain the registered app
origin and effective enforcing policy. Native document navigation remains
subject to §9.2.

Before guest load, the host MUST verify that the assigned guest store is
eligible for this policy, including when reopening an existing store. The
verification MUST rule out a retained service worker supplying guest documents
in place of the trusted loader. If eligibility cannot be verified, the host
MUST refuse guest loading and preserve existing data.

The host MUST verify enforcement for every admitted document path in each
claimed native configuration, including paths that use a reopened store.

### 8.5 Native routes for registered remote images

A native host MAY expose registered remote images at fixed local names on
the Portal's exact registered origin. The host MUST select the upstream
HTTPS targets from trusted registration for the exact app id. Image routes
MUST be distinct from local package routes. An image route MUST NOT shadow
a package resource or handle a package miss under §8.3.

The host MUST use a dedicated native image client with automatic redirects,
cookies, ambient credentials, and caching disabled. The client MUST NOT
send cookies or attach host, WebView, or app session credentials. Before
sending the first request and every redirect request, it MUST check the
scheme, host, port, and exact encoded path against the app's registered
HTTPS targets. If a check fails or cannot be completed, the image request
MUST fail locally before the refused request is sent.

The host MUST deliver approved image bytes with an image media type under
the fixed local name. The route MUST NOT grant remote content guest code
execution. The host MUST NOT forward upstream `Set-Cookie` to the WebView
or persist cookies from the image response in any store.

### 8.6 Native WebView connections and forms

The native host MUST install and verify the WebView request policy before
guest execution for every admitted document path. It MUST block direct
WebView requests to remote targets made through Fetch, XMLHttpRequest,
`navigator.sendBeacon`, WebSocket, and EventSource before sending them.
Off-origin form submissions MUST be blocked before any request is sent to
the other origin. If enforcement cannot be verified for a document path,
the host MUST refuse guest execution on that path.

The policy MUST preserve same-app package resources under §8.3 and any
registered image routes under §8.5. Guest access to remote service APIs MUST
use an explicit call to the native service client under a host grant. The
host MUST restrict that client to HTTPS service origins approved for the app.
Native document navigation and system-browser handoff are governed by §9.2.

### 8.7 Native service cookie context

For a granted native service request under §8.6, the host MUST derive a
first-party cookie context for the approved HTTPS service origin from the
trusted registration for the exact app id. Guest-provided context claims,
the guest's WebView origin, and navigation state MUST NOT determine the context.

The host MUST select cookies from the app's native jar under the applicable
cookie matching rules. `SameSite=Strict`, `SameSite=Lax`, default and valid
`SameSite=None` cookies are eligible in the approved first-party context when
the other matching rules are met. If the call explicitly omits credentials,
the host MUST NOT send cookies or store cookies from the response.

A redirect target MUST be reached only through a separate, explicitly
requested and authorized native service call. The host MUST derive the
cookie context again for that target.

---

## 9. Security requirements

These are normative. A host that does not enforce all of them is not conforming.

1. **Origin binding.** The host MUST verify that every inbound message
   originates from the expected Portal origin, and MUST drop messages that do
   not. The bridge MUST NOT be reachable from any other origin.

   For each inbound message from a native Portal, the host MUST verify from
   platform callback metadata that the sender is the main frame of the WebView
   bound to the Portal and that the source origin matches the Portal's exact
   registered origin (§8). The Portal binding MUST still be active at kernel
   delivery. The host MUST drop the message if any of these checks fails or
   cannot be completed.

   Before guest load, the native host MUST select the trusted app registration,
   WebView, private host runtime, and grants for the Portal. The host MUST
   derive public bootstrap data from this binding and MUST NOT use guest URL
   parameters or message fields to select identity, policy, grants, or provider
   partitions. It MUST verify the recipient binding at delivery and send this
   data only to the admitted guest document and its bound private host runtime.
   Bootstrap data MUST exclude host credentials (§9.4).

2. **Navigation containment.** If a mini app navigates away from its own
   origin, the host MUST tear down the bridge for that Portal. External links
   SHOULD be opened in the system browser rather than in the Portal.
   Browser-development hosts MUST implement the prevention-and-revocation
   profile in §8.1.1; production hosts remain subject to this requirement.

   A native host MUST install document navigation guards before loading the
   guest. These guards MUST prevent main-frame and subframe navigation to
   documents outside the Portal's exact registered origin and allow ordinary
   same-app navigation and reloads subject to the local loader requirements.
   A bridge-enabled main document MUST be served through that loader (§8.3).
   The initial empty WebView MUST have no bridge authority. Popups and new
   windows MUST NOT inherit the Portal's bridge authority.

   Under host policy, a native host MAY hand a user-activated external link
   to the system browser and keep the current document and Portal active only
   if it has definitively cancelled the in-Portal navigation before document
   replacement and before Portal retirement. A form submission that only
   changes the address counts as an external link where the platform does not
   tell the two apart.

   For other forbidden document navigation or an enforcing containment
   violation, the host MUST retire only the affected Portal, even if the
   destination was blocked. The host MUST mark that Portal inactive before
   cleaning up its bridge and WebView. Returning to the registered origin
   MUST NOT reactivate a retired Portal. A new Portal requires an explicit
   host action. An attempt that the platform refuses by itself without
   reporting it to the host loads no document, and the Portal MAY stay active.

   The native host MUST verify guard coverage for redirects, form submissions,
   subframes, popups, history restoration, and programmatic replacement in its
   claimed configuration. If the required coverage cannot be enforced or
   verified, the host MUST keep the Portal bridge disabled.

3. **Scope enforcement at dispatch.** The host MUST check the granted scope
   immediately before invoking a handler, not at registration time and not in
   the client. Client-side checks are a UX affordance only.
4. **No host credentials.** The host MUST NOT expose its own session tokens,
   cookies, or API keys to a mini app. If the host delegates authenticated
   access by issuing a credential, it MUST mint a separate, short-lived,
   mini-app-scoped token.

   An independent native service session (§8.6–§8.7) MAY use service-issued
   cookies in the app's native jar. That jar MUST be isolated from host HTTP
   clients, WebView stores, and other apps' jars. Same-app Portals use the
   same jar. The native client MUST NOT use ambient host credentials. The
   broker MUST exclude Set-Cookie and Set-Cookie2 from guest-visible response
   headers and MUST NOT project HttpOnly cookie values from the jar into
   guest-visible or public runtime data. Script-cookie operations MUST NOT
   set, overwrite, or delete protected HttpOnly cookies.

5. **Async only.** Every capability MUST be asynchronous. No synchronous bridge
   call may exist, at any layer, ever. A single synchronous API makes the
   native transports unimplementable.
6. **Input validation.** The host MUST validate `params` against a schema
   before dispatch and MUST NOT pass unvalidated input to platform APIs.
7. **No ambient authority.** A capability MUST NOT infer permission from
   context (which screen invoked it, how recently the user interacted, etc.).
   Only `grantedScopes` grants.

---

## 10. Versioning

- `protocolVersion` is independent of package versions.
- `0.x` offers no compatibility guarantees. Breaking changes MAY land in any
  release and MUST be recorded in `CHANGELOG.md`.
- From `1.0`, the protocol will follow SemVer and hosts will be expected to
  support a documented range of protocol versions.

---

## 11. Open questions

Tracked here rather than decided prematurely. Each SHOULD become an ADR in
`docs/adr/` when resolved.

- **Consent UI ownership.** Are permissions granted entirely at install time,
  or can a capability trigger a runtime consent prompt? Runtime consent implies
  `grantedScopes` is not static for the connection lifetime.
- **Streaming and progress.** JSON-RPC has no stream primitive. Server-initiated
  notifications correlated by a call id are the likely answer, but this is
  unspecified.
- **Multiple Portals in one host.** Whether Portals can address each other, and
  whether a shared broadcast channel exists.
- **Capability discovery.** Should a mini app be able to query which methods a
  host implements, beyond the scopes it was granted?
- **Rate limiting.** §4.8 limits how many calls wait and run. No limit for
  calls per second is defined. A later one uses `-32006`, and §5.1 already
  binds it.
- **Responses that outlive their document.** §5.1 lets a new Portal document
  take over a live connection, and every document numbers its requests from
  `1`. A response the host had already posted for the previous document can be
  delivered after the swap and matched, by id, against an unrelated request
  from the new one. The failure mode is not an error: the new document's
  promise **resolves with the previous document's data, silently**, and neither
  side can tell. §4.5's ignore-unknown-id rule only covers ids the new document
  has not reached yet.

  Choosing the §5.1 repeat handshake makes this more frequent, not less: a
  multi-page mini app swaps documents on every navigation. Accepted knowingly —
  both documents are the same mini app on the same origin, so this is wrong
  data within one principal rather than a breach of isolation, and the
  alternative (refusing repeat handshakes) breaks multi-page mini apps
  outright. Closing it properly needs a per-document epoch in the envelope,
  which is a wire change and wants its own ADR.

  The maintainer selected explicit document generations in
  [ADR 0024](docs/adr/0024-bind-rpc-work-to-document-generations.md). T30 records
  the native `0.2` rule in §5.2. T31 still defines pending-call behavior before
  implementation in T32/T33. The browser-development `0.1` profile retains the
  limitation described here.
- **Browser `0.1` peer-initiated disconnect.** `Transport` (§3.1) has no peer
  close notification. A surviving `0.1` client without local close uses §4.5.
  Native `0.2` defines verified endpoint-local termination in §4.9.
- **Eviction policy and further lifecycle events.** Native `0.2` uses the
  existing `paused` event before planned eviction where available (§4.9).
