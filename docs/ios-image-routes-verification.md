# T39 part 3 — iOS image routes verification

Date: 2026-12-23 (Asia/Seoul)
Status: T39 part 3 criteria pass in two collections on one simulator
configuration. With parts 1 and 2 this covers the T39 criteria on that
configuration. T41 changed how a Portal ends and what a package must target, and
collected the reports again, with Xcode 26.4.1
([T41 evidence](ios-guest-bridge-verification.md)). T42 did so with Xcode 27.0
([T42 evidence](android-service-verification.md#results)), and T43 again, because the image
client now shares its settings with the native services
([T43 evidence](ios-service-verification.md#results)). The numbers below are those of T39.
Design: [ADR 0042](adr/0042-fetch-each-ios-image-hop-in-its-own-urlsession.md) (accepted).
Code and criteria: [native/ios](../native/ios/README.md#t39-image-routes-part-3).
Earlier parts: [local loader](ios-loader-verification.md),
[store gate](ios-store-gate-verification.md).
Android: [image routes](android-image-routes-verification.md).

## What was built

`MoonpoolPortalWeb` gains the registered image routes of SPEC §8.5:

- `RemoteImageRegistration` in `MiniAppRegistration`: the images of one app
  (local path, HTTPS target, media type) and further redirect targets.
  `PortalWeb.open` refuses a malformed one, or a path at which the package has
  something, before it binds anything.
- `RemoteImages`: the route table and the check before every request.
  `PackageLoader` asks it first and otherwise serves the package.
- `ImageRequest`: one request in a `URLSession` of its own. It is the only code of
  the library that uses the network.
- `PortalSchemeHandler` answers 16 images at a time beside 16 files, and lets
  1,000 more wait. A stopped request, and the end of a Portal, cancel the image's
  request.

`LoaderApp` adds `ImageScenario` and, in the admission stage, a partitioned
cookie. `t39_image_fixture.py` extends the servers of `t38_fixture.py`: they
record a receipt for every request, count the connections and the UDP packets at
the ports that they advertise for HTTP/3, and include two proxies and servers
whose certificate or TLS version an image request must refuse. `run_t39.py`
makes the owned simulator trust the fixture's certificate authority.

## What `URLSession` does

Scratch programs measured these on iOS 26.4.1 and 27.0, most of them before the
design was chosen, for an ephemeral session without cookies, credential storage
and cache. Little of it is documented. The retained reports confirm those that
the criteria name; the others are observations without a retained report.

| Question | Observation |
| --- | --- |
| Does it send a `GET` more than once? | After a dropped connection up to three times. After `401` with `Negotiate` twice, without asking the app. After `401` with `Basic`, `Digest` or `NTLM` once if the app cancels the challenge, and twice otherwise. Over HTTP/2 up to nine times, after a dropped connection as well as after a stream that the server resets. |
| Can the app tell? | Over TLS 1.3 each repeat on another connection asked again whether to trust the server. Over TLS 1.2 it did not if the server had ended its connection properly, because the next one resumed the first. A repeated HTTP/2 stream stays on its connection. |
| Whom else does it ask? | A session that was used again a second after an `Alt-Svc` answer sent QUIC packets to the advertised port. A new session with the default configuration did so at once, because the app keeps the advice on disk. A new ephemeral session never did. With a process-wide proxy none did. If a server left out the issuer of its certificate, the system requested it from the plain HTTP URL in the certificate, and the image loaded. It did not ask the OCSP and CRL URLs of a complete chain. |
| Can DNS choose another port? | It did not. A record of type `HTTPS` can name one. For a name that only this Mac knew, with such a record, the requests went to the port in the URL. The log of the connection showed questions for addresses only, also for a public name that has such a record. |
| Which loader is used? | The older one unless the app asks for the other. In the other, a response with 65,536 header fields ended the app. |
| Which credentials can it take by itself? | A session with the default configuration sent the host's stored password. A stored password for a proxy was sent only by the other loader, and a stored client certificate by neither. A proxy that the host gives to its whole process with a password gets that password from every session. |
| Can other code in the app take part? | Yes. A class added with `URLProtocol.registerClass` was offered nothing. One that a replaced getter put into every new ephemeral configuration, as monitoring libraries do, was offered every request and could answer it. An empty `protocolClasses` keeps it out. |
| What do many header fields cost? | With one name, time that grows with the square of their number, in both loaders: 0.7 seconds for 33,000 fields, 2.9 for 66,000, 46 for 264,000 (1.3 MB), and more than 100 for 1,000,000. With different names 1,000,000 took 1.2 seconds. All other sessions of the process, `URLSession.shared` included, waited meanwhile. After a cancellation the caller was free at once, but the others still waited. |
| What does a compressed body cost? | It unpacks `gzip`, `deflate` and Brotli although the request asked for `identity`. A Brotli body was unpacked before the app saw its first byte: 405 bytes took 1 GB of memory for a moment, 809 bytes 2 GB, or 1 GB if the request was cancelled after 0.2 seconds. For the other two it stayed below 40 MB. |
| What do many small chunks cost? | 200,000 chunks of one byte kept one processor core busy for more than 90 seconds in the older loader, also after the request was cancelled, and 0.4 seconds in the other. The time limit of the session did not end the request meanwhile. |
| What else does it change in an answer? | It guesses a missing media type. It gives the response of a GIF, JPEG or PNG only after 512 bytes of the body or its end, and a redirect only with the end of its body. |
| Does it notice a cut body? | With a `Content-Length` and within a chunk, yes. Between two chunks, no. |
| What does a session cost? | About 3 ms for each image on this Mac. |
| Does this hold with public servers? | An earlier version of the library's request code fetched four public images four times each, over HTTP/2 and, when it was made to, over HTTP/3. Each request asked once whether to trust the server and succeeded. |

## Configuration

| Item | Value |
| --- | --- |
| Device | Dedicated `Moonpool C10 Retirement` simulator (iPhone18,1), booted by this task |
| OS | iOS 26.4.1, arm64 simulator |
| Build | Xcode 27.0 (27A266a), Swift 6.4, simulator SDK 27.0, target `arm64-apple-ios17.0-simulator`, Swift 6 language mode |

The reports of parts 1 and 2 came from another Mac with Xcode 26.4.1. All three
parts were collected again here, so `results/loader-*.json` now records this
toolchain. Before the change, the state of part 2 passed its 1,808 checks with it
too.

## Results

The first collection follows a reinstallation of the loader app. The repeat
collection keeps its data and runs in a new process. `verify_t39.py` passes
5,671 checks over both reports, parts 1 to 3 together.

| Case | Result |
| --- | --- |
| IL22 | All 65 registrations that a host must not make were refused with the expected reason, and left no record, no store and no scheme handler. |
| IL23 | 80 cases gave their expected bytes or failure with exactly the approved requests. An image whose server fell silent failed after 10.0 s, before the response as well as within a redirect or the body, and one that trickled, came in small chunks or through slow redirects after 30.0 s. One that waited three seconds for its place got its own 30 seconds after that. |
| IL24 | The 324 image requests of each run carried only the client's own headers. Each had a connection of its own, which closed with it. The host's own sessions sent its cookie and its stored password to the same servers, answered with its certificate and the proxy's password when they were asked, reached the servers that the images refused, answered from their cache, kept the answer in a file and sent packets to the advertised HTTP/3 port. No image did any of this. A `URLProtocol` that the host app had added to every new session was offered the host's request and none for an image. The second proxy got the password that the host had set with it. |
| IL25 | The same cases behaved alike in a page. B's identical path reached B's own image, and a target that only A had registered was refused in B. |
| IL26 | HTML sent as `image/png` ran nothing, while the same bytes ran as package files. |
| IL27 | Of 40 images at once, 16 were at the server at a time, and a package file came after 0.2 s. While 1,000 images waited, a further one failed at once. Each way of ending an image was tried after half a second, and the server saw the requests end after 0.49–0.52 s, before the response as well as within the body. |
| IL28 | A store whose only cookie was partitioned was refused as `cookiesPresent`, in the same process and in a new one. |

## Defects found and fixed

Two independent reviews, one of the library and one of the tests, looked at a
state that had passed all checks, and then a second time at the corrections. Each
defect of the library was reproduced and then added as a failing check before its
fix.

- **A certificate chose a URL.** A server that left out the issuer of its
  certificate made the system request it from any URL, over plain HTTP. §8.5 lets
  an image request reach only registered targets. The client now forbids it.
- **The time limit could be delayed for minutes.** The client left the 30 seconds
  to its session, which first read all 200,000 small chunks that a server had sent.
  Until then the image also kept its place. The client now has a timer of its own.
- **A page could stop the host.** 50,000 requests for an image that its server
  held took 200 MB in the host app, and when the page gave them up, the app's main
  thread stopped for 5.4 seconds. Now 1,000 may wait: 43 MB at most, and no stop
  above 40 ms.
- **A second media type could pass.** `image/gif; x=1` followed by a second
  `Content-Type: text/html` counted as a GIF, and so did a type followed by a
  no-break space.
- **An image could stand in for the entry.** If the package lacked its entry, an
  image could be registered at that path. The Portal would have opened an image
  route as its document. Android accepted this too; see below.
- **Other code in the host app could take over the requests.** Clearing the list of
  protocols was part of the first version. It was then removed, because no check
  failed without it. The second look found what it was for: a class that monitoring
  libraries add to every new session was offered all 281 different image URLs of a
  run, even redirect targets that the client refuses, and could have sent them with
  cookies. The line is back, and IL24 now has such a class.
- **The documents claimed too much:** that every repeat asks again whether to
  trust the server, that the session's time limit is exact, that 16 images are all
  that a Portal can hold in memory, and that each control of IL24 shows what
  `URLSession` does by itself. It never took a stored client certificate or proxy
  password without the app's help. IL24 now records that too.
- **The tests were weaker than the library.** The library was right, but 27 of 28
  changes by which the reviewer damaged it passed the verifier. Among them were a
  client that trusts any certificate, one that checks the certificate but not the
  host name, one that lets an app use another app's redirect targets, one that
  keeps images in the host's cache and one that forgets to end its sessions. IL22,
  IL23, IL24, IL25 and IL27 were extended for these. The second look found two that
  still passed, one with a path conflict that another check hid and one that added
  the query of a target to its redirect, and further gaps that are closed now.

Two tests of the tests followed the corrections:

- 115 defects were planted in copies of the library, and each copy was built and run
  with the image stages. The verifier noticed 106, two of them because the app
  ended without a report. The other nine changed nothing that a request or an
  answer shows. Five loosened settings against cookies or stored credentials, but
  something else still kept those out: another setting, the answer to a login
  question, the separate session of each hop, or `URLSession` itself, which takes no
  stored certificate or proxy password without the app's help. Four did the same in
  another way: they sent the checked URL as it was received, refused a login
  question with another answer, let the time limit end only the body, or matched
  registered paths by characters instead of code points.
- 52,334 single changes were made to the image parts of the two reports: a changed,
  dropped or repeated value, or two neighbours swapped. The verifier noticed 46,646.
  The others are values that no criterion names: the text of the `User-Agent`, the
  negotiated protocol, details of the host's own requests and of those for package
  files, times within their bounds, ports, and the order of requests for different
  images.

## Not established

- Images over a real network in the retained reports, and through an HTTP proxy
  that lets them pass.
- HTTP/2 and HTTP/3 in the retained reports. The fixture speaks HTTP/1.1.
- Whether a managed device adds a Kerberos ticket when a server answers
  `Negotiate`. That request is stopped except over TLS 1.2, as the README says.
- What a hostile registered server can do to the app at most. The README lists
  what was found. Nothing of it needs this library: any request that the host
  sends to such a server through `URLSession` can meet the same.
- A partitioned cookie that a frame of another site set. The page of IL28 was not
  in a frame.
- How much memory a page can make the host app use. A page that asked for 100
  images of 4 MiB and then blocked its own thread kept 430 MB there until it read
  them. 20,000 requests for a package file of 64 KiB took 1.1 GB in two seconds.
  `WKURLSchemeTask` does not say when WebKit has passed on what it got. [T55](ios-capacity-verification.md)
  found another way, and lets 32 MiB at most be on their way.
- The guest bridge (T41), the providers (T43) and navigation containment (§9.2,
  [T45](ios-navigation-verification.md)).
- Physical devices and other iOS versions. Two collections on an iOS 27.0
  simulator, which are not retained, passed every check of part 3. Those of part 2
  differed in [two points](ios-store-gate-verification.md#not-established). On iOS 27.3, where
  [T55](ios-capacity-verification.md#configuration) ran all three parts once more, only the first of them is
  left. And the host's own request to a server that leaves out a certificate of its
  chain fails there, so this control shows nothing on 27.3.

Android's `PortalWeb.open` accepted an image at the path of an entry that the
package lacks. T38 did not look at that case. T40 fixed it and collected the T38
reports again ([evidence](android-guest-bridge-verification.md#defects-found-and-fixed)).

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
python3 native/ios/build_t39.py
python3 native/ios/verify_t39.py
```

`run_t39.py --run first` and `--run repeat` start the fixture and collect new
reports with the ownership record described in part 1. The fixture creates its
certificates in the ignored `local-results/t39-tls` and adds their authority to
the owned simulator. Verifying the retained reports needs no simulator.
