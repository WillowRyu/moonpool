# T42 — Android service verification

Date: 2026-12-24 (Asia/Seoul)
Status: C01–C12 pass in two collections on one emulator configuration. This completes T42.
Design: [ADR 0046](adr/0046-send-a-mini-apps-requests-from-a-session-of-its-own.md) (accepted).
Code and criteria: [native/android](../native/android/README.md#t42-services).
Part 1, the manifest check and the providers of the host app, has
[its own document](android-provider-verification.md).
[ADR 0048](adr/0048-complete-an-android-store-in-a-later-process.md) later changed the first
registration, and the reports were collected again
([evidence](android-first-registration-verification.md)). The numbers below are those
of T42.

With part 2 a mini app on Android can sign in to its service and use it. SPEC §9.2 waited
for [T44](android-navigation-verification.md), so until then only the reference app might use the bridge.

## What was built

- `native-http` is the library that `portal-web` already used for images. It now
  also has the cookie jar of the cookie profile, one session for each app
  and the exchange of one request. Both clients are built from the same settings,
  which take no credentials from the host process.
- `portal-web` takes the services of an app in its registration and refuses one that
  is not a canonical HTTPS origin.
- `guest-bridge` gives each Portal the session of its app. Nobody has to connect it.
- The shared host bundle sends `http.*` and `cookies.*` to the host like the calls of
  part 1. It has checked the grant and the parameters before, and it checks the
  answer afterwards.
- `bridge-app` runs the shared cases in real WebViews, and `t42_fixture.py` is the
  service.

## Configuration

The same as for [T40](android-guest-bridge-verification.md#configuration): the
dedicated `Moonpool_C10_Retirement_API37` AVD, headless with no snapshot saved;
Android 17, API 37, arm64; WebView 145.0.7632.218; JavaScriptEngine 1.1.1. Requests
go out through OkHttp 5.5.1. The service runs on the development machine. Its
certificate is from an authority that only the test app trusts, and the emulator
reaches it through `adb reverse`.

## Results

The first collection follows `pm clear` of the bridge app. The repeat collection keeps
its data and runs in a new process. `verify_t42_services.py` passes 2,694 checks over
both reports. 183 requests reached the service in each run, exactly those that
the cases name.

| Case | Result |
| --- | --- |
| P01 | The build record of T40 and part 1 covers these reports too: the offline build and lint pass with no lint error, both bundles, both adapters and every fixture are packaged byte for byte, and the installed APK is that build. |
| C01 | Two Portals of an app used one session, another app its own. 32 calls without a grant, with wrong parameters, to an unregistered scheme, host or port, or without the service gave their fixed errors, in this order of checks. None of them reached the service or a cookie. |
| C02 | The login's cookie went with the next requests of both Portals, and no page saw it. With `omit` none went out or came in. The page's own `Authorization` arrived in both modes. |
| C03 | Reading, replacing, expiring and deleting an `HttpOnly` cookie all failed, and its value is in no result of any page. A response showed its seven fields and no other. |
| C04 | The library's jar gave the expected result in every step of the 117 cases, on the device. In pages, paths were compared as they are sent, IPv6 hosts as numbers, and expiry by the clock of the device. |
| C05 | Every kind of `SameSite` was sent. Two ports shared cookies, and each needed its registration. Of 33 registrations exactly the canonical ones were accepted. A deletion removed the one cookie it named. |
| C06 | Redirects and eight statuses from 401 to 599, several of which OkHttp would repeat or answer by itself, were answers to one request each. The statuses 101 and 600 failed as `network`. All seven methods arrived, with a body and without one. Bodies of exactly 2 MiB came back whole, before and after gzip. With more, the request ended while the service still held the rest. A URL of 8192 characters and header fields of 64 KiB arrived whole. After three broken connections nothing was sent again. With only a SOCKS proxy a request failed at once. |
| C07 | What a script changed was there for the next request of the other Portal. Two responses stored their cookies in the order of their headers. The login of a closed Portal counted. The seventh request was sent only when one of six had ended. |
| C08 | A reset before the header, after it, twice, and with requests waiting: no old cookie came back, no waiting request was sent, and a new login stayed. The other app went on. |
| C09 | In the web view of the shop, `document.cookie`, its accessor on the prototype, `fetch`, XHR, `sendBeacon` and a worker changed nothing, and the service heard of none of them. The registered image was loaded without a cookie. |
| C10 | The host app had signed in to the same service with its own client and its own web view. Both were still signed in after all other cases. No request of a mini app had their cookies, the host's password was asked for only by the host itself, and the web view of no mini app had a cookie. |
| C11 | The repeat run began without the cookies that the first one had left. They had no expiry. After a clear that failed once, the app had no session in any Portal, and the other app went on. |
| C12 | The shop logged in, read its profile, got a 404, followed a redirect, kept a cookie of its own and signed out. |

These collections used the final code of T42, also for everything that shares it:

| Task | Checks | Configuration |
| --- | --- | --- |
| [T36](android-host-runtime-verification.md) | 320 | Android 17 / WebView 145 |
| [T38](android-image-routes-verification.md) | 2,881 | Android 17 / WebView 145 |
| [T40](android-guest-bridge-verification.md) | 602 | Android 17 / WebView 145 |
| [T42 part 1](android-provider-verification.md) | 360 | Android 17 / WebView 145 |
| [T37](ios-host-runtime-verification.md) | 331 | iOS 26.4.1, built with Xcode 27.0 |
| [T39](ios-image-routes-verification.md) | 5,569 | iOS 26.4.1, built with Xcode 27.0 |
| [T41](ios-guest-bridge-verification.md) | 823 | iOS 26.4.1, built with Xcode 27.0 |

iOS packages the changed host bundle, but does not call the new functions yet (T43).

## What an app has to change

The shop of case C12 kept its login in a cookie of the browser. Three things had to
change in its script, and the third only because it signs out:

| In a browser | In a Portal |
| --- | --- |
| `fetch(url, { credentials: 'include' })`, `XMLHttpRequest` | `http.request`, which includes the cookies unless told otherwise |
| `document.cookie` | `cookies.get`, `cookies.set` and `cookies.delete` for cookies without `HttpOnly` |
| a request that lets the cookie expire | the same request, or `http.resetSession`, which also ends requests under way |

What else is different:

- A redirect is an answer with a `location`. The app asks for the target itself.
- Bodies are text in both directions, up to 2 MiB for a response. No binary data.
- A URL has up to 8192 characters, and the header fields of a request have 64 KiB.
- A response shows `cache-control`, `content-type`, `date`, `location`,
  `retry-after`, `server` and `www-authenticate`, and no other field.
- Images of a service are loaded by the page, but only registered ones and without
  a login.

This says nothing about a library. One that calls `fetch` by itself needs an adapter,
which has to be tested with its version.

## Time limits

Measured once with code that is not part of the repository. All six requests started
together, each in a session of its own.

| Service | On the emulator | On the desktop |
| --- | --- | --- |
| never answers | 41.0 s | 40.2 s |
| stops in the middle of the body | 41.0 s | 40.2 s |
| sends one byte of the body every five seconds | 120.8 s | 120.2 s |
| sends one byte of the header every five seconds | 120.8 s | 120.2 s |
| sends 32 MiB, on the desktop 64, of a chunk's first line, and then nothing | 43.7 s | 81.5 s |
| never reads the body of the request, 16 MiB | 43.7 s | no end |

Each ended with `network`. The last line of the desktop is a property of its Java 17:
closing the connection waits for the write that is to be ended, and with it Okio's
one thread for all time limits. Android's TLS sockets do not do that, also not while
the other five requests were waiting.

OkHttp keeps the line before a chunk in memory, however long it is. On the desktop
the heap grew to 204 MiB. OkHttp has no setting for it. Only a service that the host app has approved can do that.

## Limits of similar libraries

Read on 2026-12-24 in the sources and documents of the versions named here.

| Library | Without progress | In all | At a time | Response body |
| --- | --- | --- | --- | --- |
| [Capacitor 8.7.2, Android](https://github.com/ionic-team/capacitor/blob/8.7.2/android/capacitor/src/main/java/com/getcapacitor/plugin/util/HttpRequestHandler.java) | forever, or as the call says | none stated | no limit | none stated |
| [Capacitor 8.7.2, iOS](https://github.com/ionic-team/capacitor/blob/8.7.2/ios/Capacitor/Capacitor/Plugins/HttpRequestHandler.swift) | 600 s, or as the call says | left to iOS | left to iOS | none stated |
| [cordova-plugin-advanced-http 3.3.0](https://github.com/silkimen/cordova-plugin-advanced-http/blob/v3.3.0/www/global-configs.js) | 60 s | none stated | none stated | none stated |
| [Tauri plugin-http 2.10.0](https://github.com/tauri-apps/plugins-workspace/blob/http-v2.10.0/plugins/http/src/commands.rs) | forever; connecting as the call says | none stated | none stated | none stated |
| [React Native 0.89.1, Android](https://github.com/facebook/react-native/blob/v0.89.1/packages/react-native/ReactAndroid/src/main/java/com/facebook/react/modules/network/OkHttpClientProvider.kt) | forever | none stated | left to OkHttp | none stated |
| [OkHttp 5.5.1](https://github.com/square/okhttp/blob/parent-5.5.1/okhttp/src/commonJvmAndroid/kotlin/okhttp3/OkHttpClient.kt) | 10 s | no limit | 64, and 5 to one host | none stated |
| [WeChat mini programs](https://developers.weixin.qq.com/miniprogram/en/dev/framework/ability/network.html) | 60 s, without saying which kind | none stated | 10 | none stated |
| Moonpool (T53 kept it) | 40 s | 120 s | 6 for each app | 2 MiB |

Capacitor, Cordova and Tauri follow redirects unless told otherwise. SPEC §8.7 does
not allow that here.

## Defects found and fixed

- **A long text hid a second member name.** The shared kernel read each JSON string
  with one pattern. V8 threw an exception on a string of more than about 8.4 million
  characters. JavaScriptCore found no match after about one million, so the check
  for duplicate names (SPEC §4.8) ended early on iOS and accepted the text. The
  scan now goes from quote to quote. Both bridges send such a text now, and with the
  old code iOS answers it.
- **One header value could hold the runtime of a Portal.** The pattern that trimmed
  it tried every space inside it: 100,000 of them took four seconds in V8 and forty in
  JavaScriptCore without its JIT.
- **A service could go on after the limit of a body.** The 2 MiB were counted when the
  body had been decoded. The header of a gzip body can hold a name without an end, which
  was read on for 120 seconds. The limit is now counted while reading, before and after
  the decoding, and what passes it ends the request at once.
- **A long answer ended its Portal.** The engine takes texts of more than about 1 MiB
  only with a feature that the library did not ask for.
- **`cookies.set` had no size limits**, and a URL with half of a surrogate pair was
  passed on, where OkHttp would have replaced it.
- **One long URL could stop the host app.** The review found that OkHttp keeps a string
  for every part of a path: 4 MiB of short parts filled a heap of 256 MiB on the desktop,
  and an `OutOfMemoryError` ends the process. Trying it showed a second case. In a query
  of parts without `=`, OkHttp searches the rest again for every part. 1 MiB took ten
  seconds, and closing the Portal has to wait for it. Both came before the check whether
  the service is approved. OkHttp also compares each header field with all others:
  80,000 took six seconds. The shared kernel now has a limit for both, so the text does
  not even leave the sandbox.
- **With only a SOCKS proxy a request had no end.** The client refuses it, because Java
  would answer the proxy's question for a password with the one of the host app. Since the
  image client and the service client share their settings, it did so with an
  `IOException`. OkHttp takes that for a failed route and asks for the proxies again:
  727,000 times in two seconds, until the memory was full. Another kind of exception ends
  the call. Found in the security review, before T38 with its own case for such a proxy
  was collected again.
- **A service could plant a cookie for the hosts of strangers.** The accepted cookie rule
  asks whether the `Domain` is itself a public suffix. A name above one is not: the list
  has `*.run.app`, but not `run.app`. So one approved Cloud Run service could give another
  one a session cookie of its choice. Found in the security review and tried with the real
  jar. The jar now compares the `Domain` with the suffix of the host that sent the cookie,
  as Chromium and Firefox do. The maintainer accepted this as profile `c04-2`.
  [Rule D2](native-cookie-c04-profile.md#d2--domain-attribute-and-public-suffixes-9).
  Since T54 both libraries carry `c04-3`, which limits the number of cookies.
- **The tests had three races.** A run could end within the ten seconds in which
  WebView keeps a new Profile only in memory. One step did not wait for the one before it.
  And the test service let five connections wait, while six requests start at once: macOS
  then resets the sixth now and then.

## Reviews

Two agents read both parts of T42 before the last collections, each without knowing the
other's findings. The general review found the long URL and that these reports had still to
be collected. The security review found the SOCKS proxy and the cookies for strangers. No
person has reviewed the code yet.

## Tests of the tests

- 87 defects were planted in the Kotlin code of the services, one at a time. The cases ran
  against each of them on the desktop, with the same fixture and the same verifier. 84 were
  noticed. Two of the others change nothing that can be seen: a request after a failed clear
  is then refused later instead of at once, and finished requests stay in memory. The third
  lets OkHttp follow redirects, and OkHttp does not get to see any here. T38 tests this
  setting with the image client.
- Nine defects were planted in the new rule of the cookie jar. `check_cookies.py` noticed
  all of them. Its comparison covers 117 cases, 30,000 generated ones and each pair of a
  host and a `Domain` that a rule of the Public Suffix List can decide, 123,358 in all.
- 3,084 single changes were made to a report: each value changed once and each member
  removed once, with 12 samples from every long list. 2,978 were noticed. Of the other
  106, 72 concern attributes of cookies that their case does not ask for. 34 concern the
  fixture: ports that no request names, numbers of connections, releases that nothing
  waits for, and fields of the host app's own request besides its cookie and password.

## Not established

- Cookies that outlive the process, and how a session recovers after a failed clear
  (T48).
- A limit on the line before a chunk. T54 added limits on the number of cookies and of
  waiting requests, and on memory as a whole.
- Real HTTP and SOCKS proxies, and services on the internet with public certificates.
- Navigation containment ([T44](android-navigation-verification.md)), and a renderer or a
  sandbox that dies ([T46](android-process-loss-verification.md)).
- Libraries that send requests by themselves.
- Other WebView versions and physical devices.
- iOS, which has [its own evidence](ios-service-verification.md) (T43).

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
pnpm run test:native-bundle
python3 native/android/build_t40.py
python3 native/android/check_cookies.py
python3 native/android/verify_t42_services.py
```

`run_t42_services.py --run first` and `--run repeat` collect new reports. They
need the ownership record described in the
[T36 verification](android-host-runtime-verification.md#reproduce). Verifying the
retained reports needs no device.
