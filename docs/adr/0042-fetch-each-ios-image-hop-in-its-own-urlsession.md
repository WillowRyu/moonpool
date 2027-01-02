# 42. Fetch each iOS image hop in a URLSession of its own

Date: 2026-12-23
Status: Accepted by the maintainer on 2026-12-23 for T39 part 3. The choices
below change no SPEC rule. They carry out §8.5, extend the loader of §8.3 and add
nothing to the bridge of §9. One is a reading of §8.5 and is marked.

## Context

ADR 0039 settled the registered image routes of SPEC §8.5 on Android. Its client
is OkHttp. On iOS it is `URLSession`, with gaps of its own. Measured on iOS
26.4.1 and 27.0, for an ephemeral session without cookies, credential storage and
cache:

- **It repeats requests.** A `GET` whose connection the server drops is sent up
  to three times, over HTTP/2 up to nine times. A `401` with `Negotiate` is
  repeated without asking the app. Most repeats open a new connection and ask
  again whether to trust the server.
- **It asks others.** After an answer with `Alt-Svc`, a session that is used
  again sends QUIC packets to the advertised port, which nobody registered. If a
  server leaves the issuer out of its certificate chain, the system requests it
  from the HTTP URL that the certificate names.
- **Others can take part.** Monitoring libraries in a host app add a
  `URLProtocol` to every new configuration. It is offered each request, and can
  answer it or send it in its own way. The proxies of the process apply too, and
  one that the host set with a password gets it without a question.
- **A server can crash its other loader.** iOS 18.4 added a second one, and Apple
  writes that it may become the default. A response with more than 65,535 header
  fields ends the host app there.
- **It interprets the answer.** It guesses a missing media type, unpacks `gzip`,
  `deflate` and Brotli that nobody asked for, and takes a chunked body that is cut
  between two chunks for complete. Its time limit waits until it has read what
  came, which 200,000 small chunks delayed by more than a minute.

## Decision

- **As on Android:** the registration and its checks, the exact path and `GET`
  only, the package loader as the only answerer, redirects followed by hand for
  at most five requests, the compared host, port and encoded path, the image
  types, a `502` for each failure known before the body, 10 MiB for an image, 10
  seconds without progress and 30 in all.
- **One session per request.** Each hop gets a new ephemeral session with one
  task and an empty list of protocols. No cookie, connection or advice of an
  earlier answer reaches it, and no request waits inside a session, where waiting
  would count as no progress. The client's own timer ends an image after 30
  seconds.
- **One question of trust.** The client answers the first question whether to
  trust the server with the platform's check, for which the system may request
  nothing. It cancels every other question, also a second one about trust, which
  stops most repeats before they are sent, and gives no certificate of its own.
- **What was checked is what is sent.** A URL is parsed into scheme, user, host,
  port and path. If a registered target equals them, the URL to request is written
  anew from these parts, and only the query is taken over.
- **The older loader, by name,** where the choice exists, because a crash of the
  host is worse than a busy processor.
- **The raw answer counts.** The media type is read from the header as it came,
  and two are none. The 10 MiB count the unpacked bytes.
- **Images wait apart from files.** A Portal answers 16 images at a time beside
  its 16 files, so no image server can hold up a package file. 1,000 more may
  wait. Without this limit, 50,000 images of one page took 200 MB and later
  stopped the host's main thread for 5 seconds.
- **Lifetime.** A stopped request, a closed, retired or released Portal and an
  answer that the host drops unread each cancel the request at once.

## Consequences

- Every image needs its own connection and TLS handshake: about 3 ms on this Mac,
  and about two round trips over a network. One session for each Portal would save
  them, but it can follow `Alt-Svc`, repeats a request on a connection that the
  server has closed, and needs its connection limit raised to 16. T53 can weigh
  this again with real pages. *Since T53:* it stays as it is.
- Some repeats remain, all to the same checked server. Over TLS 1.2 one that ends
  its connection properly can get a second request, because the next connection
  resumes the first without a question. If it answered `Negotiate`, a managed
  device might add a Kerberos ticket there, which could not be tested. Requiring
  TLS 1.3 would prevent this and exclude older servers.
- **A registered server can harm the whole app.** 264,000 header fields of one name
  held up every session of the process for 46 seconds, 809 bytes of Brotli took 2
  GB of memory for a moment, and many small chunks keep a processor core busy even
  after the image was cancelled. No setting that is safe to use limits this. Only
  an HTTP client of our own over `Network` could, with a parser for hostile input
  to maintain. Such a server can do the same to any request of the host, so the
  client stays with `URLSession`, and T53 weighs this with the other limits.
  *Since T53:* T60 looks at it on a device.
- **A page can fill the memory of the host.** WebKit does not tell when the page
  has read what it got, so the place of an image is free again before that.
  Package files behave the same. T53 decides this too. *Since T55:* at most 32 MiB
  are on their way to a page ([ADR 0062](0062-keep-no-more-of-a-mini-app-than-it-uses.md),
  [ADR 0065](0065-bound-what-a-page-leaves-in-its-ios-host.md)).
- A server fails if it needs a client certificate, HTTP/1.1 for each request
  (`HTTP_1_1_REQUIRED`) or an issuer that the system would have to fetch.
- Requests carry the platform's own `User-Agent`, with the name and version of the
  host app, and the user's `Accept-Language`.
- **Proxies (reading of §8.5):** a proxy that the host sets for its whole process
  keeps working for images, and gets the password that the host gave it. This is not
  taken for one of the "ambient credentials" that §8.5 forbids, because no image
  server gets it.
- The iOS service client (T43) meets the same repeats, proxies and loader, and a
  repeated `POST` would matter more than a repeated image.

Evidence: [T39 part 3 verification](../ios-image-routes-verification.md).
