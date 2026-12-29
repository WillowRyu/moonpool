# 58. Keep the message handler out of the page's script world on iOS

Date: 2026-12-29
Status: Proposed. No rule of SPEC changes. It touches §9.1 and §9.6, because it is about what a guest can send to the host app.

## Context

[ADR 0044](0044-bind-the-ios-guest-channel-to-one-documents-key.md) gave each page the message handler of SPEC §3.1. A page can post any
value to it, not only a text. The library refused the others, but that comes too late: WebKit makes Foundation objects of the value first, in
the host app and on its main thread. Then it asks the library.

An array that holds an array, and so on, is released level by level, and each level takes a part of the stack. On the simulator with iOS 26.4.1 that
was 144 bytes for each level. The main thread of an iPhone has 1 MB. So one message with about 7,000 levels would end the host app, by this
calculation. A trial went up to 4,000 levels. No test ends an app on purpose.

WebKit registers a handler for one script world. Page code runs in the page's world, and an app can have worlds of its own. They share the document
and its events, but neither variables nor handlers.

## Decision

- **Every handler of the library is in a script world of the library.** The page's world has none.
- **A small script in that world, `guest-relay.js`, passes on text and nothing else.** `guest-adapter.js` stays in the page, because a page can only
  use objects of its own world. The two talk by events of an element that is in no document. A page's texts come in an `InputEvent`, which can carry
  only a number and a string.
- **No object of that world may get to a page.** The constructor of any such object makes functions that run in that world, next to the handler. WebKit
  hands a page two kinds of them. One is a rejected promise that nobody has taken. So the relay lets nothing fail because of what a page brings, and it
  posts a text only after the page's code has ended and has given back the stack. The other is what `caller` says of a function that is not strict, if
  that one reads a value of the page, which can run a getter of the page. So the scripts there are strict, and they read nothing that can hold an
  object of a page, such as the `detail` of a `CustomEvent`.
- **What tells of the user's taps has a second world of its own.** So a page that finds a way into the first one still cannot make up a tap, which would
  open addresses in the system browser (§9.2).
- **The two scripts find each other in either order.** WebKit runs the worlds in any order, so each of them calls once.
- **The host decides as before.** It still checks the sender, the origin, the frame, the type and the key of each message (§9.1). The relay is a
  narrower door, and no replacement for the guard behind it.

## Consequences

- `window.moonpool.connect()` gives a mini app the same client as before.
- A text leaves at the page's next `await`, or when its code has ended. Before, it left at once. So a page that calls its host and then computes for a
  second without a pause is heard a second later.
- A page can still bring an element of its own and send texts past its client, as it could with the handler. It has the same rights then.
- A value that is no text gets no answer at all. Before, it was refused.
- Frames have neither the handler nor the relay. Before, the host had to refuse their messages.
- The script with which the navigation guard notices a new document (ADR 0050) moves to the library's world too. A page can no longer make it speak.
- Each text is copied twice more, inside the page's process.
- A script world is no wall like a process. WebKit does not promise that no object gets through, and a further way would bring the problem back. The
  tests of T52 try what is known, and look at what a page is given.
- A host app that adds a handler to the page's world itself opens the same door again. The library gives no access to the web view, so this
  takes a detour through the view tree.

## Not chosen

- **A limit for the depth in the handler.** The objects exist before the handler is called.
- **Letting go of deep values in small steps.** WebKit holds them too, and releases them after the call.
- **A page script that checks the type,** without a world of its own. Page code can call the handler itself.
- **Texts as the bodies of requests** to the scheme handler, which WebKit hands over as bytes. A request does not say which frame made it, and §9.1 asks
  for that.

Evidence: [T52 verification](../ios-security-verification.md).
