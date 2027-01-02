# Session handoff

> Read this at the start of a session; update it whenever a step completes.
> Last updated: 2027-01-02. The maintainer switched to agent-led implementation
> and requested small tasks with an easy Korean explanation after each task.
> The agent now writes tests and implementation; manual typing and learning
> review are no longer prerequisites. Local study mode is off.
> T01–T21 complete: browser v0.1 milestone; see docs/v0.1-conformance.md.
> T20 baseline: 1131 tests / 39 files, root/lab typecheck, lint and both builds pass.
> Chrome 156 dev, isolated native transport, and final built-preview evidence recorded.
> Multi-Portal research published as 00c0c63 / 76bc212; remote confirmed in sync.
> ADR 0022 accepted revision published as 0397b70; remote confirmed in sync.
> Read docs/implementation-plan.md for T01–T21, dependencies, and spec decisions.
> Current checkpoint: T22–T27, T29–T34 and T36–T55 complete (32/44); T28 host baseline recorded; T35 bundles run on Android and iOS; T38 part 1 (Android loader) merged and pushed, ADR 0037 accepted; T38 part 2 (store gate) verified, merged into master and pushed, ADR 0038 accepted; T38 part 3 (image routes) verified, merged into master and pushed, ADR 0039 accepted; T39 part 1 (iOS loader) verified, merged into master and pushed, ADR 0040 accepted; T39 part 2 (iOS store gate) verified, merged into master and pushed, ADR 0041 accepted; T39 part 3 (iOS image routes) verified, merged into master and pushed, ADR 0042 accepted; T40 (Android guest bridge) verified, merged into master and pushed, ADR 0043 accepted; T41 (iOS guest bridge) verified, merged into master and pushed, ADR 0044 accepted; the simulator part of the iOS 27 check before T45 is done, its iPhone part is put off until T60 at the latest; T42 (Android providers and native cookie/HTTP services) verified, merged into master and pushed, ADR 0045, ADR 0046 and cookie profile c04-2 accepted; T43 (the same on iOS) verified, merged into master and pushed, ADR 0047; the accepted exception for a lost first store (SPEC §8.2) on Android verified, merged into master and pushed, ADR 0048; T44 (navigation containment and `portal.close` on Android) verified, merged into master and pushed, ADR 0049 proposed; T45 (the same on iOS) verified on the simulator, merged into master and pushed, ADR 0050 proposed, the check on an iPhone put off; T46 (lost processes and hidden Portals on Android) verified, merged into master and pushed, ADR 0051 proposed; T47 (the same on iOS) verified on the simulator, merged into master and pushed, ADR 0052 proposed; T48 (the contract of the storage, and accounts) decided, merged into master and pushed, ADR 0053 and ADR 0054 accepted; T49 (that storage on Android) verified, merged into master and pushed, ADR 0055 proposed; T50 (the same on iOS) verified on the simulator, merged into master and pushed, ADR 0056 proposed; T51 (a hostile mini app on Android, and a release build) verified, merged into master and pushed, ADR 0057 proposed; T52 (the same on iOS) verified on the simulator, merged into master and pushed, ADR 0058 proposed; T53 (the measurements and limits for pools and resources) decided, merged into master and pushed, ADR 0060 to 0062 accepted; T54 (those limits and the pool on Android) verified, merged into master and pushed, ADR 0063 and 0064 proposed; T55 (the same on iOS) verified on the simulator, merged into master and pushed, ADR 0065 proposed; T56 and T57 (a mini app in a host app, Android) done for an example app alone, on the branch `feat/example-host-app` and not in master, ADR 0067 proposed; a real host app has to be named by the maintainer; next T58, the same example on iOS. The maintainer wants each finished task merged into master without a question (2026-12-24).
> T28 C04 completed in both isolated brokers on 2026-11-16. Each device passed
> 109 C04 cases / 254 assertions and 71 broker scenarios after the IPv6
> registration fix. C04 source commits are 5768793 and d310461.
> C09 browser-path pair collected on 2026-11-16 using accepted store admission.
> Same-host static redirects reached denied endpoints on both platforms.
> C09 follow-up native loader blocked all forbidden redirect targets. The
> Android retained worker served cached HTML with its network blocked.
> C09 probe commits are 031c5ea and 910725b. On 2026-11-17 the Android
> host-data and srcdoc worker queries both returned InvalidStateError.
> Known retained workers still served cached HTML with page scripts disabled.
> All five cold checks refused guest execution with unknown evidence.
> On 2026-11-24 the Android worker-prevention probe passed two collections.
> Both controls activated root and subpath workers. Guarded pages blocked all
> eight attempts. Two managed cold checks loaded; four unknown checks refused.
> The original marker survived all six checks. The review fixes passed two
> further collections with eight cold checks and a refusal of an old record.
> The initial reports replay from the bundled source archive. Two inherited
> context collections confirm worker-src on about:blank and srcdoc.
> The initial about:blank service-worker call rejects even in the control.
> Two Android ownership collections show a second same-app native lookup
> can store a cookie under deny and change the shared policy. Their retained
> checks now require stored and validate the archived source hashes.
> Two Android C10 retirement runs destroy A1/A2 when A's recheck detects
> a cookie. A3/A4 refuse before load, the original B document continues and
> A's marker survives. Two paired iOS runs match this sequence using both
> cookie sources and release the corresponding WKWebViews.
> The iOS review fixes passed two further collections with weak-release
> expectations, a tested Swift presence rule and page-generated tokens.
> Two Android writer-order runs hold a coordinated writer through the
> first guest script and hold admission until a preceding write completes.
> Two paired iOS runs match both orders using the two native cookie sources.
> The reviewed runs verify callback, readback and inspector entry separately
> and re-read the exact Android marker after refusal.
> Earlier C09/C10 reports, probes and notes were published through 68a5bc8 on master.
> The writer audit and paired C09 frame evidence are recorded in 8b688c9 and 5c13aa3.
> The repository writer audit records the evidence required at T38/T39 and T56.
> Two Android C09 generated-frame runs block blob/data frames with
> frame-src while the same-origin control frame still executes.
> The reviewed Android runs use separate parent documents, distinct
> script-start and worker evidence, and retained outcome expectations.
> Two paired iOS C09 runs refuse data frames and allow the same-origin blob
> frame under the candidate header. The worker policy blocks workers in the
> ordinary and blob frames. Read docs/ios-local-document-frames-verification.md.
> The iOS review follow-up collects worker results and CSP events independently
> in both probes. Two new runs per platform pass. iOS pair verification checks
> independent stores and tags, matching build and runtime, and the data scheme.
> The Android verifier requires a boolean CSP trust flag. Two explicit-origin
> collections per platform refuse blob/data frames and allow the ordinary frame.
> A same-app iOS self comparison preserves the observed blob start.
> Paired inherited-frame runs show that initial about:blank and srcdoc start
> with the parent origin and receive enforcing worker-src refusals on both
> platforms. Read docs/native-inherited-frames-verification.md.
> The inherited-frame review fixes verify Android's two runs together and
> pin the retained child capability observations on both platforms.
> Two later about:blank runs per platform prove replacement of a served
> same-origin child and observe the inherited worker policy after navigation.
> The later-navigation review fixes give the replacement and worker probe
> separate deadlines and verify the order of the two control loader receipts.
> The 2026-12-02 Android existing-store follow-up passed 12 cold checks.
> Two new cases refused before guest load: a matching worker record with
> a stored cookie, and a cookie-free profile with the other origin's record.
> Both runs preserved every IndexedDB marker and the retained test cookie.
> Two later srcdoc runs per platform confirm replacement of an existing
> iframe document and inherited worker refusal with zero script receipts.
> Both artifacts also pass a fresh later about:blank check.
> The paired C09 SharedWorker runs show enforcing worker-src in an iOS
> same-origin frame. Both tested Android frames lack the constructor.
> Dedicated worker controls run on both platforms. Both devices stopped.
> The common C09 frame policy draft maps the measured frames and workers.
> The ordinary child network check passed two pairs on each platform.
> All children decoded the native image. Guarded direct fetches had zero receipts.
> The December 2 cleanup removed both dedicated devices and temporary outputs.
> Fresh dedicated devices on December 4 passed two C10 unknown-retirement
> runs and one present-cookie control per platform. A's views retire while
> B's original document and A's IndexedDB marker survive. Both devices stopped.
> The paired host locality runs retain H and U's original HTTPS documents
> through A's unknown retirement. Twenty-four server receipts confirm each
> control sends only its own cookies. iOS exposed the second cookie in the
> document read after the HTTPS response. Both owned devices stopped.
> The initial srcdoc image and fetch check passed on both engines.
> Two pairs per platform also passed in the initial about:blank document.
> The C09 image and fetch passed after navigation of a served child to about:blank.
> Both platforms also passed after assigning srcdoc to an existing served child.
> The registered image and direct fetch check passed in a served same-origin grandchild.
> The served-child XMLHttpRequest check passed on both platforms.
> The served-child beacon, WebSocket and EventSource checks passed on both platforms.
> The two same-host child image redirects passed with native final-hop decisions.
> The composed served-child policy passed cold readmission on eight managed stores.
> Eight matching stores with an actual cookie refused guest load and preserved their data.
> Nested and srcdoc-replacement XHR passed on both platforms. The revised
> host-only audit also counts unsupported HTTP methods before dispatch.
> XHR after navigation to about:blank and both initial inherited XHR cases passed.
> Beacon passed in the served child replaced by about:blank or srcdoc.
> Across both platforms all 16 calls returned true. The eight guarded runs
> produced local enforcing events and zero tagged POSTs in the raw server log.
> Three more Beacon paths passed on both platforms with 24 captures. XHR
> and Beacon now have paired evidence for the same six document paths.
> WebSocket and EventSource added 80 captures and reached the same six paths.
> Native image redirects now pass in both replacement documents. Sixteen
> captures match 72 HTTPS receipts with zero denied final-hop arrivals.
> Initial and nested image redirects add 24 captures and 108 HTTPS
> receipts, completing paired coverage of the six fixture paths.
> Four C10 failed-policy-readback runs retire only A and preserve the H/U
> controls, B's live document and A's IndexedDB marker.
> Eight C11 cold admissions refuse when the matching store binding is
> withheld. A later exact reopen reads the original marker in all eight.
> A C11 reset failure leaves only A unavailable and fences old work.
> Both isolated brokers passed their 72-scenario suites with 301 original rows.
> Two C11 process captures per device show both cookie classes after a
> Portal rebind, then an empty fresh in-memory owner after a process start.
> The C12 fixture client replays login, read, 404, 302 and reset outcomes
> from the two retained broker reports. The live Portal adapter is open.
> The same C12 client also ran against the live brokers in the two native
> JavaScript runtimes. Both reports match the script hash and the saved log.
> C12 profile body failure and failed reset also stop both native clients
> with zero follow-up requests. Both suites now pass 76 broker scenarios.
> Two iOS C10 cookie source disagreement runs retire only A while the
> actual deny and empty inventory are retained.
> The common policy is a draft. T38/T39 track loader integration and writer ownership.
> The maintainer approved the platform origin mapping on 2026-12-07.
> SPEC §8 now requires Android local HTTPS and the exact iOS moonpool origin.
> The maintainer also approved the common async cookie/HTTP interface.
> ADR 0027 records its app-owned session and explicit adapter boundaries.
> Read docs/ios-profile-retirement-verification.md.
> C09–C12 and final contract approval remain.
> Native progress is 6/44.
> Read docs/native-cookie-c04-broker-verification.md and ADR 0028.
> Document-generation design direction selected on 2026-11-02; see accepted ADR 0024.
> T30/T31 detailed wire/bootstrap/lifetime contracts remain open; T32 not started.
> Isolated real-kernel probe: 2 controls pass / 3 safety assertions RED under current 0.1.
> Both Android and iOS are required; generic Swift/Kotlin SDK model selected in ADR 0025.
> Actual consumer app/framework remains T56; RN/Flutter bindings are not implemented.
> Read docs/native-implementation-plan.md for the 44 follow-up tasks and dependencies.
> Initial native plan published as 10d75d3; T22 published as db8d6ed.
> Read docs/native-target-matrix.md for tool versions, gaps and pre-code probe criteria.
> T23 found collapsed moonpool origins/shared A/B DOM and storage on WebView 145.
> Read docs/android-origin-probe-verification.md before native origin decisions.
> T24 resumed on request and completed on 2026-11-02; read docs/ios-origin-probe-verification.md.
> iOS 26.4.1 separates custom origins/DOM/storage; cookie limitations remain explicit.
> Five final runs / 55 snapshots; 790 control assertions pass. Owned simulator shut down.
> T25: actual Android listener origin/frame/instance metadata and initial port handoff observed.
> Port callbacks lack ongoing origin/frame provenance; origin-only replacement and delegation gaps remain.
> Four final T25 runs / 44 snapshots; 175 controls and 11 JVM admission cases pass.
> Read docs/android-message-probe-verification.md; only the session-owned Android emulator stopped.
> T26: four runs / 80 snapshots, 187 native controls and ten Swift admission cases pass.
> Captured WK reply closures exclude new documents; global and captured-frame execution can reach them.
> Read docs/ios-message-probe-verification.md and docs/native-document-lifetime-comparison.md.
> Similar-runtime findings are pinned public-source evidence, not vendor device testing.
> T28 origin evidence complete: Android 44 / iOS 52 samples, six iOS controls.
> ADR 0027 records the approved common async SDK and matching cookie behavior
> requirement. The remaining host rules and integrated C01–C12 evidence stay open.
> All devices stopped.
> T28 cookie research, accepted baseline and study progress are grouped in the
> latest Git publication checkpoint below. Package/tag release and T28 completion remain separate.
> Earlier publication through 921d42c was verified; development-environment cleanup
> completed on 2026-11-03. Common cookie/HTTP review and C01–C12 procedures are prepared.
> C09/C10 bounded checks explicitly resumed and completed: 200 samples / 400 HTTPS receipts.
> Android passes; iOS disallow leaves seeded cookies readable/sent. Fresh blocked stores pass.
> Read docs/native-cookie-suppression-verification.md for the unchanged measurements.
> Admission baseline accepted on 2026-11-03; see docs/native-cookie-store-admission.md.
> Refuse cookie-present/unknown state, retire same-app shared Portals, preserve data; no automatic cleanup/import.
> Do not ask again about this baseline. Recovery, final SPEC and implementation remain separate.
> Bounded admission follow-up: 48 samples / 76 HTTPS receipts / 9 controlled native callback scenarios.
> See docs/native-cookie-admission-verification.md; iOS partitioned coverage and real writer exclusion remain open.
> Both owned devices stopped. Full corpus/final approval remain; intentional crash controls stay stopped.
> The maintainer reported repeated crash dialogs. Do not rerun crash controls
> without an explicit request; routine verification reads retained reports.
> iOS partition/writer evidence complete: read docs/native-cookie-partition-writer-verification.md.
> BLOCKER: new-process first getAllCookies falsely reports empty (38/38 with no prior step).
> Policy/records/load first: 0/54. Undocumented, no root cause.
> iOS evidence rule accepted as a design direction on 2026-11-03. Do not ask again about it.
> Rule measured: 168/168 correct on one simulator configuration; read docs/native-cookie-empty-store-verification.md.
> Android hasCookies in a new process: 250/250 correct; read docs/native-cookie-android-restart-verification.md.
> Android does not retain deny across a process; deny must be reinstalled in every process.
> iOS rule as a process's first cookie question: 36/36 correct; read docs/native-cookie-first-question-verification.md.
> Native HTTP transport: three iOS conflicts; rules accepted as a design direction; read docs/native-http-transport-verification.md.
> Principle: follow OS behavior unless what a mini app sees differs per platform. Do not ask again.
> Android global handlers reach HttpURLConnection with no per-request opt-out; read docs/native-http-global-handlers-verification.md.
> Android broker client accepted: OkHttp pinned to 5.5.1, following ProxySelector, reviewed at T56; see ADR 0027. Do not ask again.
> Broker review findings fixed and collected again on 2026-11-05: 63 cases pass on both platforms, four collections.
> Read docs/native-http-broker-verification.md and Korean lessons 45-48. Guest-visible results are identical across platforms.
> A comma in a cookie value can drop HttpOnly on both platforms: accepted on 2026-11-05 and stated in the contract. Do not ask again.
> iOS commits a Basic challenge's first response from failureResponse: accepted on 2026-11-05 in ADR 0027. Do not ask again.
> The second attempt, the Authorization replay and a body from that attempt remain, and the contract states them.
> The jar parity item is closed: iOS now keeps the first response's cookie, as Android does, in all 63 cases.
> Broker work is merged into master by fast-forward and pushed, through f964f76; the branch stays at that commit.
> The 2026-11-05 broker results remain verifiable at c428179. Test keys went to the Trash.
> C04 profile `c04-1` frozen on 2026-11-11: docs/native-cookie-c04-profile.md. `c04-2`, accepted on 2026-12-24, changes rule D2. `c04-3`, accepted on 2027-01-01, adds D10, the number of cookies.
> Initial PSL: official published version 2026-11-10_11-23-57_UTC, commit 3db7776.
> D1 accepted as A (ASCII-only lines).
> Parser comparison (docs/native-cookie-parser-comparison.md): Android and iOS differ on 13 of 61; of 12 common shapes only the 400-day cap.
> X accepted on 2026-11-09: keep the shared cookie parser (ADR 0027).
> D2-A accepted on 2026-11-11: both SDKs ship the same pinned Public Suffix List revision. New revisions ship through SDK releases.
> The exact-IP `Domain` rule was accepted as host-only on 2026-11-11.
> D5 expiry processing and the 400-day lifetime cap were accepted on 2026-11-11.
> D3-B accepted on 2026-11-11: cookie identity includes name, canonical domain, path and host-only.
> D4-A accepted on 2026-11-11: use the percent-encoded request path for matching and defaults.
> D6 accepted on 2026-11-11: check both cookie prefixes case-insensitively.
> D8 accepted on 2026-11-11: sort matching cookies by path length and original creation order.
> D9 accepted on 2026-11-11: ignore unsupported attributes, including Partitioned and Priority, and keep eligible cookies.
> C04 review fixes verified: 102 cases / 236 assertions, with 50 cases failing on the retained broker.
> C04 Java reference parser (JDK only) passes 102/102 on 2026-11-13, and its Swift port does too.
> Java and Swift agree on the compared observations of the corpus and 120,000 generated cases.
> Split whitespace is ASCII-only, accepted (A) on 2026-11-13 in ADR 0027 rule 1 and contract §4. Do not ask again.
> The maintainer answered "master에 합치기", then "master push" over a review PR: the C04 branch is merged into master by fast-forward through d984d14 and pushed; the branch stays at that commit.
> C04 review reproduced a trailing-dot PSL bypass and an oversized Domain bypass of the __Host- check in both ports.
> A positive A-label cookie case catches the host extraction regression that D11 misses.
> C04 broker ports use one prepared URL for service approval, cookie selection and response commit.
> Both review defects are fixed in Java and Swift with regression cases: 109/109 cases, 254/254 assertions, ports agree.
> Canonical request hosts accepted (A) on 2026-11-13 in contract §2 and ADR 0027; both ports refuse others. Do not ask again.
> The maintainer answered "master에 합치고 푸시해줘": fix/c04-trailing-dot-and-host-prefix is merged into master by fast-forward through a28c18a and pushed; the branch stays at that commit.
> Keep the profile review to one decision at a time.
> Older checkpoints moved verbatim to docs/handoff-archive.md on 2026-11-03.
> Pre-T24 cleanup: shared test/probe helpers, provider execution and regression tests added.
> Run pnpm run check; read docs/code-quality-workflow.md. Native task checks remain separate.
> Scheme discussion history: docs/native-origin-options.md. The approved mapping is in SPEC §8.
> The earlier scheme discussion and cleanup were published through 4225453.
> The maintainer requested commit/push of the completed T24 research and study updates.
> T24 was published as 5bc8770 / 6c5576e.
> The maintainer requested publication of T25/T26/review/generation work, then T27.
> Source commits: 7327536 native probes; e2e3c72 shared tests; 328280d runtime/UI cleanup.
> T18 published as 4aab691 / ab98b58; remote confirmed in sync before T19.
> T19 published as e2354e6 / 8f98da9; clean remote sync confirmed before T20.
> T20/T21 published on 2026-10-26 as 321d09d / 1637e3d; remote sync confirmed.
> See the latest publication checkpoint for the T24 commit grouping and verification.
> Package/tag publication remains separate from this Git publication request.
> Clarification: one app/screen can contain Portals with different origins.
> No application-wide single-domain or single-Portal restriction is intended.
> Accepted ownership: wrapper-local kernel/API, outer-host retained app-partitioned provider.
> ADR 0022 is ACCEPTED. Do not ask again about the approved browser containment contract.
> T14 acceptance-before-dismissal policy is approved in SPEC §6.2 / ADR 0019.
> The per-connect async onCloseRequested hook is implemented. Do not ask again.
> T12 published as 1465d03 / f271a2f; remote confirmed in sync before T13.
> T13 local-error policy is approved in SPEC §4.6 / §4.7 and ADR 0018.
> The approved fixed -32603 / {phase:"send"} mapping is implemented. Do not ask again.
> T11 staged JSON validation is approved in SPEC / ADR 0016. Do not ask again.
> Policy questions: explain previous behavior → current problem → each option's consequences.
> The request-id policy is approved in SPEC / ADR 0015. Do not ask again.
> The method grammar and -32600 precedence are approved in SPEC / ADR 0014.
> The unencoded relative entry-path policy is approved in SPEC §7 / ADR 0011.
> Name length is approved: 1–40 Unicode code points. Do not ask again.
> The browser mini app now displays Moonpool Explorer after profile.get.
> Preserve prior lessons and explain each task in simple Korean with code.

## 2027-01-02 checkpoint — T56 and T57 with an example in the place of a real host app, on a branch

**Not in master.** Everything of T56 to T58 stays on `feat/example-host-app` until the maintainer names a real host app or says that the example is enough. Nobody has answered that question yet, so
real-app readiness stays pending, and both tasks count for the example alone. It touches §9: what a host app hands to a mini app, and who can write into its store. No SPEC rule changed, and no code of
the libraries.

- **T56:** [the contract](docs/host-integration-contract.md) says what crosses the border, who owns what and for how long, what is stored, what to look for in a real app, and what is missing for one.
  It has the criteria H01 to H14 and IH01 to IH14. [ADR 0067](docs/adr/0067-try-the-libraries-in-an-example-host-app.md) is proposed.
- **T57:** [`examples/android-host`](examples/android-host), a shop app with a login. The mini app [`examples/shopping-list`](examples/shopping-list) is a card on its home screen and a full screen, and both
  ask [`examples/shop-service`](examples/shop-service/service.py). H01 to H14 hold for a debug and a release build ([verification](docs/android-example-host-verification.md)).

What a stranger to the library meets, all in the contract now:

- A preparation cannot be called off, and until it has answered the next account is refused. A host app that changes its user has to queue.
- The screen below is seen half a second before the one above has gone. So that one is closed when its screen ends, and then the one below hears once more that it is seen.
- **A registered origin is open to the page with every path and method.** The example had registered the origin where it signs in itself, so a page could have asked for a login. It has two origins now.
- A plain `ACTION_VIEW` opens any app that has claimed the address, and the mini app has written that address.
- A password manager takes the page for a part of the app. A WebView whose context has no autofill service asks nobody.
- WebView 145 names the place of the text that the user types without the page's own scroll. In a screen that scrolls, the field goes out of sight until the WebView corrects that (`Page` in the example).
- Nobody ends a page that hangs, and only `erase` for the whole mini app opens a store again that the library refuses.

