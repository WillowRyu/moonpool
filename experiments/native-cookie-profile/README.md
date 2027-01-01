# C04 cookie profile tests

The `c04-3` JSON corpus covers all 89 profile rows as 129 independent cases.
Seven cases came from the [2026-11-13 review](#review-fixes), four with
[`c04-2`](#c04-2-the-suffix-of-the-request-host) and 16 with
[`c04-3`](#c04-3-how-many-cookies-a-jar-holds).
Alternatives have letter suffixes and start with a fresh app jar. Expected
results come from the profile.
[Profile and cases](../../docs/native-cookie-c04-profile.md#4-expected-vectors),
[JSON corpus](vectors.json)

## Run the tests

Use Python 3.13 and JDK 17. The Swift subject also needs macOS with the Xcode
Swift 6 toolchain, and no simulator. Prepare the pinned `public_suffix_list.dat` using the
profile's download and checksum command. From the workspace root, run the whole
corpus or select a row and all its variants. `--subject` is required, so a
baseline run is never mistaken for a reference run. Repeat it to run several
subjects in one invocation.
[PSL snapshot](../../docs/native-cookie-c04-profile.md#public-suffix-list-snapshot)

```sh
python3 -B -m unittest discover -s experiments/native-cookie-profile -p 'test_*.py'
python3 -B experiments/native-cookie-profile/check.py --subject reference --psl /path/to/public_suffix_list.dat
python3 -B experiments/native-cookie-profile/check.py --subject reference --psl /path/to/public_suffix_list.dat --case E01
python3 -B experiments/native-cookie-profile/check.py --subject swift --psl /path/to/public_suffix_list.dat
python3 -B experiments/native-cookie-profile/check.py --subject reference --subject swift --generated 20000 --psl /path/to/public_suffix_list.dat
python3 -B experiments/native-cookie-profile/check.py --subject baseline --psl /path/to/public_suffix_list.dat
```

Exit status `0` means the selected cases pass, `1` reports behavioral
assertion failures or a difference between the two ports, and `2` reports setup
errors such as a mismatched PSL digest or a case with no assertions.
Run this isolated experiment separately from `pnpm run check`.

## Reference parser

`reference/java/src` is the reference for the shared parser in ADR 0027. Android
and iOS port it and run this corpus. The [Swift port](#swift-port) is the first. It uses only the JDK. The runner
compiles it with no classpath and `-Xlint:all -Werror`, so a dependency cannot
slip in. Callers pass the request host, the percent-encoded path and the time
in epoch seconds. The jar has no clock, I/O or platform cookie API. The broker
still checks that each URL is an approved HTTPS service origin.

| File | Role |
| --- | --- |
| `CookieJar.java` | Folded-field split, D1 parsing, D2 domains, D3-B identity, D4 paths, D5 expiry, D6 prefixes, D7 `SameSite`, D8 order, D9 ignored attributes, D10 number of cookies, script read and set |
| `PublicSuffixList.java` | Strict UTF-8 loading of both sections, and the PSL formal algorithm |
| `CookieDate.java` | RFC 6265 §5.1.1 dates with hand-written calendar arithmetic |
| `Punycode.java` | RFC 3492 encoder for Unicode PSL labels |
| `Ascii.java` | ASCII-only case and whitespace helpers |

The desktop adapter invokes `CorpusReplay`, which the Android probe also
compiles. It uses `URI.getRawPath()` for synthetic fixtures, supplies each
step's `now` and returns JSON observations. A `jar` snapshot does not remove expired entries, so the corpus
sees what `header` and `read` removed. `ReferenceSelfTest` runs before the corpus
and checks each building block against an independent source:

- RFC 3492 samples, and every Unicode PSL label against `java.net.IDN`.
- The ICANN and PRIVATE rule counts, and public suffixes for wildcard, exception, A-label and implicit-rule hosts.
- RFC 6265 date forms and rejections, and the calendar against `java.time` for every month from 1601 to 9999.
- The folded-field split against both brokers' regex, including 200,000 seeded inputs.
- Canonical request hosts, including an IPv6 literal with and without brackets, and one shared table of
  accepted and refused hosts from contract §2.

It also prints a SHA-256 digest of the canonical PSL rules, which the runner
compares with the Swift port's. The self-test exits with status 3 for failed checks, which the runner reports as
status 1. Any other JVM failure is a setup error.

Two choices keep the iOS port from drifting:

- **Own Punycode.** iOS has no IDNA API. The JDK's IDNA2003 tables (Unicode 3.2)
  reject one label of the pinned snapshot, Balinese `ᬩᬮᬶ`, unless unassigned code
  points are allowed. Both SDKs encode labels the same way, and the self-test
  compares all 493 Unicode labels with the JDK's result.
- **ASCII whitespace in the split.** The brokers split folded fields with
  `,\s*(?=[^;,=\s]+=)`. Java's `\s` is ASCII-only, but `NSRegularExpression`
  matches Unicode spaces. On macOS Foundation (Swift 6.3.1) the retained iOS split
  turns `a=1,<U+00A0>b=2` into `a=1` and `b=2`. Java keeps `<U+00A0>b=2`, which
  D1 then rejects. The reference uses Java's ASCII set, which the maintainer
  accepted on 2026-11-13 as part of ADR 0027 rule 1 and contract §4. This byte
  sequence has not been checked on a device, and whether `URLSession` passes
  U+00A0 through is unknown.

## Reference result

On 2026-11-13, two runs on Zulu JDK 17.0.18 and Python 3.13.3 produced identical
output. **All 102 cases and 236 assertions passed**, and the self-test passed
552 checks. The later IPv6 host fix added 15 checks. With the review cases and the canonical host table, the
current self-test passes 594.

Eleven mutated copies, each breaking one rule, all exited with status 1 and failed
the expected cases:

| Rule broken | Failed |
| --- | --- |
| Public-suffix check skipped | D04, D05, D08, D09, D11, D12, D13 |
| `Expires` not capped at 400 days | P10, E08a |
| Expired entries kept for header selection | E01a |
| `__Host-` accepts a default root path | X07a, X07b |
| Case-sensitive prefix check | X01b, X02b, X02c, X04a, X04b, X07a, X07b, X08a, X08b, X09b |
| Identity without the host-only flag | I01, I04, I05a, I05b, I06, O02, O03 |
| Replacement gets a new creation order | P02, O01, O02, U02, U03a, U03b |
| First valid `Max-Age` wins | E12b |
| IP hosts accept partial `Domain` values | D06a, D06b |
| Wrong Punycode digit | 361 of 552 self-test checks |
| Split without a name before `=` | 7 of 552 self-test checks |

On 2026-11-16 the research brokers compiled these reference sources and used
the same verified PSL. The paired reports replay the full corpus inside each
app and rerun all 63 original HTTPS scenarios plus eight C04 scenarios.
[Paired C04 evidence](../../docs/native-cookie-c04-broker-verification.md)

## Swift port

`reference/swift/src` ports the Java reference file by file for the iOS SDK. It
uses only the Swift standard library. The runner rejects any `import` in these
files and builds them as their own module with Swift 6 language mode and
`-warnings-as-errors`. Foundation is where the retained iOS split diverged, so
the port does not use Foundation text APIs.

Swift's `String` compares, splits and matches prefixes by `Character`, with
Unicode canonical equivalence. The port works on UTF-8 bytes wherever Java works
on chars. Every split point and comparison involves only ASCII bytes, so both
ports cut the same text.

Under `reference/swift/test`, one harness runs the self-test or the corpus
adapter. The self-test uses sources independent of the port:

- RFC 3492 samples, PSL rule counts and public suffixes, and request hosts, as in Java.
- RFC 6265 dates and the calendar against Foundation's Gregorian calendar.
- The split against an `NSRegularExpression` that spells out Java's ASCII `\s`, with 200,000 seeded inputs.

Apple platforms have no IDNA API, so the Unicode PSL labels are checked through
the rules digest. The runner fails if it differs from the Java reference's.

The adapter reads fixture URLs the way an iOS adapter should:

- **`URL.host(percentEncoded: true)` for the host.** `URLComponents.host` decodes
  an A-label to Unicode. It turns `shop.xn--55qx5d.cn` into `shop.公司.cn`, and
  `percentEncodedHost` percent-encodes that Unicode. The retained iOS broker uses
  `URLComponents.host`, while Android's `URI.getHost()` keeps the A-label. The
  reference's `Request.of` rejects a non-ASCII host, so that mistake stops a run
  with a setup error. D11 alone cannot catch it in a broker: a cookie rejected
  for a mangled host looks the same as one the PSL rejected.
- **IPv6 brackets restored by the jar.** `URL.host` drops them and
  `URI.getHost()` keeps them. `Request.of` now adds them in both ports, so
  `[::1]` names the same host.
- `URL.path(percentEncoded: true)` for the D4 path, which keeps `%2F`.

## Port comparison

With both `--subject reference` and `--subject swift`, the runner also compares
every observation of every case between the two ports. That includes jar fields
no expected value names. `--generated N` adds N seeded cases with no expected
values. Each case uses one family of related hosts, such as `example.com` and its
subdomains, `co.uk`, `www.ck`, an IP and `[::1]`. Steps receive, send, read, snapshot
and set cookies over boundary attributes, D1 rejections and delays up to the
400-day cap. Only agreement between the ports is checked.

## Swift result

On 2026-11-13, with Swift 6.3.1 and the macOS 26.4 SDK, **the Swift port passed
all 102 cases and 236 assertions**, and its self-test passed 75 checks. Both ports
reported 10,414 canonical PSL rules with the same digest,
`94796a25c73fe70eaaa66ca2e6677b7d59ed6ac32d9a497b991bc0b323ffe8a4`.

Comparing the ports found **0 differences** over the corpus and 20,000 generated
cases with the default seed, and over 100,000 with seed 1. Two runs of all three
subjects produced identical output. The baseline stays at 52 of 102.

In the 20,000 default cases, 7,950 of 32,517 header steps carried a cookie and
2,465 carried two or more. Snapshots held 1,165 domain cookies, 1,269 persistent
cookies, 545 `HttpOnly` cookies and 787 cookies on `[::1]`. `__Host-` cookies are
rare, with one stored.

Two mutated Swift copies show what each layer catches:

| Swift change | Corpus | Self-test | Port comparison |
| --- | --- | --- | --- |
| `Domain=.` rejects the line instead of falling back to host-only | 102/102 passed | Passed | 1,352 differences, status 1 |
| IPv6 brackets not restored | Not reached | 2 checks failed, status 1 | Not reached |

The self-test runs first, so the second copy stopped before its corpus run.

The retained iOS regex split 2,616 of the 200,000 seeded inputs differently
from the reference. The seeded alphabet includes U+00A0.

## Review fixes

A review of `79c0551` kept the `c04-1` policy and found two defects that both
ports shared. Both decide which service receives a cookie or which response can
delete one, so they concern SPEC §9. The cases below were added first and failed
on both ports, then both ports were fixed.

| Finding | Case | Fix |
| --- | --- | --- |
| P1. A trailing dot hid the PSL. From `a.github.io.`, `Domain=github.io.` became a domain cookie sent to `b.github.io.`, because the empty last label matched no rule | D14a, D14b, D14c | Remove one trailing dot for the lookup and restore it in the result. Any other empty label makes the whole name a public suffix |
| P2. A 1025-octet `Domain` bypassed `__Host-`. D1 skipped the attribute before `domainPresent` was set, so the cookie was stored and a matching `Max-Age=0` line deleted an existing `__Host-sid` | X10a, X10b | Record that `Domain` appeared before the length check |

Also added from the review:

- **P13.** One field `a=1,` HTAB, space `b=2,` U+00A0 `c=3` sends `a=1; b=2`. It checks
  ASCII-only split whitespace and the D1 line check together.
- **D15.** An A-label `Domain` cookie is stored and sent to a subdomain. D11 only
  expects a rejection, so a mangled host could pass it.
- **`secure` in snapshots.** Both adapters report the stored `Secure` flag. P01
  and U02 check `false`, and X01a, X02a and U02 check `true`.

D14c was not in the review. Foundation's `URL.host` accepts `a.github.io..`, while
`URI.getHost()` and OkHttp reject it. The empty-label rule keeps such a name from
naming a domain cookie. That rule alone also stopped D14a and D14b, so a Swift copy
without the trailing-dot removal still passed the corpus and failed only the
self-test. It also rejected `Domain=example.com.` from `a.example.com.`. D14c pins
that positive case. Generated cases now include a trailing-dot host family, and
`Domain` values ending in a dot or over 1024 octets.

After the fixes, two runs of all three subjects produced identical output. **Both
ports passed 109 cases and 254 assertions.** The self-tests passed 574 checks in Java
and 82 in Swift. The port comparison found 0 differences over 20,000 generated
cases and over 100,000 with seed 1. The baseline passes 53 of 109.

| Mutation | Corpus | Self-test | Port comparison |
| --- | --- | --- | --- |
| Swift stores every cookie with `secure` false | X01a, X02a, U02 failed | Passed | 505 differences |
| Swift adapter takes the host from `URLComponents.percentEncodedHost` | D15 failed, D11 passed | Passed | 415 differences |
| Swift without the trailing-dot removal | D14c failed | 2 checks failed | Not reached |
| Java records `Domain` after the length check | X10a, X10b failed | Passed | 4 differences |

The third row's corpus result comes from a copy with the self-test bypassed.

### For the broker ports

The review also asked the brokers to take the host and path from the request they
actually send. Desktop checks confirmed that the inputs differ by API:

| Input | `URI` (this adapter) | OkHttp `HttpUrl` | Foundation `URL` |
| --- | --- | --- | --- |
| `/admin/%2e%2e/public` path | Kept | `encodedPath` is `/public` | Kept |
| `[0:0:0:0:0:0:0:1]` host | Kept with brackets | `::1` | `0:0:0:0:0:0:0:1` |
| `a.github.io..` host | Rejected | Rejected | Accepted |

Each broker must use one canonical host for the approval check, cookie
selection and storage. That host and the D4 path must come from the request on
the wire. The paired run should record the path the server received beside its
`Cookie` header, and tell `%2F` apart from `/`. The jar restores IPv6 brackets,
but it does not compress an expanded IPv6 literal. Whether the iOS broker should
compress it to match OkHttp is open for the broker port. These are not jar
changes, so they wait for the broker step.

### Canonical request hosts

The follow-up review found that hosts outside the canonical form reached the jar as
DNS names. Foundation accepts `a..example.com`, and the jar stored a
`Domain=example.com` cookie from it. Foundation and OkHttp pass `127.0.0.1.`, and the
jar sent a `Domain=0.0.1.` cookie from it to `10.0.0.1.`. Both ports reproduced
both cases. OkHttp and Foundation also pass `127.1` and `0x7f.0.0.1` through, which
resolvers commonly read as IPv4. `010.0.0.1` is refused too, because a leading zero
can be read as octal. Resolver behavior was not measured on a device.

The maintainer accepted refusing these targets on 2026-11-13. Contract §2 and
ADR 0027 record the rule. `Request.of` now throws for a DNS name with an empty
label other than one trailing dot. It also throws for a host whose last label is a
number but which is not four decimal octets without leading zeros and a trailing
dot. The broker must apply the same check before approval. Both self-tests share
one table of 7 accepted and 13 refused hosts. All 13 refusals failed on both
ports before the check, and pass after it. The Java `URI` fixture already rejects
these hosts, so the corpus cannot carry them, and the self-tests check them instead.

## c04-2: the suffix of the request host

Accepted on 2026-12-24, after the security review of T42. The jar asked only whether
the `Domain` itself is a public suffix, so `review.asia-northeast3.run.app` could set a
cookie for `run.app` and with it for the hosts of other owners. D16a to D16d came first.
D16a to D16c failed on both ports and on the jar of the Android library. All three now
compare the `Domain` with the suffix of the request host. This concerns SPEC §9.
[Rule D2](../../docs/native-cookie-c04-profile.md#d2--domain-attribute-and-public-suffixes-9)

With JDK 17.0.15 and Swift 6.4, both ports pass 113 cases and 263 assertions. The
self-tests pass 597 checks in Java and 105 in Swift, with three new hosts in their table
of suffixes. The port comparison finds 0 differences over 20,000 generated cases, some of
them now with hosts below `run.app` and `kawasaki.jp`.

`native/android/check_cookies.py` compares the Kotlin jar with the Java reference. Each
name that a rule of the list could decide on, and a host below it, try to set a cookie for
that name and for all names above: 123,358 pairs, 0 differences. The same pairs were
compared once with a third reading of the list and the wording of Chromium, which asks
whether the host and the `Domain` have the same registrable domain. It decides all of them
alike. `c04-1` accepted 11,131 that it rejects. Nine defects planted into the new rule of
the Kotlin jar were all noticed.

The baseline broker was not run again. The retained T28 reports are verified against the
corpus in their own source archives.

## c04-3: how many cookies a jar holds

Accepted on 2027-01-01 with the limits of T53: 180 cookies for a domain and 1,000 in all, and the
one goes that was not used for longest. L01 to L14 came first. 14 of these 16 cases failed on
both ports and on the jars of the Android and the iOS library. L09 and L13 passed, because they
check that no cookie goes too many. This concerns SPEC §9: a script must not push out a cookie
with `HttpOnly`.
[Rule D10](../../docs/native-cookie-c04-profile.md#d10--how-many-cookies-a-jar-holds)

With JDK 17 and Swift 6.4, both ports pass 129 cases and 323 assertions. `--generated N` now also
makes N cases for jars that hold one to four cookies for a domain and one to seven in all, so a
short case reaches the rule often. The comparison finds 0 differences over 20,000 cases of each kind.

`native/android/check_cookies.py` and `native/ios/check_t43_cookies.py` compare the two libraries
with the Java reference, over 20,000 cases of each kind and the older ones, also with 0
differences. 34 defects were planted into the Kotlin jar and 36 into the Swift one, one at a
time. All but one were noticed. With the last one the Swift jar never forgot an earlier use, so it
grew with every request. `check_t50_sessions.py` now notices that too.

Unlike the reference, the libraries find the cookie that has to go without looking through the
jar. One response of 256 KiB can hold 52,425 cookies. Looking through 1,000 cookies for each of
them took the Kotlin jar 0.7 seconds on the development machine, and the other calls of the app
wait for that. Now it takes 18 ms there and 92 ms in the Swift jar. Without the rule it was 10
and 40 ms.

## Dependencies

The runner reuses the comparison experiment's
`local-results/deps/okhttp-jvm-5.5.1.jar` and its published `.sha1` file. It finds
`com.squareup.okio:okio-jvm:3.18.1`, `org.jetbrains.kotlin:kotlin-stdlib:2.2.21`
and `org.json:json:20250517` in the same directory or the local Gradle cache.
On a fresh checkout, place the exact Maven Central JARs in that directory.
[Comparison dependency setup](../native-cookie-parser-comparison/README.md#rerun-step-1)

The verifier checks the corpus's PSL SHA-256 before launching the JVM. It
compiles the retained Android research `Broker.java` from `c428179` into a
temporary directory.
The adapter calls the broker's existing fold/split, store, header selection and
script cookie operations with fixture inputs. It uses in-memory jars and makes
no HTTP requests. The baseline broker stores host-only session entries and
has no PSL or expiry clock. The reference subject needs only `org.json`, for its adapter.
[Baseline broker source](../native-http-broker-probe/android/app/src/main/java/org/moonpool/httpbroker/Broker.java)

## Fixture format

- `t0` is `2026-11-11T00:00:00Z`. An `at` value sets the clock to that many seconds
  after `t0` and stays in effect through subsequent steps in the same case.
  The default request URL is at the top of the corpus.
- `receive` supplies ordered `Set-Cookie` field values. `{repeat:x:4095}` expands
  to 4,095 copies of the ASCII byte `x` in the size-boundary cases. In a list of fields or
  steps, `{ "each": "c{i}=1; Path=/c", "i": [1, 180] }` stands for 180 items, with the numbers 1 to
  180 in place of `{i}`.
- `header` compares the exact ordered `Cookie` string. An empty string means
  the request carries no cookie header. `read` compares the ordered script-visible
  array. `set` checks acceptance of structured fields without fixing a bridge error code.
- `jar` compares all stored identities and values, and any named flags or
  expiry metadata, including `secure`. Entry order is checked through `header` and `read`.
  An explicit `expiresAt: null` expects a session cookie. A date is an absolute UTC instant.
- `count` compares the number of cookies in the jar, where naming all of them would say less.

## Baseline result

On 2026-11-11, two runs of the reviewed corpus on Zulu JDK 17.0.18 and Python
3.13.3 produced identical output. **52 of 102 cases passed and 50 failed**
across 236 assertions (139 passed, 97 failed). The baseline broker source is from `3cbb97a` and has
SHA-256 `353b295e702f30994bc298d2a910b18fee4cbae2c0ae4c3665d051841c595081`.

| Case | Expected | Observed on the retained broker |
| --- | --- | --- |
| P04 | A raw control byte rejects the whole line | Stores and sends `a=1` |
| P06b | Reject the line with a non-ASCII attribute and send `keep=1` from the same response | Sends `a=1; keep=1` |
| D01 | `Domain=example.com` matches approved hosts in that domain | Rejects the cookie |
| I01 | Host-only and domain entries coexist and send `a=1; a=2` | Keeps and sends only `a=2` |
| A05 | `Path=/a` excludes a request to `/a%2Fb/c` | Sends `a=1` |
| E01a | Replace at `T0+30s`. Send at `T0+89s` and expire before selection at `T0+90s` | Still sends the replacement at `T0+90s` |
| E01b | Expire before a script read 60 seconds after receipt | Still returns the cookie |
| E08a, E08b | Cap expiry at 400 days after the replacement received at `T0+30s` | Stores the replacement as a session cookie |
| X09b | A prefixed expiry without `Secure` preserves the entry | Deletes it |

The passing controls include P01 (host-only default path), P11 (folded comma
and `HttpOnly`), D05 (exact suffix), D06a (exact IP), and O01 (replacement
keeps creation order). Rerunning with `--subject baseline` on 2026-11-13 gave the
same totals. The [reference result](#reference-result) passes all 102 cases.
Paired native evidence is pending.

On the 109-case corpus after the review, the baseline passes 53 cases and 149 of
254 assertions. It passes P13, D14a, D14b, X10a and X10b because it rejects every
`Domain` other than the request host. It fails D14c and D15, which need domain
cookies, and P01, X01a, X02a and U02, because its adapter reports no `secure` flag.
