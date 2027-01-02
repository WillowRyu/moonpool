# T43 — iOS service verification

Date: 2026-12-26 (Asia/Seoul)
Status: C01–C12 pass in two collections on one simulator configuration. This completes T43.
Design: [ADR 0047](adr/0047-give-ios-mini-apps-the-providers-and-sessions-of-android.md).
Code and criteria: [native/ios](../native/ios/README.md#t43-services).
The manifest check and the providers of the host app have
[their own document](ios-provider-verification.md).

A mini app on iOS can now sign in to its service and use it, with the calls that it uses
on [Android](android-service-verification.md). A host app only registers the approved
origins and grants the scopes. [T45](ios-navigation-verification.md) added the guards of SPEC §9.2 later.

## What was built

- `MoonpoolNativeHTTP`, a new Swift package: the cookie jar of the cookie profile, one
  parser for URLs, one session for each app, and the exchange of one request. The image
  client of T39 now takes its settings from here, so neither takes a credential of the host
  app.
- `MoonpoolPortalWeb` takes the services of an app in its registration and refuses one that
  is not a canonical HTTPS origin.
- `MoonpoolGuestBridge` gives each Portal the session of its app, and `MoonpoolHostRuntime`
  hands a call over under the fence that also ends a document. The session asks for the
  document once more before it sends the request.
- `BridgeApp` runs the cases of T42 in real WebViews. `t43-services.json` changes the steps
  that `URLSession` answers in another way, each with its reason, and adds eleven cases.
  `t43_services.py` is the service of T42 with HTTP/2, two more host names and a proxy.

The shared TypeScript packages did not change.

## Configuration

| Item | Value |
| --- | --- |
| Device | Dedicated `Moonpool C10 Retirement` simulator (iPhone18,1), booted only for the runs |
| OS | iOS 26.4.1, arm64 simulator |
| Build | Xcode 27.0 (27A266a), Swift 6.4, simulator SDK 27.0, target `arm64-apple-ios17.0-simulator`, Swift 6 language mode |
| Service | On the development machine, which the simulator reaches on loopback. Only this simulator trusts its certificate authority. |

## What `URLSession` does

The client uses the classic loader (ADR 0042). Measured with it on iOS 26.4.1 and macOS
27.0.1. The retained reports confirm all of it except the sentences marked with a star,
which only a probe showed.

| Question | Observation |
| --- | --- |
| What does it send twice? | A `GET` or `HEAD` whose connection breaks, on another connection. The client refuses to trust the server a second time, so one request arrives. Over TLS 1.2 the next connection can resume the first without that question, and then a second one arrives. * A `401` that offers `Basic`, `Digest` or `NTLM`, with any method. If the connection of that `401` stays open and the service then drops it, a `GET` or `HEAD` arrives a third time, and over TLS 1.2 a fourth. * After one that offers `Negotiate`, iOS 26.4.1 repeats without asking the client. * A `408`, `421`, `425`, `429` or `503` leads to no repeat. |
| Who may ask for a password? | A service with a `401`, and a proxy with a `407`. The question for a proxy shows the header of its answer under the URL of the service, also its `Set-Cookie`. A `407` of a service is taken for that of a proxy. |
| When does the header arrive? | With the first byte of the body. If the answer has no type, or `text/plain`, it is held back until 512 bytes are unpacked or the body ends. |
| What does it unpack? | Every coding, whether it was asked for or not, and nobody can count meanwhile. 421 bytes of Brotli gave 1 GB. * A `gzip` body that is cut or has a wrong checksum counts as complete. |
| Which broken bodies does it notice? | One that is shorter than its `Content-Length`. Not one that is cut between two chunks. |
| What becomes of the fields? | Repeated ones are joined with commas. Two different `Location` fields fail. Bytes from 0x80 on arrive as Latin-1. A `multipart/x-mixed-replace` body arrives as several answers. An answer without a valid status line becomes the body of a `200`, with all its fields. |
| What counts as progress? | Of a body that it sends, only about each MiB. * |
| What does it keep? | After an answer `101` its connection, until the app ends. Refusing or cancelling the answer and ending the session do not close it. The newer loader closes it. * A session that is never ended keeps its last connection. |
| What does the host app's own client share? | After one login `URLSession.shared` sends the password with every later request of the host app. The cookies of `HTTPCookieStorage.shared` and those of the default web store are apart. |

## Results

The first collection installs the app anew. The repeat collection keeps its data and runs
in a new process. `verify_t43_services.py` passes 3,329 checks over both reports.
239 requests of mini apps reached the service in each run, exactly those that the
cases name.

| Case | Result |
| --- | --- |
| IP01 | The build record of T41 and of the first part covers these reports too. |
| C01 | The first request of the process waited for the Public Suffix List, and since its document had ended by then, it was not sent. Two Portals of an app used one session, another app its own. Calls without a grant, with wrong parameters, to an unregistered scheme, host or port, or without the service gave their fixed errors. None of them reached the service or a cookie. A host that begins like the registered one is another host. |
| C02 | The login's cookie went with the next requests of both Portals, and no page saw it. With `omit` none went out or came in. The page's own `Authorization` arrived in both modes. An answer that may be kept was asked for again. |
| C03 | Reading, replacing, expiring and deleting an `HttpOnly` cookie all failed, and its value is in no result of any page. A response showed its seven fields and no other. |
| C04 | The library's jar gave the expected result in every step of the 117 cases, on the simulator. In pages, paths were compared as they are sent. A cookie with a `Domain` reached both hosts that share it. |
| C05 | Every kind of `SameSite` was sent. Two ports shared cookies, and each needed its registration. Of 33 registrations exactly the canonical ones were accepted. |
| C06 | Redirects and statuses from 401 to 599 were answers to one request each, except a `401` that asks for a password: two requests arrived, with the same fields, and the cookies of the first answer counted. The statuses 101, 407 and 600, a status that is no number of three digits and a redirect to a `file:` URL failed as `network`. Bodies of exactly 2 MiB came back whole. With more, or in a coding that cannot be counted, the request ended while the service still held the rest. A body that broke off after the header failed, and the cookies of that header counted. After a broken connection nothing was sent again, also over HTTP/2. A proxy that asked for a password got none, and the cookie in its answer was not stored. |
| C07 | What a script changed was there for the next request of the other Portal. Two responses stored their cookies in the order of their headers. The login of a closed Portal counted. The seventh request was sent only when one of six had ended. |
| C08 | A reset before the header, after it, after a `401`, twice, and with requests waiting: no old cookie came back, no waiting request was sent, none was repeated, and a new login stayed. The other app went on. When all requests had ended, one connection was left, that of the `101`. |
| C09 | In the web view of the shop, `document.cookie`, its accessor on the prototype, `fetch`, XHR, `sendBeacon` and a worker changed nothing, and the service heard of none of them. The registered image was loaded without a cookie. |
| C10 | The host app had signed in to the same service with `URLSession.shared` and with a web view of its own. Both were still signed in after all other cases. No request of a mini app had their cookies or the password, also not after a `401`, and the web view of no mini app had a cookie. |
| C11 | The repeat run began without the cookies that the first one had left. They had no expiry. After a clear that failed once, the app had no session in any Portal, and the other app went on. |
| C12 | The shop logged in, read its profile, got a 404, followed a redirect, kept a cookie of its own and signed out. Its script is the one of Android, byte for byte. |

The cookie jar was also compared with the reference of the cookie profile on the
development machine: `check_t43_cookies.py` found no difference in 30,432 cases.

These collections used the final code of T43, also for everything that shares it:

| Task | Checks | Configuration |
| --- | --- | --- |
| [T37](ios-host-runtime-verification.md) | 331 | iOS 26.4.1, built with Xcode 27.0 |
| [T39](ios-image-routes-verification.md) | 5,569 | iOS 26.4.1, built with Xcode 27.0 |
| [T41](ios-guest-bridge-verification.md) | 823 | iOS 26.4.1, built with Xcode 27.0 |
| [T43, first part](ios-provider-verification.md) | 207 | iOS 26.4.1, built with Xcode 27.0 |

T43 changed nothing that a report of Android covers.

## What a mini app notices

A mini app that works on Android needs no change. What it can notice is
[in the README](../native/ios/README.md#what-only-ios-has-in-the-services). For a service
the most important difference is the second request after a `401`.

## Time limits

Measured once with code that is not part of the repository, on the simulator. Each request
ended with `network`.

| Service | Time |
| --- | --- |
| never answers, stops in the body, or sends a `204` that promises chunks | 40.7 s |
| accepts the connection and never does TLS | 40.5 s |
| sends one byte of the header every five seconds (Android: 120.8 s) | 40.7 s |
| sends a `gzip` body whose name never ends, without a type, 1 KiB every five seconds | 40.7 s |
| never reads the body of the request, 16 MiB | 40.5 s |
| answers `401` after 28 seconds and then nothing | 68.1 s, two requests |
| sends one byte of the body every five seconds, or `100` or `103` without an end | 120.9 s |

The name of a `gzip` body stays in memory until the request ends: 1 MiB took 67 MB, 16 MiB
109 MB and 200 MiB about 140 MB. That is how `URLSession` works, like the unpacking above.

## Defects found and fixed

- **The first request could go out for a document that had ended.** The session asked for the
  document and then read the Public Suffix List, which takes about 40 ms and happens once in
  a process. A Portal that closed meanwhile could not stop the request any more, against SPEC
  §5.2. Now it asks after that. Both reviews found this. Android has the same order, and gets
  the same change with the next collection of its reports.
- **An answer that is not HTTP counted as a success.** `URLSession` takes an answer without a
  valid status line for one of HTTP/0.9: a `200` whose body is everything that came, also a
  `Set-Cookie`. OkHttp refuses it. `URLSession` gives such a response two fields of its own
  and no other, and the client now refuses it by these.
- **A cookie could be stored after its request had ended.** If the 120 seconds pass while
  `URLSession` holds a header back, that header comes only with the metrics. The page had its
  error by then, and a request that it sent at once went without the cookie. Now the client
  ends the task first and answers when `URLSession` has reported.
- **No case had a proxy that asks for a password.** Its question comes with a header under the
  URL of the service. Without one condition in the client, a cookie in that header would have
  become a cookie of the service. No test noticed when the condition was taken out. Now one
  does.
- **One step of the tests did not wait.** It was to read the cookies until a certain one had
  come. Swift took the first `nil` for the result, so it read them once and failed now and
  then: 1 of 60 runs. With the type written out, 120 runs passed.
- **One check asked too much of the host app's own client.** After a login `URLSession.shared`
  sends the password with some requests before it is asked, and with others only then. The
  check knew the first way only and failed in 2 of 8 runs beside other builds. Now the
  service asks the host app again when all other cases have ended.

## Reviews

Two agents read T43 before the last collections, each without knowing the other's findings.
Both reviewed the code, ran the library on macOS against servers of their own and found
nothing serious. Both found the first request. The general review also found the answers that
are not HTTP, the late cookie, a redirect to a `file:` URL, which is now in the README, and
sentences about repeated requests that said more than the code does. The security review tried
to plant and to steal cookies, to reach other origins, to smuggle fields and to have a `POST`
sent twice, and nothing of it worked. Two small observations are open and in
[HANDOFF](../HANDOFF.md): the host name `0x`, and single sign-on of a managed device. No person
has reviewed the code yet.

## Tests of the tests

Every defect was planted alone in a copy of the code.

- 127 in the Swift code of the services. The cases ran against each on the desktop, with the
  same service and the same verifier, and 117 were noticed. Two of the others, in settings of
  the client, show only on the simulator. Eight change nothing that can be seen: another line
  refuses the same request or answer too, `URLSession` treats both values alike, or no case
  can tell them apart because every URL of the service has a query.
- 114 in the cookie jar. All were noticed, 45 of them only by the comparison with the
  reference on generated cases.
- Nine in the code that connects the services to a Portal, run in the app on the simulator.
  All were noticed.
- Seven in the client that T39 and T43 share, run against the image routes on the simulator.
  Five were noticed. Without the line for stored passwords, the image client still answers
  the question for one with none, and here C10 notices. Without the line for TLS 1.2, iOS 26
  refuses TLS 1.1 by itself. The line stays, so that this does not depend on the version.
- 3,676 single changes were made to a report in the same way as for
  [the providers](ios-provider-verification.md#tests-of-the-tests). 3,613 were noticed. Of
  the other 63, 48 concern attributes of cookies that their case does not ask for. 15 concern
  the service on the development machine: ports that no request names, and three releases
  that nothing waits for.

## Not established

- Cookies that outlive the process, and how a session recovers after a failed clear (T48).
- A limit for the connections that a service leaves open. Those for cookies, for waiting
  requests and for memory came with [T55](ios-capacity-verification.md) and T54.
- A proxy that the device's settings name, and services on the internet with public
  certificates. The test gives the proxy to the session itself.
- A web process that ends. [T47](ios-process-loss-verification.md) did that later. Navigation containment came with [T45](ios-navigation-verification.md).
- Libraries that send requests by themselves.
- Other iOS versions and physical devices.

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
pnpm run test:native-bundle
python3 native/ios/build_t41.py
python3 native/ios/check_t43_cookies.py
python3 native/ios/verify_t43_services.py
```

`verify_t43_services.py` compares the retained reports with the current sources, so it fails
after any of them changed. To collect new reports, see the
[README](../native/ios/README.md#build-collect-and-verify-the-bridge-app).