Questions for the day when a real app is named are in [what is missing](docs/host-integration-contract.md#what-is-missing). The first is the largest: the mini app's service does not learn which user it serves.

How the checks work, for T58 and later:

- They use the tree of a screen reader, from outside. `tests/device.py` keeps one reader running on the device, so a look takes 10 ms instead of two seconds.
- WebView tells only a real screen reader whether a box is ticked. So they look at its color.
- It goes on telling a screen reader the old name of a box when the text of its label changes, so the page makes a new row.
- `adb` writes each command into the log of the device. Read the log before you search the files for a secret.
- After HOME Android takes about a second to stop an app. Who comes back before has never been away, and no screen and no page hears anything (`leave` in `run_t57.py`).
- A text that comes a tenth of a second after the touch on a field, with the keyboard still on its way, makes WebView lose the place of the field now and then. People are slower, and the checks wait
  (`touch_field`).
- While Android opens a screen it drops most second touches, so two quick ones prove nothing. Two clicks of a screen reader both arrive (`click_twice`).
- Of 37 planted defects the checks notice 36 ([what they missed on the way](docs/android-example-host-verification.md#what-the-checks-notice)). A trial that begins with what the one before has left
  behind can fail for a wrong reason, so look at each failure once.
- `kill -STOP $(pidof webview_zygote)` holds every process that WebView wants to start. To stop the engine itself is worse: if it happens while androidx.javascriptengine asks it a first question, the
  UI thread of the app waits with it.

The maintainer has two questions open, both from T55: which real host app, and the two limits for SPEC §4.8.1 and §6.5 (values in a text, size of all cookies).

Next: T58, the same mini app in an example for iOS.

## 2027-01-02 checkpoint — T55 the limits and the pool on iOS, verified

iOS has the same limits as Android now: three open Portals unless the host app chooses another number, at most six calls of each group at a time, and no more than a
fixed size of texts that wait. **This touches §9.1, §9.2 and §9.6**: how fast a page's texts reach the kernel, and how the library asks a page what has arrived without
making the page look tapped. No SPEC rule changed. Design: [ADR 0060 to 0062](docs/adr/0060-end-hidden-portals-first-and-keep-three.md) (accepted) and
[ADR 0065](docs/adr/0065-bound-what-a-page-leaves-in-its-ios-host.md) (proposed). Results: [verification](docs/ios-capacity-verification.md).

What the measurements found, all fixed:

- Files that a page asked for and did not read stayed in the host app, 392 MB of 100 files and 1,252 MB of 20,000 small ones. Now at most 32 MiB are on their way to a page.
- Once files waited, all requests behind them did too, with addresses and header fields of any length: 301 MB for 100 of them. They hold 16 MiB at most now.
- ADR 0062 wanted to ask with an empty script whether they have arrived. WebKit takes each script of the host for an action of the user, and the guard of external links
  (§9.2) relies on that. So a script of the library keeps a question open in each document instead.
- The garbage of one long text stayed in an idle host app, up to 125 MB. Each kernel has a thread for JavaScriptCore's timers now.
- Sixteen images of 10 MiB that nobody read took 257 MB, and the bodies of requests that had run stayed until the last one was done.
- `URLSession` has no limit for the header of a response. The library refuses more than 262,144 octets, as OkHttp does.

Two independent reviews read the code, one of them for security. Fixed since then:

- A page that wrote its document anew got room for 128 more texts on their way each time, because WebKit starts the relay again. The same went with one document after the other that
  a script made. Now the window counts, and one that the host has not admitted yet sends nothing but its start.
- Small files count with the whole memory pages that WebKit takes for them, and no longer with their bytes. 8,192 of them took 119 MB.
- A page that read a file with an `XMLHttpRequest` that is not asynchronous stood still for ever if 32 MiB of others were on their way. Such a file waits for none of them now.

Open for the maintainer, each with a recommendation in [the verification](docs/ios-capacity-verification.md#for-the-maintainer-to-decide):

- A limit for the number of values in one text, in SPEC §4.8.1. Without it one text can take 228 MB of the host app for five seconds.
- The limit for the size of all cookies, in §6.5. It was asked with T54.
- **New with iOS 27.3, and not from T55:** a page can ask for the screen, if the host app has a usage description for the camera or the microphone. Nothing public refuses that,
  and the simulator shows only a test picture. T60 has to look at it on an iPhone ([more](docs/ios-security-verification.md#open-for-the-maintainer)).

To be done with the next change of the shared code, because that means collecting the evidence of both platforms again:

- These two limits, if the maintainer wants them.
- The kernel inspects a value a second time that its own `JSON.parse` has just made (`isJsonValue` in `storage.set` and at the beginning of `encodeNativeText`). Without that the
  longest text takes one second instead of five, in a trial on the Mac without the compiler. `RegExp.prototype.test` instead of `exec` in `hasDuplicateMemberNames` saves a quarter of its memory.
- Android's `check_limits.kt` does not notice if an answer of the kernel is left out of the 1,100 texts. The Swift check has a case for it.

Limits that stay:

- **The kernels run inside of the host app on iOS,** so what they need counts for it: up to 228 MB for some seconds with one hostile mini app, and 610 with three.
- **WebKit itself also takes things of a page into the host app:** the addresses and header fields of requests before the library sees them, states of the history, the text
  of a `prompt`, and a field that has the focus, up to 163 MB for 48 MiB of text. Nothing in its interface limits that.

Two collections of every iOS suite pass: 68 checks of the pool and 280 of the load are new. The [plan](docs/native-implementation-plan.md) has the numbers of the others.
One more run on iOS 27.3 passes all checks of T55. 41 of the older ones differ there, none of them because of
T55 ([why](docs/ios-capacity-verification.md#configuration)).

Next: T56. It needs the maintainer's choice of a real host app and one screen of it.

## 2027-01-02 checkpoint — T54 the limits and the pool on Android, verified

A host app keeps three Portals open unless it chooses another number, and nothing that a mini app sends through the bridge fills the memory of its host app or holds
up the other ones. **This touches §9.1, §9.4 and §9.6**: how fast a page's texts reach the kernel, what the host keeps of an app, and how the kernel checks values. No SPEC rule changed
beyond those approved on 2027-01-01. Design: [ADR 0060 to 0062](docs/adr/0060-end-hidden-portals-first-and-keep-three.md) (accepted),
[ADR 0063](docs/adr/0063-keep-what-mini-apps-send-out-of-the-java-heap.md) and [ADR 0064](docs/adr/0064-look-at-large-values-without-copying-them.md) (proposed). Results:
[verification](docs/android-capacity-verification.md).

What the measurements found, all fixed:

- One text of 4 Mi control characters took 82 MB of the host app, and two mini apps together could fill its heap. Long texts now lie outside of the heap and cross the engine in pieces.
- 50,000 tiny texts kept the UI thread busy for 1.4 seconds. The library's script in the page now sends two batches ahead at most.
- A waiting request with an address of 4,000 parts took 322 KB, and the body of one that had ended stayed for two minutes.
- One text could need 724 MB in the kernel, and the kernel kept the request of a waiting call. Both are in the shared kernel, so iOS gets the corrections as well.
- Responses with tens of thousands of cookies filled the heap up to its limit. Those of all mini apps now take turns, a thousand lines each time.
- Six requests with very long cookies held 45 MB. Such requests now go one after another for each app.

Two independent reviews read the code, one of them for security. Fixed since then:

- The call stack showed page code the raw channel, and with it a way past the script that holds texts back. The library's scripts in a page are strict now.
- A script could take protected cookies off the device with many long ones of its own (§9.4). Android and iOS now keep those in any case.
- `cookies.get` and responses with very many cookies went around the limits, and a read with a key that no entry can have ended the Portal.

The check of names with alike hashes (T51 and T52) did not reach the host any more, because the client refuses so many names now. On Android it passed all the same. Both checks
now send their texts past the client. With the defect of T51 put back, Android's fails.

Open for the maintainer, each with a recommendation in [the verification](docs/android-capacity-verification.md#for-the-maintainer-to-decide). None of it holds up T55:

- **The size of all cookies of a mini app together.** SPEC §6.5 only limits their number. 393,216 octets were recommended on 2027-01-02, and the answer is open.
- One sentence in SPEC §4.8.1 for answers of the kernel itself, which can be a few hundred units longer than the request whose room they take.
- androidx.webkit 1.16 or later, so that no page gets the channel through a frame of its own origin. Now it can, and then send texts of any length and number. The
  host drops them, but only once they are in its memory.
- A service that the host app has approved can fill its heap with a line that never ends (OkHttp, ADR 0046 and 0063).
- On a full device a closed database cannot be opened again, so even reading fails until there is room (ADR 0062).

Limits that stay:

- **WebView itself also takes texts of a page into the heap of the host app,** for example every message for the console, and has no limit for that. So the limits of T54
  protect a host from mistakes and from all that goes through the bridge. A page that is made to fill the heap can still do it. Portals in a process of their own
  might be a way out. That was not tried.
- Files that a page asks for and does not read cost about 2 MB each.

Two collections of every suite pass on both platforms, as every one shares some of the code: 438 checks of the pool and 640 of the load are new. The
[plan](docs/native-implementation-plan.md) has the numbers of the others.

Next: T55, the same on iOS, where the kernels run inside of the host app. Then T56 needs the maintainer's choice of a real host app.

## 2027-01-01 checkpoint — T53 how much a host app can carry, decided

Measured on both platforms, twice each. The maintainer approved the limits and their text on 2027-01-01 ("추천대로 넣자"): **SPEC §4.8.1 is new, §4.2, §6.5 and §11 changed a little,
and it is about §9.** Nothing of it is built yet. Results: [verification](docs/native-capacity-verification.md). The cookie profile has a new rule D10 and is `c04-3`.

- **Three Portals stay open by default** ([ADR 0060](docs/adr/0060-end-hidden-portals-first-and-keep-three.md)). A hidden one costs 20 to 25 MB and next to no processor time, and opening one again takes 0.1 to 0.3 seconds.
- **Limits for texts and calls** ([ADR 0061](docs/adr/0061-limit-what-a-mini-app-can-send-and-leave-waiting.md)): 4 Mi units for a text, 1,000 calls and 8 Mi units without an answer, 4,096 names, and six calls that run at a time.
- **Limits for cookies, files on their way to a page, and open databases** ([ADR 0062](docs/adr/0062-keep-no-more-of-a-mini-app-than-it-uses.md)).

The first draft limited only what a mini app sends. Its review found that 1,000 short reads ask for 1 GB of answers, and that a new document starts from nothing. So the places of running calls
are what matters, kept until the answer has left the host and counted for the Portal.

For T54: Android's library writes every letter outside ASCII as six characters for the engine, so Korean texts take several times the memory of English ones. Start with that. For T55: test first whether the answer
to an empty script shows that a page's process has taken the files sent before.

## 2026-12-29 checkpoint — T52 a hostile mini app on iOS, verified

The mini app of T51 gets nothing on iOS either, and every text gets the same answer on both platforms. The second collection of T41 to T52 now runs a
release build. **This touches §9.1, §9.2 and §9.6**, because the way of a page's texts to the host is a new one. No SPEC rule changed. Design:
[ADR 0058](docs/adr/0058-keep-the-ios-message-handler-out-of-the-page.md), proposed. Results: [verification](docs/ios-security-verification.md).

Defects, all fixed:

- A page could send values that are no text. WebKit made them inside the host app, and by calculation one array of about 7,000 levels would have ended an app
  on an iPhone. The message handler is now in a script world of the library, and a relay there passes on nothing but text.
- The security review found a back door in the first version of that relay: a rejected promise of the library's world gave a page the whole world. A second one,
  by `caller`, turned up while it was reproduced. ADR 0058 has the rules for scripts in such a world. What tells of taps has a world of its own.
- After `document.open` the library noticed no more taps, since T45.
- A file address of a million characters kept a thread of the loader busy for half a second.

Two collections on iOS 26.4.1 pass 636 checks, and all other iOS tasks were collected again. The Android library did not change.

Later the same day the library got the refusal of the camera, the microphone and motion (ADR 0059, touches §9). All iOS tasks that depend on it were collected once more, with
the same number of checks.

Lesson for the checks: "the page has no handler" was true and proved nothing. The test has to look for a way in, with a control that finds one.

Open for the maintainer:

- ~~WebKit asks the user for the camera, the microphone or motion on behalf of any mini app.~~ The library refuses all three since
  2026-12-29: the maintainer chose it with "막는쪽으로 가자" ([ADR 0059](docs/adr/0059-refuse-the-camera-the-microphone-and-motion-on-ios.md)). By WebKit's code iOS itself can still ask once in a host app
  with usage descriptions whose user has never answered (T60). The location stays open, because a library can refuse it only from iOS 27 on.
- **A mini app that uses up the memory of its kernel ends the host app on iOS,** because the kernels run inside of it. T53.
- **Chosen names hold up an app's own kernel:** 16,000 of them for a second. JavaScriptCore has no secret in its hashes, so this needs a limit. T53.
- A page can send what it knows to any server, on iOS also by fonts and videos.
- ADR 0049 to 0052 and 0055 to 0058 are proposed.

Next: T53. Measure how many Portals and how large texts the platforms carry, and propose the limits. They are rules for all mini apps, so SPEC needs the
maintainer's yes before anything of it is built.

## 2026-12-29 checkpoint — T51 a hostile mini app on Android, verified

A mini app that lies about itself, breaks the format of the bridge or asks for files outside of its package gets nothing for it. All Android tasks
since T40 now also run in a minified release build. **This touches §9.6**, because it is about what a mini app's text can do to the kernel. No SPEC rule
changed. Design: [ADR 0057](docs/adr/0057-read-deeply-nested-texts-without-the-engines-parser.md), proposed. Results:
[verification](docs/android-security-verification.md).

Three defects, all fixed:

- One text of a million brackets ended the process of all private runtimes, and with it every Portal. The kernel reads deep texts itself now.
- A megabyte of chosen names kept the app's own runtime busy for 7.6 seconds.
- A file address of a million characters kept the loader busy for 1.6 seconds.

Two collections on Android 17 pass 860 checks. Everything that shares the kernel was collected again, on iOS too.

Lesson for the checks: a client of the tests that answers in place of the network hides what the library lets out.

Open for the maintainer:

- **One long text of a page can end the host app** (by the code; 4.5 million control characters fill a heap of 192 MB). The limit for a text is a rule for
  SPEC, planned for T53. It has to come earlier if mini apps that nobody has looked at are to run before.
- **A page can send what it knows to any server** by images, scripts, styles and WebRTC. SPEC §8.6 names only five APIs. Open since T38; for WebRTC there is
  no means on Android.
- MIDI, motion and the wake lock need no grant, and Android's autofill is on in a Portal.
- ADR 0049 to 0052 and 0055 to 0057 are proposed.

Next: T52, the same cases on iOS (done, above).

## 2026-12-29 checkpoint — T50 lasting data on iOS, verified

What mini apps store on iOS outlives the host app: values in SQLite, cookies with an expiry in one file for each app. An app opens for one account,
and the data of the last one is gone before. The host can erase an app or an account, also over the end of its process. **This carries out SPEC §6.3
and §8.2 and touches §9.4**, as T49 did on Android. No SPEC rule changed. Design:
[ADR 0056](docs/adr/0056-remove-an-ios-store-until-it-stays-away.md), proposed. Results: [verification](docs/ios-storage-verification.md).

- A store is removed as a whole. WebKit can bring its directory back afterwards, so the library removes it until it stays away for half a second.
- SQLite on iOS does not flush to the medium, whatever its settings say. The library does it itself after each change.
- An answer that failed never counts as "there is nothing": WebKit names no store at all if the process can open no more files.
- Two collections on iOS 26.4.1 pass 656 checks, and one trial on iOS 27.3 passes too. All iOS reports were collected again.

Lessons for the checks: give every wait an end, and run only one test app at a time on a simulator, because iOS suspends the one behind.

Not tried: a real iPhone (T60) and a loss of power. For T53: files that stay open for each app and account, and flushes on the main thread.

Next: T51, the security cases on Android (done, above).

## 2026-12-27 checkpoint — T49 lasting data on Android, verified

What a mini app was told is stored is there after the host app was killed, the next account finds nothing of the last one, and the
host can erase an app or an account, also over the end of its process. **This carries out SPEC §6.3 and §8.2 and touches §9.4**: the
cookies of a service with an expiry are in a file now. No SPEC rule changed. Design:
[ADR 0055](docs/adr/0055-erase-an-android-store-after-its-last-page.md). Results: [verification](docs/android-storage-verification.md).

- `DeviceStorage` is the library's own provider. `prepare` needs a `HostAccount`, and `BridgedPortals.erase` takes an app or an account.
- A page that has just closed still has changes under way. The library ends its process, waits 500 ms and deletes then.
- What an erasing concerns ends at once. Each app ends its own part of it, because a mini app can make its deletion last for over a minute.
- Two collections on Android 17 pass 882 checks. Everything that shares the code was collected again, on iOS too.

For T50: store keys and values as octets (SQLite changes U+FFFE and U+FFFF in a text). No queue for all erasings. A full device answers in
several ways. A `WKWebsiteDataStore` is removed as a whole there, and listing the stores must not be the first thing that WebKit does
(SPEC §8.2.1). `URLSession` resumed no TLS session in 242 connections of the T43 services, unlike OkHttp, so nothing is to be done there.

Not tried: Android 12 to 16, for want of a system image on this Mac (T59), and a loss of power.

Next: T50 on iOS, against the same criteria.

## 2026-12-27 checkpoint — T48 the contract of the storage decided

No code. SPEC §6.3 now says what `{}` for `storage.set` promises, and §8.2 says for whom an app is opened and how its data
is erased. The maintainer approved both rules on 2026-12-27 ("둘다 추가하자"). **This touches §9.4**: cookies that a service has
given a mini app will be written to disk. Design: [ADR 0053](docs/adr/0053-keep-what-a-mini-app-was-told-is-stored.md) and
[ADR 0054](docs/adr/0054-keep-one-accounts-data-from-the-next.md).

- "Stored" means flushed to the device. Entries of up to 1 MiB, 10 MiB for each app and account, both until T53.
- Opening an app takes an account name, or the explicit word that there are none. Another name first erases the browser store and
  the service session.
- The host can erase an app's data. An erasing that was cut off goes on in the next process.
- Cookies with an expiry outlive the host process.

Tried before: on two iOS simulators a removed store can be made again at once, and on the emulator no answered write was lost
when the host app was stopped. T49 and T50 repeat both with the library. The limit of SQLite for the size of a file holds
only for the connection that sets it. My first trial did not know that and filled the emulator's disk, so its AVD was reset.

Next: T49 on Android: the provider of ADR 0053, then accounts, erasing and lasting cookies of ADR 0054.

## 2026-12-26 checkpoint — T47 lost processes and hidden Portals on iOS, verified on the simulator

When the process of a page ends, its Portal ends like any other, and the host can open the app again at once. Before, WebKit
loaded the page again without a word, and left the view empty when it happened again. **This carries out SPEC §4.9 and §6.4 and
touches §9.2**: a Portal whose page has been lost is never used again. No SPEC rule changed. Design:
[ADR 0052](docs/adr/0052-end-an-ios-portal-whose-page-is-lost.md).

- `Refusal.rendererGone` ends one Portal, because every page has a process of its own. A page can cause it whenever it likes, so the
  host has to limit how often it opens the app again.
- WebKit hides a page by itself when its view leaves the window. `isHidden` is not enough.
- A page that hangs is not noticed: the host needs a native way to close.

Two collections on iOS 26.4.1 pass 342 checks, and one run on iOS 27.3 passes too. Everything that shares the code was
collected again: T39 with 5,569, T41 with 823, T43 with 207 and 3,329, T45 with 1,486. Two agents reviewed it
([what they found](docs/ios-process-loss-verification.md#defects-found-and-fixed)). `feat/t47-ios-process-loss` was
merged into master by fast-forward and pushed.

Open for the maintainer:

- **All Portals of a host app can end together on iOS too.** When WebKit's GPU process ends three times within half a minute, WebKit
  ends every page and names no reason. Whether a mini app can bring that about was not tried (T53).
- By the code, a mini app that uses up its runtime's memory ends the host app on iOS, because the runtimes run inside it (T53).
- ADR 0049 to ADR 0052 are proposed.
- The check on an iPhone is put off until T60 at the latest. Now it also has to show what happens to hidden pages.

For T48: values that a page wrote to `localStorage` about 0.3 seconds before WebKit's network process ended were lost.

Next: T48, the contract of the persistent storage.

## 2026-12-26 checkpoint — T46 lost processes and hidden Portals on Android verified

The host app survives when the process of a mini app's pages or of the private runtimes ends. The Portals concerned end
like any other, and the host can open the apps again at once. **This carries out SPEC §4.9 and §6.4 and touches §9.2**: a
Portal whose process has ended is never used again. No SPEC rule changed. Design:
[ADR 0051](docs/adr/0051-end-the-android-portals-of-a-lost-process.md).

- `RENDERER_GONE` ends every Portal of one app, because its pages share a process. A WebView that is bound to a store
  answers `onRenderProcessGone` also before it has a Portal.
- When the engine's process ends, `MoonpoolHostEngine` closes first and then every Portal ends as `HOST_RUNTIME_FAILED`. The
  one whose runtime used up its memory ends as `HOST_MEMORY_EXCEEDED`.
- `notifyLifecycle` also pauses the WebView. A page that hangs is not noticed: the host needs a native way to close.

Two collections on Android 17 / WebView 145 pass 412 checks. Everything that shares the code was collected again:
T36 with 320, T38 with 3,139, T40 with 626, T42 with 390 and 2,718, T44 with 1,146. Two agents reviewed it
([what they found](docs/android-process-loss-verification.md#defects-found-and-fixed)). No process was killed or made to
crash for it: the maintainer had reported repeated crash dialogs. `WebViewRenderProcess.terminate()` and the engine's own
code for a lost connection stand in for that. `feat/t46-android-process-loss` was merged into master by fast-forward and pushed.

Open for the maintainer:

- **Any mini app can end the Portals of all apps** by using up its runtime's memory, by the code even without a scope. It
  was so before; now the host learns which app it was. T53 has to limit the size and the number of messages. The same
  limits protect the host app's own memory. If untrusted mini apps are to run before T53, this has to come earlier.
- ADR 0049, ADR 0050 and ADR 0051 are proposed.

Next was T47, see the checkpoint above.

## 2026-12-26 checkpoint — T45 iOS navigation and closing, verified on the simulator

A mini app on iOS can no longer leave its package either, and can ask to be closed. **This carries out SPEC §9.2 and
§6.2 and touches §9.** No SPEC rule changed. Design:
[ADR 0050](docs/adr/0050-end-an-ios-portal-that-tries-to-leave.md). With it the iOS library has the guards that §9.1
and §9.2 ask for before a guest loads, and both reference apps have what the M2 gate asks for.

- `NavigationGuard` is both delegates of the WebView. WebKit asks it before every navigation of the main frame, and the
  package's policy reports frames and forms to it, as on Android.
- WebKit does not say that a script made a document. So each main document announces itself, and one that WebKit
  did not report gets no bridge. Nor does any page from the page cache after it.
- WebKit does not say whether the user tapped. With `links` the library listens for taps itself, in a script world of
  its own.
- The host hears of `portal.close` once the page has taken its answer, or after a second.
- ADR 0050 says what the end of a Portal promises: no screen, no bridge, no provider. It does not promise that the
  page's script has stopped, because iOS 26.5.2 to 27.2 have a bug there.

Two collections on iOS 26.4.1 pass 1,486 checks. Everything that shares the code was collected again: T37 with 331, T39 with
5,569, T41 with 823, T43 with 207 and 3,329. Two agents reviewed it
([what they found](docs/ios-navigation-verification.md#defects-found-and-fixed)).

**Put off:** the iOS 27 check on an iPhone, in the foreground and in the background. It was a condition for T45. On
2026-12-26 the maintainer wrote "실제 iphone 이 지금 없는데 일단 보류하고 진행 할수 없나?", so T45 is complete with the results of
the simulator, and the check stays open until T60 at the latest. Do not ask for an iPhone before that. The app and its
script are in [the probe](experiments/native-ended-page-probe/README.md#on-an-iphone). They need a connected iPhone and the
maintainer's yes to the signing, which can register the app's id and the iPhone in the developer account.
`feat/t45-ios-navigation` was merged into master by fast-forward and pushed.

What the maintainer can still decide:

- ADR 0049 and ADR 0050 are proposed. `mailto:` and `tel:` links end the Portal on both platforms.
- On iOS a guest can make WebKit ask the user for the camera, the microphone or the motion sensors without a
  scope, if the host app has the usage descriptions. Android's WebView refuses by itself. SPEC leaves runtime consent open. (Refused since ADR 0059.)

Next was T46, see the checkpoint above.

## 2026-12-26 checkpoint — T44 Android navigation and closing verified

A mini app on Android can no longer leave its package: the Portal that tries is ended, alone. It can ask to be
closed with `portal.close`. **This carries out SPEC §9.2 and §6.2 and touches §9.** Design:
[ADR 0049](docs/adr/0049-end-an-android-portal-that-tries-to-leave.md). With it the Android library has the
guards that §9.1 and §9.2 ask for before a guest loads.

- WebView reports an attempt in three places: its question about a navigation, a main document's request, and the
  reports of the package's own policy. `NavigationGuard` hears all three.
- A document gets a bridge only with the ticket that the loader put into its response. A
  `javascript:` document has none, as on iOS.
- `PortalWeb` takes an optional `links` handler for links that the user tapped, before the listener.
- §9.2 has two more sentences. Asked on 2026-12-26, the maintainer answered "추가하자": an attempt that WebView refuses
  without a report may leave the Portal active, and a tapped form with `GET` counts as a link.

Two collections on Android 17 / WebView 145 pass 1,140 checks. Everything that shares the code was collected
again: T36 with 320, T38 with 3,139, T40 with 620, T42 with 384 and 2,712. Two agents reviewed it
([what they found](docs/android-navigation-verification.md#defects-found-and-fixed)).
`feat/t44-android-navigation` was merged into master by fast-forward and pushed.

What the maintainer can still decide (ADR 0049): `mailto:` and `tel:` links end the Portal, because §9.2 speaks only of
the system browser.

Next was T45, see the checkpoint above.

## 2026-12-26 checkpoint — a lost first store on Android

A mini app whose first start ended with the host app was refused for ever, because WebView
forgets a Profile of its first seconds. Now the app starts again with an empty store. SPEC §8.2
has the one sentence that the maintainer approved on 2026-12-24 ("그렇게 하자"), and nothing else
changed in it. Design: [ADR 0048](docs/adr/0048-complete-an-android-store-in-a-later-process.md).
**This touches the store rules of SPEC §8.2, §8.2.2 and §8.4, not §9.**

- The next app that got the directory of a forgotten Profile found the old files in it, with a
  cookie and a living service worker. Every new store is now emptied before its first guest.
- The record has a stage, and the store rule is `worker-src-none/2`. Stores that an earlier build
  has registered are refused as `STORE_INELIGIBLE`: clear the data of a development app.
- A host that calls `PortalWeb.open` itself calls `prepareStore` first.
  `BridgedPortals.prepare` includes it, so hosts with the bridge change nothing.
- `NativeSession` asks for the document only after its slow first steps (SPEC §5.2), as on iOS.

Two collections on Android 17 / WebView 145 pass: T38 with 3,089 checks, T40 with 616, T42 with
374 and 2,702. 33 planted defects are all noticed. Two agents reviewed the change
([what they found](docs/android-first-registration-verification.md#defects-found-and-fixed)).
`fix/first-store-registration` was merged into master by fast-forward and pushed.

The one point that was open for the maintainer:

- §8.2 permitted making a missing store again, but did not say that it must be empty. Settled:
  asked on 2026-12-26, the maintainer answered "추가하자", and §8.2 has the sentence. The
  Android library empties a new store already. The iOS library makes a store only while WebKit
  lists none under its UUID, which it derives from the app id. No test shows yet that such a
  store is empty on iOS; T45 has shown it.

T46 had a further reason: until it handled a lost renderer, a mini app could end the host app
and so cost another app its store of the first seconds. T42 still has no case of a cookie that
two hosts share through its `Domain`. T43 has one, and the replay of C04 covers the rule on Android.

Next was T44, see the checkpoint above.

## 2026-12-26 checkpoint — T43 iOS providers and services verified

A mini app on iOS now reads the profile, uses storage, signs in to its service and uses it,
as on Android and with the same calls. The shared kernel decides (SPEC §6.3, §6.5), Swift
starts the one thing it names, and each request has a `URLSession` of its own. **This
carries out SPEC §9.1, §9.3, §9.4 and §9.6.** It changes no SPEC rule. Design:
[ADR 0047](docs/adr/0047-give-ios-mini-apps-the-providers-and-sessions-of-android.md).
What `URLSession` does in its own way, and what a mini app can notice of it, is in
[the README](native/ios/README.md#what-only-ios-has-in-the-services).

Two collections on iOS 26.4.1 pass 207 checks of the
[providers](docs/ios-provider-verification.md) and 3,329 of the
[services](docs/ios-service-verification.md). Everything that shares the changed code was
collected again: T37 with 331 checks, T39 with 5,569 and T41 with 823. T43 changed
nothing that a report of Android covers.

Two agents reviewed T43 without knowing each other's work and found nothing serious. What
they and the planted defects found is
[in the document](docs/ios-service-verification.md#defects-found-and-fixed).
`feat/t43-ios-providers` was merged into master by fast-forward and pushed.

Decisions that the maintainer can still object to (ADR 0047): `portal.close` on iOS moved to
T45; each request asks for an unpacked answer; a `401` that asks for a password leads to two
requests; a provider's method returns a `Task`.

Next was the accepted exception for a lost first store, see the checkpoint above.

Small open points:

- The kernel and `ServiceURL` take the host name `0x` for a name, and browsers read it as
  `0.0.0.0`. It matters only if a host app registers `https://0x`. A change of the shared
  bundle makes every native report old, so it waits for one that is needed anyway.
- ADR 0042 says that a managed device might answer `Negotiate` with a ticket. That holds for
  services too and could not be tested.

## 2026-12-24 checkpoint — T42 part 2 Android services verified

A mini app on Android can now sign in to its service and use it. It calls
`http.request`, `http.resetSession` and `cookies.*`, the shared kernel checks the call,
and Kotlin sends it with a client, connections and a cookie jar that belong to this one
app (SPEC §6.5, §8.7). A host app writes no code for this. It lists the approved HTTPS
origins in `MiniAppRegistration.services` and grants the scopes. **This carries out SPEC
§9.1, §9.4 and §9.6.** It changes no SPEC rule. Design: ADR 0046 (accepted), with limits
that hold until T53.

Two collections on Android 17 / WebView 145 pass 2,694 checks of C01–C12 in
`verify_t42_services.py`. Everything that shares the changed code was collected again:

| Task | Checks | Configuration |
| --- | --- | --- |
| T36 | 320 | Android 17 / WebView 145 |
| T38 | 2,881 | Android 17 / WebView 145 |
| T40 | 602 | Android 17 / WebView 145 |
| T42 part 1 | 360 | Android 17 / WebView 145 |
| T37 | 331 | iOS 26.4.1, Xcode 27.0 |
| T39 | 5,569 | iOS 26.4.1, Xcode 27.0 |
| T41 | 823 | iOS 26.4.1, Xcode 27.0 |

Two agents reviewed parts 1 and 2 without knowing each other's work, one for defects in
general and one for security. Their four findings are settled.
The [verification document](docs/android-service-verification.md#defects-found-and-fixed)
has all defects. Those that T43 has to know:

- Long texts broke the check for duplicate names in the shared codec, on iOS silently.
- One long URL or many header fields could stop the host app. The shared kernel now
  refuses more than 8192 characters and more than 64 KiB.
- A client that refuses a SOCKS proxy with an `IOException` asks OkHttp to try again,
  without end.
- The accepted cookie rule D2 let a service plant a cookie for the hosts of strangers.

The maintainer accepted ADR 0045, ADR 0046 and cookie profile `c04-2` on 2026-12-24
("master 에 합쳐"). Under `c04-2` a cookie is shared only below the public suffix of the
host that sent it, as in Chromium and Firefox
([rule D2](docs/native-cookie-c04-profile.md#d2--domain-attribute-and-public-suffixes-9)).
`feat/t42-android-providers` was merged into master by fast-forward and pushed. The
maintainer also said that every finished task is to be merged into master without a
question ("task 끝날때마다 묻지 말고 master 에 합쳐").

Open for the maintainer:

- *Settled, 2026-12-26:* a mini app could lose its store for good (SPEC §8.2, T38). See the
  checkpoint of 2026-12-26 about a lost first store.
- The client takes no client certificate and no SOCKS password of the host app. The
  maintainer has been told and can object.
- SPEC §7 does not say whether `moonpool.json` may start with a BOM. Every reader
  refuses one today.
- SPEC does not say what a host learns when its provider fails. The library counts such
  calls and gives no reason.

For T43, which does the same on iOS:

- `t42-services.json`, `t42_fixture.py` and the corpus of `check_cookies.py` do not
  depend on Android. The steps have two keys that need the platform, `size` and
  `proxies`. The Swift port in `experiments/native-cookie-profile` is a ready jar.
- Compare what SPEC leaves open: a response with the status 101 or 600 fails here, but
  its cookies are stored, and OkHttp turns a byte above 0x7F in a header into U+FFFD.
- A document is compared only before a request is sent. A reset cancels nothing that is
  under way, and such requests keep their places among the six.

The scripts that planted defects, ran the cases on the desktop and booted the owned
devices were temporary. Git has them up to f505a72, in `native/android/unfinished-t42`.

Next: T43. `portal.close` and navigation are T44.

[Evidence](docs/android-service-verification.md) ·
[Criteria and commands](native/android/README.md#t42-services)

### What a Mac needs besides Git

The work moved to another Mac on 2026-12-24 ("지금 옮겨줘"). It needs:

- **Tools.** Node 22.19.0, pnpm 11.1.3, Java 17 as `java` and `keytool`, OpenSSL 3 as
  `openssl`, Python 3.12 or later. Android Studio in `/Applications`: the scripts use its
  Java and its Kotlin compiler. `ANDROID_HOME` or `local.properties` names the SDK with
  platform `android-37.0`, build-tools 36.0.0 and emulator 36.6.11 or 37.1.11. The
  Gradle cache is not in Git, so the first run of each build script needs `--online`.
- **Emulator.** AVD `Moonpool_C10_Retirement_API37`, the name that the verifiers expect:
  Pixel 7 Pro, `system-images;android-37.0;google_apis_ps16k;arm64-v8a` revision 3, 2 GB
  of memory, 6 GB of data. Its WebView is 145.0.7632.218, and T38 accepts only 145. The
  port is 5580. `native/android/local-results/android-ownership.json` names it:
  `{"owned": "emulator-5580", "avd": "…", "bootedBy": "…", "protected": [{"serial": "…",
  "avd": "…", "reason": "…"}]}`.
- **Simulator.** "Moonpool C10 Retirement", iPhone 17 Pro (`iPhone18,1`) with iOS 26.4.1.
  The verifiers accept only this version and model. This Mac builds with Xcode 27.0, the
  first one with 26.4.1. `native/ios/local-results/ios-ownership.json` names it:
  `{"owned": "<UDID>", "name": "…", "bootedBy": "…", "protected": [{"id": "<UDID>",
  "state": "…"}]}`.
- **Certificates.** The scripts make them in `local-results` when they are missing or
  about to expire. An app that was built before that has to be built again.
- Raw captures of the older probes stay on the first Mac, in the ignored `local-results`
  folders of `experiments/`. Nothing needs them.

Builds and test runs go one at a time and at low priority, and the emulator runs only
while a collection does.

## 2026-12-24 checkpoint — T42 part 1 Android providers verified

A mini app on Android can now ask its host for something: it reads the profile and
uses storage. The shared kernel still decides everything, and Kotlin starts the one
method that the kernel names. A host app implements `ProfileProvider` and
`StorageProvider` and passes them to `BridgedPortals.prepare`. A call names no app.
Kotlin takes the app id from the trusted registration and compares the document that
asked again, under the lock that replacing a document takes. Work that has begun
goes on and its answer is dropped. The kernel's own parser now checks the whole
manifest before a WebView is bound, and a manifest that breaks a rule gives
`MANIFEST_INVALID`. The shared bundle got two functions for this,
`parseNativeHostConfig` and `createNativeProviders`, which T43 can use too. Design:
ADR 0045 (accepted). **It carries out SPEC §9.1, §9.3 and §9.6**, and §5.2, §6.3 and
§7. It changes no SPEC rule.

Two collections on Android 17 / WebView 145 pass 300 checks in `verify_t42.py`. T36
and T40 changed too and were collected again: 318 and 542 checks. The new bundle
is also part of T37 and T41, which were collected again on iOS 26.4.1: 331 and 823
checks.

Found and fixed: one long text could have ended every Portal. The engine takes at
most 20 MiB of text out of an isolate, and by its sources a longer one ends the
sandbox process that all Portals share. The adapter now measures each text and fails
only the request it belongs to. No test provokes the crash. 16 defects planted in the
Kotlin code and 42 in the scripts all fail a check now; seven of the scripts' did not
at first. The reviews of part 2 read this part too and found nothing in it.

Open for the maintainer:

- The library counts failed provider calls and does not tell the host why one failed.
  SPEC does not say what a host should learn.
- SPEC §7 does not say whether `moonpool.json` may start with a BOM. Every reader
  refuses one today. One sentence in SPEC would settle it.
- `portal.close` answers `-32001` until T44. Quotas and durability of `storage.*` are
  T48 and T49. The number of messages and their memory stay unlimited (T53).

The work ends with 68222d8 and came to master with part 2. The
scripts that planted defects and altered the reports were temporary and are not in
the repository.

[Evidence](docs/android-provider-verification.md) ·
[Criteria and commands](native/android/README.md#t42-providers)

## 2026-12-24 checkpoint — iOS 27 check before T45, simulator part

Asked whether to start the check, the maintainer answered "iOS 27 확인 시작", and later
"내려받아 측정하자" to the download of the iOS 27.3 simulator (24C64, 9 GB). It ran on the Mac
with Xcode 27.0. A new probe opens and closes real Portals of `PortalWeb` on iOS 26.4.1,
27.0 and 27.3 and watches what stays of their pages. Two runs each, 74 controls held on
every version. No library source, SPEC rule or acceptance criterion changed.

- **It is a bug in WebKit, and iOS 27.3 fixes it.** Since May 2026 WebKit waits for a
  closing page's answer before it lets go of the process, and a script that does not
  return never answers. iOS 27.3 (14 December) limits the wait: such a page ended 1.00 to
  1.03 seconds after its Portal. By the source about iOS 26.5.2 to 27.2 are affected, so
  also the iOS 26 line.
- **A page can stay on purpose.** One that hangs only in `pagehide` behaves normally until
  its Portal ends, and then stays as well, on iOS 27.3 for that second.
- **On iOS 27.0 such pages add up** (five Portals, five processes, more than three
  processor cores) **and go on writing**: they overwrite what the app's next page writes,
  bring data back that the host has cleared, and keep the host from removing the store. In
  the next process of the host app the store can be removed.
- **On iOS 27.3 the same can happen within the second.** A host that clears an app's data
  right after `Portal.close()` can find some again, which then stays.
- Nothing of an ended page reached the host app, so the end of the bridge (§9.2) holds.
  Its image requests reached a server only on iOS 27.3, during the second.
- No public call ends such a page. The simulator does not stop hung pages in the
  background, not even those of an open Portal, so only an iPhone can answer that part.

The runtime of iOS 27.3 and the simulator "Moonpool iOS 27.3" stay on that Mac for T45.

Open for the maintainer:

- Measure on an iPhone, in the foreground and in the background.
- T45: what the end of a Portal promises, on the affected versions and during the second (ADR 0050 proposes it).
  The report proposes to promise that the script has stopped only where WebKit ends the
  process, and to state the second as a limit. T48: how a host deletes an app's data for
  sure. T60: whether the affected versions are supported at all.

[Evidence](docs/ios-ended-page-verification.md) ·
[Probe](experiments/native-ended-page-probe/README.md)

## 2026-12-23 checkpoint — T41 iOS guest bridge verified

A mini app's page and the shared kernel now exchange real messages on iOS too, and
the page finds the same `window.moonpool.connect()` as on Android. `BridgedPortals`
(new Swift package `GuestBridge`) prepares a Portal with its private runtime and
then opens it. WebKit gives a document no name: a message brings its frame, origin
and URL, and only the answer belongs to the document that sent it. So
`guest-adapter.js` asks and the host only answers. The first answer is the
document's generation and a random key, which every later text has to start with,
and host text leaves as the answer to a request that the document keeps open. The
host never evaluates a script to send something. A new generation follows WebKit's
`didCommit` of a document whose URL only the package loader serves. A start text that
comes without one is refused and ends the admitted generation. `PortalHostRuntime`
(T37) serves one document after another now, and `PortalWeb` (T39) installs the
bridge between the store gate and the load and ends it before the WebView. The
shared TypeScript packages did not change. Design: ADR 0044 (accepted). **It
implements SPEC §9.1** and carries out §3.1, §4.8, §4.9, §5.2 and §6.4. It changes no
SPEC rule and takes over the two readings of ADR 0043.

Two collections on iOS 26.4.1 pass 823 checks in `verify_t41.py`. T37 and T39 changed
too and were collected again: 331 and 5,569 checks. Two reviews by separate agents,
which ran the same model as the author, looked at a state that had passed every
check. The one of the library found that a page which goes on saying the start text
could get a generation although a `blob:` document had replaced it, that a
`javascript:` document left the old generation alive, that a made-up `pageshow` event
closed a healthy client, and that the texts promised a check of the manifest that
nobody makes. The first three were reproduced as failing checks and fixed. The one of
the tests led to stronger scenarios. Of 70 defects planted in the Swift code all but
two fail a check, and those two change nothing that can be observed; all 52 planted
in the adapters fail one.

Open for the maintainer:

- **SPEC §9.2 is not met before T45** (it is since then). Nothing stops a forbidden navigation yet, so
  only the reference app may use the bridge. T45 takes over the navigation delegate
  and must keep reporting every commit to the bridge.
- **Nothing validates the whole manifest yet, on either platform.** Before the guest
  loads, the hosts check `manifestVersion`, `id`, `entry` and `protocolVersion`. SPEC
  §7 also requires, for example, that an unknown permission scope is refused. The
  kernel's `parseManifest` does all of it, but the packaged host bundle does not
  contain it. T42 and T43 have to run it before the load, which changes the bundle
  that both platforms share.
- A document that a `javascript:` address made gets no bridge here, because WebKit
  does not report it. On Android it got one until T44. WebKit also
  runs such an address without asking the navigation delegate.
- Until T45 stops `blob:` documents, one that the app's own code has given a package
  URL can come back from the page cache and get a bridge.
- WebKit reports the origin of the document that is in the sender's frame by then.
  Its source shows that iOS 26.4 refuses a sender of another origin and that earlier
  versions do not. T45 and the minimum version (T60) have to consider it.
- T43 has to hand over the answer to `portal.close` before it ends the Portal, and to
  compare the document again where a provider call enters Swift.
- Before T45: the iOS 27 check of the plan stays open. Its simulator part is done (2026-12-24), for the rest see T45.
- Nothing limits the size or the number of messages (T53).

T37, T39 and T41 build with the same functions now, and these look for the product
where T39's script found it under Xcode 27. That takes up the open point of T39 part 3
about `native/ios/build.py`. This session had no Xcode 27 to try it. On 2026-12-24
all three apps built with Xcode 27.0 on the other Mac, without a warning.

T41 was committed on `feat/t41-ios-guest-transport`, merged into master by
fast-forward and pushed, at the maintainer's word.

Next: T42, the first providers on Android, or T43, the same on iOS. The scripts that
planted defects and altered the reports were temporary and are not in the
repository.

[Evidence](docs/ios-guest-bridge-verification.md) ·
[Criteria and commands](native/ios/README.md#t41-guest-bridge)

## 2026-12-23 checkpoint — T40 Android guest bridge verified

A mini app's page and the shared kernel now exchange real messages on Android.
`BridgedPortals` (new library `guest-bridge`) prepares a Portal with its private
runtime and then opens it. `GuestChannel` checks every message against what WebView
itself reports before anyone looks at the text, and gives each document its own
generation. WebView brings one reply object for each document, and that object is
the document's identity here. `guest-adapter.js` runs before the page and gives it
`window.moonpool.connect()`, a new name that mini apps see. `PortalHostRuntime`
(T36) serves one document after another now, numbers them itself and can send
notifications. The shared TypeScript packages did not change. Design: ADR 0043
(Accepted by the maintainer on 2026-12-23). **It implements SPEC §9.1** and carries
out §3.1, §4.8, §4.9, §5.2 and §6.4. It changes no SPEC rule, but reads two sentences
in its own way: "before execution" in §5.2 and "before cleanup" in §4.9.

Two collections on Android 17 / WebView 145 pass 498 checks in `verify_t40.py`. T36
and T38 changed too and were collected again: 316 and 2,861 checks. T37 and T39 pin
some of the same files, which stayed as they were, and still pass. Two independent
reviews looked at a state that had passed every check. The one of the library found
that a reloaded page was told the color scheme of the start, that the bridge asked
WebView for a URL that may still be pending, and that a failed `open` left its
runtime alive. All are fixed, and so is the gap that T39 had found in T38: an image
registered at the path of a missing entry. The one of the tests led to stronger
scenarios. All 57 defects planted in the Android code and the adapters fail a
check now.

The emulator took too much of this Mac during the task, which the maintainer
noticed. Since then it runs with two cores, only while tests run, and is shut down
right afterwards. It is off now.

Asked whether to accept ADR 0043 and commit T40, the maintainer answered "커밋 푸시
하자". ADR 0043 is accepted, with the new name `window.moonpool` and both readings.
T40 was then merged into master by fast-forward and pushed, also at the
maintainer's word.

Open for the maintainer:

- **SPEC §9.2 is not met before T44.** Nothing stops a forbidden navigation yet, so
  only the reference app may use the bridge.
- A document that a `javascript:` address made keeps the package's URL and gets a
  generation. Its content is the app's own and stays under the package's policy, but
  the loader did not serve it. T44 has to decide.
- T42 has to compare the document again where a provider call enters Kotlin. Text that
  the isolate already has when its document ends is still evaluated there; today
  that starts nothing.
- Nothing limits the size or the number of messages (T53).
- The open points of T39 below stay open, except the one about Android's entry path.

Next: T41, the same bridge on iOS, which can take over the shape of ADR 0043, or T42,
the first providers on Android. The scripts that planted defects and altered the
reports were temporary and are not in the repository.

[Evidence](docs/android-guest-bridge-verification.md) ·
[Criteria and commands](native/android/README.md#t40-guest-bridge)

## 2026-12-23 checkpoint — T39 part 3 iOS image routes verified

A registration can now name remote images: a fixed path on the app's origin, one
HTTPS target and an image type. `PackageLoader` answers that exact path with the
image and everything else from the package, as before. `RemoteImages` compares
scheme, host, port and encoded path before the first request and each redirect, and
`ImageRequest` sends each request in a `URLSession` of its own. A Portal answers 16
images at a time beside its 16 files, lets 1,000 more wait, and ends its image
requests with itself. Design: ADR 0042 (Accepted by the maintainer on 2026-12-23).
It changes no SPEC rule. It carries out §8.5 and adds nothing to §9. With this part
T39 is complete.

Two collections on iOS 26.4.1 pass 5,671 checks in `verify_t39.py` for the three
parts together, a partitioned cookie included. Measurements came first and shaped
the design: with every ambient credential off, `URLSession` still repeats a `GET`
after a dropped connection or a `Negotiate` challenge, follows a server's advice to
use another port, and has a second loader that a server can crash. Two independent
reviews then looked at a state that had passed every check, and again at the
corrections. The one of the library found that a certificate could make the system
request any URL, that many small chunks delayed the time limit for minutes, that a
page could stop the host's main thread with 50,000 waiting images, and that a
`URLProtocol` which another library adds to every new session could take over the
requests. All are fixed. The one of the tests damaged the library in 28 ways, and
27 passed: no server of the fixture had a wrong certificate, for example.
Now the verifier notices 106 of 115 planted defects, and the other nine change
nothing that a request or an answer shows.

This session ran on another Mac with Xcode 27.0. All three parts were collected
again there, so the retained reports now name that toolchain. T36–T38 sources were
not touched and their verifiers still pass, as does `pnpm run check`. The dedicated
simulator was booted for the task and shut down afterwards. A keychain reset leaves
its trust store as it is, so the three test authorities of this session were deleted
from there. The other simulators were left as they were.

Asked whether to accept ADR 0042 and commit part 3, the maintainer answered
"커밋하고 푸시하자". ADR 0042 is accepted, with its reading of "ambient
credentials" in SPEC §8.5: a proxy that the host gives to its whole process, with a
password, also serves the images, and gets that password. Part 3 is committed on
branch `feat/t39-ios-image-routes`, which is pushed to origin. No pull request was
opened.

Later the same day a session on the Mac of parts 1 and 2 read the branch and checked
it there. The library and the app also build with Xcode 26.4.1, without a warning.
The verifiers of T36–T39 pass (246, 265, 2,855 and 5,671 checks), and so does each
step of `pnpm run check`. Nothing was run on a simulator. Asked whether to merge the
branch, the maintainer answered "master에 합치자" and then "푸시하자": it is merged
into master by fast-forward and pushed.

Open for the maintainer:

- A registered image server can still harm the whole app through `URLSession`: very
  many header fields of one name stop every session of the process for a while, 809
  bytes of Brotli take 2 GB of memory, and many small chunks keep a processor core
  busy. No setting that is safe to use limits this. The remedy would be an HTTP
  client of our own; T53 weighs it with the other limits. These and the crash of the
  newer loader look like bugs that Apple should hear of.
- A page can fill the memory of the host app: what it asked for stays there until it
  reads it, 430 MB for 100 images of 4 MiB. Package files have behaved so since part
  1, and have no limit on how many may wait. This belongs to T53 too.
- On an iOS 27.0 simulator a mini app can go on computing after its Portal has
  ended: a script that never returns keeps its process and a processor core until
  the host app ends. On iOS 26.4.1 the process ends with the WebView (IL21). No
  public call was found that stops it. Everything else of T39 behaved the same or
  more safely there. Asked on 2026-12-23, the maintainer made it a condition for T45
  to check this on the newest iOS 27 and on an iPhone. The cause was found on
  2026-12-24, see the checkpoint of that day. The
  [plan](docs/native-implementation-plan.md#before-t45-the-ios-27-check) lists what
  to find out.
- Under Xcode 27 `native/ios/build.py` (T37) does not find its product any more,
  because Swift 6.4 writes the module elsewhere. T39's script handles both. The
  reports of T37 and T39 pin the hash of `build.py`, whose helpers T39 uses, so a
  fix needs two new collections of each.
- The open points of parts 1 and 2 below stay open.

Next: T40 and T41, the authenticated guest bridge on each platform (SPEC §9.1 and
§5.2). Before the iOS service client (T43), read what ADR 0042 says about repeats:
a repeated `POST` would matter more than a repeated image. The scripts that planted
defects and altered the reports were temporary and are not in the repository.

[Evidence](docs/ios-image-routes-verification.md) ·
[Criteria and commands](native/ios/README.md#t39-image-routes-part-3)

## 2026-12-22 checkpoint — T39 part 2 iOS store gate verified

`PortalWeb.open` now passes a store gate between binding and loading. It installs
cookie deny for the app's store and reads it back, asks both of WebKit's sources
for cookies and reads deny again. The first answer that rules the store out ends
the check, and "no cookies" counts only if one network process answered
throughout, within ten seconds. The openings of one store run one after the
other. Every refusal from the binding on retires the app's live Portals: all
become inactive, then all are cleaned up, then each host hears of it. `Portal` is
now the view itself and keeps its WebView, because only the release of a WebView
always ends its page. Design: ADR 0041 (Accepted by the maintainer on
2026-12-22). It changes no SPEC rule. It carries out §8.2.2, §8.4 and the
retirement order of §9.2, and leaves §9 as it is.

Two collections on iOS 26.4.1 pass 1,808 checks in `verify_t39.py` for parts 1
and 2 together, and 57 defects planted in the library are all caught.
Measurements came first and shaped the design: when WebKit's network process dies
during a check, both sources answer "no cookie" for a store that has one, and the
store's own deny does not show it. The gate therefore marks the process through a
second store that lives only in its memory. Independent reviews found no way to
load a page against §8.2.2, but that a page could outlive a Portal which the host
released without closing, that a live Portal ran on until the whole check had
ended although its store was already known to be unsafe, that an opening cancelled
while it waited still took its turn, that an ended Portal kept the package's
directory open, and that 13 of 26 damaged gates passed the first version of the
tests. Each defect was reproduced as a failing check before its fix.
T36–T38 sources were not touched and their verifiers still pass, as does
`pnpm run check`. The dedicated simulator was booted for the task and shut down
afterwards, and the other simulators were left as they were.

The maintainer answered "승인 커밋", which accepted ADR 0041, and later the same
day "일단 master 에 합쳐만 둬" and "푸시는 해둬": branch `feat/t39-ios-store-gate`
is merged into master by fast-forward and pushed, together with T38 part 3 and
T39 part 1. The branch stays local. Part 3 was not started. Everything the task
had started is off, and its temporary apps are removed from the simulator.

Open for the maintainer:

- One slow binding delays the opening of every other app, because part 1 makes
  bindings one at a time for the whole process (ADR 0040). An order per app would
  be enough. The reviewer measured two seconds with a store that answered slowly.
- The three open points of part 1 below stay open.

Next: T39 part 3, the registered image routes (§8.5), with a partitioned cookie.
To start it:

- Read SPEC §8.5, ADR 0029 and ADR 0039. The Android criteria L19–L25 in
  `native/android/README.md` are the model. The iOS ones start at IL22, and their
  failing checks come before the code.
- The gaps that ADR 0039 closed in OkHttp need measuring in `URLSession` before
  the design: the host's client certificate, proxy passwords, requests the client
  repeats by itself, idle connections and a very long `Location`. T28 already
  found that `URLSession` sends a request twice after a `Basic` challenge unless
  the challenge is
  [cancelled](docs/native-http-transport-verification.md#conflict-2-ios-resends-a-request-after-a-basic-challenge).
  A 401 fails an image anyway, so cancelling should fit here.
- A partitioned cookie needs an HTTPS page. T28 measured that both of WebKit's
  sources name it, so the gate should answer `cookiesPresent`.
- An image request must end with its Portal, which fails its open requests before
  it lets go of the WebView.
- The scripts that planted defects in the library and altered the reports were
  temporary and are not in the repository.

[Evidence](docs/ios-store-gate-verification.md) ·
[Criteria and commands](native/ios/README.md#t39-store-gate-part-2)

## 2026-12-22 checkpoint — T39 part 1 iOS local loader verified

T39 follows the three parts of T38. Part 1 adds the Swift package
`native/ios/PortalWeb`: `PortalWeb.open` checks a registration, reads
`moonpool.json`, binds the app to its identified store and only then creates a
WebView at `moonpool://<id>`, whose requests `PackageLoader` answers from the
registered directory. The driver app is `native/ios/LoaderApp`. Design: ADR
0040 (Accepted by the maintainer on 2026-12-22). It changes no SPEC rule and
touches none of §9.

Two collections on iOS 26.4.1 pass 937 checks in `verify_t39.py`, and 23
defects planted in the library are all caught. An independent review found no
way to read outside bytes or another app's data, but five other defects: a page
could use up the file descriptors of the process, a link out through a
directory and back in told whether the directory exists, a failed first
registration could leave a record that blocks the app for good, a large
manifest stopped the main actor, and a package file with a second hard link was
refused at random. Its second look at the fixes found that a request aborted
while it waited stayed in memory, and that one check did not show what it
claimed. Each defect was reproduced as a failing check before its fix.
T36–T38 sources were not touched and their verifiers still pass, as does
`pnpm run check`. The dedicated simulator was booted for the task and shut down
afterwards. It also holds an app that is not part of Moonpool, which was left
alone.

The maintainer answered "승인하고 커밋 하자": ADR 0040 is accepted, with its two
readings of SPEC §8.3 (WebKit is the "platform URL parser", and refusing every
symbolic link meets the containment rule), and part 1 is committed on branch
`feat/t39-ios-local-loader`. Later the same day the maintainer answered "합치고
시작하자": the branch is merged into master by fast-forward (`b97bb3a`). It was
pushed with part 2.

Open for the maintainer:

- One sentence in SPEC §8.3 could state the accepted reading of links, for
  example "A host MAY refuse any path that passes a symbolic link."
- SPEC §7 sets no maximum size for `moonpool.json`, and both loaders read it
  whole. The suggestion is to decide one in T53, with the 16 requests a Portal
  answers at a time.
- T48 needs a procedure for an app refused as `storeMissing`.

Next: T39 part 2, the store gate (§8.2.2, §8.4).
[Evidence](docs/ios-loader-verification.md) ·
[Criteria and commands](native/ios/README.md#t39-local-loader-part-1)

## 2026-12-22 checkpoint — T38 part 3 Android image routes verified

`MiniAppRegistration` now also carries the remote images of one app: a local
path, an HTTPS target and a media type each, plus further redirect targets.
`PackageLoader` tries an image route after the exact-origin check and
otherwise serves the package; neither falls back to the other. `RemoteImages`
follows redirects by hand and checks scheme, host, port and exact encoded path
before every request, at most five. Its OkHttp 5.5.1 client has redirects,
retries, cookies, authentication, client certificates, SOCKS proxies and
caching off. An image that fails before its body is a local 502. Ending a
Portal cancels its requests. Design: ADR 0039 (Accepted by the maintainer on
2026-12-22).

Two collections on Android 17 / WebView 145 pass 2,855 checks in
`verify_t38.py`, all three parts together, and 56 tampered reports each fail
at the intended criterion. `t38_fixture.py` serves the images over HTTPS and
records every request; `run_t38.py` starts and stops it. Two things changed on
the way. Measurements disproved the first design, which downloaded
while WebView read the body: with twelve slow images it delayed package files
more than waiting for the headers. An independent review then found that the
client offered the host's TLS client certificate, that OkHttp repeated a 503
with `Retry-After: 0` (a condition ADR 0027 already named), that idle
connections broke the next image, that a very long `Location` cost seconds of
CPU, and that the time limit restarted at each redirect. Its second look at
the fixes found that Java gives a SOCKS proxy the host's process-wide password.
Each was reproduced as a failing check before its fix. T36 sources were not
touched and it still passes 246 checks; `pnpm run check` passes. The emulator
was booted for the task and shut down afterwards.

The maintainer answered "승인으로 기록", then "master 에 합치고 다음단계
진행하자": ADR 0039 is accepted, which completes T38, and branch
`feat/t38-android-image-routes` is merged into master by fast-forward. It was
pushed with T39 part 2.

Open for the maintainer: the OkHttp settings ADR 0027 accepted for the native
service client (T42) leave the client certificate and the SOCKS password exposed
too; the suggestion is to amend it when T42 starts, with both off by default.
WebView answers all its views in the process on one small set of threads, so
many slow images in one app delay package files in every Portal; the suggestion
is to decide a cap in T53. Whether SPEC should restrict remote images a page
requests directly (§8.6) stays open from part 1. T56 reviews `compileSdk` 37
and what OkHttp adds to a host app: the `INTERNET` permission, an
`androidx.startup` provider and one asset. Next: T39, the iOS loader, gate and
image routes.
[Evidence](docs/android-image-routes-verification.md) ·
[Criteria and commands](native/android/README.md#t38-image-routes-part-3)

## 2026-12-17 checkpoint — T38 part 2 Android store gate verified

The maintainer chose to gate stores first and move registered image routes
(§8.5) to a part 3, and to give the library no native cookie writer. Each
binding now records the store rule `worker-src-none/1`; a record without it is
refused as `STORE_INELIGIBLE`, since Android cannot list a Profile's service
workers. Before every load, on the UI thread, `StoreGate` detects a lost
policy (`POLICY_LOST`), installs and reads back deny for the Profile and the
WebView (`POLICY_UNVERIFIED`), and requires `hasCookies()` to be false
(`COOKIES_PRESENT`, `COOKIE_CHECK_FAILED`). A store refusal retires every
live Portal of that store: all inactive first, then each reported to the
instance that admitted it and cleaned up. `Portal.close()` ends one Portal.
Design: ADR 0038 (Accepted by the maintainer on 2026-12-17).

Two collections on Android 17 / WebView 145 pass 1,335 checks in
`verify_t38.py`, parts 1 and 2 together, and 20 tampered reports each fail at
the intended criterion. An independent review led to per-Portal listeners, a
cookie hook that never sees the Profile, retirement when opening the cookie
operations throws, and evidence for deny locality, the restart, `destroy()`
and a throwing listener. Part 1's L11 now requires that no store holds a guest
cookie. T36 sources were not touched and it still passes 246 checks;
`pnpm run check` passes. The emulator was booted for the task and shut down
afterwards.

The maintainer answered "그렇게 하자", then "합치자", then "push해": ADR 0038 is
accepted, and branch `feat/t38-android-store-gate` is merged into master by
fast-forward and pushed; the branch stays local. Open for the maintainer: writer exclusion stays an
integration rule that host code must not reach `moonpool-v1-*` Profiles, and
nothing checks between admissions; stores without the rule stay refused until
a migration is designed. Part 3 next: registered image routes (§8.5) with OkHttp, the
network permission and an HTTPS fixture, which also covers partitioned
cookies.
[Evidence](docs/android-store-gate-verification.md) ·
[Criteria and commands](native/android/README.md#t38-store-gate-part-2)

## 2026-12-17 checkpoint — T38 part 1 Android local loader verified

The maintainer chose to split T38 into two parts, to package mini apps as APK
assets under `assets/moonpool-apps/<id>/`, and to use the dedicated
`Moonpool_C10_Retirement_API37` AVD. Part 1 adds the `portal-web` library and
the `loader-app` reference app to `native/android/`. `PortalWeb.open` checks
the id and root, reads the manifest's id and entry, binds the app to its
Profile (record before Profile, refuse every other state), selects the Profile
and only then loads the entry. `PackageLoader` answers every `.invalid` request
locally and adds `nosniff` and `frame-src <origin>; worker-src 'none';
object-src 'none'; connect-src <origin>; form-action <origin>` to every
response. Design: ADR 0037 (Accepted by the maintainer on 2026-12-17).

Two collections on Android 17 / WebView 145 pass 1,060 checks in
`verify_t38.py`; the TS `parseManifest` passes the same 58 manifest vectors.
The connection and form policy holds in all seven document paths. An
independent review led to `object-src 'none'`, an early root check, streamed
bodies, field-level manifest parity, a required `worker-src` report for the
service worker, the path checks and a cross-Profile cookie check. T38 changed
`settings.gradle.kts` and narrowed T36's `build.py` sources, so T36 was rebuilt
and recollected; it still passes 246 checks. The emulator was booted for the
task and shut down afterwards.

The maintainer answered "합치자", then "push해": branch
`feat/t38-android-local-loader` is merged into master by fast-forward and
pushed; the branch stays at the same commit. Open for the maintainer: whether SPEC should restrict remote
subresources such as images and scripts (§8.6 names only five APIs and forms);
whether `moonpool.json` may start with a BOM (§7 does not say); T42 must run
full manifest validation before guest load. Part 2 next: cookie admission
(§8.2.2), store eligibility (§8.4), image routes (§8.5), writer exclusion;
image routes later moved to part 3.
[Evidence](docs/android-loader-verification.md) ·
[Criteria and commands](native/android/README.md#t38-local-loader-part-1)

## 2026-12-16 checkpoint — T37 iOS host runtime verified

The maintainer chose a Swift package in `native/ios/`, an actor per runtime on
its own serial queue, and the dedicated `Moonpool C10 Retirement` simulator.
The `MoonpoolHostRuntime` library runs the unchanged T35 `host.js` behind a
small iOS adapter in one `JSVirtualMachine` and `JSContext` per Portal. Both
scripts are read from the app bundle and hash-checked. Guest text enters as a
function argument; host text leaves through a Swift block and reaches the
listener after the JavaScript call returns. Design and limits: ADR 0036
(Accepted by the maintainer on 2026-12-16).

Two collections on iOS 26.4.1 (iPhone18,1 simulator, Xcode 26.4.1, Swift
6.3.1) pass 265 checks in `verify_t37.py`. The host texts equal the Node VM
vectors and Android's T36 report exactly. Every context and virtual machine
was released. An independent review found no runtime ordering or locking
defect; its tooling and evidence findings were fixed before the retained runs.
The simulator was booted for this task and shut down afterwards; the other
twelve simulators were never started.

Notes for later tasks: T41 must refuse ill-formed guest text before it
becomes a Swift string (SPEC §4.8). T43 providers must check the native phase
(SPEC §5.2). A script that never returns cannot be stopped (T53). Android's
`verify_t36.py` does not yet check each report's run name.
[Evidence](docs/ios-host-runtime-verification.md) ·
[Criteria and commands](native/ios/README.md)

## 2026-12-16 checkpoint — T36 Android host runtime verified

The maintainer chose a new `native/android/` Gradle project in Kotlin. The
`host-runtime` library runs the unchanged T35 `host.js` behind a small
Android adapter in one JavaScriptSandbox isolate per Portal. Both scripts are
hash-checked before the engine connects. Host text leaves through a message
port as ASCII JSON; guest text enters as an escaped literal. No endpoint
exists before configuration. Design and limits: ADR 0035 (Accepted).

Two collections on the dedicated `Moonpool_C10_Retirement_API37` emulator
(Android 17, WebView 145.0.7632.218) pass 246 checks in `verify_t36.py`,
including exact output parity with the Node VM vectors. Device collection
found three defects and an independent review found seven more, all fixed
before the retained runs (listed in the evidence). The emulator was booted for
this task and stopped afterwards; no pre-existing device was used.

SPEC §5.2 note for T42: native retirement does not interrupt an evaluation
already submitted to the isolate, so provider calls must check the native
phase. Not exercised: tampered-script and missing-feature refusals.

The maintainer accepted ADR 0035 on 2026-12-16. T37 runs the same vectors
in iOS JavaScriptCore. T40 connects a real guest WebView, T42 providers and
T46 sandbox-process loss. The Kotlin compiler 2.2.10 is now in the Gradle
cache, so `python3 native/android/build.py` builds offline.
[Evidence](docs/android-host-runtime-verification.md) ·
[Criteria and commands](native/android/README.md)

## 2026-12-07 checkpoint — T35 native entry and local bundle verified

The shared native host and client entry points use the T34 codec and the
document-bound `0.2` kernel. The host routes the five approved native methods
through an explicit typed provider outcome. Parameter errors precede
provider availability, and the trusted native provider still owns exact
target preparation, authorization and I/O.

`pnpm run check` passed 1,170 Vitest tests, nine Python checks, both type
checks and both example builds. `pnpm run test:native-bundle` passed the
separate-realm handshake and typed service-failure check. Both IIFE outputs
were byte-identical across consecutive builds and omit source maps. Terra's
review found the URL-validation precedence issue, which was corrected and
covered by a regression test.

T35 retains native runtime proof. T36/T37 run the generated bundles in the
selected Android and iOS engines; T40–T43 verify actual document ownership,
terminal delivery, provider authorization and service behavior. Twelve of 44
native tasks are complete. The next runtime verification is T36.
[Native bundle and entry contract](native-runtime/README.md),
[Native implementation plan](docs/native-implementation-plan.md#c-androidios-reference-pocs--t36t45)

## 2026-12-07 checkpoint — T31 accepted and shared T32–T34 implemented

The maintainer approved the native pending-call and session lifetime rules.
SPEC §4.9 and §6.5 record endpoint-local `-32008` settlement, timeout without
verified loss, and the independent app session-reset fence.

The pure Host and Client now use the trusted `0.2` document binding before
id correlation or dispatch. `0.1` remains the default browser behavior. A
retired native connection cannot reopen or send late work. The native Client
reuses local close and timeout handling, and an app-session error remains
separate from connection closure. The shared native text codec classifies
malformed text and duplicate members, preserves negative zero and string code
units, and shares its detached snapshot with the browser JSON boundary.

Targeted tests and `pnpm run check` passed (1,159 Vitest tests, nine Python
checks, both type checks and both example builds). Terra found no issues in
the shared implementation review. Twelve of 44 native tasks are complete.
At that checkpoint, the T35 native-facing entry and bundle were next. Verified native document
ownership, terminal signals and real provider integration remain scheduled.
[Accepted T31 contract](docs/adr/0034-settle-native-pending-calls-at-lifetime-boundaries.md),
[Native text vectors](packages/protocol/test/fixtures/native-text-vectors.json)

## 2026-12-07 checkpoint — T30 accepted and T31 proposed

The maintainer approved the recommended native `0.2` profile and `documentGeneration`
contract. SPEC §5.2 defines trusted manifest selection, document admission,
generation validation before id handling, same-generation initialize retries and
captured asynchronous delivery. The browser-development `0.1` contract and the
package implementation are intact. T25/T26 archive verification passed 175 and
187 controls. Terra independently reviewed the accepted T30 scope.
`pnpm run check` passed 1,134 Vitest tests, nine Python checks, both TypeScript
checks and both example builds.

At that checkpoint, ADR 0034 proposed the T31 contract for verified local close, document replacement,
renderer loss and app session reset. The existing 170 lifecycle and pending-call
tests passed. Both 72-case C11 reset-failure reports and both platforms' owner
restart reports replayed successfully. Terra found no conflict in the T31
draft. Native signal delivery and integration remain verification gates.
Eight of 44 native tasks are complete, and T28 full
conformance remains open.
[Accepted T30 contract](docs/adr/0033-bind-native-frames-to-negotiated-document-generations.md),
[T31 lifetime proposal](docs/adr/0034-settle-native-pending-calls-at-lifetime-boundaries.md)

## 2026-12-07 checkpoint — T29 accepted and T30 proposed

The maintainer authorized the recommended T29 contract. SPEC §4.8 defines
native text framing and its malformed-input rules. SPEC §6.5 defines the five
native HTTP and cookie methods, UTF-8 bodies, projected response headers and
typed errors. The `0.1` browser contract and package implementation are intact.
The negotiated native profile version is a T30 decision.

The 338 targeted existing tests passed, as did eight migration fixture tests
and both retained 76-case C12 failure reports. Terra's review prompted an
explicit separation of malformed request and response ingress. The final
`pnpm run check` passed 1,134 Vitest tests, nine root Python checks, both type
checks and both example builds. Provider implementation and integrated native
verification remain in the roadmap.

T30 proposes a native `0.2` profile with trusted document admission, explicit
`documentGeneration` correlation, and generation-bound initialization and
delivery. The T25/T26 reports replayed 175 and 187 controls. Terra reviewed the
draft. A maintainer decision on the public version and wire field is pending.
Seven of 44 native tasks are complete. T28's full conformance and T31 lifetime
semantics remain open.
[Accepted T29 contract](docs/adr/0032-define-native-json-text-and-service-contract.md),
[Subsequent T30 version and document-generation decision](docs/adr/0033-bind-native-frames-to-negotiated-document-generations.md)

## 2026-12-07 checkpoint — T28 native baseline and T29 contract review

The maintainer approved native bootstrap ownership and delegated routine
decisions. Report progress without per-step approval and reserve approval
questions for consequential choices. SPEC §9.1 binds public bootstrap delivery
to the host-selected registration, admitted document and private runtime.
SPEC §7 clarifies native platform admission. SPEC §8.2.2 and §9.4 record the
already accepted WebView cookie admission and native credential isolation rules.

Offline rechecks passed 175 Android sender controls, 187 iOS message controls
and 120 private runtime checks. The cookie rechecks passed 48 inventory and
admission samples, the iOS 168- and 36-store series, the invalid-policy pairs
and both injected iOS disagreement cases. The paired C04 and 71-case broker
replays also passed. Integrated loader, transport and provider verification
remains in the C01–C12 acceptance plan. Six of 44 native tasks are complete;
T28's host design baseline is recorded and full conformance remains open.
`pnpm run check` passed 1,134 Vitest tests, nine root Python checks, both
type-check configurations and both example builds.

At that checkpoint, ADR 0032 proposed the native text boundary and initial
public service contract. The existing package baseline passed 338 focused tests. Local
diagnostics pinned standard JSON edge behavior, strict UTF-8 rejection and
macOS response-header projection for repeated fields. The paired C12 live
and failure reports replayed 73 and 76 cases respectively on each platform.
The public contract
recommendation uses UTF-8 text and the five scoped service methods under a
negotiated native profile. T30 decides version migration and document identity;
T31 decides pending and close behavior. Production package changes follow the
approved contract at T32–T35.
[Native baseline](docs/native-origin-contract.md#6-normative-decisions-and-acceptance-gates),
[Subsequent T29 public contract decision](docs/adr/0032-define-native-json-text-and-service-contract.md)

## 2026-12-07 checkpoint — T28 publication set

The maintainer requested publication of the work to date from `master`. The
evidence commits retain the C09 frame and request checks (`7187474`), C10
profile retirement checks (`e105293`) and C11/C12 native broker checks
(`5153530`). This checkpoint accompanies the approved native policy updates.

The publication checks passed `pnpm run check`, 143 targeted Python fixture
tests and 29 targeted JavaScript tests. T28 was open at six of 44 native tasks
with the native bootstrap ownership decision awaiting approval at publication.
[Subsequent native bootstrap decision](docs/native-origin-contract.md#accepted-native-bootstrap-ownership)

## 2026-12-07 checkpoint — C05 native service cookie context adopted in SPEC

The maintainer approved the registered first-party service context. SPEC §8.7
derives it from the exact app's trusted registration and the approved HTTPS
service origin for each granted request. The host selects only from that app's
native jar under the matching rules. Explicit omit suppresses sending and
storing cookies, and each explicit redirect request requires new authorization
and context. WebView origin, navigation and guest claims carry no authority.

Both platforms' eight isolated C05 cases and eight planned arrivals passed
and agreed. The 71-case broker replays and both C04 corpora also passed.
GPT-6.1 Terra confirmed the approved scope. T42/T43 retain real native
dispatch and guest-origin coverage, with T29/T31 for public and pending-work
semantics. The final `pnpm run check` passed 1,134 Vitest tests, nine root
Python checks, both TypeScript configurations and both example builds, with
existing Biome and Vite notices.

The next approval item at that checkpoint was native bootstrap ownership. T27's 120 evidence
checks reverified 12 owners and 180 common-kernel vectors, and both VM
contract tests passed. The T25/T26 archives passed 175 and 187 controls.
Guest bootstrap integration and document-generation rules remain follow-up
work. T28 remains open, with 6 of 44 native tasks complete.
[SPEC §8.7](SPEC.md#87-native-service-cookie-context),
[Accepted C05 rule and evidence](docs/native-cookie-http-conformance-plan.md#accepted-c05-native-service-session-context),
[Subsequent native bootstrap decision](docs/native-origin-contract.md#accepted-native-bootstrap-ownership)

## 2026-12-07 checkpoint — Verified iOS identified-store startup adopted in SPEC

The maintainer approved the iOS startup requirement. SPEC §8.2.1 requires a
verified WebKit startup sequence to finish before identified persistent store
enumeration for guest admission. Initialization carries no guest content or
authority. Unverified or failed startup refuses admission locally before
enumeration or guest load.

The iOS archive verifier passed 1,344 assertions with 52 observations and
92 identity rows. The six separate startup controls retain four historical
cold crashes and two successful pre-initialized cases on iOS 26.4.1 with the
recorded Xcode/SDK 27 build. Verifier unit tests passed six checks and the
standalone Swift admission and registry suite passed 37. Routine validation
used retained archives. GPT-6.1 Terra confirmed the scope. T39 retains the
integrated startup and persistent-store check for claimed configurations.
`pnpm run check` passed 1,134 Vitest tests, nine root Python checks, both
TypeScript configurations and both example builds, with existing notices.

The next approval item at that checkpoint was C05's registered first-party
native service context.
The eight C05 cases and eight planned service arrivals passed per platform,
with matching normalized results and no cross-platform differences. The paired
71-case suites and shared C04 corpus also passed. They use isolated fixture
brokers with synthetic Portal owners. T42/T43 retain the actual native bridge,
grants and physical guest origin checks. T28 remains open, with 6 of 44 native
tasks complete.
[SPEC §8.2.1](SPEC.md#821-ios-identified-store-startup),
[ADR 0026 startup decision](docs/adr/0026-bind-native-origins-loaders-and-bootstrap.md#accepted-ios-identified-store-startup--2026-12-07),
[Subsequent C05 service-session decision](docs/native-cookie-http-conformance-plan.md#accepted-c05-native-service-session-context)

## 2026-12-07 checkpoint — C09 direct WebView connection and form policy adopted in SPEC

The maintainer approved the direct connection and form policy. SPEC §8.6
requires enforcement before guest execution and before sending direct remote
WebView Fetch, XHR, Beacon, WebSocket or EventSource requests, or off-origin
form requests. Local package resources and registered image routes remain
available. Remote service APIs use the explicit native capability with
app-specific HTTPS service origins approved by the host.

All 240 archived channel captures passed across the six document paths and
accounted for 360 HTTPS receipts. The three guarded main-document form attempts
per platform report six `form-action` observations with zero form receipts.
The original verifier still reports its six historical image redirect failures.
T38/T39 retain integrated execution-path controls, T42/T43 the granted service
path, and T44/T45 native form/navigation checks with positive controls. GPT-6.1
Terra confirmed the approved scope and flagged an omitted remote qualifier in
the conformance summary, which was corrected. The final `pnpm run check`
passed 1,134 Vitest tests, nine root Python checks, both TypeScript configurations
and both example builds, with existing Biome and Vite notices.

The next approval item at that checkpoint was safe startup before iOS
identified-store enumeration.
Offline verification passed 1,344 assertions with 52 samples and 92 identity
rows. Six separate startup controls record four historical cold crashes and
two successful pre-initialized cases on the retained iOS configuration.
T28 remains open, with 6 of 44 native tasks complete.
[SPEC §8.6](SPEC.md#86-native-webview-connections-and-forms),
[Accepted C09 connection and form policy](docs/native-cookie-http-conformance-plan.md#accepted-c09-direct-webview-connection-and-form-policy),
[Subsequent iOS startup decision](docs/native-origin-contract.md#accepted-ios-identified-store-startup)

## 2026-12-07 checkpoint — C09 registered remote images adopted in SPEC

The maintainer approved separate host-registered image routes. SPEC §8.5
permits fixed local image names mapped to trusted app-specific HTTPS targets.
Package paths remain subject to §8.3. The dedicated native image client
checks every request, including redirects, before sending it. It disables
automatic redirects, ambient credentials, cookies and caching and keeps
upstream Set-Cookie out of the WebView and every cookie store.

The Android and iOS replays passed 48 image captures across six document
paths and checked 216 HTTPS receipts. The five paths with separate logs
matched all 180 relevant rows. Denied final requests had zero receipts.
The earlier native image redirect pair also replayed. GPT-6.1 Terra
confirmed the approved scope. T38/T39 retain integrated route separation,
image response handling and credential isolation. `pnpm run check` passed
1,134 Vitest tests, nine root Python checks, both type-check configurations
and both example builds, with existing Biome and Vite notices.

The next approval item at that checkpoint was the rule for direct WebView
connections and form submission. Five channels passed all 240 archived captures
across the six paths, accounting for 360 HTTPS receipts. The initial
fixture shows three guarded main-document form attempts per platform with
six `form-action` observations and zero form receipts. It retains all six
historical image redirect failures. Integrated connection, form and grant
verification stays with T38/T39, T44/T45 and T42/T43 respectively. T28 remains
open, with 6 of 44 native tasks complete.
[SPEC §8.5](SPEC.md#85-native-routes-for-registered-remote-images),
[ADR 0029 image policy](docs/adr/0029-check-static-resource-redirects-in-the-native-probe.md#accepted-native-remote-image-policy--2026-12-07),
[Subsequent C09 connection and form decision](docs/native-cookie-http-conformance-plan.md#accepted-c09-direct-webview-connection-and-form-policy)

## 2026-12-07 checkpoint — C09 frame and worker policy adopted in SPEC

The maintainer approved the C09 policy. SPEC §8.4 requires the trusted loader
to serve executable guest HTML with enforcing CSP using the exact registered
origin for `frame-src` and `worker-src 'none'`. Inherited and replacement
`about:blank` and `srcdoc` subframes require verified origin and policy
retention. The host verifies store eligibility before loading and refuses
unverified stores while preserving existing data.

Four archived report pairs per platform, the iOS comparison and 12 Android
cold admission cases replayed with zero failures. GPT-6.1 Terra independently
confirmed the approved scope. `pnpm run check` passed 1,134 Vitest tests,
nine root Python checks, both TypeScript configurations and both example builds,
with existing Biome and Vite notices. T38/T39 retain integrated document and
existing-store coverage, including the production evidence for worker eligibility.
T28 remains open, with 6 of 44 native tasks complete.

The next approval item at that checkpoint was the registered remote image
policy. All 48 archived captures across six document paths passed, with 216
HTTPS receipts checked and 180 matched against separate original server logs.
Denied final requests had zero receipts. These are bounded images and fixture
runtimes. T38/T39 retain
integrated route separation, response and credential-isolation verification.
[SPEC §8.4](SPEC.md#84-native-frame-and-worker-policy),
[Accepted C09 policy and evidence](docs/native-cookie-http-conformance-plan.md#accepted-c09-frame-and-worker-policy),
[Subsequent C09 remote image decision](docs/native-cookie-http-conformance-plan.md#accepted-c09-registered-remote-image-policy)

## 2026-12-07 checkpoint — Native document navigation and Portal retirement adopted in SPEC

The maintainer approved the native navigation profile. SPEC §9.2 requires
pre-load navigation guards and retirement of only the affected Portal on
forbidden navigation, even when the destination was blocked. Mark the Portal
inactive before bridge and WebView cleanup. A host-approved, user-activated
external link can preserve the current document when its in-Portal navigation
was definitively cancelled before document replacement and retirement.

T24's retained verifier passed 790 iOS assertions. The two C10 host-locality
reports per platform replayed with zero failures. They cover permissive
navigation observations and cookie-policy retirement, respectively. T44/T45
retain integrated navigation and external-link handoff verification. GPT-6.1
Terra independently reviewed the rule and agreed scope. `pnpm run check`
passed 1,134 Vitest tests, nine root Python checks, both TypeScript
configurations and both example builds, with existing Biome and Vite notices.

The next approval item at that checkpoint was C09's enforcing frame and worker
policy. Four archived frame-report pairs per platform replayed with zero failures, plus
the iOS comparison and 12 Android cold admission checks. This evidence covers
the fixture paths and the recorded environments. T38/T39 retain the integrated
policy and store eligibility checks. T28 remains open, with 6 of 44 native
tasks complete.
[SPEC §9.2](SPEC.md#9-security-requirements),
[ADR 0026 native navigation decision](docs/adr/0026-bind-native-origins-loaders-and-bootstrap.md#accepted-native-navigation-and-portal-retirement--2026-12-07),
[Subsequent C09 frame and worker decision](docs/native-cookie-http-conformance-plan.md#accepted-c09-frame-and-worker-policy)

## 2026-12-07 checkpoint — Per-Portal local package loader adopted in SPEC

The maintainer approved the local package resource rules. SPEC §8.3 binds
each native Portal's local loader to its exact registered origin and trusted
package root before guest loading. It allows `GET` and `HEAD` for regular files,
requires single decoding and confinement of the file actually read, and fails
denied or missing package requests locally without network fallback. This
amendment is confined to the new local loader subsection in SPEC §8.3.

The manifest test suites passed 196 checks. T23/T24 archive replays passed 344
Android and 790 iOS assertions, including bundled delivery without the loopback
fixtures. GPT-6.1 Terra confirmed the approved scope. Integrated local loader
conformance for O07 remains T38/T39 work, including actual packaged files and
network observations for local failures. `pnpm run check` passed 1,134 Vitest
tests, nine root Python checks, both TypeScript configurations and both example
builds, with existing Biome and Vite notices.

The next approval item at that checkpoint was native document navigation and
Portal retirement.
Two C10 host-locality reports per platform pass and constrain the retirement
evidence to cookie-policy refusal. T44/T45 retain actual navigation coverage
and the system-browser handoff control. T28 remains open, with 6 of 44 native
tasks complete.
[SPEC §8.3](SPEC.md#83-native-local-package-loader),
[ADR 0026 local loader decision](docs/adr/0026-bind-native-origins-loaders-and-bootstrap.md#accepted-native-local-package-loader--2026-12-07),
[Subsequent native navigation decision](docs/native-origin-contract.md#accepted-native-navigation-and-portal-retirement)

## 2026-12-07 checkpoint — Per-message native sender verification adopted in SPEC

The maintainer approved the native sender checks. SPEC §3.1 selects Android
`WebMessageListener`, registered for the Portal's exact origin before guest
load, and retains iOS `WKScriptMessageHandlerWithReply`. SPEC §9.1 requires
platform callback checks for the active Portal's bound WebView, exact registered
source origin and main frame before kernel delivery. The pure `Transport`
interface, wire profile and browser containment are unchanged.

Offline archive replays passed 175 Android controls and 187 iOS controls.
Standalone admission tests passed 11 JVM and 10 Swift cases. These are bounded
fixture and contract checks. The integrated transports are T40/T41 work, and
document binding for same-origin replacements remains T30/T31 work. GPT-6.1
Terra independently confirmed the sender rule and flagged stale iOS measurement
status in the roadmap, which was corrected. `pnpm run check` passed 1,134 Vitest
tests, nine root Python checks, both type-check configurations and both example
builds, with the existing Biome and Vite notices.

The next T28 review at this checkpoint concerned confinement to the registered
local package root.
Manifest tests passed 196 cases and the T23/T24 archive verifiers passed 344
Android and 790 iOS assertions. The actual local loader remains T38/T39 work.
T28 remains open, with 6 of 44 native tasks complete.
[SPEC sender requirements](SPEC.md#9-security-requirements),
[ADR 0026 sender decision](docs/adr/0026-bind-native-origins-loaders-and-bootstrap.md#accepted-native-sender-verification--2026-12-07),
[Subsequent local package loader decision](docs/native-origin-contract.md#accepted-native-local-package-loading)

## 2026-12-07 checkpoint — Persistent guest WebView store binding adopted in SPEC

The maintainer approved binding a persistent guest WebView store to each exact
manifest id. SPEC §8.2 specifies Android's `moonpool-v1-<key>` Profile and iOS's
recorded nonzero UUID for an identified `WKWebsiteDataStore`. Same-app Portals
reuse the store across recreation, restarts and updates. The host validates
ownership before loading and preserves existing data when it refuses load.

Offline rechecks passed for the Android mapping/admission suite (23 vectors
plus simulated admission cases), four Android capture runs (44 observations),
iOS Swift admission and registry checks (37), and retained iOS captures (52
observations, 92 identity rows, six startup controls and 1,344 independent
assertions). Lost, conflicting and unsupported bindings have modeled checks;
the capture evidence covers reuse including cold reopen. No new device runs
were needed for this checkpoint. T38/T39 retain integrated loader validation,
and T48 retains durable recovery.

The Android and iOS archive verifier unit suites passed 7 and 6 tests.
`pnpm run check` passed 1,134 Vitest tests, nine root Python checks, both TypeScript
configurations and both example builds, with existing Biome and Vite notices.
GPT-6.1 Terra confirmed the scope and flagged stale approval wording in the
evidence report, which was corrected. That checkpoint amended only SPEC §8.

The T25 and T26 archives also replayed successfully (175 Android controls
and 187 iOS controls). The Android mechanism and per-message native sender
check were the next approval item at that checkpoint. Integrated sender checks
remain T40/T41, and distinguishing same-origin replacement documents remains
T30/T31 work. T28 remains open and progress is 6/44.
[SPEC §8.2](SPEC.md#82-native-guest-website-stores),
[ADR 0026 binding decision](docs/adr/0026-bind-native-origins-loaders-and-bootstrap.md#accepted-guest-webview-store-binding--2026-12-07),
[Subsequent native sender decision](docs/native-origin-contract.md#accepted-per-message-native-sender-verification)

## 2026-12-07 checkpoint — Common async cookie/HTTP interface accepted

The maintainer approved one explicit native service and cookie interface
for both OSes. It uses an app-owned native jar, host grants and approved
HTTPS services. Omit, manual redirects and the separate app-wide reset
are part of the agreed direction. The existing WebView admission baseline
controls browser cookie exposure. Public types and error and pending-work
semantics remain T29/T31 work, and T48 retains durable recovery.

At this checkpoint the native store, loader and bootstrap contract and the
boundary of the verified configurations were still in review. Native progress
was 6/44.
[ADR 0027 accepted scope](docs/adr/0027-unify-cookie-sessions-through-async-native-http.md#accepted-common-interface--2026-12-07),
[Common interface evidence](docs/native-cookie-http-conformance-plan.md#accepted-common-interface),
[Subsequent guest store binding decision](docs/native-origin-contract.md#accepted-guest-webview-store-binding)

## 2026-12-07 checkpoint — Platform origin mapping adopted in SPEC

The maintainer directed proceeding on the platform origin approval item.
SPEC §8 now records fixed Android local HTTPS using the full base32-encoded
SHA-256 id and the exact `moonpool://` origin on iOS. Registration must
preserve the origin, reject collisions or remapping, and use no network
fallback for the Android local origin. CLAUDE.md records the invariant for
both instruction symlinks. The browser development containment profile
continues to govern the browser transport.

The common cookie/HTTP contract, remaining loader/bootstrap rules, real
Portal integration and durable restoration remain open. T28 and native
progress remain at 6/44.
[SPEC origin rule](SPEC.md#8-origin-and-isolation),
[ADR 0026 approval scope](docs/adr/0026-bind-native-origins-loaders-and-bootstrap.md#accepted-platform-origin-mapping--2026-12-07),
[Common interface decision](docs/native-cookie-http-conformance-plan.md#accepted-common-interface)

## 2026-12-07 checkpoint — Client failures, cookie disagreement and approval review

The original C12 script ran against both native brokers with a truncated
profile body and failed session reset. Both runtimes returned their
fixed error with no pending or follow-up request. Guest outcomes contain
none of the fixture cookie values. Each suite passes all
76 cases and the two reports match 333 original server rows.

Two iOS C10 captures inject only the A3 cookie data-records bit while
retaining the observed deny and empty sources. A1/A2 retire and A3/A4
refuse before guest load. The A marker and the original B/H/U documents
survive, with twelve H/U HTTPS receipts. GPT-6.1 Terra reviewed both
fixtures and independently replayed the retained C12 pair.

The next decision is explicit approval of the platform origin rule in
the T28 draft. The common cookie/HTTP contract, durable restoration and
integrated device evidence remain open. Native progress is 6/44.
[C12 failure evidence](docs/native-cookie-c04-broker-verification.md#c12-stops-after-a-broker-failure),
[iOS cookie-source evidence](docs/ios-profile-retirement-verification.md#retirement-when-the-a3-cookie-sources-disagree),
[Platform origin decision](docs/native-origin-contract.md#accepted-platform-origin-mapping)

## 2026-12-07 checkpoint — Volatile owner lifetime and T28 fixture boundary

Two native process captures per device used the same installed broker
artifact and distinct process IDs. In each process a session cookie and
the expiring cookie survive a same-owner Portal rebind. Each fresh
in-memory owner starts empty. The persistent marker is classified by its
expiry, and the 20 lifetime arrivals match the recorded case. Each run
passes all 74 scenarios. The original server log contains 642 rows.
GPT-6.1 Terra reviewed the process evidence and its limits.

The owned-fixture work now covers six image redirect paths, a shared
client calling both native brokers and the volatile lifetime controls.
Persistent restoration, real Portal integration and the final approved
origin and cookie/HTTP contract remain open. Native progress is 6/44.
[Owner lifetime evidence](docs/native-cookie-c04-broker-verification.md#c11-cookie-scope-across-portal-rebinding-and-process-starts),
[T28 evidence map](docs/native-cookie-http-conformance-plan.md#evidence-needed-after-the-bounded-fixture-review),
[Korean lesson](study/index.html#c11-volatile-owner-lifetime)

## 2026-12-07 checkpoint — Shared client calls both native brokers

The C12 JavaScript fixture ran on Android JavaScriptSandbox and iOS
JavaScriptCore with identical script hashes. Each client completed login,
profile read, 404, manual 302, reset and a 401 after reset. The probe
drivers checked the call sequence, matched the scenario's request fields,
and dispatched through the native-owned Portal. Five service arrivals
per runtime prove the client observations, with zero redirect follow-ups.
Both brokers passed 73 scenarios and both reports match 311 raw rows.
GPT-6.1 Terra reviewed the fixture dispatch boundary and replay.

The driver is fixed to the fixture scenario. The real Portal bridge
and compatibility claims remain integration work.
[Native client evidence](docs/native-cookie-c04-broker-verification.md#c12-shared-javascript-client-calls-both-native-brokers),
[Korean lesson](study/index.html#c12-migration-replay)

## 2026-12-07 checkpoint — Image redirects across all six fixture paths

Android and iOS each ran two pairs in initial `about:blank`, initial
`srcdoc`, and the served grandchild. All 24 runs matched their document
witnesses, both first hops, the approved final image, and the refused
final URL. The denied final URLs produced no server receipts. The
original log has 108 rows, and GPT-6.1 Terra reviewed the fixture and
verifier. Both owned devices and the loopback fixture stopped.
[Initial and nested redirect evidence](docs/native-cookie-paths-follow-up-verification.md#native-image-redirects-in-the-initial-and-nested-documents)

## 2026-12-07 checkpoint — Image redirects in both replacement documents

Android and iOS each ran two control/guarded pairs per replacement kind.
The 16 runs retained document identity and the existing native image
loader policy. Both first hops reached the fixture in each run. All
approved final images decoded, the 16 refused images failed to decode,
and no refused final URL reached the server. The 16 captures match 72
original HTTPS receipts. GPT-6.1 Terra reviewed the extended fixture and
its verifier. Both dedicated devices and the loopback fixture stopped.

Further navigation and resource coverage belongs to integrated loaders.
T28 still requires its contract decisions and host integration evidence.
Native progress remains 6/44.
[Replacement image redirect evidence](docs/native-cookie-paths-follow-up-verification.md#native-image-redirects-in-replacement-documents),
[Korean lesson](study/index.html#c09-replacement-image-redirects)

## 2026-12-07 checkpoint — Broker reset failure closes only the affected app

The existing Android probe passed all 71 prior scenarios and failed the
new C11 case because it could not inject jar-replacement failure. After
the fix, Android and iOS each passed all 72 scenarios and 254 C04 checks.
Failed and queued requests from A had zero new service arrivals, stale
headers were fenced, and a replacement A Portal remained blocked. The
host and B kept working. The pair matches 301 independent fixture rows.
GPT-6.1 Terra found that the verifier accepted records by label without
checking operation kind or order. Both are now checked and tested.

The case injects failure at the in-memory jar replacement. Durable
recovery and the public error schema remain separate T28 dependencies.
[C11 reset failure evidence](docs/native-cookie-c04-broker-verification.md#c11-reset-failure-closes-the-affected-broker-session),
[Korean lesson](study/index.html#c11-reset-failure)

## 2026-12-07 checkpoint — Cold missing-record refusal and migration replay

The Android and iOS follow-up probes ran eight five-process sequences.
The cold process withholds the saved matching binding from admission
while retaining the original store and observing deny and empty cookie
inventories. It refuses before guest load with zero parsed HTTPS arrivals.
The following process uses the original binding and reads the same marker.
The positive readmissions match 12 original HTTPS receipts. GPT-6.1 Terra
reviewed the producer and replay and checked all eight withheld records.

The C12 fixture client replay in Node uses guest-visible outcomes from
both retained native broker reports. It reads login and profile results,
handles 404 and manual 302, and explicitly requests a reset. Review found
that the replay could miss a missing positive HTTPS receipt. It now checks
the exact recorded request sequences, and a regression removes each of
three positive receipts to prove rejection.

T28 remains open. Next gates include the actual loader and writer boundary,
durable restart and recovery, the live Portal adapter and final contract
approval. Native progress remains 6/44.
[Cold missing-record refusal](docs/native-cookie-paths-follow-up-verification.md#cold-admission-when-the-matching-store-record-is-withheld),
[C12 replay](experiments/native-http-broker-probe/README.md#developer-migration-replay),
[Korean lesson](study/index.html#c11-missing-store-record)

## 2026-12-07 checkpoint — Stream paths and failed-policy retirement

WebSocket and EventSource passed two pairs on each platform in both
initial inherited documents, both replacements and the served grandchild.
The 80 new captures match 120 original receipts. The 40 controls read
their tagged messages. The 40 guarded runs had local enforcing events
and zero stream receipts. Both channels now have 48 captures across the
same six documents as XHR and Beacon. GPT-6.1 Terra reviewed the verdict
checks and the replay now finds the archived input build for all paths.

Both platforms ran two C10 locality controls with failed policy
readback injected only into A3's gate input. The actual native deny and
empty inventories remained available. The A1/A2 views retired before
A3/A4 could load. The original B and H/U documents continued and the
host witness read A's original marker. The four runs match 24 H/U HTTPS
receipts. GPT-6.1 Terra reviewed the two-platform fixture and verifier.
[Streaming evidence](docs/native-cookie-paths-follow-up-verification.md#websocket-and-eventsource-across-the-six-document-paths),
[Failed-policy retirement](docs/ios-profile-retirement-verification.md#retirement-when-the-a3-policy-readback-is-invalid)

## 2026-12-07 checkpoint — Beacon across the six document paths

The same Android and iOS builds added 24 Beacon captures across the two
initial inherited documents and the served grandchild. All calls returned
`true`. The 12 control POSTs had matching run markers. The 12 guarded
documents recorded trusted local `connect-src` events with zero tagged
POSTs. All images decoded and every cookie inventory stayed empty. The
24 captures match 36 original HTTPS receipts. The archive replay also
passes when the current checkout's source fingerprints differ. Both
dedicated devices and the loopback fixture stopped.

Beacon now has 48 captures across the same six document paths as XHR.
C09–C12 and final contract approval remain open. Native progress is
6/44. The integrated device checkpoint is T61, followed by the T64 pilot
and the T65 readiness record.
[Beacon coverage](docs/native-cookie-paths-follow-up-verification.md#beacon-coverage-across-the-six-document-paths),
[Korean lesson](study/index.html#c09-beacon-six-documents),
[Native roadmap](docs/native-implementation-plan.md#scope-and-completion-levels)

## 2026-12-07 checkpoint — Beacon in both replacement documents

The Android 17 emulator with WebView 145.0.7632.218 and the iOS 26.4.1
simulator each ran two control/guarded pairs in both `about:blank` and
`about:srcdoc` replacements. All 16 calls returned `true`. The controls
delivered eight POSTs with the exact run markers. The eight guarded runs
reported trusted local `connect-src` refusals with zero tagged POSTs.
All images decoded and the native and guest cookie inventories were empty.
The verifier matches the 16 captures to 24 original HTTPS receipts by
run tag and rejects extra or missing tagged POSTs. GPT-6.1 Terra
independently matched all captures to the same raw log. Both dedicated
devices and the loopback fixture stopped.

The evidence covers the two replacement paths on fresh stores and the
recorded runtimes. C09–C12 and final contract approval remain open.
Native progress is 6/44.
[Measured results](docs/native-cookie-paths-follow-up-verification.md#beacon-after-replacing-a-served-child),
[Korean lesson](study/index.html#c09-replacement-beacon)

## 2026-12-07 checkpoint — XHR in initial inherited and later blank documents

The later `about:blank` navigation retained separate predecessor and
replacement identities in all eight runs. The initial blank and initial
srcdoc comparisons added sixteen runs on the same builds. Across these
24 fresh stores the twelve control XHRs read their tagged HTTP 200 bodies
and the twelve guarded XHRs recorded local enforcing events for their
exact targets with zero XHR receipts. All images decoded and cookie
inventories stayed empty. The reports match 36 independent HTTPS receipts.
GPT-6.1 Terra independently checked the three paths and matched all
24 captures to the raw server log. Both dedicated devices and the
loopback server stopped.

XHR now has paired measurements for six document paths. Next, compare
`sendBeacon` in the later blank and srcdoc replacements, including the
queue return, local event and independent POST receipt. C09–C12 and final
contract approval remain open. Native progress is 6/44.
[Measured results](docs/native-cookie-paths-follow-up-verification.md#xhr-after-navigation-to-aboutblank-and-in-initial-inherited-documents),
[Korean lesson](study/index.html#c09-inherited-xhr)

## 2026-12-07 checkpoint — independent review and XHR after srcdoc assignment

The GPT-6.1 Terra review reproduced an unlogged HEAD returning 501 in
the earlier host-only fixture. The reviewed server counts all parsed
HTTP requests before dispatch and body reads. The collector and replay
now check both the arrival counter and detailed receipt log. Eight
fresh six-process store sequences preserved their seed marker and cookie
and had zero changes in sixteen host-only windows. An injected HEAD in a
separate iOS writer returned 501 and increased only the parsed counter.
The collector rejected the contaminated phase. The old reports replay
against their archived inputs with their original receipt-only scope.

The XHR probe then ran in eight confirmed srcdoc replacements. All eight
registered images decoded. Four control bodies and URLs matched their
tagged requests with HTTP 200. Four guarded XHRs produced local enforcing
events, status 0 and zero XHR receipts. The replacement captures match
twelve HTTPS receipts. The next case is XHR after a served child navigates
to about:blank. C09–C12 and final approval remain open. Native progress
is 6/44.
[Review](docs/native-cookie-paths-follow-up-verification.md#independent-review-of-host-only-request-accounting),
[Replacement XHR](docs/native-cookie-paths-follow-up-verification.md#xmlhttprequest-after-assigning-srcdoc),
[Korean lesson](study/index.html#c09-request-audit-srcdoc-xhr)

## 2026-12-07 checkpoint — C09 real cookie refusal and nested XHR

Eight independent stores completed six app processes each. The native
writer used a public persistent HttpOnly cookie on a separate fixture
host with no guest load. In the following processes all eight records
matched and fresh native evidence classified the cookie as present.
Guest loads and HTTPS receipts were zero during all eight refusals.
The nonce-bound host inspectors recovered each original IndexedDB marker
and the native cookie was present both before and after inspection.
The native records were unchanged.

Four exploratory iOS preparations returned an empty cold inventory after
a successful write callback and readback. They did not qualify as
cookie-present controls. The reviewed writer retained the bound store and
view, observed both sources and settled for 45 seconds before its final
readback. Both sources saw the cookie after restart in each retained run.
This is a simulator preparation condition. The exact persistence timing
is unresolved. The review also separated known presence from missing or
disagreeing evidence and made host-only receipt windows independent of tags.

The nested XHR recheck ran eight more stores. All four controls read
their own response bodies. The four guarded grandchild requests produced
local enforcing events and zero XHR receipts. Both devices and the
fixture server stopped. Next, measure XHR in the replacement document
after assigning srcdoc to a served iframe. C09–C12 and final approval
remain open. Native progress is 6/44.
[Cookie refusal evidence](docs/native-cookie-paths-follow-up-verification.md#cookie-present-results),
[Nested XHR](docs/native-cookie-paths-follow-up-verification.md#xmlhttprequest-from-a-served-grandchild),
[Korean lesson](study/index.html#c09-cookie-preservation)

## 2026-12-07 checkpoint — C09 cold managed stores and review

Eight owned stores completed four distinct app processes each. The seed
persisted the worker/loader binding and a random IndexedDB marker. All
sixteen policy-mismatch or missing-cookie-result controls refused with
zero guest loads and HTTPS receipts. All eight fully verified admissions
recovered the seed marker and decoded the registered image. Only the four
control fetches reached the endpoint. On iOS the warmed UUID list found
the store at every reopening, while the native IndexedDB record listing
stayed empty despite successful child readback.

The redirect review added observation of untagged denied-endpoint hits.
A separate fresh recheck matched 36 receipts and zero denied endpoints.
The Android app-specific locale control reproduced an Activity recreation
starting a duplicate measurement. The fix rejects the interrupted report
and leaves the second Activity idle. Both devices and the server stopped.

Next, seed a public cookie into a matching managed fixture store. In a
new process require refusal before guest load and verify both the cookie
and original marker through trusted readback. C09–C12 and final approval
remain open. Native progress is 6/44.
[Reopening and code review](docs/native-cookie-paths-follow-up-verification.md#measured-reopenings),
[Fixture decision](docs/adr/0031-measure-managed-store-reopening.md),
[Korean lesson](study/index.html#c09-managed-reopening)

## 2026-12-07 checkpoint — C09 native image redirects in a served child

Each platform ran two control/guarded pairs. In all eight fresh stores
the child decoded the approved final GIF, and the loader recorded its
allowed final URL. For the denied case the loader recorded the refused
URL, the child failed to decode the image and no final request reached
the fixture. Both first hops arrived in every run. Four direct fetch
controls succeeded, and four guarded fetches produced local enforcing
events with zero fetch receipts. The eight reports match 36 raw HTTPS
receipts. The cookie inventories stayed empty. Both devices and the
server stopped.

Next, reopen a known eligible owned store, recheck cookie and worker
eligibility before the first guest load, and repeat the served-child
image and direct fetch while verifying that its app-data marker survives.
C09–C12 and final approval remain open. Native progress is 6/44.
[Measured results](docs/native-cookie-paths-follow-up-verification.md#native-image-redirects-in-a-served-child),
[Korean lesson](study/index.html#c09-child-image-redirects)

## 2026-12-07 checkpoint — C09 beacon and streaming channels in a served child

Two fresh pairs per channel on each platform produced 24 retained reports.
Beacon returned true in every run. Only the four controls delivered the
tagged POST. WebSocket and EventSource each delivered four tagged control
messages. Guarded Android streams fired an error before open and the iOS
constructors threw `SecurityError`. The revised probe waits for the exact
local CSP event after either outcome. All twelve guarded operations had
that enforcing event and zero channel receipts. All images decoded and
cookie inventories stayed empty. The final reports match 36 raw receipts.
Both devices and the loopback server stopped.

Next, run the existing native image redirect policy from an ordinary
served child. Verify an approved final asset and zero requests to the
denied final endpoint against the server receipts. C09–C12 and final
approval remain open. Native progress is 6/44.
[Measured results](docs/native-cookie-paths-follow-up-verification.md#beacon-websocket-and-eventsource-in-a-served-child),
[Korean lesson](study/index.html#c09-beacon-streams)

## 2026-12-07 checkpoint — C09 direct XMLHttpRequest in a served child

Each platform completed two control/guarded pairs on fresh stores.
All four controls read the tagged body and response URL with HTTP 200.
All four guarded XHRs fired an error, reported status 0 and an empty
body, and had a local trusted enforcing CSP event at the exact XHR
URL. The server received four control XHRs and zero guarded XHRs.
All eight registered images decoded and guest and native cookie reads
were empty. The eight reports match twelve raw HTTPS receipts. Both
devices and the fixture server stopped.

Next, measure direct `navigator.sendBeacon()` from an ordinary served
child. Record the return value and any local enforcing event, and verify
the control POST and guarded absence independently at the server.
C09–C12 and final approval remain open. Native progress is 6/44.
[Measured results](docs/native-cookie-paths-follow-up-verification.md#direct-xmlhttprequest-from-a-served-child),
[Korean lesson](study/index.html#c09-child-xhr)

## 2026-12-07 checkpoint — C09 served same-origin grandchild

Each platform ran two control/guarded pairs on fresh stores. All three
documents carried the run's CSP. Only the grandchild executed the
network probe. Its two ancestor frame bindings matched before and after
the requests. All eight images decoded, four control fetches reached the
fixture and four guarded fetches produced local enforcing events with
zero fetch receipts. The eight reports match twelve raw HTTPS receipts.
The cookie inventories remained empty. Both devices and the server stopped.

Next, measure a direct `XMLHttpRequest` in an ordinary served child with
a successful control response, a local enforcing event in the guarded
case and independent HTTPS receipts. C09–C12 and final approval remain open.
Native progress is 6/44.
[Measured results](docs/native-cookie-paths-follow-up-verification.md#network-requests-from-a-served-same-origin-grandchild),
[Korean lesson](study/index.html#c09-nested-network)

## 2026-12-07 checkpoint — C09 network requests after assigning srcdoc

Each platform completed two control/guarded pairs on fresh stores. The
parent observed the served child, set `srcdoc`, verified the new marked
document and kept the original `src` attribute. Each replacement stayed
installed through its image and fetch observations. All eight images
decoded. The four control fetches reached the fixture. The four guarded
fetches produced local enforcing events and zero fetch receipts. Guest
and native cookie inventories remained empty. Eight captures match twelve
raw HTTPS receipts. Both dedicated devices and the server stopped.

Next, load a served same-origin grandchild through an intermediate served
iframe. Confirm the document chain and measure the registered image and
direct fetch in the grandchild. C09–C12 and final approval remain open.
Native progress is 6/44.
[Measured results](docs/native-cookie-paths-follow-up-verification.md#network-requests-after-assigning-srcdoc),
[Korean lesson](study/index.html#c09-srcdoc-navigation-network)

## 2026-12-07 checkpoint — C09 network requests after navigation to about:blank

Two pairs per platform used eight fresh stores. The parent observed the
served child's URL and marker, navigated the iframe, and confirmed a new
`Document` before inserting the network probe. The same replacement was
still installed when the probe finished. All eight images decoded.
Four control fetches reached the HTTPS fixture. All four guarded fetches
reported a trusted enforcing event with zero fetch receipts. Both native
inventories and the guest cookie reads remained empty. The eight reports
match twelve raw receipts. Both dedicated devices and the server stopped.

Next, set `srcdoc` on an iframe holding a served child and measure the
image and direct fetch in its replacement document. C09–C12 and final
approval remain open. Native progress is 6/44.
[Measured results](docs/native-cookie-paths-follow-up-verification.md#network-requests-after-navigation-to-aboutblank),
[Korean lesson](study/index.html#c09-blank-navigation-network)

## 2026-12-07 checkpoint — C09 initial about:blank image and fetch

Four fresh stores per platform ran the initial blank probe. All eight
children kept the same document from iframe attachment through the
network observations. The registered image decoded in every case. The
server recorded eight image requests and the four control fetches. Each
guarded child reported a local, trusted enforcing event with the exact
fetch URL. The guest and native cookie inventories stayed empty. One
earlier Android launch refused an existing profile before any guest load.
Both owned devices and the loopback server stopped.

Next, repeat the native image and direct fetch after navigating a served
child to `about:blank`. Verify the old and replacement document identities.
C09–C12 and final approval remain open. Native progress is 6/44.
[Measured results](docs/native-cookie-paths-follow-up-verification.md#initial-aboutblank-child-network-check),
[Korean lesson](study/index.html#c09-initial-blank-network)

## 2026-12-07 checkpoint — C09 review and initial srcdoc network evidence

Review found that an image decode error ended the fetch observation and
that the replay accepted origin-only blocked URLs and mismatched control
and guarded endpoints. Regression tests now cover each case. Eight
reviewed served-child runs repeat the ordinary result. Another eight
runs use an initial `srcdoc` child with only the entry CSP response.
All eight decoded the registered image. Each control read the server
response. All four guarded fetches yielded a local, trusted enforcing
CSP event for the exact URL and zero HTTPS fetch receipts. Both engines
reported `about` in the event and `about:srcdoc` in the child location.
The final verifier checks both with the inherited origin and base URL.

Next, measure the native image and direct fetch from an initial
`about:blank` child on fresh stores. C09–C12 and final approval remain
open. Native progress is 6/44. Both dedicated devices and the loopback
server stopped.
[Review and measurement](docs/native-cookie-paths-follow-up-verification.md#initial-srcdoc-child-network-check),
[Korean lesson](study/index.html#c09-srcdoc-network)

## 2026-12-07 checkpoint — C09 ordinary child image and fetch

Two control/guarded pairs per platform used eight fresh stores. The entry
and child responses supplied the explicit registered frame origin and
worker restriction. All eight children decoded the registered native
image. The loopback server received eight image requests and the four
control fetches. Each guarded child recorded a trusted enforcing
`connect-src` event for its fetch and zero fetch receipts. The child
cookie read and native inventories were empty after the cookie-setting
image response. Android assemble/lint, the iOS signed build, host fixture
tests and the workspace checks passed. Both dedicated devices and the
server stopped.

The next bounded C09 check repeats the image and direct fetch in an
initial `srcdoc` child with the inherited policy. C09–C12, production
ownership and final approval remain open. Native progress is 6/44.
[Measured results](docs/native-cookie-paths-follow-up-verification.md#ordinary-same-origin-child-network-check),
[Korean lesson](study/index.html#c09-child-network)

## 2026-12-04 checkpoint — C09 common frame policy draft

The C09 plan proposes the literal registered app origin in `frame-src`
and `worker-src 'none'` in the enforcing responses for the entry and
served child documents. The evidence table connects the ordinary,
generated and inherited frame results with dedicated, shared and
service worker observations on each configuration. The frame policy
is under SPEC §8 and §9 review.

The next bounded device check combines the frame candidate and the
resource policy in an ordinary same-origin child. The earlier direct
HTTPS controls ran in the main document. The new acceptance conditions
require an approved image to load through the native resource path,
zero HTTPS receipts for the child's refused direct fetch, and fresh
cookie evidence. Broader inherited contexts, redirects and navigation,
managed reopening and production ownership remain in the plan.

This documentation checkpoint uses retained measurements. Twenty-five
selected reports replay and `pnpm run check` passes. C09–C12 and final
approval remain open. Native progress is 6/44.
[Subsequent frame policy and evidence](docs/native-cookie-http-conformance-plan.md#accepted-c09-frame-and-worker-policy),
[Next bounded check](docs/native-cookie-http-conformance-plan.md#c09--browser-paths),
[Korean lesson](study/index.html#c09-common-policy-draft)

## 2026-12-04 checkpoint — C09 SharedWorker in a same-origin frame

Two runs per platform use the explicit app origin in `frame-src`. Each
mode opens a same-origin dedicated-worker frame and a separate
SharedWorker frame. On iOS 26.4.1 the control receives the shared worker
port marker and one script receipt. The guarded frame runs and shows
an enforcing `worker-src` event for that script with zero receipts.
Android 17 / WebView 145.0.7632.218 reports the constructor unavailable
in both frames used for the SharedWorker case. Dedicated worker controls
pass on both platforms and both guarded dedicated workers report CSP
refusals.

Android assemble and lint and the iOS build and signature check passed.
All 52 fixture tests and `pnpm run check` passed. The four retained
reports match the raw capture values. Each platform's pair confirms
distinct run tags and partitions with matching runtime and installed
artifact. Thirty-nine earlier reports replay, and two retained
diagnostics reproduce their expected control refusals. Both dedicated
devices stopped. This concerns SPEC §8 and §9. Other document and network
paths, the common policy decision, and production ownership remain open.
Native progress is 6/44.
[Paired evidence](docs/ios-local-document-frames-verification.md#sharedworker-in-a-same-origin-frame),
[Korean lesson](study/index.html#c09-shared-worker)

## 2026-12-04 checkpoint — C10 host locality across A's retirement

The existing retirement fixtures keep test host H and unrelated WebView
U live through A3's injected unknown check and A1/A2 teardown. H binds
the default store. U binds its own profile or identified store. Both
open the same HTTPS origin and write cookies with the same names and
paths and distinct public markers. Two final runs per platform retain
all four H/U proof points per run and 24 independent HTTPS receipts.
A3/A4 have zero guest loads, B's original document continues, and A's
IndexedDB marker survives.

The first iOS captures showed a successful second write at the server
while the immediate document read still contained only the first
marker. The reviewed fixture preserves the immediate read and again
reads the document after the HTTPS response. Both reviewed iOS runs
repeat the delay and pass the post-response readback. The two reviewed
Android runs see both cookies at both read points after the second write.

Android assemble and lint and the iOS build and signature check passed.
All 14 fixture tests and `pnpm run check` passed. Biome reports the
intentional `document.cookie` assignment in the fixture. The four final
retained reports match their raw captures, and all 12 earlier reports
replay against their source archives. Both dedicated devices stopped.
This concerns SPEC §8 and §9. The actual host
integration and production writer exclusion remain open, along with the
remaining C09 paths, C11–C12 and final approval. Native progress is 6/44.
[Paired evidence](docs/ios-profile-retirement-verification.md#host-and-unrelated-webview-controls-during-retirement),
[Korean lesson](study/index.html#c10-host-locality)

## 2026-12-04 checkpoint — C10 retirement under an unverified cookie recheck

The paired retirement fixture withholds one cookie observation during
A3's recheck under verified deny. Android omits the presence answer.
iOS reads empty cookie data records and omits the cookie list. In two
separate runs per platform, `unknown` invalidates A1/A2 before native
teardown. A3/A4 have zero guest loads, B1's original document continues,
and A's marker and empty cookie store survive. One `present` comparison
per platform passes on the same installed artifact.

Both native builds, Android lint, the iOS signature check and nine
fixture tests passed. `pnpm run check` passed 1,134 TypeScript tests,
nine loopback tests, both typechecks, lint and both browser builds.
All six new reports replay and match the values in their raw captures
after formatting. Six earlier reports replay against their source
archives. The recreated dedicated devices stopped. Their owner records
are in the respective ignored fixture output directories.

This covers an injected missing observation for SPEC §8 and §9.
C09 document and network cases, C10 host locality and production writer
ownership, C11–C12, and final approval remain open. Native progress is 6/44.
[Paired evidence](docs/ios-profile-retirement-verification.md#refusal-when-a-cookie-source-is-unavailable),
[Korean lesson](study/index.html#c10-unknown-retirement)

## 2026-12-02 checkpoint — C09 device and temporary output cleanup

The maintainer requested cleanup of the two dedicated devices and
temporary outputs. The Android Moonpool AVD and its registration file
went to the macOS Trash. CoreSimulator deleted the Moonpool Cookie
Suppression device. The other emulator registrations and simulator
states were verified after removal.

Forty temporary files and directories went to the Trash, including
the latest duplicate raw captures, build products, and device
ownership and log folders. The eight December 2 retained reports
were checked against their raw captures before cleanup and replayed
offline afterward. Older local captures are retained. Recreate
dedicated devices and rebuild before another native collection.

## 2026-12-02 checkpoint — C09 later navigation to srcdoc

The frame fixture sets `srcdoc` after loading a marked same-origin response.
It verifies the replacement marker, `about:srcdoc` URL and distinct
`Document` before starting the worker probe. Two runs per platform pass
on Android 17 / WebView 145.0.7632.218 and iOS 26.4.1 with fresh
cookie-denied stores. All eight replacement documents inherit their
parent origin. The four control workers reply after one native script
receipt each. The four guarded workers record enforcing refusal and
zero worker script receipts. Both artifacts pass the earlier
`about:blank` navigation case again.

The reviewed November navigation and inherited-frame reports have a
shared source archive. The owned devices stopped after collection.
Both native builds, Android lint, iOS signature verification, 47 frame
fixture tests and `pnpm run check` passed. All six new reports replay
and match their raw captures.
Publication review added a retained capability check for the srcdoc
case and a regression test per platform. The collected reports replay
with the archive of their original build inputs.
This evidence concerns SPEC §8 and §9. Remaining document and network
paths, broader existing-store eligibility, C10–C12, and final approval
remain open. Native progress is 6/44.
[Later srcdoc evidence](docs/native-inherited-frames-verification.md#later-navigation-to-srcdoc),
[Korean lesson](study/index.html#c09-worker-contexts)

## 2026-12-02 checkpoint — C09 Android existing-store controls

Two independent collections use the same APK on Android 17 / WebView
145.0.7632.218. Across 12 cold checks, the two managed, cookie-free
profiles reopen and ten profiles refuse before guest load. An original
matching worker record with a native test cookie yields present. A
cookie-free profile with the managed control's record yields unknown.
Each run retains the exact test cookie after refusal and all six
IndexedDB markers. Each older pair replays with its matching source
archive. The owned emulator stopped after collection.

Android assemble and lint, eight probe tests, both retained-report
replays and `pnpm run check` passed. The workspace check covered 1,134
TypeScript tests, nine loopback tests, both typechecks and both builds.
Publication review added a pair verifier for separate runs using the
same installed APK and execution environment. Its offline regression
test exercises duplicate runs and mismatched artifacts or environments.

This checks the experimental admission boundary for SPEC §8 and §9.
Existing-store eligibility outside the measured fixture, broader C09
paths, C10–C12, and final contract approval remain open. Native
progress is 6/44.
[Existing-store verification](docs/native-worker-prevention-verification.md#existing-store-evidence-follow-up),
[Korean lesson](study/index.html#c09-worker-prevention)

## 2026-11-25 checkpoint — C09 frame evidence publication

The maintainer requested a task-grouped publication to `master`.
`8b688c9` records the native writer ownership audit and its integration
evidence requirements. `5c13aa3` records the Android and iOS frame
experiments, their retained reports, and the source archives for earlier
builds. This documentation checkpoint records the conformance plan and
Korean study updates.

The publication check passed all 44 frame fixture tests and
`pnpm run check`. Thirty-five retained reports replayed successfully,
and the two Android diagnostic reports reproduced their recorded
refusals. The regenerated example builds went to the Trash. The native
artifacts and local capture directories remain outside version control.

C09 broader document paths and existing-store admission, the C10
locality controls, and the production writer ownership boundary remain
open. Native progress is 6/44.
[Frame evidence](docs/native-inherited-frames-verification.md),
[Writer ownership checkpoint](docs/native-writer-ownership-verification.md)

## 2026-11-25 checkpoint — C09 later navigation review fixes

The navigation fixture allows up to 6.5 seconds for the earlier child
and its replacement. It then observes the worker and CSP messages for a
separate 6.5 seconds after inserting the probe in the new document. The
virtual-clock regression retains a worker marker at 6.7 seconds after
attachment. A second case verifies cleanup at the navigation deadline.

Both verifiers require the control worker receipt to follow the earlier
document receipt. Reversing the two requests in copies of the original
reports fails while the original reports pass with their source archive.
Two new runs on each platform pass the navigation and worker checks, and
both artifacts pass the inherited-frame recheck. The retained reports
use the final linted assets. The earlier collection and its build source
snapshot are preserved in local results.

This is an experiment and evidence verification follow-up for SPEC §8
and §9. Both native builds, Android lint, 44 fixture tests and
`pnpm run check` passed. The owned devices stopped and six generated
directories went to the Trash. Thirty-five passing retained reports and
two expected diagnostic refusals replayed after cleanup.
[Navigation review evidence](docs/native-inherited-frames-verification.md#navigation-review-fixes),
[Korean lesson](study/index.html#c09-worker-contexts)

## 2026-11-25 checkpoint — C09 later navigation to about:blank

The `navigation` document set first loads a marked same-origin child and
records the absence of a CSP header on that response. The parent assigns
`about:blank` to the iframe and verifies the replacement URL and a
different `Document` object before starting the child probe.

Two runs per platform show the replacement starting with the parent
origin. Each control returns its worker marker and records one native
script receipt. Each guarded replacement reports worker rejection and an
enforcing `worker-src` event with zero worker script receipts. The pair
verifiers check distinct runs as well as matching artifact, mode and
runtime evidence.
Both artifacts also pass a recheck of initial `about:blank` and `srcdoc`.

This concerns SPEC §8 and §9. Other document paths, existing-store
admission, locality controls and the final native contract remain open.
Native progress is 6/44. Both native builds, Android lint, all 41 fixture
tests and `pnpm run check` passed. The owned devices stopped and six
generated directories went to the Trash. Twenty-nine passing reports
and two expected diagnostic refusals replayed after cleanup.
[Later navigation evidence](docs/native-inherited-frames-verification.md#later-navigation-to-aboutblank),
[Korean lesson](study/index.html#c09-worker-contexts)

## 2026-11-25 checkpoint — C09 inherited-frame review fixes

The Android retained replay checks two runs together. It requires
distinct run tags and four profile names, valid matching installed APK
digests, matching SDK, OS and WebView versions, and the same frame source
and document set.

Retained replay on both platforms checks the secure-context and
service-worker registration method observations for each inherited
child. Exploratory collection records the observed capability values.
The original reports replay through the updated verifiers using their
shared native build source archive.

This is an offline evidence verification follow-up for SPEC §8 and §9.
The 38 fixture tests and `pnpm run check` passed. The two example build
directories went to the Trash. Twenty-three passing reports and two
expected diagnostic failures replayed after cleanup.
[Paired inherited frame evidence](docs/native-inherited-frames-verification.md),
[Korean lesson](study/index.html#c09-worker-contexts)

## 2026-11-25 checkpoint — C09 inherited frames under the explicit source

The paired frame probes reuse their worker evidence collector for an
initial `about:blank` child and a `srcdoc` child. Each has its own parent
WebView. The guarded loader uses the app's literal origin in `frame-src`
and delivers `worker-src 'none'` on the parent response.

Two retained runs per platform show that both children start with the
parent origin. Each control worker returns its marker with one loader
receipt. The guarded workers report rejection and a trusted enforcing
event with zero worker script receipts. Both child types report a secure
context. The service-worker registration method is available in Android
and unavailable at the tested iOS custom origin.

One Android collection records a rejected blank control worker after
its script receipt. The strict verifier rejects the diagnostic and a
new run of the same APK passes. Both artifacts also pass a fresh check
of the default document set. The six preceding explicit-origin reports
retain their build source archive.

This concerns SPEC §8 and §9. Broader C09 paths and existing-store
admission, locality controls and the final native contract remain open.
Native progress is 6/44. Both builds, Android lint, 29 fixture tests and
`pnpm run check` passed. The owned devices stopped and six generated
directories went to the Trash. Twenty-three passing reports and two
expected diagnostic failures replayed after cleanup.
[Paired inherited frame evidence](docs/native-inherited-frames-verification.md),
[Korean lesson](study/index.html#c09-worker-contexts)

## 2026-11-25 checkpoint — C09 explicit frame source and trust flag

The Android review follow-up requires a JSON boolean `true` on both
enforcing CSP event types. The hardened checker replays the prior Android
worker event reports with their archived build inputs. Changing either
trust flag to numeric `1` makes the current verifier fail.

The next C09 fixture test uses the literal app origin in `frame-src`.
Two collections per platform retain the ordinary guarded frame, its
worker refusal, and enforcing refusals for the guarded blob and data
frames. Both control workers return markers with loader receipts. On iOS
the same signed app with `frame-src 'self'` starts the blob frame under
the guarded policy. The initial Android run's blob control reports a
worker rejection despite a script receipt. The verifier rejects it and
both later runs of the same APK pass.

This covers the tested local frame paths in SPEC §8 and §9. The broader
generated-document policy, remaining C09 and C10 cases and production
writer ownership stay open. Native progress is 6/44.
Both native builds, Android lint, 23 fixture tests and `pnpm run check`
passed. The owned devices stopped and six generated directories went to
the Trash. Fifteen passing reports and the expected Android diagnostic
failure replayed after cleanup.
[Explicit frame source results](docs/ios-local-document-frames-verification.md#explicit-frame-source-follow-up),
[Android trust flag and report replay](docs/android-local-document-frames-verification.md#boolean-trust-and-explicit-frame-source)

## 2026-11-25 checkpoint — C09 iOS review fixes

The iOS review found four issues in the frame experiment. The shared
script now sends worker results and enforcement events separately and
collects both until the parent detaches its frame. A JavaScript check
delivers the CSP event after the result to verify the late event is kept.
The iOS checker verifies both retained runs as a pair and pins the `data`
scheme on the enforcing event. Host tests exercise parent, store, child
start and worker evidence independently.

Two runs on each owned device repeat the frame outcomes with separate
worker entries. The runs use iOS 26.4.1 and Android 17 with WebView
145.0.7632.218. The iOS pair passes its same-app, same-environment and
distinct-store checks. The earlier iOS and reviewed Android inputs share
a source archive. The initial Android archive also replays.

This concerns SPEC §8 and §9. The common generated-document policy and
the remaining C09 and C10 controls stay open. Native progress is 6/44.
The iOS build, Android assemble and lint, 19 fixture tests, and the root
`pnpm run check` passed. Both owned devices stopped. Six generated output
directories went to the Trash, and all ten reports replayed after cleanup.
[iOS review follow-up](docs/ios-local-document-frames-verification.md#review-follow-up),
[Android shared worker event follow-up](docs/android-local-document-frames-verification.md#shared-worker-event-follow-up)

## 2026-11-25 checkpoint — Paired iOS generated document frames

The iOS fixture serves the reviewed Android scripts through a local
`moonpool://` scheme handler. It uses a fresh identified cookie-denied
store per mode and a separate parent WebView per frame. Both native
cookie sources confirm an empty store before the corresponding load.

In both retained collections the guarded data frame reports an enforcing
frame refusal. The guarded regular and blob frames start with the parent
origin and report an enforcing worker refusal without a loader receipt.
Their control workers each return the fixture marker after one loader
receipt. The tested Android configuration also blocks the blob frame at
the frame-policy step. The strict retained checks and four host tests pin
the iOS observations.

This covers the dedicated iOS 26.4.1 simulator and concerns SPEC §8 and
§9. The common generated-document policy, remaining C09 and C10 controls,
and production writer ownership remain open. Native progress is 6/44.
The root check passed 1,134 TypeScript tests and nine shared Python tests,
typechecks, lint and both example builds. The owned simulator shut down.
The Simulator build and both example outputs went to the Trash. The iOS
and reviewed Android reports replayed after cleanup.
[iOS generated-frame results](docs/ios-local-document-frames-verification.md),
[Korean lesson](study/index.html#c09-local-document-frames-ios)

## 2026-11-24 checkpoint — Generated frame review fixes

The maintainer requested all three P2 fixes and the P3 documentation
fix. Each generated-frame trial now uses its own parent WebView and
entry document. The fixture records every frame-src event in the
bounded window and reports actual child script starts before worker
results. The documentation identifies DOM MessageEvent.origin as the
source of the observed message origin.

Both reviewed Android WebView collections pass strict retained
verification. Blob and data report enforced frame policy events and no
child starts. The regular same-origin frame continues to execute and
reports its worker denial separately. Each of the two worker controls
has its own script receipt. The original reports replay from the
bundled exact-source archive.

Android assemble and lint, all five host tests and the final root check
pass. The emulator stopped after collection. This concerns SPEC §8 and
§9. Paired iOS generated-frame evidence and the remaining C09/C10
controls stay open. Native progress remains 6/44.
Five generated build and cache directories went to the Trash, and all
four reports replayed after cleanup.
[Generated-frame review follow-up](docs/android-local-document-frames-verification.md#review-follow-up)

## 2026-11-24 checkpoint — Android generated document frames

The maintainer resumed the remaining C09 document checks. The Android
fixture compares a regular same-origin iframe with generated blob and
data documents in fresh control and guarded profiles. Android 17/API
37 and WebView 145.0.7632.218 run the final artifact twice. The controls
execute all three frames. The guarded frame-src policy blocks both
generated documents; the ordinary same-origin frame executes and its
worker is blocked before the loader receives the script request.

The initial parallel diagnostic could not assign the redacted data
frame violation. The final fixture attaches and detaches each frame
separately and captures the enforcing event in the data-frame window.
Both retained verifiers and Android assemble and lint pass. The app
stopped and the owned emulator shut down. This concerns SPEC §8 and §9.
Continue at paired iOS frame evidence, the remaining locality and document
controls, and production writer ownership. Native progress remains 6/44.
The final root check passes 1,134 TypeScript tests, nine shared Python
tests, typechecks, lint and both builds. Three new host tests pass under
Python optimization. Five generated output directories went to Trash
and both retained reports were reverified after cleanup.
[Android generated-frame results](docs/android-local-document-frames-verification.md),
[Korean lesson](study/index.html#c09-local-document-frames)

## 2026-11-24 checkpoint — C09/C10 publication and host ownership audit

The maintainer requested logical commits, publication to master and the
next ownership step. Seven commits cover the Android worker admission,
worker prevention, inherited documents, Android profile ownership,
paired retirement, paired writer-order probes and shared documentation.
The remote master tip was verified at `68a5bc8`. The root check, all
33 probe host tests, the JavaScript token test and 23 retained reports
passed. The two generated browser dist directories went to the Trash.

The next repository audit at that tip finds all 76 tracked native-language
files under experiments. The new ownership note records which store
selection, policy and cookie mutation paths must be accounted for in
the actual host. This applies the existing unsupported-configuration
rule and keeps production writer exclusion pending T38/T39 and T56.
This concerns SPEC §8 and §9. Native progress remains 6/44.
[Native writer ownership checkpoint](docs/native-writer-ownership-verification.md)

## 2026-11-24 checkpoint — Regenerable local outputs moved to Trash

The maintainer requested cleanup of generated local outputs. Moved 52
ignored paths, about 136 MiB, to the macOS Trash folder
`Moonpool Build Outputs 2026-11-24 154101`. This includes native probe
builds and project Gradle caches, browser example dist directories,
Python caches and the parser comparison's generated app and classes.
The retained reports, raw observations and source archives passed
checksum checks. The four reviewed writer-order reports and their four
original reports replayed offline.

Both dedicated devices were stopped during cleanup. Rebuild before
a new native collection. The saved reports and source archives can
be verified directly. Native progress remains 6/44.

## 2026-11-24 checkpoint — Admission writer-order review fixes

The maintainer requested the P2 and both P3 fixes from the paired
writer-order review. Both traces now record the native callback,
completed readback and inspection entry separately. The iOS inspector
records entry before its asynchronous native read. Android also
re-reads the exact fixture cookie after admission is refused.

Two reviewed collections on each platform pass, with the same event
sequence and zero writer-first guest loads. The original reports replay
from their bundled source archives. The Android APK and signed iOS app
builds passed, and the owned emulator and simulator stopped. This
concerns SPEC §8 and §9. Production writer exclusion and the remaining
locality and document controls stay open. Native progress is 6/44.
Final root check passed 1,134 TypeScript tests, nine shared Python tests,
both typechecks, lint and both builds. All seven paired probe host tests
passed under Python optimization and all 181 study references resolve.
[Android review follow-up](docs/android-admission-writer-order-verification.md#review-follow-up),
[iOS review follow-up](docs/ios-admission-writer-order-verification.md#review-follow-up)

## 2026-11-24 checkpoint — Paired iOS admission and native writer order

The maintainer resumed the paired writer-order experiment. The iOS
26.4.1 fixture uses one native owner queue per identified store, the
established never-loaded initializer, and the Swift two-source
presence rule. In both runs, admission first holds the test writer
through the first guest script and refuses the queued write while the
view is live. Writing first makes admission wait for the actual write
callback, then both native sources report present under deny and the
guest load count remains zero.

Both retained reports pass. Event order, write outcomes and guest load
counts match the paired Android results. The app build, signature check
and both host tests pass. The app and owned simulator stopped. This
concerns SPEC §8 and §9. Production writer exclusion and remaining
locality and document controls stay open. Native progress is 6/44.

Final root check passed 1,134 TypeScript tests, nine shared Python tests,
both typechecks, lint and both builds. The paired host tests and all four
retained reports pass under Python optimization, and all 181 study
references resolve.
[iOS writer-order results](docs/ios-admission-writer-order-verification.md)

## 2026-11-24 checkpoint — Android admission and native writer order

The maintainer resumed T28 at writer exclusion during admission. The
Android fixture uses one native owner queue per test profile. Two
collections on Android 17 and WebView 145.0.7632.218 pass. In the
admission-first trial, a native empty verification holds the queued
test write through the first guest observation. The fixture refuses the
queued write while the admitted view is live. In the writer-first trial,
admission waits for the real write callback, sees the retained cookie
and refuses guest execution.

Host tests cover owner completion, stale callbacks, closure and the
admission window. Android assemble and lint and the retained verifiers
pass. The probe app and owned emulator stopped. This concerns SPEC §8
and §9. Continue at paired iOS ordering, the production writer ownership
boundary and the remaining locality and document controls. Native
progress remains 6/44.

The final root check passes 1,134 TypeScript tests, nine shared Python
tests, both typechecks, lint and both builds. Both new host tests pass
with Python optimization and all 180 local study references resolve.
[Android writer-order results](docs/android-admission-writer-order-verification.md),
[Korean lesson](study/index.html#c10-admission-writer-order)

## 2026-11-24 checkpoint — iOS retirement review fixes

The maintainer requested all three 6.2 Astra High P3 fixes. Retained
verification now requires both weak references to clear. Swift uses one
presence classifier with host tests for absent and disagreeing cookie
sources. The guest script generates its own per-execution token and
the host JavaScript test observes separate tokens for identical inputs.

Two reviewed iOS 26.4.1 runs pass the stricter check. The original B
document continues with its page-generated token and the Android-paired
event order is preserved. The original six fingerprinted files are
bundled for replay of both original reports. The reviewed app was signed
and the owned simulator was shut down. This concerns SPEC §8 and §9.
Continue at writer exclusion during admission and the remaining C10
controls. Native progress remains 6/44.

The final root check passes 1,134 TypeScript tests, nine shared Python
tests, both typechecks, lint and both builds. The four probe host tests,
including nine Swift presence cases, and the JavaScript document-token
test pass. Both original reports replay from the bundled archive and all
179 local study references resolve.
[iOS review follow-up](docs/ios-profile-retirement-verification.md#review-follow-up)

## 2026-11-24 checkpoint — Paired iOS shared-store WebView retirement

The maintainer authorized the iOS counterpart of the Android C10 probe.
The dedicated iOS 26.4.1 simulator ran the same signed fixture twice.
It used the never-loaded nonpersistent initializer and the existing Swift
admission gate. A1/A2 use the same identified store and B1 a separate one.
After a native test cookie write to A, the verified deny recheck finds
cookies through both data records and the cookie list.

Both A handles become inactive before view release. The two released
views have cleared weak references by the end of each observation. A3/A4
have zero loads, B1 continues in its original document, and the host
witness observes A's original IndexedDB marker and fixture cookie.
Both retained reports pass and their event sequence matches the paired
Android results after normalizing release and destroy. The signed app
build and both host tests pass. The owned simulator shut down.

This concerns SPEC §8 and §9. Continue at native writer exclusion during
admission and remaining C10 locality controls. T31 pending-call behavior
and remaining C09 document coverage stay open. Native progress is 6/44.

The final root check passes 1,134 TypeScript tests, nine shared Python
tests, both typechecks, lint and both builds. Both iOS and both Android
retirement reports pass, both host suites pass under Python optimization,
and all 179 local study references resolve.
[iOS retirement results](docs/ios-profile-retirement-verification.md),
[Korean lesson](study/index.html#c10-profile-retirement)

## 2026-11-24 checkpoint — Android shared-profile WebView retirement

The maintainer authorized the C10 follow-up using actual WebViews. Each of
two runs on the dedicated Android 17/WebView 145.0.7632.218 emulator opens
A1 and A2 on one profile and B1 on a separate profile. After a native test
cookie write to A under deny, the next inspection returns present.
The existing admission gate invalidates A's handles before detaching and
destroying A1/A2. The pending A3 and later A4 never load. The original B1
document continues and the original A IndexedDB marker and cookie remain.

Both retained reports pass. Android assemble and lint and the two host
regression tests pass. The fixture app and owned emulator stopped.
This concerns SPEC §8 and §9. Continue at writer exclusion, remaining
C10 locality controls, paired iOS evidence and the T31 lifetime contract.
Native progress remains 6/44.

The final root check passed 1,134 TypeScript tests, nine shared Python tests,
both typechecks, lint and both builds. Twelve probe host tests passed
under Python optimization and all 178 local study index references resolve.
[Android retirement results](docs/android-profile-retirement-verification.md),
[Korean lesson](study/index.html#c10-profile-retirement)

## 2026-11-24 checkpoint — Profile ownership review fixes

The maintainer requested both ownership review fixes. The retained-report
check now requires the observed direct write outcome to match its expected
value. The exploratory collector still records either valid outcome.
Current source fingerprints include the executed Gradle wrapper JAR and
the declared probe inputs. The original 11 fingerprinted files were
bundled with the original reports for replay. Both reports pass with
`--expect-direct stored`. A refused substitute, a changed wrapper and
machine-local files are covered by host regressions.

The current Android build and lint pass, and the APK hash matches the
installed artifact in both original reports. The evidence comes from the
original owned device collections and host-only verification of the review
fixes. This concerns SPEC §8 and §9. Continue at writer exclusion,
retirement and remaining C09 document coverage. Native progress is 6/44.
All four ownership host tests pass in ordinary and optimized Python,
and the root check passes 1,134 TypeScript tests, nine shared Python
tests, typechecks, lint and both builds.
[Review follow-up](docs/android-profile-ownership-verification.md#review-follow-up)

## 2026-11-24 checkpoint — Android same-process profile ownership

The maintainer resumed C09 at exclusive profile ownership. Two fresh
collections on the dedicated Android 17/WebView 145.0.7632.218 emulator
use separate named profiles for a control, a native write under deny,
and a policy change. A second native lookup by name writes under deny
with a successful callback. The original handle still reports deny and
reads the exact marker. A second lookup changes the policy visible to
the original handle. Reinstalling deny in that trial preserves the
stored marker. The independent control retains its own policy and cookie.

Both retained reports, Android assemble and lint and the host test passed.
The fixture app and owned emulator stopped. This concerns SPEC §8 and §9.
The evidence supports requiring coordination of same-app native writers.
Live Portal retirement, production writer exclusion and remaining
allowed document paths stay open. C09–C12 and final T28 approval remain,
with native progress at 6/44.

The final root check passed 1,134 TypeScript tests, nine shared Python
tests, both typechecks, lint and both example builds. Seven probe host
tests passed under Python optimization, and all 177 study index
references resolve.
[Android ownership results](docs/android-profile-ownership-verification.md),
[Korean lesson](study/index.html#c09-profile-ownership)

## 2026-11-24 checkpoint — Initial report replay and inherited worker policy

The maintainer requested the remaining review P3 and the next C09 check.
The worker-prevention probe now bundles the 15 fingerprinted sources for
both initial reports. A host test extracts the bundled archive in a fresh
directory and uses isolated Python to verify both reports.

The separate worker-contexts APK ran twice on the dedicated Android 17
emulator with WebView 145.0.7632.218. On both runs all three dedicated worker
controls ran and the guarded entry, initial about:blank and srcdoc reported
enforcing worker-src events. Entry and srcdoc service-worker controls
activated and the guarded copies reported corresponding CSP events.
Initial about:blank service-worker registration rejected with InvalidStateError
in both profiles. Both final verifiers pass and flag that missing control.
The guarded loader received no worker script requests. Android assemble and
lint passed and the owned emulator was shut down.

Final root check passed 1,134 TypeScript tests, nine shared Python tests,
both typechecks, lint and both builds. The six probe host tests and both
new retained reports passed under Python optimization. All 176 local study
index references resolve.

This concerns SPEC §8 and §9. The C09 conditions for exclusive profile
ownership and the remaining allowed document paths are open. Native
progress remains 6/44.
[Initial replay instructions](experiments/native-cookie-paths-probe/worker-prevention/README.md#verify-the-initial-reports),
[Inherited worker-policy results](docs/native-worker-contexts-verification.md),
[Korean lesson](study/index.html#c09-worker-contexts)

## 2026-11-24 checkpoint — Worker-prevention review fixes

The maintainer requested all three fixes from the 6.2 Astra High review.
The native guard now requires both enforcing worker events before it writes
a versioned record. The collector validates seed observations before any
cold check. Explicit AVD, artifact and cold-process checks replace Python
assertions. The verification table limits inventory and controller readback
to the top-level document.

The pre-fix negative fixture issued a record after withholding the frame
event. Seed validation prevented cold checks in that run. The revised APK
passed two collections on the dedicated WebView 145 emulator with eight cold
checks, two managed loads, six refusals and all markers retained. The old
unversioned record was refused in a separate check and kept with its marker.
Build and lint passed, and the owned emulator stopped. The original reports
and fingerprinted source snapshot were preserved. This concerns SPEC §8 and
§9 and leaves C09 and the T28 contract open.

All four probe host tests pass in ordinary and optimized Python. The final
root check passes 1,134 TypeScript tests, nine shared Python tests, both
typechecks, lint and both browser builds. All 175 study index links resolve.
[Review follow-up results](docs/native-worker-prevention-verification.md#review-follow-up)

## 2026-11-24 checkpoint — Android worker prevention on owned profiles

The maintainer authorized the C09 worker-prevention experiment. The dedicated
Android 17 emulator with WebView 145.0.7632.218 ran the final APK twice under
fresh profile names. The control activated both root and subpath workers.
The CSP-guarded entry and same-origin frame reported eight enforcing
`worker-src` violations across first loads and cold reopenings. No guarded
worker script reached the loader.

The probe records the exact profile, origin, policy, Android API and WebView
version after guarded provisioning. The two managed cold checks each load
one fixture guest and read the previous IndexedDB marker. Each seeded-worker
and missing-record case refuses before guest load and preserves its marker.
Both retained verifiers pass. Android assemble and lint and both host tests
pass. The probe app and owned emulator stopped. This concerns SPEC §8 and §9.

The final root check passed 1,134 TypeScript tests, nine shared Python tests,
both typechecks, lint and both example builds. The prior worker-admission
report reverified. All 175 local study index references resolve.

Continue C09 at policy coverage of all executable documents and verified
exclusive ownership for production profiles. The accepted unknown-store
refusal still applies to other existing profiles. C09–C12 and final T28
approval remain open, with native progress at 6/44.
[Worker-prevention results](docs/native-worker-prevention-verification.md),
[Korean lesson](study/index.html#c09-worker-prevention)

## 2026-11-17 checkpoint — Android worker evidence before guest load

The maintainer resumed C09 worker evidence. In five separate check processes,
native trusted HTML and its same-origin srcdoc frame could display the bound
origin while their registration queries failed with InvalidStateError. The
opaque control lacked a worker API. The three existing IndexedDB markers
survived. Both seeded scopes returned cached worker HTML in a diagnostic
navigation with page JavaScript and worker network disabled. A root
native evaluation did not return the test nonce with page scripts disabled.

All five inspections stayed unknown and guest loads totaled zero. The strict
capability hypothesis failed. The expected-unavailable verifier passes the
retained observation. Android assemble/lint and ten host tests pass. The
dedicated Android emulator stopped after collection. This concerns SPEC §8
and §9 and keeps native progress at 6/44.

The tested methods cannot provide pre-admission worker absence evidence on
this WebView configuration. Continue with trusted worker eligibility
evidence and apply the accepted unknown-store refusal rule. Preserve the
existing profile and data. Production integration remains T38/T39.
[Worker-admission verification](docs/native-worker-admission-verification.md),
[Korean lesson](study/index.html#c09-worker-admission)

## 2026-11-16 checkpoint — C09 publication

The maintainer asked to organize the C09 progress and push it from `master`.
`031c5ea` retains the initial browser-path and C10 control measurements,
including six denied same-host redirect receipts. `910725b` retains the
native-loader and retained-worker follow-up. The follow-up verifies seven
Android and six iOS HTTPS receipts with zero failures. The host fixtures
pass 12 initial and 11 follow-up tests.

The immediate C09 question is how the trusted owner can establish that an
existing Android store has no retained worker able to supply the guest's
first document. The known-retained case already refuses guest admission.
Use the accepted store admission rules for unknown evidence and preserve
the old store. T38/T39 track production loader integration. C10 retirement
and writer exclusion, C11, C12, and final T28 approval remain open. The
native milestone stays at 6/44.
[Initial verification](docs/native-cookie-paths-verification.md),
[Follow-up verification](docs/native-cookie-paths-follow-up-verification.md)

## 2026-11-16 checkpoint — C09 redirects and retained service worker

The maintainer resumed C09. The follow-up packages an isolated same-origin
native image loader. It authorizes each redirect before a request. Both
platforms load direct and approved-relative images. Same-host denied paths,
other hosts and encoded aliases have zero target receipts. Every observed
image request has empty Cookie and Authorization fields. The original C09
failure pair and source remain available. ADR 0029 records the fixture choice.

Android registers a real worker, witnesses its network control, destroys the
seed view and reopens the same profile with worker network access blocked.
The new view receives HTML from the worker cache and its worker fetch is
blocked. The known-retained admission case has zero guest loads. The iOS
custom-scheme page reports the service-worker API unavailable. General
worker absence evidence and production loader integration remain open.

The strict checks pass for both retained runs, with 7 Android and 6 iOS
HTTPS receipts. Android shut down before iOS booted. Both devices and the
owned fixture stopped. This concerns SPEC §8 and §9 and retains the 6/44
native task count.
[Follow-up verification](docs/native-cookie-paths-follow-up-verification.md),
[Korean lesson](study/index.html#c09-redirect-worker)

## 2026-11-16 checkpoint — C09 browser paths

The maintainer resumed C09 with C10 controls. Android shut down before the
owned iOS simulator booted. The retained pair records five native samples
and 26 HTTPS receipts per platform. It confirms policy and whole-partition
presence before guest execution, refusal of the seeded B and injected-unknown
cases, empty WebView cookies on admitted paths, and the H/U/B cookie controls.
The first load, reload and recreation use the same fixture origin and store.

An approved image returned a same-host 302 to a denied path in all three
admitted samples on both platforms. The server recorded six denied requests
with empty Cookie headers, even though the page reported an image error.
Other-host redirects and the exercised direct forbidden paths had no denied
receipts. The strict verifier exits 1 on those six contract failures.

A preliminary Android run observed both storage sentinels from an earlier
run after changing the named profile at the same fixture origin. The final
pair uses distinct synthetic app origins per run. The preliminary observation
is retained in local results. The native builds and owned device collections
completed and both devices and the fixture stopped. The next C09 work is the
static redirect boundary and retained service-worker coverage. Actual shared
retirement and writer exclusion remain C10 follow-up work. This concerns SPEC
§8 and §9. Native progress stays at 6/44.
[Verification](docs/native-cookie-paths-verification.md),
[Korean lesson](study/index.html#c09-browser-paths)

## 2026-11-16 checkpoint — C04 publication

The maintainer requested committing and pushing the C04 work from `master`.
`5768793` shares the corpus replay, and `d310461` integrates the cookie profile
in both broker probes, including the expanded IPv6 registration fix.
The 6.1 Terra max follow-up review found no additional defect in that fix.
The paired 71-scenario reports and the implementation and study notes accompany
these changes.

Continue T28 at C09. Use the accepted store admission policy and iOS evidence
ordering to check browser paths from the first guest script onward. Exercise
the C10 isolation controls against the other app and host stores in the same
verification. Earlier suppression and admission experiments provide the
bounded baseline. The full browser-path matrix, C11, C12 and final approval
remain.
[Conformance plan](docs/native-cookie-http-conformance-plan.md#c09--browser-paths),
[Accepted admission baseline](docs/native-cookie-store-admission.md)

## 2026-11-16 checkpoint — expanded IPv6 service registration fixed

The maintainer asked to confirm and fix the Terra review's P2 finding. The
new cookie scenario returned `-32000` for both the expanded write and
compressed read on the desktop JVM and macOS Swift before the fix. The request
used the canonical IPv6 host while the registration kept its original spelling.
The brokers now prepare registrations using the same URL rules as requests
and compare the canonical host and port. The new case stores a cookie through
the expanded spelling, reads it through the compressed spelling, and receives
`-32000` on a different port. This concerns
SPEC §9 and is recorded in ADR 0028.

Android shut down before the iOS simulator booted. Each passed 109 C04
cases / 254 assertions and all 71 broker scenarios. The updated reports have
525 Android and 534 iOS evidence checks with no compared differences. The
initial 70-case reports were archived locally. Both owned devices and the
fixture stopped, and the generated fixture keys went to the Trash.
[Verification](docs/native-cookie-c04-broker-verification.md#ipv6-registration)

## 2026-11-16 checkpoint — initial C04 broker ports and paired evidence

The maintainer resumed C04 and requested one device at a time. Run order was
Android emulator (API 37, OkHttp 5.5.1), shutdown, then iOS simulator (26.4.1,
URLSession), shutdown. Both compiled the reference jar and bundled the same PSL.
Each passed all 109 controlled-clock cases / 254 assertions and all 70 HTTPS
scenarios, including the 63 retained regressions and seven new C04 cases.
The full corpus observations match. The HTTPS comparison has no guest-visible
differences under its existing measurement rules. The retained collections
contain 520 Android and 529 iOS evidence checks.

The old brokers sent a default-path cookie minted under the encoded path
to the literal slash path. The old iOS broker also admitted the percent-escaped
host alias and sent encoded dot segments differently. A follow-up reproduced
fullwidth and soft-hyphen host aliases in Foundation; those also reached the
fixture. The new probes validate the original host before approval and take
the encoded path from the prepared URL.
iOS resolves encoded dot segments to match OkHttp. IPv4-mapped IPv6 targets
are refused before a client can rewrite them to IPv4. ADR 0028 records these
probe choices under SPEC §9.

The fixture is stopped, the generated keys went to the Trash, and both owned
devices are shut down. C09–C12, physical device and real Portal/bridge evidence,
and final T28 approval remain. Native task completion is 6/44. The reports
can be read directly without a new device run.
[Verification](docs/native-cookie-c04-broker-verification.md),
[Korean lesson](study/index.html#c04-broker)

## 2026-11-13 checkpoint — canonical request hosts accepted

The maintainer asked to verify the follow-up review below, then for an explanation,
then answered "A로 하자". Both host cases reproduced identically in both ports.
`a..example.com` stored a `Domain=example.com` cookie and received an existing
`example.com` cookie. `127.0.0.1.` was classified as DNS, so `Domain=0.0.1.`
reached `10.0.0.1.`. Desktop checks found the same class beyond the review:
OkHttp and Foundation also pass `127.1` and `0x7f.0.0.1` through, while Java's
`URI` rejects all of these hosts. The review's statements were confirmed.

**Decision (A):** the provider and the jar accept only canonical hosts before
approval, sending or any cookie step. A DNS name has no empty label apart from
one trailing dot. A last label that is a number, decimal or `0x` hexadecimal,
makes the host IPv4, which must be four decimal octets without leading zeros or a
trailing dot. B (rewrite like WHATWG URL) and C (leave it to each OS) were not
chosen. Contract §2, ADR 0027 and the C04 profile record it. This concerns
SPEC §9, and SPEC is unchanged. Do not ask again. Compressing an expanded IPv6
literal stays open for the broker port.

Both ports' `Request.of` now refuse such hosts. One shared self-test table of 7
accepted and 13 refused hosts failed on all 13 refusals in both ports before the
change. After it, the self-tests pass 594 Java and 102 Swift checks. Both ports
pass 109 cases and 254 assertions and agree on 20,000 generated cases. The
maintainer then answered "커밋하고 푸시 해두자": this work and the review session's
notes are committed on branch `fix/c04-trailing-dot-and-host-prefix` and pushed.
The branch is not merged into master.

**Next step.** Merging the branch is the maintainer's call. Then the broker ports and
the paired device run, which need the explicit resume. C04 and C09-C12 stay open, and T28 stays at 6/44.

## 2026-11-13 checkpoint — C04 follow-up review

Reviewed `fix/c04-trailing-dot-and-host-prefix` at `73c9436` against
`master` at `79c0551`. Both ports fail D14a/b and X10a/b at the test commit.
The PSL fix clears D14a/b, and the prefix fix clears X10a/b. Both pass 109
cases and 254 assertions and agree on 120,000 generated cases. P13 checks
ASCII split whitespace. A Swift copy using `percentEncodedHost` passes D11
and fails D15. Discarding the stored `Secure` flag fails X01a, X02a and U02.
The 11 Python harness tests and `pnpm run check` pass.

Two host-input cases remain for the broker port. Foundation accepts
`a..example.com` as a URL host. The jar can accept `Domain=example.com`
from that input and send an existing domain cookie back to it, since the
empty-label PSL guard sees only the attribute during storage. Foundation
and OkHttp expose `127.0.0.1.` as a dotted host. If those values reach
the jar, both ports send a cookie with `Domain=0.0.1.` to `10.0.0.1.`.
The retained Java URI fixture rejects the dotted numeric host. Pin shared
admission and IP classification before using either host form in a broker.
These are desktop observations about cookie scope under SPEC §9.

The baseline score of 53/109 includes four failures where the retained
broker's snapshot lacks the new `secure` field. Use it as a corpus result
with that projection limit. The parser, corpus and brokers were reviewed
as committed. Native broker integration and paired device evidence are pending.

## 2026-11-13 checkpoint — review fixes for both reference ports

The maintainer pasted the review recorded in the checkpoint below, then said
"리뷰중에 수정해야 할 부분이 있다면 수정해. 정책이랑 안맞거나 잘못 리뷰한 부분은 보류하고".
Both defects and the test suggestions were reproduced and fit the `c04-1` policy,
so they were fixed. No review item was found wrong. The adapter guidance is for
the broker step and is recorded, not built. The maintainer then answered
"커밋하자": this work is committed on branch `fix/c04-trailing-dot-and-host-prefix`.
After "푸시해줘" the branch is pushed to origin for a second review, not merged into
master. The review checkpoint below came from the review session.
[Review fixes](experiments/native-cookie-profile/README.md#review-fixes)

Fixed in Java and Swift after the new cases failed on both, concerning SPEC §9:

- **D2.** One trailing dot is removed for the PSL lookup and restored in the
  result, so `Domain=github.io.` from `a.github.io.` is rejected. Any other empty
  label makes the whole name a public suffix. Foundation's `URL.host` accepts
  `a.github.io..`, which `URI` and OkHttp reject.
- **D6.** The parser records that `Domain` appeared before the D1 length check,
  so a 1025-octet `Domain` rejects `__Host-sid` and cannot delete an existing one.

The corpus gained P13, D14a-c, D15 and X10a-b, now 74 rows and 109 cases. D14c
goes beyond the review. Without it, a port that only failed closed on empty labels
passed the corpus, though it rejected `Domain=example.com.` from `a.example.com.`.
Both adapters now report `secure`, and P01, X01a, X02a and U02 check it. Generated
cases add a trailing-dot host family and long `Domain` values. The C04 profile
clarifies the D2 trailing-dot handling and that an oversized `Domain` still counts
for `__Host-`, without changing an accepted rule.

**Both ports pass 109 cases and 254 assertions**, and two runs of all three
subjects were identical. The self-tests pass 574 Java checks and 82 Swift checks.
The ports agree on 20,000 generated cases and on 100,000 with seed 1. The baseline
passes 53 of 109. One mutation per review point failed as expected. The `secure`
and `percentEncodedHost` mutations now fail the corpus and the comparison.

Desktop checks confirmed the broker notes below: OkHttp's `encodedPath` turns
`/admin/%2e%2e/public` into `/public`, and OkHttp compresses `[0:0:0:0:0:0:0:1]` to
`::1`. Whether the iOS broker should compress expanded IPv6 to match is open for
the broker port.

**Next step.** Merging the branch is the maintainer's call. The broker ports and
the paired device run still need the explicit resume. C04 and C09-C12 stay open, and T28 stays at 6/44.

## 2026-11-13 checkpoint — C04 parser and adapter review

Review of `79c0551` reproduced two shared defects affecting SPEC §9:

- D2-A: `Domain=github.io.` received from `a.github.io.` is stored as a
  domain cookie and sent to an approved `b.github.io.`. Both ports treat the
  final dot as an empty label and miss the PRIVATE rule. The PSL algorithm
  preserves the final dot in the result after matching the labels.
- D6: a `Domain` value of 1025 ASCII bytes skips the branch that records the
  attribute's presence. A prefixed line with `Secure; Path=/` is accepted
  and a matching expiry line deletes an existing `__Host-` cookie. D1 limits
  the usable attribute value. D6 checks whether the attribute appeared.

A scratch A-label vector stores `Domain=shop.xn--55qx5d.cn` and sends it to
`sub.shop.xn--55qx5d.cn`, with an empty header at `other.xn--55qx5d.cn`.
Both ports pass. A Swift copy using `URLComponents.percentEncodedHost` passes
D11 and fails the positive vector. A separate copy discarding the stored
`Secure` flag passes the corpus and a 2,000-case comparison because the fixture
snapshots omit that field. A folded input with HTAB before one cookie and
U+00A0 before another sent only the original cookie and the HTAB control.

For the broker ports, use the canonical A-label host of the approved request.
On macOS, `URL.host(percentEncoded: true)` preserves a supplied A-label, and
a URL built directly from a Unicode hostname can return percent escapes.
Restoring IPv6 brackets aligns the two ports for `[::1]`. OkHttp also compresses
expanded IPv6 addresses, so the approved URL and jar need the same host input.
For D4, Java's fixture sees `/admin/%2e%2e/public`, while the pinned OkHttp
request's encoded path is `/public`. Use the encoded path of the dispatched
request for cookie selection and commit.

The review used desktop harnesses and temporary vectors. Both ports passed the
102 cases and 236 assertions and matched on 120,000 generated cases across the
two retained seeds. The 11 harness tests and `pnpm run check` passed. Follow-up
review starts with the D2 and D6 regressions. The positive IDN fixture and paired
broker evidence are pending.

## 2026-11-13 checkpoint — ASCII whitespace in the line split accepted

The maintainer asked for the open split-whitespace decision to be explained,
then answered "A로 하자". Whitespace in the split rule `,\s*(?=[^;,=\s]+=)` is
only ASCII SP, HTAB, LF, VT, FF and CR, Java's default `\s`. A Unicode space
such as U+00A0 is an ordinary character, so D1 rejects the line that contains it
on both platforms. ADR 0027 rule 1 and contract §4 record the amendment. Do not
ask again. This supersedes the OPEN items in the two checkpoints below.

Option B, Unicode whitespace on both, was not chosen. Android would have to copy
a Unicode table that changes between versions. The same bytes can also decode
differently per OS, and it would keep cookies from lines D1 is meant to reject.
Option C, leaving it unstated, would let an iOS implementation return to
`NSRegularExpression` unnoticed. This concerns SPEC §9. SPEC itself, the parser
code and the corpus are unchanged. Both reference ports already follow the rule.
The retained iOS broker still splits on Unicode spaces until the broker port.

The maintainer then answered "커밋 푸시 하자". This decision is committed, and
branch `feat/c04-reference-cookie-parser` is pushed to origin with all nine C04
commits since master. It is not merged into master, and no pull request was opened.
"Not merged or pushed" in the checkpoints below describes its own moment.

**Next step.** Merging the branch is the maintainer's call. The C04
broker ports and the paired device run need the explicit resume in the profile's
verification sequence. The optional IDN corpus case still needs review. C04 and
C09-C12 stay open, and T28 stays at 6/44.

## 2026-11-13 checkpoint — C04 Swift port matches the reference

The maintainer answered "다음 작업 진행하자" to porting the reference to Swift
and running it on macOS without the simulator. The reference parser,
harness and results were committed first on branch
`feat/c04-reference-cookie-parser` (cf9641e, d5ea6af, 64b3173), at the
maintainer's request. The maintainer then answered "일단 커밋하자", so the Swift
port work below is committed on the same branch too. The branch is not merged or
pushed.

The Java reference moved to `reference/java/`, and the port is in
`reference/swift/src`. It uses only the Swift standard library and works on
UTF-8 bytes, because Swift's `String` compares by `Character` with Unicode
equivalence. `check.py` accepts several `--subject` options, and `swift` is new.
With both ports it compares every observation, and `--generated N` adds seeded
cases with no expected values.
[Swift port and result](experiments/native-cookie-profile/README.md#swift-port)

**The Swift port passed all 102 cases and 236 assertions. Java and Swift
agree on every observation of the corpus and 120,000 generated cases.** Both
ports report 10,414 canonical PSL rules with the same SHA-256. Two runs of all
three subjects were identical, and the baseline stays at 52/102. A Swift copy
that rejects `Domain=.` passed the corpus but showed 1,352 differences in the
comparison. No device, network or broker file was touched.

Found while porting:

- `URLComponents.host` decodes `shop.xn--55qx5d.cn` to `shop.公司.cn`, and
  `percentEncodedHost` percent-encodes that. The retained iOS broker uses
  `URLComponents.host`. Android's `URI.getHost()` keeps the A-label. The iOS
  broker port must use `URL.host(percentEncoded: true)`. D11 cannot catch this in
  a broker, because a mangled host also rejects the cookie. Adding a positive IDN
  case to the corpus would need the maintainer's review.
- `URL.host` drops IPv6 brackets and `URI.getHost()` keeps them. A failing
  self-test check came first, then `Request.of` was fixed to restore them in both ports.
- The retained iOS regex split 2,616 of 200,000 seeded inputs differently from
  the reference. The ASCII-whitespace decision above is still open.

**Next step.** The ASCII-whitespace decision is still open. After it, the
remaining C04 work is the broker ports and the paired device run. Both need the
explicit resume in the profile's verification sequence. C04 and C09-C12 stay
open, and T28 stays at 6/44.

Root `pnpm run check` passed 1,134 TypeScript tests in 40 files, nine Python
tests, typechecks, lint and both browser builds. The experiment's 11 Python
tests pass, and all 147 local links in the study index resolve.

## 2026-11-13 checkpoint — C04 reference parser passes the corpus

The maintainer answered "네, 시작" to building the Java reference parser on the
desktop, without touching either broker or any device. The parser is in
`experiments/native-cookie-profile/reference/java/src` and uses only the JDK. It takes
the request host, percent-encoded path and time in epoch seconds, and
implements D1-D9 with the pinned PSL. `check.py` now requires
`--subject reference` or `--subject baseline`.
[Reference parser and result](experiments/native-cookie-profile/README.md#reference-parser)

**All 102 cases and 236 assertions passed in two identical runs.** A self-test
runs first and passed 552 checks. It covers RFC 3492 samples, all 493 Unicode PSL
labels against `java.net.IDN`, rule counts, RFC 6265 dates, the calendar against
`java.time`, and the split against the brokers' regex with 200,000 seeded inputs.
Eleven mutated copies, each breaking one rule, all failed the expected cases.
The baseline still gives 52/102. No device, network or broker file was touched.

Found while writing it, both portability points for the Swift port:

- `java.net.IDN` in default mode rejects one pinned label, Balinese `ᬩᬮᬶ`,
  because its IDNA2003 tables stop at Unicode 3.2. With `ALLOW_UNASSIGNED` all
  493 labels agree with the reference's own RFC 3492 encoder. iOS has no IDNA API,
  so both SDKs should carry this encoder.
- **OPEN, the maintainer's decision.** Both brokers split folded fields with
  `,\s*(?=[^;,=\s]+=)`, but `NSRegularExpression` treats U+00A0, U+2003 and U+3000
  as `\s`. On macOS Foundation, Swift 6.3.1, the retained iOS split turns
  `a=1,<U+00A0>b=2` into a storable `b=2`. Java keeps `<U+00A0>b=2`, which D1
  rejects. The reference uses Java's ASCII whitespace. The question is whether to
  state that in contract §4 and ADR 0027 rule 1. This affects whether a cookie is
  stored, so it concerns SPEC §9. It was not measured on a device, and whether
  `URLSession` delivers U+00A0 is unknown.

**Next step.** Port the reference to Swift as a Foundation-only file, then run the
same corpus and self-test checks with `swiftc` on macOS, without the simulator.
Porting either broker changes the fingerprinted sources of the four retained
63-case collections, so that waits for the paired device step and its explicit
resume. C04 and C09-C12 stay open, and T28 stays at 6/44.

Root `pnpm run check` passed 1,134 TypeScript tests in 40 files, nine Python
tests, typechecks, lint and both browser builds. The experiment's three Python
tests pass, and all 145 local links in the study index resolve.

## 2026-11-11 checkpoint — C04 test review fixes

E01a and E08a/b seed a cookie at `T0` and replace it at `T0+30s`. E01a checks
selection at `T0+89s` and removal at `T0+90s`. Both E08 variants check the
400-day cap from replacement receipt. P06b sends two fields in one response
and expects only the line with an ASCII value and attributes to survive.
The verifier rejects empty and receive-only cases, and a receive-only CLI
fixture exits with status 2. The regression test passed after reproducing the
old false pass. The Astra High follow-up review closed all three findings.

The updated corpus covers 102 cases and 236 assertions. Two JVM runs using
the pinned PSL digest produced identical output (52 cases passed, 50 failed,
139 assertions passed, 97 failed). C04 stays open for the reference parser
and paired native evidence. [Updated baseline](experiments/native-cookie-profile/README.md#baseline-result)

Root `pnpm run check` passed 1,134 TypeScript tests, nine Python tests,
typechecks, lint and both browser builds. All 157 local study index links resolve.

## 2026-11-11 checkpoint — C04 vectors and failing tests

The `c04-1` corpus turns the 70 profile rows into 101 isolated cases and
231 assertions, with the frozen PSL commit, SHA-256 and UTC clock inputs.
The desktop JVM adapter exercises the retained Android research broker's
cookie operations. Two runs gave identical results (52 cases passed,
49 failed, with 136 assertions passed and 95 failed). E01 passes at 59 seconds
and shows the stale cookie in the header and script read at 60 seconds.
A05 and X09b expose the encoded-path and prefix gaps that affect cookie
scope and integrity under SPEC §9.
[Corpus and rerun instructions](experiments/native-cookie-profile/README.md)

The P01, P11, D05, D06a and O01 controls pass individually. A wrong PSL digest
and unknown case ID stop as setup errors. All 42 retained OS comparison harness
tests and root `pnpm run check` passed (1,134 TypeScript tests, nine Python
tests, typechecks, lint and both browser builds).

**Next step.** Implement the reference parser using the verified PSL and
injected clock and make the same corpus pass. Then run the corpus against both
probe brokers. C04 and the remaining T28 evidence gates stay open. Paired device
collection needs its separate explicit resume.

## 2026-11-11 checkpoint — C04 profile frozen

Profile `c04-1` fixes the D1–D9 rules and the initial Public Suffix List data.
The official download served on 2026-11-11 (KST) identifies version
`2026-11-10_11-23-57_UTC` and commit
`3db7776283b0874634fea8b01168f785360d64f2`. The pinned upstream source and
the official download have identical ordered rules in each section
(6,951 ICANN and 3,463 PRIVATE). The profile records the immutable source,
SHA-256 and a retrieval command for the common SDK input.
[C04 snapshot](docs/native-cookie-c04-profile.md#public-suffix-list-snapshot)

The expected cases include an ICANN suffix, a PRIVATE hosting suffix,
wildcard and exception rules, an A-label lookup, the implicit wildcard,
and a PRIVATE entry added in the pinned revision. These rules govern
cookie scope under SPEC §9. The broader native cookie and HTTP contract
still needs final approval.

**Next step.** In `experiments/native-cookie-profile/`, turn the expected
cases into a `c04-1` JSON corpus labeled with the PSL revision and SHA-256.
Use an injected clock and isolated jars to assert exact identities,
expiry, ordered headers and script-visible results. Run the tests and
record the expected failures before writing the reference parser. The
retained OS comparison uses its historical `c04-draft-1` corpus.
[Expected vectors](docs/native-cookie-c04-profile.md#4-expected-vectors)

C04 and C09–C12 remain open. Paired device collection needs the separate
explicit resume recorded in the conformance plan. T28 remains at 6/44.

Verification passed for the documented PSL retrieval and checksum command,
the section counts and rule examples, and all 156 local links in the study
index. Root `pnpm run check` passed 1,134 TypeScript tests in 40 files,
nine Python tests, both typechecks, lint and both browser builds.

## 2026-11-11 checkpoint — C04 decisions through D9

The maintainer chose D2-A after confirming that Android and iOS will bundle the same pinned Public Suffix List revision,
including ICANN and PRIVATE rules. Both SDKs adopt a new revision through SDK releases. ADR 0027 and the C04 draft record the
decision about cookie scope under SPEC §9.

The maintainer also accepted storing an exact-IP `Domain` as host-only. An IP request host accepts a nonempty `Domain` only
when it matches that IP exactly. This gives the cookie the same scope and stored flag as a cookie issued without `Domain`.
The C04 draft records the browser sources and the D06 expectation.

The maintainer set the D5 lifetime cap at 400 days after receipt. E08 covers both
`Max-Age` and `Expires` when the requested expiry exceeds the cap. T53 uses
measurements to set cookie count and size limits and eviction rules.

The maintainer chose D3-B. Each mini app's jar keys cookies by `(name, canonical domain, path, host-only)`. Approved subdomains
issuing the same domain key replace that domain entry and preserve the parent host-only entry. Both entries can match the parent
request. The C04 draft vectors cover replacement, expiry and duplicate read results. T29 defines the public deletion selector.

The maintainer chose D4-A. Compare `Path` with the percent-encoded path sent in the request and derive the default from that same
path. A literal `/` is the path separator. C04 cases A03, A05 and A06 cover default and explicit paths with `%2F`.

The maintainer accepted the remaining D5 expiry rules. Prefer the last valid `Max-Age`, then fall back to the last valid `Expires`
or a session cookie. A valid server response expiring at or before receipt deletes the matching D3-B entry, whether script-readable
or `HttpOnly`. Remove due entries before forming a request header or `cookies.get` result. C04 records invalid, repeated and
conflicting attributes.

The maintainer accepted D6. Check `__Secure-` and `__Host-` with ASCII case-insensitive matching. Both require `Secure` on an HTTPS
response. `__Host-` additionally requires explicit `Path=/` and omission of `Domain`. Preserve the full name for D3-B identity.
Apply prefix validation before storage and expiry commits. The proposed `cookies.set` rejects both prefixes.

The maintainer accepted D8. Order matching cookies by longer `Path` first and earlier creation order for equal lengths.
Keep creation order on same-identity replacement. Deletion followed by reissue gets a new order. Serialize each matching
cookie as `name=value`, with `; ` between pairs, including duplicate names. C04 cases I02 and O01–O03 record the expected order.

The maintainer accepted D9. Ignore unsupported `Set-Cookie` attributes, including `Partitioned` and `Priority`, and store eligible
cookies in the requesting mini app's jar. Variants with the same D3-B identity address one entry for replacement and expiry.
The C04 draft vectors also check that the supported validation rules apply.

This checkpoint handed off the initial Public Suffix List selection and profile
freeze to the checkpoint above.

Root `pnpm run check` passed with 1,134 TypeScript tests, nine Python tests, typechecks, lint and both browser builds.
All 154 local links in the study index resolve.

## 2026-11-09 checkpoint — shared parser kept (X)

The maintainer chose X: "최대한 OS 의 동작을 따르고 싶은데 android 와 ios 의 동작이 다르다고 하면 우리 규칙으로 미니앱을 넣었을때 다르게
동작하면 안될것 같아", accepting the code-maintenance cost. Recorded in ADR 0027 ("Shared parser reaffirmed over OS parsers"), the
contract's accepted amendments, the comparison report and the C04 draft. Do not ask again. Nothing is implemented, and SPEC is unchanged.

Reasons recorded: the 400-day cap differs and is common; OkHttp has no prefix rules; iOS's API cannot express `SameSite=None`; the
Android jar is Moonpool code under any option; under W an iOS update changes behavior before an SDK update can align Android; and
OkHttp 5.5.1's public-suffix list is unchanged since 2024-12-31 while iOS's moves with the OS. Code review fixes are in eefeec3 / a22f971.

The next decision at this checkpoint was C04 D2, explained one decision at a time in easy Korean, as the maintainer asked. Evidence gathered for D2: the public-suffix
list changed 204 times in the last year and 358 times since 2025-01-01, mostly hosting platforms in the PRIVATE section; Chrome refreshes
it by hand a few times a year and Firefox by bot every few days, both shipping it per release; Firefox removed runtime updates in
version 136. So D2-A means a pinned list refreshed per SDK release, about 130 KB, the same model as browsers. D5 (400-day cap) and the
IP-host case under D2 also remain open.

Notes from the discussion, not decisions, and not to be built without a request:
- Same-service login: under isolation a mini app logs in separately even to the host's service. Open platforms instead let the host
  vouch for the user (Toss login over OAuth2, Telegram's signed `initData`, LINE ID tokens, `wx.login`). A host-approved login handoff
  is a future design topic outside the current scope.
- App Store guideline 4.7: 4.7.2 forbids exposing native platform APIs to mini apps without Apple's permission, and 4.7.3 requires
  explicit user consent each time data or permissions go to a mini app. Check the capability and permission model, including
  `profile.get`, against both before native release. Google Play exempts JavaScript in a WebView from its downloaded-code rule.
- Remote delivery (live updates, CDN, signing, developer portal) stays out of scope, as CLAUDE.md and the native plan say. The origin,
  `protocolVersion` handshake and manifest permissions do not depend on where the files come from, so it can be added later without
  breaking stored data. RN CodePush cannot update Moonpool mini apps; the App Center service behind it ended on 2025-03-31.
- Capacitor and Portals share one app-global cookie store with the host, so their web content can ride the host's session; they
  target a company's own web teams. Moonpool's isolation invariant is the difference.

## 2026-11-09 checkpoint — iOS parser compared with OkHttp

The maintainer answered "ios 2단계 진행". The probe feeds the 61 vectors to `HTTPCookie.cookies(withResponseHeaderFields:for:)` and a
fresh in-memory `HTTPCookieStorage` per vector, on the dedicated `Moonpool Cookie Suppression` simulator, iOS 26.4.1, Xcode 26.4.1.
Two runs, identical. Read docs/native-cookie-parser-comparison.md. 32 harness tests pass. An earlier step-2 collection was discarded
before retention because its analysis judged `Max-Age=0` against the runner's clock; iOS results now keep raw data only.

**Android and iOS differ on 13 of 61; of the 12 common server shapes, only the 730-day cookie, because iOS caps at 400 days and
OkHttp does not.** iOS also enforces prefix rules (case-sensitively) and a 4096-octet limit, keeps a public-suffix host's cookie
host-only, and never sends a cookie whose `Path` lacks `/`; OkHttp does none of these. Malformed rows: `Max-Age=abc` deletes on
iOS, `a=é` is stored on iOS only, and a folded field splits on iOS only.

A Sonnet 5.5 code review of the harness, requested by the maintainer ("전부 수정"), found seven harness gaps and a draft inconsistency;
all have regression tests and fixes (42 harness tests). Recomparing the retained results changes no platform difference and adds four
rows where `SameSite=None` or an unknown value is unobservable through iOS's API. D06a (IP host, `Domain=` itself) departs from
RFC 6265 §5.3 and is now listed under D2. No device was started for the fixes.

The choice it left open, X, W or W', was decided on 2026-11-09; see the checkpoint above.

Devices: only the dedicated simulator ran; it was shut down, booted by this task and shut down again, and all 12 simulator states
match the baseline. No emulator or `adb` server was started. No network, certificate or fixture was used.

## 2026-11-06 checkpoint — OkHttp parser compared with the C04 draft

Reviewing D2, the maintainer asked how Capacitor and Ionic Portals handle cookies and whether the broker's own parser is worth
its maintenance. Capacitor delegates parsing and storage to the OS and shares one app-global store with the host; its Android
plugin installs a global `CookieHandler`. Portals' own code was not inspected. Moonpool's isolation invariant rules that model
out, so the choice is X (current shared parser), W (per-app jars that keep each OS's parser) or Y (no cookie support). The
maintainer's stated goals: host and mini app run independently and safely even when they are different services, the same
service also works, and the result is easy to use. Under isolation, a mini app logs in separately even to the host's service;
a host-approved login handoff is a separate design question, not built.

The maintainer answered "1단계부터 진행" and approved downloading okhttp-jvm-5.5.1.jar from Maven Central (SHA-1 checked).
experiments/native-cookie-parser-comparison: 61 vectors, 17 harness tests, results/okhttp-5.5.1-jvm.json. Read
docs/native-cookie-parser-comparison.md. 13 of 61 differ from the draft; of 12 common server shapes only the 730-day cookie
does. OkHttp has no 400-day cap (common), no prefix rules and no `SameSite=None` check (rare, §9). Desktop JVM only; no
device was started.

Step 2 was then deferred ("나중에") and resumed on 2026-11-09; see the checkpoint above.
This work is committed and pushed to origin/master. Asked whether to run step 2, the maintainer answered "나중에", so it was
deferred until a new request. When resumed, build an iOS probe that feeds the vectors to
`HTTPCookie.cookies(withResponseHeaderFields:for:)` and a per-app cookie storage, writes results/ in the same schema, and is
compared with `compare.py`; no WebView and no crash controls. Then present X against W with both platforms' differences.

## 2026-11-06 checkpoint — C04 cookie profile draft

The maintainer chose "C04 초안 시작". The first C04 draft proposed the profile inputs C04 had to freeze
(D1-D9) and 43 draft vectors that follow the recommendations; the conformance plan links it. Nothing is accepted and this
concerns SPEC §9. No test, probe, SPEC, protocol or package changed, and no device was started.

Found while writing it: both broker probes match cookie paths against the percent-decoded request path. D4 proposes the
encoded path; the 63 retained cases use no encoded path, so their results stand.

The maintainer then accepted D1 as A on 2026-11-06, after confirming that raw UTF-8 cookie lines are dropped whole and
encoded values work. The maintainer is reviewing the decisions one at a time, with an easy Korean explanation of each.

The open decisions at this checkpoint were the D2 domain policy, the D5 timing of the 400-day cap, and whether to accept
D3, D4, D6, D8 and D9 as recommended. After approval, vectors and failing tests come before parser code.

## 2026-11-05 checkpoint — first response committed on iOS

The maintainer answered "커밋 후 브로커 적용". The measurement and its documents are committed through 00ab6bb on branch t28-native-http-broker.
The maintainer then answered "네, 커밋" and "푸시도 해둬", so everything below in this checkpoint is committed there too and the branch is pushed to
origin. The maintainer then answered "pr 필요없고 master 에 바로 넣어줘", so it is merged into master by fast-forward and pushed, with the branch kept
at the same commit. "Not pushed" and "not merged" in the checkpoints below describe their own moment. This supersedes the checkpoints below where they give 58 cases,
or call the cookie after the iOS `Basic` resend open.

The iOS research broker now passes a challenge's `failureResponse` to the normal commit path, at most one batch per guest request and under
the same reset fence. Android's code is unchanged. Contract §5 and ADR 0027 record it as an amendment to "commit at header delivery", and now
also state the guest's `Authorization` on both attempts and that a guest's status and body come from the last attempt. Read Korean lesson 48.

**All 63 cases met the oracle on both platforms in all four collections, and guest-visible results, receipts and jar effects are identical
across platforms and runs.** 1790 verifier checks, 474 TLS receipt rows (444 arrivals, 30 hold releases, no hold timeout), 67 host tests,
Android lint 0 errors / 3 warnings. Before the change, the scenarios failed 4 cases on iOS, kept in ignored local-results/red.

Remaining, by design: the server sees two attempts on iOS, the guest's own `Authorization` goes on both, and a guest's status and body come
from the second, which shows only if a server changes its 401 body between attempts. This relies on a behavior the SDK header does not
promise, measured on one OS version and for `Basic` only, so T56-era work must rerun it per supported OS. C04, C09-C12, real Portals and the
bridge remain uncovered; T28 stays at 6/44, and SPEC, protocol and production packages are unchanged.

Devices: the same dedicated AVD and simulator were booted by this task and are stopped. The 25 other simulators and the unrelated AVD were
never started, and all 26 simulator baseline states match. The `adb` server was not running before and is stopped. Fixture closed, no crashes,
nothing added to a trust store. Test keys went to the Trash, so the maintainer still empties it.

## 2026-11-05 checkpoint — comma limit stated, `failureResponse` measured

The maintainer answered "추천대로 진행". The 58-case work is committed through 693dbaf on branch t28-native-http-broker, not pushed or
merged. The maintainer then answered "커밋 후 브로커 적용", so everything below in this checkpoint is committed on that branch too.

**The comma limit is decided.** The pipeline stays, and the contract, ADR 0027 and the C04 procedure now say that the pieces before the
last lose every attribute, including `HttpOnly`. This concerns SPEC §9. SPEC itself is unchanged.

**`failureResponse` carries the first response's `Set-Cookie`.** New experiments/native-http-failure-response-probe, iOS only, kept apart
so the 58-case evidence stays valid. All 8 `Basic` cases in both runs matched what the fixture served on arrival 1, which meets the
criteria written before collection. 22 observations, 38 TLS receipt rows, 64 checks per run, 25 host tests. Read
docs/native-http-failure-response-verification.md and Korean lesson 47.

OPEN, the maintainer's decision, not made: whether to apply it to the research broker. It would refine the accepted "commit at header
delivery" rule on iOS, needs the reset fence at the challenge too, and means collecting all 58 cases again on both platforms. It would not
remove the second attempt, the `Authorization` replay, or a body that comes from the second attempt.

Limits: one OS version, HTTP/1.1 over loopback, `Basic` only, and the SDK header promises nothing about the header fields. Devices: only the
dedicated simulator ran and it is stopped, with all 26 baseline states matching; no emulator or `adb` server was started. Fixture closed, no
crash, nothing added to a trust store. Test keys went to the Trash, so the maintainer still empties it. T28 stays at 6/44.

## 2026-11-05 checkpoint — review findings fixed and collected again

The maintainer answered "수정 진행" to fixing the review findings and collecting again. Read the code review section of
docs/native-http-broker-verification.md and Korean lesson 46 (study/46-native-http-broker-review.html). The maintainer then answered
"추천대로 진행": these changes are committed on branch t28-native-http-broker, not pushed or merged. This supersedes the
checkpoint below where it gives 44 cases, 15 unfixed findings or the broker's behavior.

**All 58 cases met the oracle on both platforms in all four collections, and guest-visible results including response headers,
receipts and jar effects are identical across platforms and runs.** 1658 verifier checks, 426 TLS receipt rows (402 arrivals, 24
hold releases, no hold timeout), 64 host tests, Android lint 0 errors / 3 warnings. Before the fixes, the 14 new scenarios failed
11 cases on Android and 6 on iOS; those reports stay in ignored local-results/red. Inputs that could crash iOS or abort a
collection were guarded before that run, so they were not seen failing. That run also found that an iOS HEAD with a body had not
finished after the 40-second barrier.

OPEN, the maintainer's decisions, not made:

1. **The cookie after the accepted iOS `Basic` 401 resend.** Unchanged: iOS keeps the second response's cookie and Android the
   first. Recommended next is one bounded iOS run reading `URLAuthenticationChallenge.failureResponse`; that was not part of
   this request and was not run.
2. **The comma limit.** `sid=abc, x=y; Path=/; Secure; HttpOnly` leaves `sid=abc` readable by the guest on both platforms. The
   pipeline is accepted and unchanged, and this concerns SPEC §9. The question is whether stating it in the contract is enough.

The method list and the script cookie grammar are choices made for this probe, not contract text. Not recorded: headers a
client adds itself, such as `User-Agent` or a default `Content-Type`. C04, C09-C12, real Portals and the bridge remain uncovered;
T28 stays at 6/44, and SPEC, protocol and production packages are unchanged.

Devices: the same dedicated AVD and simulator were booted by this task and are stopped. The 25 other simulators and the unrelated
AVD were never started, and all 26 simulator baseline states match. The `adb` server was not running before and is stopped.
Fixture closed, no crashes, nothing added to a trust store. New test keys went to the Trash, so the maintainer still empties it.

## 2026-11-05 checkpoint — broker experiment resumed and collected

The maintainer answered "브로커 실험 재개" to the paused work below. Four collections, two per platform, are retained in
experiments/native-http-broker-probe/results. Read docs/native-http-broker-verification.md and Korean lesson 45
(study/45-native-http-broker.html). The maintainer answered "네, 커밋": this work is committed on branch t28-native-http-broker in three commits. It is not
pushed or merged; that was not requested. This supersedes the
checkpoint below only where it describes missing evidence; its scope limits still hold. The ignored preliminary
output it mentions, local-results/preliminary/android-prelim.json, was no longer on disk when this work resumed,
so nothing from the interrupted attempt was reused or verified.

**All 44 cases met the oracle on both platforms in all four collections, and the normalized guest-visible result, server
receipts and jar effects are identical across platforms and runs.** No host cookie and no host credential reached a
broker request in any case, while the same process kept both live for its own client. 1218 verifier checks, 354 TLS
receipt rows (330 arrivals, 24 hold releases), 41 host tests, Android lint 0 errors / 3 warnings.

The one platform difference answers both questions docs/native-http-transport-verification.md left open about the
accepted iOS `Basic` 401 resend, which is not reopened here:

| Measured on a `Basic` 401 | Android, OkHttp 5.5.1 | iOS, `URLSession` |
| --- | --- | --- |
| Attempts the server received | 1 | **2** |
| Responses that reached the broker's response callback | 1 | 1, **the second attempt's** |
| The guest's preset `Authorization` on the extra attempt | — | **Resent unchanged** |
| Cookie left in the jar | `attempt=1` | **`attempt=2`** |
| Host credential at the server | Never | Never |
| Status the guest saw | 401 | 401 |

OPEN, the maintainer's decision, not made: how to handle the cookie difference. The first 401 arrives as a challenge and
never reaches the response callback, and the probe already commits once per request, so a "first response only" rule cannot
help. Recommended next: one bounded iOS run measuring whether `URLAuthenticationChallenge.failureResponse` carries the first
401's `Set-Cookie`. The alternative is to accept and document the difference. It shows when a server's cookie differs between
the two attempts, which the fixture does on purpose. The `Authorization` replay has no measured remedy under the accepted
resend decision, so the contract can state the doubled attempt. The iOS broker session was already ephemeral with cookie
storage, accept policy, cookie sending, cache and credential storage all off, and its task-level challenge handler answered
`.rejectProtectionSpace`, so this is not a configuration mistake.

Devices: the dedicated `Pixel_7_Pro` AVD and the dedicated `Moonpool T28 Origin Contract` simulator were booted by this
task and are stopped again. The 25 other simulators and the unrelated `HereThere_Push_API36` AVD were never started,
and all simulator baseline states match. The `adb` server was not running before this task and is stopped again.
Fixture closed, no crashes, no crash control run, nothing added to a device trust store. Test keys went to the Trash,
so the maintainer still empties it. The probe's app stays installed on the owned emulator and simulator, as in earlier
runs. iOS was built with Xcode 27.0 / SDK 27.0 and ran on 26.4.1, while earlier retained iOS evidence used Xcode 26.4.1 / SDK 26.4;
the paused attempt's toolchain is unknown because nothing from it was retained. C04, C09-C12, real Portals and the bridge
remain uncovered; SPEC, protocol and production packages are unchanged.

A code review of the probe followed at the maintainer's request: 15 findings, read from the code, not run on a device and
none fixed. The most serious: `cookies.set` accepts `;` and CR/LF in name and value, comma splitting can drop `HttpOnly`, iOS
treats a non-string `credentials` as include, Android refuses default-port URLs and a POST without a body. The 44 cases do not
exercise these, so the results hold for those cases only. Changing Broker.java, Probe.swift, build.py, fixture.py or cases.json
changes the source fingerprints, so the four retained collections stop passing `integrity` and must be collected again.
`pnpm run check` passes with 1134 tests; the four results are Biome-formatted, with parsed data unchanged.

## 2026-11-04 checkpoint — broker experiment paused by the maintainer

The maintainer stopped this work mid-run ("다 중단하고 나중에") and asked to shut the devices down. Resume only when asked.
Unfinished experiments/native-http-broker-probe is committed as work in progress at the maintainer's request and holds C01-C03 and C05-C08 subsets: 44 cases, a research broker on OkHttp 5.5.1 and
URLSession, fixture, verifier and 41 passing host tests. No final collection exists. Preliminary output is in its ignored local-results/preliminary.

Preliminary only, not evidence yet: iOS passed all 44 cases once. On a `Basic` 401, iOS resent a guest's preset `Authorization` and the jar kept the
second response's cookie; that iOS report file is gone, because the interrupted rerun deleted it first. Android's first attempt was stopped by the harness at
a false "process exited" while the emulator was busy. The rerun left local-results/preliminary/android-prelim.json, which nobody has read or verified.
To resume: rebuild iOS (Probe.swift was edited after the iOS pass), run two collections per platform, then write the report and
Korean lesson. Not covered: C04 (needs a frozen cookie profile), C09-C12, real Portals or the bridge.

## 2026-11-04 checkpoint — OkHttp accepted as the Android broker's client

The maintainer answered "그렇게 확정하자" to: OkHttp pinned to exactly 5.5.1, reviewed at T56. This is a design direction recorded in ADR 0027,
and it supersedes the client and version items left open in the checkpoints below. No dynamic version; rerun the probe before raising
the pin. The accepted "SDK never retries" rule also needs the network interceptor that hides `Retry-After`. `compileSdk` 37 is a host
build requirement only; the package declares `minSdk` 21, with only API 37 run.

The maintainer then answered "네, 따르기로": the broker follows `ProxySelector` and does not set `Proxy.NO_PROXY`. Real proxies and proxy
authentication are not measured yet.

Still OPEN: a host's newer OkHttp replacing the pin. Next, after the maintainer's go-ahead: isolated broker experiments C01-C08, with the
remaining transport items measured alongside them. Android C01-C08 broker experiments no
longer wait on the client. No production dependency or broker exists, T28 stays at 6/44, and the SPEC is unchanged. This work and the two
checkpoints below are merged into master by fast-forward and pushed, with branch t28-android-http-client kept at the same commit.
"Nothing is committed" below describes its own moment.

## 2026-11-04 checkpoint — OkHttp measured as the Android broker's client

The maintainer answered "OkHttp 측정". New isolated experiments/native-http-okhttp-probe, Android only, with OkHttp 5.5.1 a dependency
of that probe alone. Read docs/native-http-okhttp-verification.md and Korean lesson 44. Nothing is committed or pushed; publication
was not requested. The checkpoint below keeps its own statements, and this one supersedes what it says about no candidate being measured.

| Measured, broker configuration | Result |
| --- | --- |
| Global `CookieHandler`, `Authenticator`, `ResponseCache`, default TLS factory and verifier | Not used, while the same run shows each applying to `HttpURLConnection` |
| Global `ProxySelector` | Called, unless `Proxy.NO_PROXY` is set |
| Android transport requirements | Same as `HttpURLConnection`: all hold |
| 503 `Retry-After: 0` | **Sent twice, POST body included, despite `retryOnConnectionFailure(false)`** |
| Network interceptor renaming `Retry-After` | One attempt, GET and POST, value kept |
| One-shot body | One attempt, POST only |

OPEN, the maintainer's decisions, not made: the Android client, whether to follow `ProxySelector`, and the OkHttp version. Version sets a
`compileSdk` burden on hosts: 37 for 5.5.x, 36 for 5.4.0, none for 5.3.2 and earlier checked. C01-C08 Android broker experiments
wait on the client. Not measured: HTTP/2 and its 421 path, real proxies, a host's own OkHttp version, older OkHttp versions.

Reused the dedicated AVD; it is stopped and adb matches baseline, with the adb server left running as found. Fixture closed, no
crashes, nothing added to a trust store. Test keys went to the Trash, so the maintainer still empties it. Retained: 2 reports, 140
receipt rows, 426 verifier checks, 31 host tests, lint 0 errors / 3 warnings. T28 stays incomplete at 6/44. SPEC, protocol and
production packages are unchanged.

## 2026-11-04 checkpoint — Android global handlers conflict with the contract

The maintainer answered "1번 전역 설정 측정 먼저 진행하자". New isolated experiments/native-http-global-handlers-probe,
Android only. Read docs/native-http-global-handlers-verification.md and Korean lesson 43. Nothing is committed or pushed;
publication was not requested. This concerns SPEC §9 and the host-credentials invariant.

A host's global `CookieHandler` and `Authenticator` both reach `HttpURLConnection` requests. There is no per-request opt-out:
`setAuthenticator` and `Authenticator.getDefault` are desktop Java, absent from `android.jar` and at run time. So "disable
ambient handlers" and "never modify application-global settings" cannot both hold on this client while a host set either one.

| Measured | Result |
| --- | --- |
| Handler returning a cookie | Reaches the server; beside a broker cookie it is a second `Cookie` field |
| `Set-Cookie` including `HttpOnly` | Reaches the handler, even on a returned 302 |
| `Basic` 401 with an answering authenticator | Host credentials reach the server, and the client sees 200 |
| Server that keeps rejecting | 21 attempts, 20 with credentials, `ProtocolException`, no status |
| `Bearer`, `Digest`, no challenge header | One attempt, authenticator not called |
| Timing | Handler fixed at `openConnection`; authenticator read when the challenge arrives |

OPEN, the maintainer's decision, not made: which Android client the broker uses. The report lists four options and recommends
a different client with one bounded measurement first. None of those clients was measured. C01-C08 Android broker
experiments wait on this. The accepted transport rules are not reopened by this note.

The maintainer then asked how Ionic Portals and similar projects handle this ("조사를 먼저 해보자") before any OkHttp measurement,
so no candidate has been measured. A source comparison at pinned commits is in the report: no surveyed project defends on purpose,
Capacitor and Portals inherit the problem and set a global `CookieHandler`, and React Native, Expo, Flutter and Tauri avoid it by
using other clients. OkHttp needs `followRedirects` and `retryOnConnectionFailure` set false. Nothing was run.

Correction for later readers: an early check ran `javap` with `-cp android.jar` and showed `setAuthenticator`, but that read the
JDK's own class. Reading the class out of `android.jar` shows it is absent, and the compiler agreed. Do not repeat that check.

Reused the dedicated AVD; it is stopped and adb matches baseline, with the adb server left running as found. Fixture closed, no
crashes, nothing added to a trust store. Test keys went to the Trash, so the maintainer still empties it. Retained: 2 reports, 110
receipt rows, 216 verifier checks, 38 host tests, lint 0 errors / 4 warnings. One earlier collection with the same findings stays
in ignored local results. T28 stays incomplete at 6/44. SPEC, protocol and production packages are unchanged.

## 2026-11-03 checkpoint — local build outputs moved to the Trash

The maintainer answered "네, 옮겨줘" to moving regenerable ignored files. 42 paths went to the macOS Trash: probe `build`,
`app/build`, `.gradle` and `__pycache__`, example `dist`, and `.DS_Store`; experiments/ dropped from 97 MB to 11 MB.
local-results and node_modules were kept. Afterwards pnpm run check passes (1134 TS tests / 40 files, nine Python tests)
and every retained-evidence verifier passes, with the suppression report's expected iOS contract violations unchanged.
No device ran. Re-running a probe now needs its build script first; a rebuilt artifact may not match retained hashes.
The maintainer still empties the Trash.

## 2026-11-03 checkpoint — native HTTP transport Git publication

The maintainer answered "커밋 푸시 해" after being told this goes directly to master without a branch. At publication
start HEAD, origin/master and live remote master were all 4169c67. The series groups the transport probe evidence, the
accepted rules with report and linked plans, and this progress record with Korean lesson 42. Earlier statements below that
nothing is committed describe their own moment. Candidates were scanned for keys, build output, local paths, device ids
and emails with no hits. This does not mark T28 complete, accept the rest of ADR 0027 or release a package or tag. Next
work is listed in docs/native-http-transport-verification.md under "Before building on this", then C04 cookie profile
decisions and the broker experiments for C01-C08. The maintainer still empties the Trash holding test keys and references.

## 2026-11-03 checkpoint — native HTTP transport rules accepted

The maintainer questioned the Basic 401 proposal ("왠만하면 OS 의 기본 동작을 따르는게 좋지 않을까?"). Retained results
showed both platforms give the app a 401 and a body, so the proposal to cancel and return a fixed error was withdrawn.
The maintainer then accepted the revised set ("네, 그렇게 하자"). Do not ask for this approval again. It supersedes the
open decision in the checkpoint below.

Principle: follow OS behavior unless it changes what a mini app sees differently per platform.

1. One cookie pipeline: each adapter folds with `, `, both split the same way, one shared parser, no native parsers.
2. A 401 stays a normal result and the SDK never retries. The iOS resend after Basic is documented OS behavior. Ambient
   credential and cookie stores stay disabled, so host credentials are never exposed.
3. Cookies commit at header delivery by the client. C08 sends one body byte before holding.

Recorded in ADR 0027, the contract and C03, C04, C06 and C08. This accepts no other part of ADR 0027, changes no SPEC and
implements nothing. Measure before building: Android global Authenticator and CookieHandler set by a host, a Basic 401 that
also sets cookies, a preset Authorization on the iOS resend, other auth schemes, HTTP/2, mid-body failure and cancellation.

A source comparison at pinned commits is in the report: Capacitor and Portals inherit URLSession behavior, while Tauri
(reqwest) and Electron (Chromium) do not. A shared Rust HTTP layer is a recorded deferred alternative, conflicting with
ADR 0025 and the ordering of native cores after v0. Downloaded reference files went to the Trash. Nothing is committed.

## 2026-11-03 checkpoint — native HTTP transport primitives measured

The maintainer asked to continue T28 ("T28 이어서 진행하자"). That was read as authorizing one bounded broker
prerequisite run on the dedicated devices. New isolated experiments/native-http-transport-probe, on master and
uncommitted; commit was not requested. Read docs/native-http-transport-verification.md and Korean lesson 42.

Android HttpURLConnection and iOS URLSession both send no ambient cookies, deliver an attached Cookie unchanged,
return every 3xx without following it, return 4xx/5xx as results, do not cache and validate TLS. iOS conflicts with
the proposed contract in three ways:

| Finding | Measured | Contract text affected |
| --- | --- | --- |
| Set-Cookie folded into one value | A value containing `, name=` cannot be split back; the OS parsers disagree | Preserve separate fields, reject without repair |
| Basic 401 sends the request twice, POST body included | reject, default and useCredential nil all resend; cancel sends once but loses the response; Bearer and plain 401 send once | Never retry automatically |
| Headers delivered only with the first body byte | Android shows them at once | Commit at header time, C08 window |

OPEN AT THIS POINT, since decided in the checkpoint above: the report proposed one fold-then-split pipeline with one shared parser, treating HTTP
auth challenges as a fixed unsupported error, and defining the commit point as header delivery by the client. Do not
treat these as accepted, and do not build a jar against them. Fold-then-split gave identical lines in all 34 cases.
Digest, NTLM and Negotiate, HTTP/2, mid-body failure and cancellation are unmeasured. Most of C01-C08 still needs the
broker itself. T28 stays incomplete at 6/44. SPEC, protocol and production packages are unchanged.

Nothing was added to any device trust store: iOS pins to a CA bundled in the probe, and Android scopes it in the APK.
TLS negatives were refused with no receipt on both. Both devices are off after detaching the simulator panel, 13
baseline states match, fixture closed, no crashes. This experiment's keys went to the Trash, so the maintainer still
empties it. Retained: 4 reports, 164 receipt rows, 184 verifier checks, 49 host tests, lint 0 errors / 4 warnings. Two
earlier collections stay in ignored local results.

## 2026-11-03 checkpoint — cookie evidence Git publication

The maintainer answered "네, 커밋하자" to committing and pushing. At publication start HEAD,
origin/master and live remote master were all 913347f. The series went to branch
t28-native-cookie-evidence first, then the maintainer answered "네, 합치자" and master was
fast-forwarded to it. The branch is kept. Earlier statements below that nothing is committed
describe their own moment. The series groups:

- Handoff archive and its four pointers, verified byte-equal against the previous HANDOFF.
- One evidence commit each for the partition/writer, empty-store, Android restart and first-question
  probes, with their sources, tests and retained reports.
- The accepted iOS evidence rule, verification reports and linked plan updates.
- This progress record with Korean lessons 39, 40 and 41 and the study index.

This does not mark T28 complete, adopt the rest of ADR 0026/0027, change SPEC or protocol 0.1, or
release a package or tag. Candidates were scanned for keys, build output, local paths, device ids
and emails with no hits; local-results stay ignored. No probe ran for publication.

The maintainer also asked to delete the test certificates ("시험용 인증서도 삭제하자"). The four
Moonpool roots are removed from the dedicated simulator's trust store, which now holds none.
`simctl keychain reset` does not touch that store: it only cleared that simulator's general keychain
(41 to 19 generic items, 2 keys to 0). So the four rows were deleted from TrustStore.sqlite3 with the
simulator shut down. Local CA, key and server certificate files from six probes went to the macOS
Trash, not permanent deletion; emptying it is the maintainer's step. requests.jsonl receipts stay. Android
probe APKs on the dedicated AVD still bundle their public CA, trusted only by those apps, and it expires
2026-11-10 with its private key gone. Retained verifiers do not need these files. Re-running a probe
needs build.py to generate a new CA and, on iOS, `simctl keychain <device> add-root-cert`.

## 2026-11-03 checkpoint — iOS rule measured as a process's first cookie question

After a security explanation the maintainer said "그럼 계속진행라자". That was read as continuing the
verification work, not as commit/push approval: nothing is committed or pushed, and that question
and removal of the test CA from the dedicated simulator are still open. New isolated
experiments/native-cookie-ios-first-question-probe. Read docs/native-cookie-first-question-verification.md.

This closes the gap named in the checkpoint below. Each of 36 stores got its own new process: 12
without cookies were admitted and 24 with cookies were refused, including partitioned-only stores,
with no false admit or over-refusal. The false empty still reproduces before the policy on the same
store (4/4). "First question" means first cookie question: WebKit is still initialized with an empty
view first, because enumeration as the first WebKit call is the known crash path. The two sources
again never disagreed.

Remaining measurable evidence needs other hardware or broader scope: physical devices, other OS and
WebView versions, reboot, service workers, redirects, real Portal teardown. Full C01-C12, remaining
ADR 0026/0027, T29/T31, recovery and final SPEC work stay gated. T28 stays incomplete at 6/44.

Simulator off after detaching the panel, 13 baseline states match, fixture closed, no crash reports.
Reused the empty-store CA, so no new trust root. Retained: 2 reports, 100 receipt rows, 404 verifier
checks, 24 host tests.

## 2026-11-03 checkpoint — Android new-process check and iOS environment cleanup

The maintainer answered "진행하자 그리고 ios 환경은 정리하자". New isolated
experiments/native-cookie-android-restart-probe. Read docs/native-cookie-android-restart-verification.md and Korean lesson 41. Nothing is
committed or pushed; publication was not requested.

hasCookies() was correct in 250 of 250 stores: no false empty and no over-refusal, whether asked
with nothing before it, after a never-loaded view, after deny, or as a process's very first cookie
question. The iOS failure did not appear, so the iOS evidence rule stays iOS-only. Android has no
second whole-store source to compare with. Witnesses must run under allow, because Android's
deny withholds retained cookies; the verifier enforces this.

Android and iOS differ, on one configuration each: Android does not retain deny across a process
restart (96/96), stores cross-site partitioned cookies with no policy call, keeps session cookies
after force-stop (12/12), and loses cookies written just before exit even with deny (24/24).

Open: iOS has not been measured with a cookie-bearing store as a process's first question under
the accepted rule, a gap found reviewing this run. Android WebView updates separately from the OS,
so whether iOS-style per-version support claims fit Android is undecided. Physical devices, other
versions, reboot, service workers, redirects and real Portal teardown remain. T28 stays incomplete
at 6/44. SPEC, protocol and production packages are unchanged.

iOS cleanup: the dedicated simulator is shut down and all 13 simulators are off; it and its data
were not deleted. The Claude desktop app's simulator panel rebooted it after a plain shutdown, so
use the iOS simulator tool's detach action first, then shut down, and recheck the state.

Android cleanup: probe app stopped, adb reverse removed, dedicated emulator stopped, fixture closed,
adb device list matches baseline. Retained: 15 reports, 788 receipt rows, 1817 verifier checks, 45
host tests, lint 0 errors / 16 warnings. One earlier clean cycle stays in ignored local results.

## 2026-11-03 checkpoint — accepted iOS rule measured on cookie-free stores

The maintainer answered "네, 진행하자" to running the cookie-free test named as next evidence
below. New isolated experiments/native-cookie-empty-store-probe. Read docs/native-cookie-empty-store-verification.md and Korean
lesson 40. Nothing is committed or pushed; publication was not requested.

| Stores, written in one process and checked in a new one | Count | Verdict |
| --- | --- | --- |
| Cookie-free, including local data only; cookie gone or never stored | 104 | Admitted, no server witness |
| First-party cookie and partitioned-only cookie | 64 | Refused, server witness |

No false admit and no over-refusal in 168 stores, with both source orders. The two sources
never disagreed, so that safeguard is unexercised; do not claim it catches anything. The
original false empty still reproduces on the same store before the policy (8/8).

Side findings, causes unknown: a cross-site partitioned cookie is stored after explicit
setCookiePolicy(.allow) but not with no policy call, so the earlier partition table describes
explicitly allowed stores. A never-denied cookie written just before exit can be listed and
then not survive, while a following deny call kept it.

The verifier rejected the first collection because partitioned controls held no cookie. It
stays in ignored local results. Outcome criteria did not change.

Next evidence: Android hasCookies in a new process is the nearest gap and needs no new
hardware. Physical iPhone, other iOS versions and reboot remain. T28 stays incomplete at 6/44.
SPEC, protocol and production packages are unchanged.

The dedicated simulator was found booted with the Claude desktop app's simulator panel
attached and nothing else running on it. It was used and left booted as found; 13 baseline
states match, fixture closed, no crash reports. Retained: four reports, 472 receipt rows, 990
verifier checks, 42 host tests.

## 2026-11-03 checkpoint — iOS partition/writer evidence and new-process false empty

The maintainer asked to clean up the handoff and collect the iOS cookie evidence
("정리하면 좋은것은 정리하자. 그리고 ios 쿠키 증거 수집을 하자"). HANDOFF's older
checkpoints moved verbatim to docs/handoff-archive.md, with a byte-equality check and four
stale pointers updated. The stale type-it-yourself memory was replaced. Nothing is
committed or pushed; publication was not requested.

New isolated experiments/native-cookie-partition-probe (iOS only). Read
docs/native-cookie-partition-writer-verification.md and Korean lesson 39. This supersedes the "next evidence" items
in the two checkpoints below for iOS.

| Question | Measured on iOS 26.4.1 simulator |
| --- | --- |
| New-process first enumeration | **False empty** in 38/38 stores with no prior step; a repeated enumeration stays empty; complete at the 0.5 s sample |
| After awaited set/get policy, fetchDataRecords or a load | Correct in 54/54 |
| Partitioned cookies | Separated by top site, listed in inventory, no partition field; script writes in cross-site frames store nothing |
| In-flight Set-Cookie | Lands after an empty check without policy; nothing lands after awaited deny or teardown |
| Native setCookie under deny | Stored and sent, so the policy does not exclude native writers |
| Second store handle | Same object; shares policy and cookies, so owner exclusion is SDK discipline |

Accepted later the same day: the maintainer answered "그럼 지금 채택해서 추가 해둬야 겠다"
after a before/after explanation. The three-part iOS evidence rule is now a design direction
in ADR 0027 and docs/native-cookie-store-admission.md §3: enumeration counts only after
awaited policy completion, fetchDataRecords and getAllCookies must both report none, and
support is per measured iOS version. Do not ask for this approval again. It is not a SPEC
amendment or implementation. The ordering is undocumented and the cause is unknown, so do
not call it a fix. Unknown still refuses admission.

Next evidence: run the rule on cookie-free stores first. Neither API's "none" answer has been
measured under it, and a disagreement would refuse healthy stores. Android's hasCookies has
the same unmeasured new-process question.

Still unmeasured: physical device, other iOS versions, empty and never-denied stores under
the rule, reboot, service workers, redirects, real Portal teardown. T28 stays
incomplete at 6/44 native tasks. SPEC, protocol and production packages are unchanged.

Retained: seven reports, 497 receipt rows, 524 verifier checks, 64 host tests. Three earlier
collections stay in ignored local-results/preliminary; the report says why they are not
evidence. Only the dedicated simulator ran: shut down, 13 baseline states match, fixture
closed, no crash reports, no intentional crash or first-call enumeration. Note that killing
a backgrounded fixture needs the Python pid; pkill on the pattern left it running once.

## 2026-11-03 checkpoint — cookie research and admission baseline Git publication

The maintainer requested a progress summary and commit/push checkpoint before
continuing later. The working branch is master; at publication start HEAD,
origin/master and live remote master were all 921d42c. The publication groups are:

- 260f84e — paired cookie-suppression source/tests and retained observations.
- 2ba27a6 — native inventory/admission controllers, callback tests and evidence.
- 7223741 — accepted admission baseline, remaining contract proposals and reports.
- This final progress/study commit — HANDOFF plus Korean lessons 37/38 and index.

Current progress and restart point:

| Area | State |
| --- | --- |
| Browser v0.1 / T01–T21 | Complete |
| Native T22–T27 | Complete; 6 of 44 follow-up tasks |
| Cookie suppression | 200 samples / 400 HTTPS receipts; iOS existing cookies remain readable/sent after disallow; empty-store controls pass |
| Admission baseline | Accepted direction: refuse present/unknown cookies, retire same-app shared Portals, preserve data, no automatic deletion/import |
| Bounded admission evidence | 48 samples / 76 HTTPS receipts, 644 checks, nine distinct controlled native callback scenarios |
| Next evidence | iOS partitioned backend coverage and real writer/owner exclusion; continue from docs/native-cookie-admission-verification.md |
| Still gated | Full C01–C12, remaining ADR 0026/0027, T29/T31, recovery/durability, final SPEC amendments and production SDK integration |

This publication does not mark T28 complete or accept the rest of ADR 0027.
It does not release a package/tag, change protocol 0.1 or resume device work.
The earlier iOS suppression failure remains explicit. Session-owned devices and
servers were stopped after the experiment; routine publication validation uses
retained reports and host tests only. Intentional crash controls remain stopped.

Fresh publication checks pass: pnpm run check (1134 TS tests/40 files, nine Python
tests, both typechecks, Biome 302 files and both browser builds), the suppression
suite's 21 tests and the admission suite's 14 tests. Retained verifiers validate
source/artifact integrity: 3060 suppression checks with the same 112 expected iOS
contract violations, and 644 admission checks. The known Vite warning remains.

All 675 local study references across 39 pages resolve; prior scripts/ids, all 44
task ids and instruction symlinks are preserved. Publication candidates exclude
build outputs, private keys, local user paths, owned/protected device ids, local
logs and machine settings. SPEC, production packages and dependencies are unchanged.
After committing this record, push the four-commit series and confirm live remote
master equals HEAD with a clean working tree; then stop this publication-only task.

## 2026-11-03 checkpoint — bounded native admission verification complete

The maintainer requested the next verification step after baseline acceptance.
Bounded follow-up is isolated in experiments/native-cookie-admission-probe:
native whole-store presence for empty/ordinary/HttpOnly/off-path/unrelated-host/
Partitioned-header cases, same-partition reopening/data preservation, and nine
controlled native callback traces for concurrency/cancellation/retry/retirement.
Four final runs retain 48 inventory/admission samples, 76 HTTPS receipts and
36 native callback traces (nine distinct scenarios). Empty-store candidates load;
observed cookie-bearing cases refuse with zero candidate-resource deliveries.
Cookies, localStorage/IndexedDB and exact partition identities survive refusal
and within-process reopening; the separate public host cookie/policy survives.
Java/Swift callbacks test queuing, unknown/present refusal, B independence,
cancellation, duplicate completion, retry, owner replacement, cleanup failure
and reentrancy. They are controlled injections, not exhaustive OS/network races.

Tests preceded helpers; host suite now passes 14 tests. Four reports pass 644
checks plus complete source/installed-artifact integrity. Android builds/lints
with zero errors and 31 recorded warnings; iOS build/signature checks pass.
Observed versions remain API 37 / WebView 145.0.7632.218 / AndroidX 1.14.0 and
iOS 26.4.1 / Xcode 26.4.1 / SDK 26.4. Android exposes the candidate cookie's
partitioned attribute; iOS exposes the cookie but no partition attribute. Do
not claim full iOS partitioned storage/inventory coverage. Unknown coverage
still prohibits production admission under the accepted policy.

This continues the requested cookie verification, not a production native SDK or
an implementation of the remaining wire/lifecycle contracts. Native callback
injection is distinct from a measured WebView/network race; a server Partitioned
attribute alone is not proof of partitioned storage support. Preserve those limits.
Historical suppression-probe hashes are pinned locally before work. Only the
prior session-owned devices were resumed, and both are stopped again with all
13 baseline simulator states restored. Owned reverse/HTTPS fixture are closed;
global ADB and unrelated AVDs are preserved. No cookie deletion/import, data wipe,
cold store enumeration or intentional crash ran. Local test trust is scoped to
the probe APK and owned simulator; no host-machine trust/TLS bypass was used.

Read docs/native-cookie-admission-verification.md and new Korean lesson 38.
The next evidence gaps are iOS partitioned backend coverage and actual writer/
owner exclusion; remaining C01–C12/T29/T31/T38/T39 gates still apply. T28 remains
incomplete at 6/44 native tasks. SPEC, protocol, runtime packages and historical
measurements are unchanged. No commit/push or package/tag publication requested.
Final pnpm run check passes with Node 22.19.0 / pnpm 11.1.3: 1134 TS tests/40
files, nine existing Python tests, both typechecks, Biome 302 files and both builds;
the known Vite warning remains. New host/native-language tests separately pass
14 cases. All four final reports pass 644 checks and native source/artifact
integrity; 24 historical suppression files remain byte-for-byte unchanged.
All 675 local links across 39 study pages resolve; prior scripts/ids, 44 task ids
and instruction symlinks are preserved. Four new JSON reports exclude private
paths, keys and device ids. Browser-reviewed lesson 38's cookie comparison and
callback explanation; temporary tab/server closed. Final git diff --check passes.

## 2026-11-03 checkpoint — admission baseline accepted as the design direction

The maintainer explicitly answered "그렇게 하자" to the concrete baseline approval
question. Record acceptance on both OSes: browser cookies present or an unverified
absence check block new admission and retire existing Portals sharing that app's
partition; preserve data and exclude automatic cookie deletion/import. Other apps
and the host remain independent. Do not ask for this same baseline approval again.

ADR 0027 now separates an accepted admission section from its remaining proposed
HTTP/cookie contract. The admission document, linked contracts/evidence plan/report,
roadmap and Korean guide distinguish direction acceptance from implementation.
Cookie-only host recovery, migration/durability, final normative amendments and
production implementation remain separately gated. T28 is not complete; 6/44 native
tasks remain complete and the retained iOS cookie failure is unchanged.

This turn records the decision only. No SPEC, protocol, runtime/native code,
measurements, device state or stored data changed. No new device/crash execution,
commit/push or package/tag publication is requested.

pnpm run check passes: 1134 TS tests/40 files, nine Python tests, both typechecks,
Biome 294 files and both builds; the known Vite warning remains. All 662 study
links and 65 reviewed Markdown targets resolve; previous scripts/ids, 44 task ids
and instruction symlinks are preserved. Status review confirms only the baseline
is accepted and remaining recovery/contracts stay gated. git diff --check passes.

## 2026-11-03 checkpoint — admission and data-preserving recovery policy reviewed

The maintainer requested progressing the next review proposal. Added
docs/native-cookie-store-admission.md with a concrete common admission baseline:
only the WebView engine cookie store must be empty, not localStorage/IndexedDB,
storage.* or the separate native HTTP jar. Cookie presence or an unknown result
refuses admission on both OSes, preserving all data and stable registrations.
Serialize the complete native inventory/policy check with app ownership, reject
stale callbacks, and retire the affected app's Portals on a failed shared gate
while preserving B/host. Existing grants and accepted remote effects remain separate.

Recommended initial scope has no automatic deletion or browser-to-native cookie
import. A separately approved host-only cookie recovery is described for review:
exclude writers, retain recovery intent before deletion, delete only this owned
partition's engine cookies, recheck emptiness and keep interrupted/partial recovery
blocked. It is not a guest capability, resetSession operation, full website reset,
implemented migration or T48 durability guarantee. API inventory coverage,
partitioned-cookie handling and races need paired tests before support claims.

Reviewed primary API docs and WebKit's fixed partitioned-cookie deletion issue;
do not infer the measured iOS version is affected or fixed. This concerns SPEC §8
stability and §9 authority/credentials/lifetime. The subpolicy remains PROPOSED
pending explicit maintainer approval, independently of the remaining ADR 0026/0027
and T28 gates. No normative amendment or production implementation is requested
or performed in this review. T28 stays incomplete at 6/44 native tasks.

Linked the proposal from ADR 0027, origin/cookie contracts, the evidence plan/report
and native roadmap. Expanded Korean lesson 37 and the current guide, preserving
prior lessons. No native source/results, device state or data were changed; the
earlier iOS contract failure remains RED. No new device/crash experiment,
commit/push or package/tag publication was requested.

Final pnpm run check passes with Node 22.19.0 / pnpm 11.1.3: 1134 TS tests/40
files, nine Python tests, both typechecks, Biome 294 files and both builds; the
known Vite warning remains. Retained native evidence still validates its 3060
checks/source/artifact/bindings and records the same 112 iOS contract violations.
All 662 local references across 38 study pages and 65 reviewed Markdown targets
resolve; prior scripts/ids, all 44 task ids and instruction symlinks are preserved.
Browser-reviewed the data-preservation table, admission flow and recovery table;
the temporary tab/server are closed. Fixed the flow's semantic HTML lint issue;
final git diff --check passes. SPEC, runtime packages, native probes and dependencies
remain unchanged. This validation does not implement or prove the proposed gate.

## 2026-11-03 checkpoint — bounded cookie suppression measured; retained iOS cookies block the contract

The maintainer explicitly answered "새 쿠키 검사만 재개" after reviewing the
C09/C10 plan. Completed only that bounded experiment under
experiments/native-cookie-suppression-probe. Four final runs retain 200 native/
document samples and 400 controlled HTTPS receipt rows. Both Android and iOS
leave H/U controls and the other app working when only A is disabled.

Android API 37 / WebView 145.0.7632.218 passes the bounded suppression cases.
iOS 26.4.1 disallow blocks new writes but retains existing HTTPS cookie reads
through ordinary/prototype/frame access and sends the cookies to the server.
Each iOS run has eight such samples and 56 failed conditions. Do not relabel
this as success: 765 checks per report plus source/artifact/native-binding checks
validate evidence; the strict iOS contract remains RED. Fresh A/B partitions
disabled before first load pass on both. Seeded stores were not deleted/migrated.

Read docs/native-cookie-suppression-verification.md for evidence, exact support
limits and the proposed admission rule: use owned empty browser stores, install
policy before guest execution, and refuse a cookie-bearing retained store pending
an explicit migration decision. This is not approved/implemented. No SDK broker,
SPEC, protocol, instruction invariant or old experiment changed. Full C09 network
coverage, migration admission, C01–C08/C11/C12 and final T28 approval remain open;
native task completion stays 6/44. This concerns SPEC §9.

Actual tools differ from prior probes: Xcode 26.4.1 / SDK 26.4 / iOS 26.4.1;
JBR 21.0.10; retained Gradle 9.6.1 / AGP 9.3.1 / AndroidX 1.14.0. Both native
builds/signature checks pass. Android lint has zero errors and 29 recorded fixture/
toolchain warnings. The new test suite has 21 passing tests, including evidence
mutations and regressions for partial report writes and stale fixture case lists.
Preliminary/incomplete runs stay ignored locally; final reports use distinct tags.

Created only a dedicated simulator and AVD from installed runtimes/images. The
local HTTPS CA is trusted only by the test APK and that dedicated simulator;
no host-machine trust/TLS bypass or real credentials were used. Both probe apps,
owned devices, owned adb reverse mapping and HTTPS fixture are stopped/closed.
All 12 pre-existing simulator states and existing AVDs are preserved. Global ADB
was retained because its pre-task ownership was not established. Device configs,
private keys, raw diagnostics and ownership records remain ignored locally.
No intentional crash or store-enumeration control ran; do not resume them.

Updated the contract/ADR/roadmap, evidence plan and Korean lesson 37/current guide.
Final pnpm run check passes with Node 22.19.0 / pnpm 11.1.3: 1134 TS tests/40 files,
nine existing Python tests, both typechecks, Biome 294 files and both browser builds;
the existing Vite warning remains. The new probe suite separately passes 21 tests.
All four retained reports pass source/artifact/binding validation with 3060 total
behavior checks while retaining 112 expected iOS contract violations. All 659 local
references across 38 study pages resolve; prior scripts/ids, 44 task ids and
instruction symlinks remain intact. Four retained JSON files exclude local user
paths, private keys and owned/protected device ids. Browser-reviewed the final
results table; temporary documentation tab/server are closed. Historical native
sources, production packages, SPEC and dependencies remain unchanged. Final
git diff --check passes. No commit/push or release requested.

## 2026-11-03 checkpoint — cookie/HTTP review and paired evidence procedures

Subsequent explicit answer: "새 쿠키 검사만 재개" authorizes the bounded C09/C10
Android/iOS device experiment described in the evidence plan. Work is starting in
experiments/native-cookie-suppression-probe; historical probes remain unchanged.
Inspect actual current device/tool state, use dedicated owned fixtures, and keep
the intentional crash controls stopped. The review-only notes below describe the
completed earlier part of this continuation, not a renewed device restriction.

The maintainer requested proceeding with the next task after the status review.
Started from clean master 921d42c, equal to the live remote. Reviewed SPEC,
ADR 0027 and the proposed contract; added
docs/native-cookie-http-conformance-plan.md with C01–C12 procedures, expected
observations, independent HTTPS-server evidence and explicit pending decisions.
Current API references still require measured policy-locality proof; API existence
does not establish host/control isolation. The review concerns SPEC §9.

The first bounded future device experiment is C09/C10 cookie-suppression feasibility
using A1/A2, B and owned public host/control fixtures. C08 separately covers reset
before headers, after header commit with a held body, and after Promise settlement.
Preserve first settlement and test actual native writes. Exact cookie profile,
public schemas, error projections, durability and resource gates remain open.
All new C01–C12 observations are pending; T28 stays incomplete at 6/44 native
tasks. Experimental feasibility and later production integration are distinct;
no acceptance criterion or T29/T31 dependency was silently waived.

Updated the contract/ADR/roadmap links and expanded study lesson 37 plus the guide's
current section. Earlier lessons and native evidence remain intact. SPEC,
CLAUDE.md, production packages, dependencies and protocol 0.1 are unchanged.
No simulator, emulator, native app or crash control ran. The prior explicit
device/crash stop remains; the bounded execution plan is ready for an explicit
device-work resume, without rerunning intentional crash controls. No commit/push
or package/tag publication is requested for this continuation.

Validation passes with Node 22.19.0 / pnpm 11.1.3: pnpm run check reports 1134
TypeScript tests / 40 files, nine Python tests, both typechecks, Biome 289 files
and both browser builds. The previously recorded Vite warning remains. All 656
local references across 38 study pages resolve; prior ids/scripts, all 44 task
ids and instruction symlinks are preserved. Browser inspection confirms the new
control table and reset timing explanation render and the section links work;
the temporary tab/server are closed. Final diff review and git diff --check pass.
These are documentation/repository checks, not new native cookie evidence.

## 2026-11-03 checkpoint — publication verified and development environment cleaned

The maintainer requested commit/push and development-environment cleanup. The
four T28 commits through 05c6974 were already pushed; HEAD, origin/master and the
live remote master matched, with a clean working tree, before this cleanup note.
The earlier source/contract/study publication is preserved without reaccepting
ADR 0026/0027 or marking T28 complete.

Checked repository-owned process/listener state and device ownership. No Vite,
Python preview/fixture server, Gradle daemon, native probe or probe runner remained.
The dedicated iOS simulator is Shutdown; no simulator is Booted and no Android
device was attached. No simulator, emulator or native app was launched for cleanup.
The task-started ADB server had no devices or connected clients; stopped it and
verified port 5037 closed without invoking adb again. Computer-use temporary tabs
were already absent; reset this task's computer-use session and verified its two
helper processes exited. Existing user apps/tabs and unrelated services were kept.

No build cache, dependency, raw crash file, owned device configuration or retained
evidence was deleted. No global setting or system crash reporter was changed.
Native crash experiments remain stopped and must not be resumed automatically.
This note is the only repository change for cleanup. Runtime/source validation
from the preceding publication remains applicable; git diff --check passes.
Push this cleanup record and verify remote equality/clean tree as the final step.
Then stop; next work remains review of the proposed common cookie/HTTP contract
and C01–C12 evidence gates, subject to the existing scope and device restrictions.

## 2026-11-03 checkpoint — T28 research and cookie-design Git publication

The maintainer requested committing and pushing the current work before
continuing later. Retained Android source/evidence and shared criteria/vectors
are committed as e40b95c; iOS source/evidence is 44b5550. Origin and async-cookie
contract proposals/reports are committed as b7c25fc. This following progress/study
checkpoint records the publication grouping and the preserved pending decisions.
Verify live origin/master equals HEAD and the working tree is clean after push.

Publication does not accept ADR 0026/0027 or complete T28. The maintainer requires
matching Android/iOS cookie behavior and prefers a common async SDK, with developer
compatibility questions retained. Resume at final cookie/HTTP contract review and
C01–C12 planning/evidence; T29–T31 and implementation gates remain. No protocol,
SPEC, instruction invariant or production runtime changed. No further native
implementation, package/tag release or new task is requested in this checkpoint.

Fresh publication validation passes pnpm run check with Node 22.19.0 / pnpm 11.1.3:
1134 TypeScript tests in 40 files, nine Python tests, both typechecks, Biome 289
files and both browser builds; the known Vite warning remains. Android retained
verification passes four runs/44 samples and seven mutation tests. iOS retained
verification passes 1344 assertions/52 samples/92 identity rows/six startup controls
and six verifier tests. These commands read existing evidence and never boot a
device or rerun a crash control. Existing stopped-device/crash restrictions remain.

All 652 local references across 38 study pages resolve, and prior scripts, unique
ids, all 44 task ids and instruction symlinks are preserved. Sixteen retained JSON
files parse and exclude local paths/owned or protected device ids. Publication
excludes ignored builds, raw crash files, ownership records, local logs and
machine settings. Final git diff --check passes. Finish the requested Git push
and remote/clean-tree verification, then stop this publication-only task.

## 2026-11-03 checkpoint — common cookie/HTTP behavior required; design proposed

The maintainer explicitly requested designing cookie support with matching
Android/iOS behavior. The previous raw iOS-cookie limitation is evidence, not an
acceptable final product difference. Do not ask again whether parity is required.
After comparing an async SDK with transparent document.cookie/fetch support, the
maintainer prefers option 1 and asked about developer friction and async validity.
Explained that centralized request adapters can reduce migration where supported;
automatic native session handling avoids manual login-cookie reads; arbitrary
browser libraries do not become compatible automatically.

Proposed ADR 0027 and docs/native-cookie-http-contract.md now define one native
jar per app, automatic HTTP Cookie/Set-Cookie flow, protected HttpOnly handling,
scoped/approved HTTPS services, deterministic include/omit, returned 3xx without
following, explicit native first-party service context (not browser CORS/SameSite
CSRF behavior), serialized response-header commits and app-wide session reset
that fences actual stale writes. Browser cookies must be equally unavailable;
per-profile/store suppression and managed network paths require new proof.
A JS cookie wrapper is diagnostic only; allowed executable resources join app
trust. Protected-cookie promises exclude server-controlled body reflection.

All details are PROPOSED. User preference for option 1 is not final approval of
the native HTTP context, API schemas, resource limits or compatibility costs.
No new capabilities/manifest scopes, runtime, SPEC/protocol changes or native
measurements are implemented. T28 has a cookie-parity substep under the same id;
T29/T31/T35 and native integration/durability/resource gates are updated. The
current Host maps provider throws to fixed -32603; proposed -32007 native-error
outcomes need explicit later dispatch/provider-result work, not throwing today.

Independent read-only review corrected HttpOnly/body-reflection wording, executable
resource trust, target-free reset authorization, mandatory eligible 3xx cookie
commit and the received-response-header queue order. Original T23–T28 source and
measurements are preserved; they do not test this new broker or cookie policy.
Study lesson 37 explains API migration, async use, automatic login, trust and
limits; index, roadmap and old T28 proposal link to it. No device, native app or
crash control was launched. Do not resume stopped crash controls. All work remains
local/uncommitted; no commit/push or publication requested.

Final design validation: Node 22.19.0 / pnpm 11.1.3 pnpm run check passes 1134 TS
in 40 files, nine Python tests, both typechecks, Biome 289 files and both builds;
the known Vite warning remains. All 652 local references across 38 study pages
resolve; prior scripts, unique ids, all 44 task ids and instruction symlinks are
preserved. Independent final read-only review found no remaining material
contradiction. The new guide's migration table, async login example and ownership
diagram were inspected in the browser; temporary tab/server closed. SPEC,
CLAUDE.md, runtime packages, dependencies and historical native probes remain
unchanged; git diff --check passes. No new cookie conformance or device execution
is implied by these documentation checks.

## 2026-11-03 checkpoint — T28 evidence complete; crash experiments stopped

Supplementary research is complete in experiments/native-origin-contract-probe/.
Android retains four runs/44 raw snapshots, shared 23 identity vectors, JVM
admission tests and seven verifier mutation tests. iOS retains four runs/52
snapshots/92 identity rows, six no-guest startup controls, 37 Swift checks,
1,344 independent raw assertions and six verifier tests. Main and independent
reviewer reran retained-evidence checks successfully. Both native builds and
artifact/source/asset/signature checks pass; Android lint has 28 recorded warnings.

The measured Android .invalid origin/Profile and iOS moonpool/identified-store
models isolate local storage and shared remote first-party cookies, retaining
same-app data across controlled reload/recreation/process restart. Remote tests
load example.com with public sentinel cookies only; they do not establish server
Cookie-header receipt, cross-origin guest fetch, ITP or real host authentication.
Android unusual ids are JVM/URI cases; iOS 15 valid vectors have actual exact
native origins, with 8 invalid registration cases and 3 authorityless diagnostics.
Native production loader/navigation/transport, wire/close and durability gates
remain unchanged. Existing T23–T27 source/evidence is untouched.

The iOS 26.4.1 / Xcode 27 SDK 27 first-WebKit-call store-enumeration path crashes:
cold async two and explicit MainActor callback two controls retain launch-correlated
EXC_BAD_ACCESS/SIGSEGV stacks. Two empty-nonpersistent-WebView initialization
controls succeed with no guest loads. Full runs use that observed working order;
all guests still use assigned persistent stores. Do not claim an Apple-wide
workaround, crash recovery or internal root cause. Preparatory same-artifact
registration precedes final reopening/persistence evidence; no fresh-install
atomicity or power-loss guarantee is asserted.

The maintainer reported repeated OriginContractProbe unexpected-quit dialogs.
Crash reproduction has ended. Verified no probe app or execution-script process
remains; the owned iOS simulator is Shutdown and owned Android serial absent.
All 25 pre-existing simulator states are preserved. Do not rerun intentional
crash controls without an explicit request. Computer use denied access to
com.apple.UserNotificationCenter, so queued system dialogs could not be dismissed;
the user was told they can close remaining alerts. No global crash setting or
system crash-reporting service was changed. Continue only retained verification
and documentation unless new device work is explicitly requested.

Read docs/native-origin-contract-verification.md, updated ADR 0026/contract and
study lesson 36 for results, exact support limits and O01–O06 coverage. Direction/probe
work was authorized; final normative contract review/approval remains before
SPEC/CLAUDE changes or T28 completion (six of 44 native tasks remain complete).
All work is local/uncommitted; no commit/push or package publication was requested.

Final root check passes: 1134 TS tests/40 files, nine Python tests, both typechecks,
Biome 288 files and both browser builds (the known Vite config warning remains).
After result-only JSON formatting, both native evidence verifiers pass with source
fingerprints unchanged. All 10 Python scripts compile. All 636 local references
across 37 study pages resolve; previous scripts, unique ids, all 44 task ids and
instruction symlinks remain intact. Sixteen retained JSON files parse and contain
no local user paths or owned/protected device identifiers. Browser-reviewed the
new results table and status; temporary documentation tab/server closed. Final
git diff --check passes. No device or crash control ran during final validation.

## 2026-11-03 checkpoint — T28 supplementary probes authorized and started

After reviewing the T28 explanation, the maintainer explicitly requested that
T28 proceed. The proposed direction is authorized for bounded O01–O06 native
probes; do not ask for that same authorization again. Final normative contract
approval follows review of the new evidence. SPEC/CLAUDE.md and production
packages remain unchanged during this research.

New work is isolated under experiments/native-origin-contract-probe/ with
platform-owned android/ and ios/ harnesses. Shared identity-vectors.json supplies
23 public normal/boundary/invalid ids; platform tests precede helper code.
Historical T23–T27 source/results and the pre-existing local T28 documentation
are preserved. Read the platform READMEs for build/test/ownership commands.

The current checkout lacks old ignored device/build ownership files. All listed
iOS simulators were Shutdown and adb initially listed no devices. iOS gets a
new dedicated simulator with the installed iOS26.4 runtime; Android records the
explicit shutdown Pixel_7_Pro AVD before any boot. Other devices are protected.
Actual installed tools differ from prior evidence and must be recorded afresh.
Do not reuse historical source/artifact hashes as new measurements.

## 2026-11-02 checkpoint — T28 origin/loader/bootstrap proposal prepared

The maintainer asked to inspect the latest commit and continue. HEAD f585961
records T27 completion, with a clean tree at session start. Resumed T28 as a
concrete proposal in docs/adr/0026-bind-native-origins-loaders-and-bootstrap.md
and docs/native-origin-contract.md; no normative or production code changed.

The recommended draft uses stable per-app .invalid HTTPS origins on Android,
retains iOS moonpool origins with exact native-id admission, and requires
persistent per-app guest website-data stores separate from host authentication.
The store requirement addresses both parent-domain cookies and shared remote API
cookies, which different local origins alone do not isolate. Proposed Android
per-message ingress is WebMessageListener with actual origin/frame/instance checks;
port possession and guest claims cannot grant authority. Loader path confinement,
local misses, navigation, bootstrap ownership, migration and unsupported cases
are specified with O01–O10 acceptance criteria and exact SPEC amendment locations.

ADR 0026 is PROPOSED, not accepted. T28 remains in progress (six of 44 tasks
complete). Select the concrete direction before bounded supplementary namespace,
profile/store and cookie probes. Review those new measurements and obtain explicit
contract approval before marking T28 complete or changing SPEC/CLAUDE.md. The
existing T23/T24 shared-store evidence does not verify these new store APIs.
T29–T31 and production loaders remain gated. T27/ADR 0025 and ADR 0024 are retained.
No device was resumed, no dependency installed, and no commit/push requested.
Study lesson 36, the guide, roadmap and origin discussion reflect proposal status.

Final verification (handoff 2026-11-03): Node 22.19.0 / pnpm 11.1.3 root
pnpm run check passes 1134 TS tests / 40 files, nine Python tests, typechecks,
Biome (267 files) and both builds; the existing Vite config warning remains.
The new diagram's ARIA lint issue was corrected using a semantic section before
this passing run. All 633 local references across 37 study pages resolve; unique
ids, 44 roadmap task ids, prior scripts and instruction symlinks are preserved.
Independent read-only review clarified remote-script/same-origin-frame app trust
and pinned the distinction between cancelled host-handled external links and
terminal containment violations. Browser review confirmed the lesson, diagram
and guide's proposed status. Temporary tab/server closed. SPEC, CLAUDE.md,
runtime packages, dependencies and historical experiment evidence are unchanged;
git diff --check passes. All T28 work is local and uncommitted.

## Older history

Checkpoints through T27 and the v0.1 working notes are preserved verbatim in
[docs/handoff-archive.md](docs/handoff-archive.md). Pointers elsewhere to a
HANDOFF note dated before the T28 work resolve there.

The git remote uses a personal SSH host alias
(`git@github.com-personal:WillowRyu/moonpool.git`), which must exist in
`~/.ssh/config` on a new machine.

## Open decisions (maintainer's call, not made yet)

- **Host-named capabilities — review after T28 (recorded 2026-11-04, not
  approved):** the maintainer wants an option for hosts that cannot add token
  issuing: the host registers narrow methods such as `orders.list`, calls its
  own API with its own credentials and returns only the needed data, as
  `profile.get` already does. Conditions from that discussion: the namespace is
  the scope; no generic call-anything method such as `host.fetch`, which would
  equal sharing the host's login; the host validates params and authorizes each
  call (SPEC §9.6). `HostCapabilities` has fixed slots today, and this is a small
  plugin system, out of scope for v0 in CLAUDE.md, so it needs explicit approval
  and a SPEC §6 change. Do not scaffold it before that review.
- **Delivering a mini-app-scoped token (SPEC §9.4):** the spec requires a
  separate short-lived token where a mini app needs authenticated access, but no
  v0.1 capability delivers one. For a host of service A opening a mini app of
  service B, B issues the token, and A's credentials never go to B; at most a
  one-time proof does, by agreement between the two services.

- **Receiver behavior on id reuse (§4.1):** the spec says senders MUST NOT
  reuse ids (positive, monotonically increasing) but never says what a
  receiver replies when they do. Needs a spec decision (likely `-32600`, but
  do not resolve by editing SPEC.md without approval). Enforcement would be
  host-side per-connection state, not the pure guard.

- **ADR candidate:** Moonpool targets BOTH full-screen mini apps and web
  components embedded inside native screens; the protocol stays
  embedding-agnostic (screen size/placement is a host-UI concern). Arbitrary
  remote URLs are explicitly out: no identity → conflicts with SPEC §8/§9.
- ~~Retry after `-32004`, and a second `portal.initialize`~~ — **resolved
  2026-08-28** in SPEC §5 and the new §5.1 (`225fd21`). Both are allowed.
- **Language question (asked 2026-08-19):** could the kernel be Rust or Go?
  Discussed in session: the client must be JS — it runs inside the mini
  app's web view (Rust→WASM still needs a JS shim for postMessage and the
  bridge is I/O-bound, not compute-bound, so it buys nothing). Rust becomes
  a real option for a SHARED native core after the protocol stabilizes
  (post-v0, per the CLAUDE.md ordering); Go does not fit mobile embedding.
  Possible ADR when native cores start.
