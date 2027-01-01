# T38 part 3 — Android image routes verification

Date: 2026-12-22 (Asia/Seoul)
Status: T38 part 3 criteria pass in two collections on one emulator
configuration. With parts 1 and 2 this covers the T38 criteria on that
configuration. T40 added one refusal, an image at the path of a missing entry, and
collected the reports again ([T40 evidence](android-guest-bridge-verification.md)). T42
shares the client with the native services, and so did the same
([T42 evidence](android-service-verification.md#results)).
[ADR 0048](adr/0048-complete-an-android-store-in-a-later-process.md) later changed the first
registration, and the reports were collected again
([evidence](android-first-registration-verification.md)). The numbers below are those
of T38.
Design: [ADR 0039](adr/0039-fetch-registered-android-images-through-a-checked-native-client.md) (accepted).
Code and criteria: [native/android](../native/android/README.md#t38-image-routes-part-3).
Earlier parts: [local loader](android-loader-verification.md),
[store gate](android-store-gate-verification.md).

## What was built

The maintainer chose on 2026-12-17 to give the registered image routes of SPEC
§8.5 a part of their own. `portal-web` gains:

- `RemoteImageRegistration` in `MiniAppRegistration`: the images of one app
  (local path, HTTPS target, media type) and further redirect targets.
  `PortalWeb.open` refuses a malformed one, or a path the package already has,
  before it binds anything.
- `RemoteImages`: the route table, the per-hop check and the OkHttp 5.5.1
  client. `PackageLoader` asks it first and otherwise serves the package.
- Cancellation: a Portal that closes or is retired ends its image requests.

`loader-app` gains the `INTERNET` permission and an image stage with two new
packages, and a partitioned-cookie case in the admission stage.
`t38_fixture.py` serves the images over HTTPS from the development machine and
records a receipt for every request it gets. Only the loader app trusts its
certificate authority, and only for loopback names. The listener on the other
port asks for a client certificate, and the host process has one configured.
The fixture also runs a SOCKS proxy that asks for a password and records it.

## Configuration

As parts 1 and 2: the dedicated `Moonpool_C10_Retirement_API37` AVD, headless
with no snapshot saved; Android 17, API 37; WebView 145.0.7632.218;
androidx.webkit 1.14.0; offline Gradle 9.6.1 and AGP 9.3.1. New: OkHttp 5.5.1
and `compileSdk` 37 for `portal-web` and `loader-app`.

## Results

`verify_t38.py` passes 2,855 checks over both reports, parts 1 to 3 together.
56 tampered copies of the reports each fail at the intended criterion.

| Criterion | What the reports show |
| --- | --- |
| L19 | 38 malformed or conflicting registrations are refused before any binding |
| L20 | 40 cases read from the loader give their expected bytes or failure with exactly the approved requests. No refused address received a request |
| L21 | The 161 image requests of each run carry only the client's own headers, and no credential reached the SOCKS proxy. The control requests gave the servers the host's cookie, credentials and certificate, and the proxy its password |
| L22 | The same cases behave alike in a page. App B's identical path reaches B's own image |
| L23 | HTML sent as `image/png` runs nothing, while the same bytes run as package files |
| L24 | A package file loads while the server holds one image. A Portal was closed or retired two seconds into its requests, and the server saw them end after 2.0 s |
| L25 | A store holding only a partitioned cookie is refused, in the same process and in a new one |

An image whose server stays silent failed after 10.0–10.1 s, one that kept
trickling after 30.0 s, and a chain of slow redirects also after 30.0 s.

## Findings

- **Downloading during the body read was the slower design.** The first
  version answered WebView at once and fetched the image while WebView read
  the body, to keep package files moving. The table gives the time a page
  needed to read a small package file while the server held each image for
  three seconds. The library now waits for the upstream headers, which also
  turns every refusal known by then into a 502.

  | Held images | Fetch during the read | Wait for the headers |
  | --- | --- | --- |
  | 1 | 0.2 s | 0.2 s |
  | 12 | 6.0 s | 2.4 s |

- **Slow images reach across Portals.** With twelve held images in app A, a
  package file of app B, in another WebView with another Profile, needed
  2.7–2.8 s. WebView answers the requests of all its views in the process on
  one set of threads.
- **An independent review found faults that all checks had passed.** The first
  pass found five and a second look at the fixes one more, the proxy. Each was
  first reproduced as a failing check against the unfixed library:

  | Fault | Seen before the fix |
  | --- | --- |
  | The client answered a server's certificate request from the process-wide key store | The image server received the host's client certificate |
  | OkHttp repeated a `503` with `Retry-After: 0`, which ADR 0027 already warned of | Two requests for one image |
  | A pooled connection that the server had closed was used again | The next image after a pause failed |
  | A `Location` of any length was parsed. A very long international host name cost the reviewer's computer seconds of CPU | A redirect with a 9 KB address was followed |
  | The time limit restarted at every redirect | Five slow hops held a thread for 40 seconds |
  | Java answered a SOCKS proxy's password request from the process-wide `Authenticator`, whatever OkHttp is told | The proxy received the host's password four times |

- **A host process has more ambient credentials than ADR 0027 measured.** It
  covered the cookie handler and the authenticator for HTTP. A process-wide
  key store and the authenticator for SOCKS are two more, and OkHttp's defaults
  use both. The settings it accepted for the native service client do not
  cover them, so T42 has the same choices to make.
- **The partitioned cookie gap of part 2 is closed.** `hasCookies()` was true
  for a store whose only cookie WebView lists as partitioned and `HttpOnly`,
  and the gate refused it.

## Not established

- Images over a real network, an HTTP proxy or a public certificate authority.
- Time limits for host name lookups. The platform cannot cancel one, so a
  resolver that hangs holds its thread for longer.
- A server that closes idle connections within two seconds. By the reviewer's
  test on a desktop JVM, the next image can then still fail.
- Remote images that a page requests directly, outside the registered routes.
  SPEC §8.6 names only the five connection APIs and forms, so they still load
  through the WebView; the question is open since part 1.
- How WebView schedules its threads. The delays above are measurements on a
  four-core emulator, not a documented guarantee.
- A limit on simultaneous images. An image that the page does not read costs the host app about 2 MB ([T54](android-capacity-verification.md)).
- Navigation containment (§9.2, [T44](android-navigation-verification.md)), the guest bridge (T40) and the
  providers (T42).
- Devices other than this emulator, and other WebView versions.

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
python3 native/android/build_t38.py
python3 native/android/verify_t38.py
```

`run_t38.py --run first --install` and `--run repeat` start the fixture and
collect new reports, with the ownership record described in part 1. The build
creates the fixture's certificates in the ignored `local-results/t38-tls`,
valid for 30 days. Verifying the retained reports needs no device.
