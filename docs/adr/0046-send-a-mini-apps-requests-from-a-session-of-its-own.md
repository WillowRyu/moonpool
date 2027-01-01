# 46. Send a mini app's requests from a session of its own

Date: 2026-12-24
Status: Accepted by the maintainer on 2026-12-24 for T42, part 2. The choices below
change no SPEC rule. They carry out §6.5, §8.6, §8.7, §9.1, §9.4 and §9.6 on Android,
with the client that ADR 0027 accepted. `MiniAppRegistration.services` is a new name
that host apps will see.

## Context

The page of a mini app cannot reach a server: §8.6 blocks its connections and §8.2.2
its cookies. So the host sends its requests and keeps its cookies. ADR 0027 chose
OkHttp 5.5.1 and one cookie parser for both platforms. Three things were left open.

- **OkHttp does more than send.** It repeats some requests, answers some itself and
  reads the headers of both sides for that. A mini app would see the difference.
- **Java keeps credentials for the whole process.** A client certificate and the
  password of a SOCKS proxy would go out with a mini app's request.
- **SPEC sets no limits.** A service can answer without end or not at all, and a mini
  app can ask with a URL of many megabytes.

## Decision

- **One session for each app id.** It has the cookie jar, the connections and the
  waiting requests, and all Portals of the app share it. Connections are not shared
  between apps, because some servers sign in a connection and not a request.
- **The host registers origins, exactly.** `services` takes HTTPS origins in their
  canonical spelling and refuses any other text, so what was registered is what is
  compared. One parser reads the URL for the approval, the request and the cookies.
- **Nothing of the host goes along:** no cookie, no password, no client certificate.
  SOCKS proxies are not used, because Java takes their password from the process.
- **OkHttp sees an empty exchange.** The mini app's headers are added and the
  service's taken away below it. So OkHttp follows, repeats and caches nothing. It
  speaks only HTTP/1.1, because it repeats some requests over HTTP/2.
- **A reset puts up its fence first.** Requests that wait are not sent. Those under
  way go on, since one of them may be the sign-out, but they change no cookie. If the
  clear fails, the app has no session until the process ends.
- **Only what SPEC names comes back:** a status from 200 to 599, seven fields and
  strict UTF-8. Everything else is `network`, without a reason.
- **Limits, which T53 kept (ADR 0061):** 2 MiB for a response body, before and after gzip,
  40 seconds without progress, 120 seconds in all and six requests at a time for
  each app. A URL has up to 8192 characters, and the header fields of a request have
  64 KiB, counted as in HTTP/2 (RFC 9113 §6.5.2). The shared kernel refuses more of
  them with `-32602`, on both platforms and before the text leaves the sandbox.

## Why these limits

Similar libraries wait between 10 seconds and forever for a silent service. WeChat's
mini programs, the closest relative, wait 60 seconds and run ten requests at a time.
None of them states a limit for a body
([comparison](../android-service-verification.md#limits-of-similar-libraries)).
Moonpool needs one because the body becomes a string in the page: a byte takes up to
seven characters on its way there, and the engine takes 20 MiB at once (ADR 0045). The
40 seconds are those that T28 chose for both platforms.

The limits for a request protect the host app from a single call. OkHttp takes ten
seconds to read some URLs of 1 MiB, and closing the Portal waits for it. It needs
hundreds of megabytes for others. RFC 9110 §4.1 asks for at least 8000 octets, and
servers usually refuse more: Apache takes a line of 8190 octets and nginx one of 8 KiB
unless they are told otherwise.

## Consequences

- The page gives up after 30 seconds (§4.5). The request behind it goes on, may
  still change cookies and keeps its place among the six until it ends. A reset frees no
  place either, so a mini app cannot get around the six by resetting.
- Cookies are in memory. A mini app's user is signed out when the host process ends.
  T48 decides on disk, and on how a session recovers after a failed clear (ADR 0054).
- A service that wants a client certificate, HTTP/2 or a SOCKS proxy cannot be used.
- A guest may send `Accept-Encoding`, which §6.5 does not refuse. A coding other than
  gzip then fails as `network`.
- OkHttp reads the line before a chunk without a limit, so a service can fill the
  memory of the host app for up to 120 seconds. OkHttp has no setting for it.
- The library ships the Public Suffix List unmodified, which is under MPL-2.0.
- An answer can be longer than what Android passes between processes at once. So the
  engine must support `JS_FEATURE_EVALUATE_WITHOUT_TRANSACTION_LIMIT`.
- iOS needs the same session and limits in T43. The case file is ready for it.

Evidence: [T42 services verification](../android-service-verification.md).
