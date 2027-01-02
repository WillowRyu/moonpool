# 47. Give iOS mini apps the providers and sessions of Android

Date: 2026-12-24
Status: In force with T43. On 2026-12-24 the maintainer asked that finished tasks are
merged without a question, and can still object to any choice below. None changes a SPEC
rule. They carry out §5.2, §6.3, §6.5, §7, §8.6, §8.7, §9.1, §9.3, §9.4 and §9.6 on iOS as
ADR 0045 and ADR 0046 do on Android. The names that host apps will see are the same:
`HostProviders`, `ProfileProvider`, `StorageProvider` and `MiniAppRegistration.services`.

## Context

A mini app should not notice which phone it runs on. The shared kernel, the adapter for
native providers, the vectors and the service cases of T42 were ready for iOS. Three
things are different there.

- **An `async` method starts later.** Swift runs its first line only when the caller has
  gone on. By then the document that asked may have been replaced, and two calls may
  have changed places.
- **Swift compares texts by their looks.** `"\u{e9}"` equals `"e\u{301}"`, and half of a
  surrogate pair does not exist. For a mini app these are three different storage keys.
- **`URLSession` does more than send.** It repeats requests, unpacks bodies that nobody
  asked to be packed, joins header fields that came twice, and has no switch for any of
  it ([measurements](../ios-service-verification.md#what-urlsession-does)).

## Decision

- **What Android does, unless iOS forces a difference.** The kernel decides, and Swift
  starts the one method that it names. A call names no app. The check of the document and
  the start of a provider are one step under the fence that a replacement takes too. A
  request may have to wait for its turn, so it asks for its document once more just before
  it is sent. The session of an app, its registered origins, the reset, the limits and the
  answers to every error are those of ADR 0046.
- **A provider method returns a `Task` and is not `async`.** So its work has begun when it
  returns. A completion handler could be called twice or never, and a `Task` cannot.
- **A provider gets a `StorageKey`,** which compares code units. Values stay JSON text.
- **Each request has a `URLSession` of its own,** with the settings of the image client
  (ADR 0042), which now lives in the same library. No connection, cookie or advice of an
  earlier answer reaches a request.
- **One connection for a request.** `URLSession` repeats nearly always on another one, and
  then it asks again whether to trust the server. The client says yes once, and once more
  only after a `401` whose question for a password it has answered with none. So no
  `POST` is sent twice unless a service has refused the first one (ADR 0027). A service
  that drops connections can still get a `GET` or `HEAD` more than once.
- **Every request asks for an unpacked answer,** also if the mini app asks for something
  else. Nobody can count bytes before `URLSession` has unpacked them, and 421 bytes of
  Brotli become a gigabyte. Only `gzip` with a `Content-Length` of up to 2 MiB is taken
  nevertheless, because some services always send it.
- **A field that came twice is left out** if it makes sense only once, as on Android. It
  shows by a comma where one value cannot have it. Two `Location` fields end the request.
- **One parser of our own reads the URL,** as on Android. `URL` keeps `..` in a path, and
  the approval, the request and the cookies must agree on one reading.
- **`portal.close` moves to T45.** ADR 0044 had left its answer to T43. A Portal must hand
  that answer over before it ends (§4.9), and on iOS the answer waits until the page asks
  for its next text. How long an ending Portal waits belongs with the rest of dismissal.
  Until then the method answers `-32001`, as on Android until T44.

## Consequences

- A service sees two requests for a `401` with `Basic`, `Digest` or `NTLM`, and a body
  goes with both. A mini app avoids that by sending `Authorization` with the first one.
- A `401` that offers `Negotiate` to a request with a body fails on iOS 26. Its repeat
  cannot be told from that of a broken connection. Allowing a second connection for it
  would let `URLSession` send any `GET` twice.
- Some answers differ from Android: those that `URLSession` cannot show truthfully fail as
  `network`. [The README](../../native/ios/README.md#what-only-ios-has-in-the-services)
  lists them, and `t43-services.json` has a reason for each.
- Each request pays for a new TLS connection, about two round trips. T53 can weigh this.
  *Since T53:* it stays.
- HTTP/2 is used where a service offers it, because `URLSession` cannot be kept from it.
  A service can then make it repeat a request on the same connection.
- `URLSession` holds some headers back, and the unpacking cannot be stopped meanwhile. So
  a service can still fill the memory of the host app (T53). An HTTP client of our own
  would be the only remedy, as ADR 0042 says. *Since T55:* a header of more than 262,144
  octets is refused, but only once `URLSession` has all of it.
- The cookie jar exists in Kotlin and in Swift. `check_t43_cookies.py` compares the Swift
  one with the reference of the cookie profile on 30,000 generated cases and on every rule
  of the Public Suffix List.

Evidence: [providers](../ios-provider-verification.md) and
[services](../ios-service-verification.md).
