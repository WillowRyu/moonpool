# iOS C10 shared-store retirement probe

A1 and A2 share an identified `WKWebsiteDataStore` and B1 uses a
separate store. The fixture opens actual `WKWebView` instances only after
setting and reading back cookie deny and comparing cookie records with
the cookie list. A test-owned native cookie write to A triggers a recheck
when A3 requests admission.

The probe uses the existing Swift admission gate and the established
never-loaded WebKit initializer before identified-store operations.
The fixture serves local `moonpool://` pages. A host-supplied page reads
the original A IndexedDB marker after retirement.

From this directory, run the tests and build the Simulator app.

```sh
python3 -B -m unittest discover -s . -p 'test_*.py'
node --test test_guest.mjs
python3 -B run_probe.py build
```

Use a fresh tag and the explicitly owned, booted simulator record.
The collector verifies the installed app hash and terminates that
fixture app after collection.

```sh
python3 -B run_probe.py run --run retirement-recheck --owner /path/to/ios-owner.json
```

Use `--scenario unknown` to omit the cookie list during A3's recheck.
The fixture still observes cookie deny and reads the cookie data records.
It makes no test cookie write.

```sh
python3 -B run_probe.py run --run unknown-recheck --owner /path/to/ios-owner.json --scenario unknown
```

Use `--scenario locality` to run the unknown recheck with a live default
host store and a separate identified control store. The runner collects
independent HTTPS receipts for both controls.

```sh
python3 -B run_probe.py run --run locality-recheck --owner /path/to/ios-owner.json --scenario locality
sources=results/ios-host-locality-sources.zip
python3 -B check.py results/ios-host-locality.json --source-archive "$sources"
python3 -B check.py results/ios-host-locality-repeat.json --source-archive "$sources"
```

Use `--scenario invalid-policy` for a failed A3 policy readback supplied
to the gate. The probe records the actual deny and empty inventory
separately. H and U stay live as locality controls.

```sh
python3 -B run_probe.py run --run invalid-policy-recheck --owner /path/to/ios-owner.json --scenario invalid-policy
sources=results/ios-invalid-policy-sources.zip
python3 -B check.py results/ios-invalid-policy.json --source-archive "$sources"
python3 -B check.py results/ios-invalid-policy-repeat.json --source-archive "$sources"
```

## Cookie-source disagreement

Use `--scenario source-disagreement` to supply A3 with disagreeing
cookie sources. The probe retains the actual deny and empty observations
and supplies a positive data-records bit to the gate. The H/U locality
controls use the same HTTPS fixture.

```sh
python3 -B run_probe.py run --run cookie-disagreement --owner /path/to/ios-owner.json --scenario source-disagreement
sources=results/ios-source-disagreement-sources.zip
python3 -B check.py results/ios-source-disagreement.json --source-archive "$sources"
python3 -B check.py results/ios-source-disagreement-repeat.json --source-archive "$sources"
```

## Verify the reviewed reports

The unknown and locality runs require both weak references to clear.
Use the corresponding source archive for the earlier captures.

```sh
sources=results/ios-retirement-dec04-sources.zip
python3 -B check.py results/ios-present-dec04.json --source-archive "$sources" --expect-cleared-weak-references
python3 -B check.py results/ios-unknown-dec04.json --source-archive "$sources"
python3 -B check.py results/ios-unknown-dec04-repeat.json --source-archive "$sources"
sources=results/ios-profile-retirement-review-sources.zip
python3 -B check.py results/ios-profile-retirement-review.json --source-archive "$sources" --expect-cleared-weak-references
python3 -B check.py results/ios-profile-retirement-review-repeat.json --source-archive "$sources" --expect-cleared-weak-references
```

## Replay the original reports

The [original source archive](results/ios-profile-retirement-original-sources.zip)
preserves the source checksums of both original reports.

```sh
sources=results/ios-profile-retirement-original-sources.zip
python3 -B check.py results/ios-profile-retirement.json --source-archive "$sources" --expect-cleared-weak-references
python3 -B check.py results/ios-profile-retirement-repeat.json --source-archive "$sources" --expect-cleared-weak-references
```

[Verification and scope](../../../docs/ios-profile-retirement-verification.md)
