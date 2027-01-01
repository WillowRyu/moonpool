# 43. Bind the Android guest channel to one document's reply object

Date: 2026-12-23
Status: Accepted by the maintainer on 2026-12-23 for T40. The choices below change
no SPEC rule. They carry out §3.1, §4.8, §4.9, §5.2, §6.4 and §9.1 on Android. Two
sentences of the SPEC cannot be met to the letter there; how they are read is
stated below and is part of what was accepted. `window.moonpool` is a new name
that mini apps will see.

## Context

SPEC §3.1 fixes the Android transport: a `WebMessageListener` for the Portal's
exact origin. §5.2 wants a new generation for every admitted document and nothing
of an old document in a new one. Left open are how the host notices a new
document, who numbers it, and how a mini app gets its client. The host runtime of
ADR 0035 served one document and then ended. Measured on Android 17 / WebView 145:

- **A reply object names one document.** WebView gives the listener one reply
  object per document and always the same one. A text for a replaced document
  reaches nobody.
- **The origin says too little.** The channel object also appears in subframes of
  the same origin and in main documents that a page makes itself: `blob:`,
  `about:blank` and the result of a `javascript:` address. Only the last keeps the
  package's URL.
- **`WebView.getUrl` is ahead.** It already gives the URL of a load that is still
  pending. The current entry of the back/forward list is the committed one.
- **A window can outlive its content.** `document.open` keeps the window and its
  reply object, and runs the start scripts again.

## Decision

- **The reply object is the document.** `guest-adapter.js` runs before every
  script of the page and first sends a fixed text. A reply object that is new, in
  the main frame and at the exact origin starts a document with that text, once.
  From then on only its texts count, and host text leaves only through it.
- **The URL has to fit.** A document whose committed URL is not at the app's
  origin gets no generation. The previous one ends all the same, because its
  document is gone.
- **The private runtime numbers the documents.** It lives as long as its Portal
  and gives each document a new kernel endpoint. The old generation ends and the
  new one is taken in one step on the UI thread.
- **The environment is the Portal's.** The runtime keeps the current locale and
  color scheme. Every handshake answers them as they are by then, whichever
  document heard of the change (§5, §6.4).
- **Nobody reads on the way.** Kotlin checks the sender and hands the text on with
  its generation. Only the shared kernel decodes it (§4.8). Host text is checked
  against the current document twice, on the runtime's thread and on the UI
  thread right before it is sent.
- **The library brings the client.** Each main document finds
  `window.moonpool.connect()`, which resolves to its one client after admission.
  The adapter takes the raw channel off the window. So a mini app needs no package
  of ours, its client always fits the host, and the channel's name and its two
  control texts stay private. With a client in every mini app they would be a
  public contract.
- **Opening takes two steps.** `prepare` checks the features, the registration,
  the package and its protocol, and starts the runtime, without touching a store.
  `open` binds the store, passes the gate of ADR 0038, installs the bridge and
  loads the entry in one call. A missing feature, a manifest that is not for `0.2`
  and a runtime that does not start are refusals. There is no fallback.
- **The end is ordered.** The Portal becomes inactive, its runtime retires, the
  live document gets the fixed closed text (§4.9), the script and the listener go,
  and the WebView last. Every step is attempted. If the runtime ends first, its
  Portal ends with it.

**Two readings.** §5.2 wants the fresh generation "before execution". A new
document's own scripts may run before the UI thread has admitted it, so this is met
for what the bridge controls: until then the document has no generation,
`connect()` waits and nothing can be called. The previous generation ends when the
new document says that it started, not when the navigation begins. §4.9 wants a
terminal Portal invalidated "before cleanup". A runtime that ends by itself closes
its port and isolate first, and its Portal becomes inactive one step later, on the
UI thread. Nothing is served in between: that runtime refuses all work from the
moment it ends.

## Consequences

- **§9.2 is not met yet** (since T44 it is, see [ADR 0049](0049-end-an-android-portal-that-tries-to-leave.md)).
  No guard stops a navigation, so until T44 only the
  reference app may use the bridge. While a foreign document is shown, the last
  generation stays current, but no document receives anything.
- **T44 has to decide about `javascript:` documents.** Their content is the app's
  own script output and the package's policy still applies, but the package loader
  did not serve them, as §9.2 demands, and nothing the bridge sees tells them
  apart. ADR 0049 decides: the loader hands out tickets, and these get no bridge.
- A document restored from a back/forward cache would keep its old reply object and
  be ignored. WebView has that cache switched off; T44 and T46 must keep it so.
- Text that the isolate already has when its document or its Portal ends is still
  evaluated there, and the answer is dropped. Today that starts nothing. T42 must
  compare the document again where a provider call enters Kotlin (§5.2, §9.1).
- The size and the number of messages were not limited here. ADR 0061 does that.
- iOS keeps the one-document adapter, which has no notifications yet, until T41.
  That task can take over this shape and should offer the same `window.moonpool`.

Evidence: [T40 verification](../android-guest-bridge-verification.md).
