# 49. End an Android Portal that tries to leave

Date: 2026-12-26
Status: Proposed. It carries out SPEC §9.2 and §6.2 on Android and added two sentences to §9.2,
which the maintainer approved on 2026-12-26.
It touches §9: it decides what counts as an attempt to leave, and which documents get a bridge.

## Context

§9.2 asks for guards before the guest loads: no document of another origin in the main frame
or in a subframe, and the end of the Portal that tried, even if nothing loaded. WebView
has no single place that sees every navigation. 116 ways to leave a document were measured on
WebView 145 before anything was decided:

- `shouldOverrideUrlLoading` is asked before every main-frame `GET` that a page starts,
  whatever the scheme, also from a frame, a form or a `_blank` link. Returning true keeps the
  old document, and nothing is requested. In frames it is asked only for other schemes than HTTP.
- It is not asked for a `POST`, a page that the host loads, going back, or a page
  that a speculation rule fetches ahead. The loader is asked for all of these.
- Frames and forms that the package's policy stops never reach the host, unless the
  policy has a `report-uri`. Then a `POST` to that address reaches the loader, also for a
  frame inside a sandboxed frame without scripts.
- A `javascript:` URL replaces the document without any request. The new one has the URL,
  the origin and the policy of the old one.

## Decision

- **Three places report to one guard.** The question about a navigation, a main-frame request
  outside the package, and the policy's report each end the Portal as `NAVIGATION_FORBIDDEN`.
  Only that Portal: it is inactive first, then its bridge and its WebView go (ADR 0038).
- **The policy has two parts** (§8.4, §8.6). The first limits frames, embedded pages and forms to the
  app's origin and is reported. The second refuses workers, connections and every embedded
  page and is not reported: nobody leaves the app with these, so they are only refused.
- **A document proves that the loader served it.** Each main document gets a random ticket in a
  `Server-Timing` header, which only that document can read, before its first script. The
  ticket is good once, and a document without one gets no bridge. This replaces the look
  at the URL (ADR 0043), which a `javascript:` document passes. The Portal stays, as on iOS.
- **A link can go to the system browser** if the host gives `PortalWeb` an `ExternalLinks`: only
  from the main frame, after a tap, with `http` or `https`, and never to a Moonpool origin.
  WebView has its answer first and the host is called afterwards. If the host cannot open the
  link, the Portal ends. Without `ExternalLinks` a tapped link ends it too.
- **A host cannot lose the guard by accident.** The question is final in the client that it may subclass,
  and each Portal has a client of its own. Two settings that would pass by the guard are switched off:
  links that a device's administrator sends to other apps, and WebView's back/forward cache.
- **`portal.close` follows its answer.** Both take the runtime's one ordered port and then the UI
  thread. The host gets the Portal that asked, so a late dismissal cannot meet another one. A
  request whose document has ended by then is dropped (§5.2). What the handler throws is only logged.

## Two sentences added to §9.2

The rule says that the Portal ends "even if the destination was blocked". Two cases did not fit:

- *"An attempt that the platform refuses by itself without reporting it to the host loads no document,
  and the Portal MAY stay active."* Chromium refuses `data:`, `file:` or `view-source:` in the main frame,
  and a new window without a tap, and tells only the console. A page can also hide a frame or `POST` that
  the policy stops: Chromium drops a report of more than 64 KiB, which holds the page's own address, and
  sends none for a frame that is gone. Nothing loads, and the page gains nothing.
- *"A form submission that only changes the address counts as an external link where the platform does
  not tell the two apart."* WebView describes a form with `GET` like a link, and a page could make the
  same link from the same fields. After a tap it goes to the browser. A `POST` ends the Portal.

## How the rest of §9.2 is read

- `mailto:` and `tel:` links end the Portal. §9.2 speaks of external links in the system browser,
  and these belong to other apps. The maintainer may want to open them.
- A tap is good for one navigation within about five seconds, as WebView does it. A page can use it to
  send the user to an address of its own choice. The host's policy sees the address first.
- A page of the app that does not exist, or a `POST` to the app itself, shows WebView's error page. It has no
  bridge, and the Portal stays until the host loads or closes it. The generation before it ends when the next
  document is admitted, so a call that the last document had made is still carried out.

## Consequences

- A mini app can end its own Portal at will. It gains nothing: it could also ask to be closed.
- The report of a frame arrives after the frame was refused, so the Portal lives for a few
  milliseconds longer. Nothing was loaded in that time.
- A mini app with a link in a frame to another site, or an embedded video, does not work. §8.4
  never allowed that; now it also ends the Portal, which is easier to notice.
- The header relies on `performance.getEntriesByType('navigation')`. If a later WebView leaves it out,
  no document gets a bridge, and nothing opens by accident.
- The policy's reports rely on WebView asking the loader for them. If a later one does not, frames and
  forms are still stopped, but their Portals stay. The device tests notice it.
- T45 does the same on iOS with other means. T46 handles a renderer that ends.
