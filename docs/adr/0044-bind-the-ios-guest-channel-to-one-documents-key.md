# 44. Bind the iOS guest channel to one document's key

Date: 2026-12-23
Status: Accepted by the maintainer on 2026-12-23 for T41. The choices below change
no SPEC rule. They carry out §3.1, §4.8, §4.9, §5.2, §6.4 and §9.1 on iOS. The two
readings of ADR 0043 apply here too, with one difference that is stated below and is
part of what was accepted.

## Context

SPEC §3.1 fixes the iOS transport: a `WKScriptMessageHandlerWithReply`. ADR 0043
settled the shape on Android, where a reply object names the document that sent a
message. WebKit has no such name. Measured on iOS 26.4.1:

- **Nothing names a document.** A message comes with its WebView, frame, origin and
  URL. Two documents of the package can have all of them in common.
- **Only an answer is bound.** The answer to a message reaches the document that
  sent it and no other. A script that the host evaluates runs in whatever document
  is there by then.
- **WebKit reports new documents, but not always in order.** `didCommit` comes
  between the last message of the old document and the first of the new one only if
  both run in one process. If WebKit changes the process, texts of the old document
  arrive after the new one has started.
- **The page cache gives documents back**, with their window and their client. The
  start script does not run again.
- **The origin says too little.** Every frame and every foreign document has the
  handler. A `blob:` document has the app's origin and another URL. The result of a
  `javascript:` address keeps both, but WebKit does not report it as a new document.

## Decision

- **The document asks, the host only answers.** `guest-adapter.js` runs before every
  script of the page. It keeps one request open, and host text leaves as the answer
  to it. The host never evaluates a script to send something, so no text can end up
  in another document or be taken for source.
- **A key stands in for the name.** The first message of a document is a fixed text.
  Its answer is the generation and a random key, which nobody else is told. Every
  later message starts with that key. Texts with another one are dropped, whenever
  they arrive.
- **WebKit says when a document is new.** At `didCommit` the previous generation
  ends. If the URL that WebKit shows by then is one that the package loader serves,
  one start text may admit that document. Any other start text is refused. It also
  ends the admitted generation: WebKit does not report the document of a
  `javascript:` URL, so the admitted one may be gone, and a retired generation must
  start nothing more (§5.2).
- **A refusal is the end.** Everything the host does not take is answered with the
  same error. A refused request closes the client of that one document (§4.9).
- **A document that comes back starts again.** In `pageshow` the adapter closes the
  old client before it asks for a new generation (§4.9). Its listener is the first
  of the page.
- **Text is never converted on the way in.** It stays an `NSString` until the
  kernel has it. ADR 0036 expected that T41 would have to refuse text with an
  unpaired surrogate, because a Swift string would change it. Nothing makes a Swift
  string of it, so the kernel decides, as it does on Android (§4.8).
- **The rest is ADR 0043.** The same `window.moonpool.connect()`, one runtime per
  Portal that numbers the documents and keeps the environment, no store and no guest
  before the runtime has its configuration, and an ordered end. A Portal that its
  owner only lets go of ends in the same order, so nothing here keeps a WebView.

**The readings.** As on Android, a document's own scripts may run before the main
thread has admitted it; until then `connect()` waits. But here the previous
generation ends with `didCommit`, before the new document can say anything.

## Consequences

- **§9.2 is not met yet.** No guard stops a navigation, so until T45 only the
  reference app may use the bridge. T45 takes over the navigation delegate and must
  keep telling the bridge of every commit. It must also stop `javascript:` URLs,
  which WebKit runs without asking the delegate, and `blob:` documents. Such a
  document can take a package URL and come back with it from the page cache.
  *Since T45:* it is met (ADR 0050). `javascript:` still runs, and the guard, not the URL, says
  which document may have a bridge.
- **The origin check leans on WebKit.** WebKit reports the origin of the document
  that is in the sender's frame by then. According to its source, WebKit in iOS 26.4
  refuses a sender whose own origin differs, and earlier versions do not. T45 keeps
  foreign documents out of the main frame. The minimum version (T60) has to consider
  the rest.
- **A page may see its old client for a moment.** WebKit tells a page that comes
  back `visibilitychange` before `pageshow`. A page that has called
  `document.open` has lost the adapter's listener, and keeps the old client, which
  then closes.
- **The handler is open to every value a page can make.** WebKit makes objects of it in the
  host app before the library is asked. *Since T52:* it is out of the page's reach, and a script of
  the library passes on nothing but text ([ADR 0058](0058-keep-the-ios-message-handler-out-of-the-page.md)).
- **The key separates documents and not code.** Page code can post on its own. A
  page that goes on running after its replacement can say the start text in the
  place of the next one or after it, and that one then has no bridge. Both belong to
  one app with the same grants, and pages of one origin could always reach into each
  other.
- An ending Portal drops the host texts that its document has not asked for. T43
  must hand over the answer to `portal.close` before it ends the Portal (§4.9), and
  compare the document again where a provider call enters Swift (§5.2).
  *Since T43:* `portal.close` moved to T45 (ADR 0047), which does this (ADR 0050).
- Neither the number and size of messages nor the texts that wait for a request are
  limited (T53). The end of a web process is T47 (ADR 0052).
  *Since T55:* they are, by SPEC §4.8.1 ([ADR 0061](0061-limit-what-a-mini-app-can-send-and-leave-waiting.md)).

Evidence: [T41 verification](../ios-guest-bridge-verification.md).
