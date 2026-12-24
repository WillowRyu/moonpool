# Temporary helpers for the unfinished part of T43

T43 was paused on 2026-12-24 at the maintainer's request. These scripts check the
providers and services while they are being finished, and this file has what is measured
but not yet written down elsewhere.
**Delete this folder before T43 is merged.** Nothing else uses it and no report pins it.
[HANDOFF.md](../../../HANDOFF.md) has the next steps.

| File | What it does |
| --- | --- |
| `desk.py`, `Main.swift` | Compile `NativeHTTP` and `ServiceCases.swift` for macOS and run the merged cases against the fixture. Used by the next two. |
| `second_look.py` | Lists what differs from the case files, the open connections and the registrations. `second_look.py C06` runs only the cases whose id starts that way. All of them take 20 seconds. |
| `defects.py` | Plants 126 defects, each into its own copy of `NativeHTTP`, and runs the cases on every copy, six at a time. All of them take nine minutes. `defects.py 17 40` runs two of them. |
| `cookie_defects.py` | The same for 114 defects of the cookie jar, the dates and the Public Suffix List, with the cases of `check_t43_cookies.py`. |
| `sim_defects.py` | The same for 31 defects of the providers, the services and the loader in the app, and three runs without a defect. It needs the booted simulator: `on_simulator.sh "python3 -B native/ios/unfinished-t43/sim_defects.py"`. |
| `on_simulator.sh` | Boots the owned simulator, runs the given commands and always shuts it down. |
| `alter.py` | Changes a report in many small ways and lists what its verifier does not notice. |

Builds go to `build/`, which Git ignores.

## Planted defects so far

`defects.py`, first run: 91 of 126 were noticed, 32 were missed and three did not compile.

- 17, 19, 20, 22, 23 and 24 are noticed since new steps were added or the defect was repaired.
- 33, 39, 46, 47, 53, 54, 59, 63, 65, 66, 67, 70, 73, 94, 114, 117, 118, 121 and 122 have
  a new step, a new check or a repair as well, but **have not run again**.
- 55 and 58 show only on the simulator (`sim_defects.py` 25, 27 and 28).
- Eight change nothing that can be seen. 30: the count while reading ends the request
  first. 41: there is no password anyway. 52: the first header was admitted before. 79 and
  86: the fence refuses these requests too, a little later. 99: the kernel refuses these
  URLs before. 105: `URLSession` treats an empty body like none. 125: every URL of the
  fixture has a query.

Of `cookie_defects.py` only number 0 has run, and it was noticed. `sim_defects.py` has not run.

## Measured, for the two verification documents

All with the classic loader, on macOS 27.0.1 and the iOS 26.4.1 simulator, unless it says
something else.

- Only `GET` and `HEAD` are repeated after a broken answer. With one trust question for
  each request, one arrives.
- A `401` with `Basic`, `Digest` or `NTLM` leads to one repeat, with `Bearer` or no scheme
  to none. For `Negotiate`, iOS 26.4.1 repeats without asking. A `408`, `421`, `425`, `429`
  or `503` leads to none. A `407` is an error.
- The header is delivered with the first byte of the body if the type is, for example,
  JSON. Without a type, or with `text/plain`, it needs 512 unpacked bytes or the end.
- The metrics come before the end and have the header of the first answer, except for a
  `407`, a `204` with chunks and two different locations.
- Every coding is unpacked. 421 bytes of Brotli gave 1 GB. A `gzip` body that is cut or has
  a wrong checksum counts as complete, and one of seven plain bytes gives a `200` with `""`.
- A body shorter than its `Content-Length` is an error. One cut between two chunks is not.
- Two different `Location` fields are a failure without cookies. Bytes from 0x80 on arrive
  as Latin-1. `multipart/x-mixed-replace` is taken apart.
- While a body is sent, progress counts only for about each MiB. An endless field of the
  header took 1.4 GB.
- After one login, `URLSession.shared` sends the password with every later request of the
  host app. `HTTPCookieStorage.shared` and the default web store share no cookies.
- **Connection of a `101`.** It was still open 148 seconds after the request had ended, on
  macOS. Refusing or cancelling the answer, `invalidateAndCancel`, `becomeStream` and
  `Connection: close` do not close it. The other loader closes it.
- **Other connections.** A session that is never invalidated keeps its connection: 104 were
  open after the cases C02, C03 and C06. With `finishTasksAndInvalidate`, 20 requests that
  were cancelled at the header, at the first byte or at the last byte of 10 bytes, 3 MiB or
  30 MiB left none, with both loaders.

Time limits with the real numbers on the simulator. Every case ended with `network`:

| Service | Time |
| --- | --- |
| Never answers, stops in the body, or a `204` that promises chunks | 40.7 s |
| Accepts the connection and never does TLS | 40.5 s |
| Sends one byte of the header every 5 s (Android: 120.8 s) | 40.7 s |
| `gzip` with an endless name and no type, 1 KiB every 5 s | 40.7 s |
| Never reads a request body of 16 MiB | 40.5 s |
| A `401` after 28 s, then silence | 68.1 s, two requests |
| One byte of the body every 5 s, an endless `100` or an endless `103` | 120.9 s |

Memory of an endless `gzip` name, for the image client: on iOS 26.4.1 1 MiB took 67 MB,
16 MiB 109 MB and 200 MiB about 140 MB. On macOS 27.0.1 8 MiB took 41 MB and 16 MiB 1 GB.

The scripts and raw results of these measurements are on the maintainer's Mac in
`native/ios/local-results/t43-work`, which Git ignores.
