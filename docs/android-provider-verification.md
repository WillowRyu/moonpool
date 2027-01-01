# T42 — Android provider verification

Date: 2026-12-24 (Asia/Seoul)
Status: Part 1 passes in two collections on one emulator configuration: the
manifest check, `profile` and `storage`. Part 2, the native cookie and HTTP
services, has [its own document](android-service-verification.md). It collected these
reports again, now with 360 checks, because they also cover the files that it added.
[ADR 0048](adr/0048-complete-an-android-store-in-a-later-process.md) later changed the first
registration, and the reports were collected again
([evidence](android-first-registration-verification.md)). They
now have the case P12. The numbers below are those of part 1.
Design: [ADR 0045](adr/0045-start-android-providers-from-the-kernels-calls.md) (accepted).
Code and criteria: [native/android](../native/android/README.md#t42-providers).

This is the first time a mini app on Android gets something done by its host. SPEC
§9.2 waited for [T44](android-navigation-verification.md), so until then only the reference app might use the bridge.

## What was built

- The shared host bundle has two new functions. `parseNativeHostConfig` runs the
  kernel's manifest parser over the whole manifest. `createNativeProviders` turns
  the kernel's provider methods into calls that carry only strings.
- `host-adapter.js` sends such a call through the port of the host text, with its
  document and a number of its own, and gives the answer back to the kernel.
- `host-runtime` has the interfaces that a host app implements, `ProfileProvider`
  and `StorageProvider`. `PortalHostRuntime` starts a provider only for the current
  document and binds its answer to that document.
- `guest-bridge` takes the providers in `prepare` and passes the registered app id
  along.
- `bridge-app` has two sample providers, which keep their data in memory, and runs
  the scenarios in real WebViews.

## Configuration

The same as for [T40](android-guest-bridge-verification.md#configuration): the
dedicated `Moonpool_C10_Retirement_API37` AVD, headless with no snapshot saved;
Android 17, API 37, arm64; WebView 145.0.7632.218; JavaScriptEngine 1.1.1.

## What the engine allows

| Question | Answer |
| --- | --- |
| How long can a text be that leaves an isolate? | 20,971,520 characters, for ASCII text. Exactly this length passed, both as a provider call and as host text. |
| What happens to a longer one? | It was not tried. According to the published sources of JavaScriptEngine 1.1.1 and of Chromium's service, the app refuses it with an exception, the exception travels back into the sandbox process, and nothing there catches it. That process runs the isolates of all Portals. |
| How long can a text be that enters an isolate? | The engine has no limit of its own. Answers of 20 MiB arrived. |

## Results

The first collection follows `pm clear` of the bridge app. The repeat collection
keeps its data and runs in a new process. `verify_t42.py` passes 300 checks over
both reports.

| Case | Result |
| --- | --- |
| P01 | The offline build and lint pass with no lint error. Both bundles, both adapters and every fixture are packaged byte for byte. The installed APK is the recorded build. |
| P02 | The three manifests that only the kernel's parser refuses gave `MANIFEST_INVALID` once, on the UI thread and after `prepare` had returned. No record, owner or Profile existed before or afterwards. The Node test refuses every invalid manifest of the shared vectors in the same way. |
| P03 | The mini app's own script read the profile, found no note, stored one, read it back, deleted it and found none again. The providers heard exactly these six calls. |
| P04 | 48 requests in four Portals gave exactly the expected host texts and provider calls, in order. |
| P05 | All eight codes that the kernel produces appeared, and no provider heard of a refused request. |
| P06 | Nine failures of six kinds each gave the fixed `-32603` of their method and one diagnostic. The page saw nothing else of them, and its next call was answered. |
| P07 | Both late answers for a replaced document were dropped, its write stayed, and the next document read it with its own id 1. The second of two calls that the isolate had already made started no provider. A replacement on another thread had to wait for the provider that was starting. Five busy documents left with 250 texts, calls and answers of theirs under way in the first run and 244 in the repeat, all of them accounted for. A provider that finished after its Portal or the whole engine had closed did its work and disturbed nobody. |
| P08 | All 65,536 code units, as a key and as a value, 4 MiB of ASCII, 1,048,576 wide characters and twelve small JSON values came back unchanged, and the provider got their exact text. Texts of exactly 20 MiB passed. With one character more, the write failed and reached no provider, and the read failed. The next call was answered both times. The error for a method name of 20 MiB ended its own Portal, and the other one answered on. |
| P09 | Two Portals of one app shared a value. The other app had its own under the same key, and deleting it changed nothing for the first. A write under way when its Portal closed took effect, and a new Portal of the app read it. |
| P10 | 500 calls reached the provider in order. Answered from the last to the first, each got its own answer. In between, a ping of the same Portal and a read of another one were answered. |
| P11 | The client ended the call after 30 seconds with `-32003`. The late answer was not shown to the page, and its next call was answered. |

T36 and T40 changed with T42 and were collected again with the same results as
before: `verify_t36.py` passes 318 checks and `verify_t40.py` 542. T37 and T41
package the changed host bundle too. Collected again on iOS 26.4.1, they pass
331 and 823 checks. iOS does not use the new functions yet (T43).

## Defects found and fixed

- **One mini app could have ended every Portal.** A stored value that takes more than
  20 MiB on its way out of the isolate would have reached the limit above. The
  adapter now measures each text first. The sources showed this; no test provoked
  it, because the crash control of the maintainer's rules stays off.
- **The tests were weaker than the code.** Planting defects showed what no test
  noticed: a failed write that the page was told had worked, a deletion that did not
  wait for its provider, a host with only a profile that also claimed storage,
  escapes of the wrong length, and a replacement that did not wait for a starting
  provider. The verifier did not look at the threads of half of the scenarios. All
  of this is tested now.
- **One check depended on luck.** Two collections of the same app counted a dropped
  answer once and not at all. A provider answered right after its Portal had closed,
  and the library counts such an answer only until the thread of that Portal has
  stopped. Both numbers were right. The scenario now waits for the thread first.

## Tests of the tests

- 27 changes were planted in the Android adapter and 17 in the shared provider code,
  one at a time. The Node tests notice all but two, and those two change nothing that
  can be observed.
- 16 defects were planted in the Kotlin code, in seven builds that ran on the
  emulator. Each of them fails a check. One of them had shared a build with another
  that hid it, so it got a build of its own.
- 2,410 single changes were made to a report: each value changed once and each
  member removed once, with about 40 samples from every long list. The verifier
  noticed all but 39. They concern the numbers that the library gives its
  runtimes, the number of lint warnings, the hash of the one asset that OkHttp
  packages, and the name of the run, which only the comparison of both runs reads.

The [reviews of part 2](android-service-verification.md#reviews) read this part too and
found nothing in it.

## Not established

- Storage that outlives the process, its quotas and its failures (T48, T49). The
  sample keeps everything in memory.
- Navigation containment and `portal.close`, which still answered `-32001`: [T44](android-navigation-verification.md).
- A provider that blocks. The interface forbids it, and nothing enforces that.
- Limits on the number of messages and on memory, which T54 has added. A value that is within about
  30 characters of the limit can be stored but not read back, because the answer is
  a little longer than the call.
- What the sandbox does with a text over the limit. For a sandbox process that dies see
  [T46](android-process-loss-verification.md).
- Other WebView versions and physical devices.
- iOS, which has [its own evidence](ios-provider-verification.md) (T43).

## Reproduce

From the workspace root, with Node 22.19.0 and pnpm 11.1.3:

```sh
pnpm run test:native-bundle
python3 native/android/build_t40.py
python3 native/android/verify_t42.py
```

`run_t42.py --run first` and `--run repeat` collect new reports. They
need the ownership record described in the
[T36 verification](android-host-runtime-verification.md#reproduce). Verifying the
retained reports needs no device.
