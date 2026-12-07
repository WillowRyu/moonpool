# Android C10 shared-profile retirement probe

This fixture uses the existing research admission gate with real Android
WebViews. A1 and A2 use the same named profile and origin. B1 uses its own
profile. After a native write to A's test cookie jar, A3 requests admission
through the gate and the owner rechecks A. The probe records handle
invalidation, detachment and destruction of A1/A2, refusal of A3 and a
later A4, and a second observation of B1's original document.

The fixture serves local content under synthetic HTTPS origins. An
inspection view reads the existing A marker after retirement using
host-supplied HTML. The app writes no real cookie values.

From this directory, run the host tests and build the APK.

```sh
python3 -B -m unittest discover -s . -p 'test_*.py'
python3 -B run_probe.py build
```

Collect on the specific, owned emulator with a fresh tag. The collector
checks the AVD name and installed artifact hash, then stops the fixture
app after the run.

```sh
python3 -B run_probe.py run --run retirement-recheck --owner /path/to/android-owner.json
```

Use `--scenario unknown` to omit the native presence answer during A3's
recheck. The fixture leaves the verified deny readback available and
makes no test cookie write. A3 must still retire A1/A2 and refuse new
loads, and B1 must continue in its original document.

```sh
python3 -B run_probe.py run --run unknown-recheck --owner /path/to/android-owner.json --scenario unknown
```

Use `--scenario locality` to keep H's default profile and U's named
profile live across A's unknown recheck. The runner serves a local HTTPS
page and collects its receipts during the run.

```sh
python3 -B run_probe.py run --run locality-recheck --owner /path/to/android-owner.json --scenario locality
sources=results/android-host-locality-sources.zip
python3 -B check.py results/android-host-locality.json --source-archive "$sources"
python3 -B check.py results/android-host-locality-repeat.json --source-archive "$sources"
```

Use `--scenario invalid-policy` for a failed A3 policy readback supplied
to the gate. The probe records the actual deny and empty inventory
separately. H and U stay live as locality controls.

```sh
python3 -B run_probe.py run --run invalid-policy-recheck --owner /path/to/android-owner.json --scenario invalid-policy
sources=results/android-invalid-policy-sources.zip
python3 -B check.py results/android-invalid-policy.json --source-archive "$sources"
python3 -B check.py results/android-invalid-policy-repeat.json --source-archive "$sources"
```

The earlier present and unknown runs replay against the corresponding
source archives.

```sh
sources=results/android-retirement-dec04-sources.zip
python3 -B check.py results/android-present-dec04.json --source-archive "$sources"
python3 -B check.py results/android-unknown-dec04.json --source-archive "$sources"
python3 -B check.py results/android-unknown-dec04-repeat.json --source-archive "$sources"
sources=results/android-profile-retirement-present-sources.zip
python3 -B check.py results/android-profile-retirement.json --source-archive "$sources"
python3 -B check.py results/android-profile-retirement-repeat.json --source-archive "$sources"
```

[Verification and scope](../../../docs/android-profile-retirement-verification.md)
