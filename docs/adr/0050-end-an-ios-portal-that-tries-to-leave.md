# 50. End an iOS Portal that tries to leave

Date: 2026-12-26
Status: Proposed. It carries out SPEC §9.2 and §6.2 on iOS, with the two sentences that the maintainer
added to §9.2 for ADR 0049, and the sentence of §8.2 about a new store.
It touches §9: it decides what counts as an attempt to leave, and which documents get a bridge.

## Context

ADR 0049 has the rules, and the same mini app has to end in the same way on both platforms. WebKit
gives a host other means than WebView. 154 ways to leave or to stay were measured on iOS 26.4.1 and
27.3, with practically the same answers, before anything was decided:

- WebKit asks the navigation delegate before every navigation of the main frame that a page
  or the host starts, whatever the scheme and the method, also for a `POST` and for going back.
  A cancelled one keeps the old document and requests nothing. Letting go of the WebView
  inside that question works.
- It asks in frames too, but the package's policy has stopped a frame, an embedded page or a form by
  then. The host hears of these only through a `report-uri`, as on Android. The address has to be absolute.
- It does not ask before it runs a `javascript:` URL. The result replaces the document, with the URL and the
  origin of the old one, and WebKit reports no new document. The page cache gives such a document back like any other.
- A new window with a tap is a question of its own. Without one WebKit opens none and tells nobody.
- A long press on a link shows its page in a Safari view inside the host app, without any question.
- WebKit does not tell a host whether a navigation follows a tap.

## Decision

- **One guard is both delegates of the WebView**, and the package's policy reports to it, in the two parts of ADR
  0049. A forbidden navigation is cancelled first. Then the Portal ends alone, as `navigationForbidden`: inactive
  first, then its bridge and its WebView (ADR 0041). A new window of the package is a navigation of this WebView.
- **The guard says where a document comes from.** The loader has just served it, the page cache gave it back, or the
  loader had no file for it. The bridge admits the first kind. It admits the second only until a script has made a
  main document in this Portal, because the page cache could give back that one. Nothing in the document has to prove
  anything, so there is no ticket as on Android. This replaces the look at the URL (ADR 0044).
- **The library notices taps itself.** With `ExternalLinks` it listens in a script world of its own, which page code
  cannot reach, for events that WebKit marks as trusted. A tap is good for one navigation within five
  seconds and for its own document. The rest is as on Android: `http` and `https`, from the main frame, without
  user info, and the host is called after WebKit has its answer.
- **A form is no link.** WebKit tells the two apart, so the sentence of §9.2 about forms is not needed here. After a
  tap, a `GET` form that leads out ends the Portal.
- **Link previews are off.** A long press on a link selects nothing and shows nothing, as in Android's WebView.
- **`portal.close` waits for its answer to be taken.** Host texts wait until the document asks for them (ADR 0044), and
  the end of the Portal drops those that wait. So the host's handler runs once the document has taken every text up to the
  answer, or after one second if the page is too busy. The Portal that asked is passed to it. If its document has
  ended by then, nobody is called (§5.2).
- **A new store is empty** (§8.2). The library makes a store only for an identifier that WebKit does not list, and WebKit
  lists each one whose folder exists. So there is no folder that could hold earlier data. No second look is needed.

## What the end of a Portal promises

When a Portal has ended, its page is off the screen, its bridge is gone and no provider starts for it. That its
script has stopped is not promised. On most versions it has. A script that does not return goes on for a second on iOS
27.3, and until the host app ends on 26.5.2 to 27.2, because of a bug in WebKit
([measurements](../ios-ended-page-verification.md)). It can write to its own app's store in that time and to no
other. No public call ends such a page, and waiting for it would slow down every return to an app.

## Consequences

- A mini app can end its own Portal at will, as on Android.
- The handler of `portal.close` can come up to a second after the answer was given, if the page does not take it.
- A Portal in which a script has made a main document gives no bridge to pages from the page cache any more. A page that
  the loader serves again gets one. Mini apps have no reason to do this.
- A host that keeps `ExternalLinks` waiting keeps the Portal's object, not its page.
- The host cannot put a navigation or UI delegate of its own on the WebView. A guest's `alert()` and its requests for the
  camera therefore get WebKit's answers for a host without a delegate.
- If a later WebKit asks no question where it asks one today, the policy still stops frames and forms, and a document
  of another origin that commits ends the Portal then. The device tests notice it.
- T47 handles a web process that ends.
