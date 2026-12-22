# 39. Fetch registered Android images through a checked native client

Date: 2026-12-22
Status: Accepted by the maintainer on 2026-12-22 for T38 part 3. The choices
below change no SPEC rule.

## Context

SPEC §8.5 lets a host offer remote images at fixed local names on a Portal's
exact origin. Trusted registration picks the HTTPS targets, every hop is
checked before it is sent, no credentials travel, and image bytes never gain
code execution. ADR 0029 keeps such routes in the host's registry, apart from
package resources. ADR 0027 chose OkHttp 5.5.1 for native requests, because
`HttpURLConnection` reads the process-wide `CookieHandler` and `Authenticator`.
SPEC leaves open what the mini app sees on a failure, which media types count
as images, and any limits.

## Decision

- **Registration.** `MiniAppRegistration` carries a list of remote images,
  each with a local path, a target and a media type, and a list of further
  redirect targets. A path uses only unreserved ASCII, so its encoded and
  decoded forms are the same and the route compares one exact string. Targets
  must be written in the client's canonical form, so the registered text is
  what is compared and sent. `PortalWeb.open` refuses a malformed entry, or a
  path the package already has, before it binds anything.
- **Placement.** `PackageLoader` stays the only answerer for the origin. After
  the exact-origin check it looks for an image route, and otherwise serves the
  package. Neither falls back to the other.
- **Hops.** Redirects are followed by hand, for at most five requests. Each
  URL, the first included, must be `https`, carry no user info, and match the
  host, port and exact encoded path of a target registered for this app. The
  query is not compared, because SPEC §8.5 does not list it and image hosts
  sign URLs with it. A registered redirect target therefore may not have one.
- **Client.** One call sends one request. OkHttp repeats some 503 and HTTP/2
  421 answers by itself, so an interceptor hides `Retry-After`, as ADR 0027
  requires, and only HTTP/1.1 is offered. The client has its own TLS context
  with an explicitly empty key manager list: the platform default would answer
  a server's certificate request from the process-wide
  `javax.net.ssl.keyStore`. Server trust stays the platform's.
- **Proxies.** The client follows the device's proxies, as ADR 0027 decided for
  the service client, except SOCKS ones. Java answers their password request
  from the process-wide `Authenticator`, and a socket cannot opt out. With only
  SOCKS proxies an image fails; it does not go around them.
- **Connections.** Idle ones are dropped after two seconds, since a request on
  a connection the server has closed fails and is not retried. A server that
  closes sooner can still break an image.
- **Media types.** PNG, JPEG, GIF, WebP and AVIF. SVG is left out: opened as a
  document at the app's origin, it could run script. The upstream type must
  equal the registered one, and the response carries that bare type, the
  loader's policy and `nosniff`.
- **Delivery and limits.** The interception callback waits for the upstream
  headers, so every refusal known by then is a local 502. The body is streamed
  and breaks off past 10 MiB or when it is incomplete. An image fails after 10
  seconds without progress and 30 seconds in all, not counting host name
  lookups, which the platform cannot cancel. Buffering whole images would turn
  every failure into a 502, but a page could then make the host hold many of
  them in memory at once.
- **Lifetime.** Ending a Portal, by `close()` or a store refusal, cancels its
  image requests and refuses new ones.

## Consequences

- WebView answers the requests of all its views in the process on one small
  set of threads, and an image occupies one until it has arrived. Many slow
  images therefore delay package files, also in other apps' Portals. The
  interception API offers no way to wait without a thread, and a cap would
  make the images above it fail. T53 decides resource limits.
- The first design answered at once and downloaded while the body was read, to
  keep package files moving. Measured with one slow image it made no
  difference, and with twelve it was the slower design. The reference app
  keeps it as a comparison.
- The mini app can read the bytes of a registered image. Hosts register only
  images the mini app may see. A target that needs a signature or a cookie
  belongs to an explicitly granted native service instead.
- A redirect to an unregistered address fails even if the image exists there.
  A CDN that redirects to changing paths cannot be registered.
- The OkHttp settings that ADR 0027 accepted for the native service client
  leave two of these gaps open: a server that asks gets the host's client
  certificate, and a SOCKS proxy its password. T42 must close or accept them.
- OkHttp raises `compileSdk` to 37, as ADR 0027 noted. Its manifest adds the
  `INTERNET` permission and an `androidx.startup` provider to every host app
  that uses `portal-web`, and it packages one asset of its own outside every
  package root. T56 reviews all of these.
- The changes implement SPEC §8.5 and extend the loader of §8.3. They add
  nothing to the bridge of §9.
