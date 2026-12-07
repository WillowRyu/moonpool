# 31. Measure managed store reopening in separate fixture processes

2026-12-07. Applied to the isolated served-child experiment.

## Context

A fresh store cannot establish whether admission survives an app restart.
A persisted worker-prevention record covers a particular loader, origin,
partition, policy and runtime. Cookie evidence must be obtained in the
current process. WebKit's data-record listing can omit custom-scheme
storage even when a document can read it.
[Store admission](../native-cookie-store-admission.md),
[Android worker prevention](0030-measure-worker-prevention-on-owned-android-profiles.md),
[iOS storage observations](../ios-origin-probe-verification.md)

## Decision

Provision the fixture under exclusive ownership. Write the record only
after checking both served documents, the platform-specific worker
observations, empty cookie inventory and a committed IndexedDB marker.
Use separate app processes for provisioning, a policy mismatch, an
injected missing cookie observation and matching readmission. The cold
process only reads the marker. Verify each negative control before
starting the next process.

On Android, resolve the pre-existing managed profile by its dedicated
name. On iOS, initialize WebKit with a never-loaded nonpersistent view
and confirm the registered UUID in the platform's store list before
opening it. Record the IndexedDB listing as a diagnostic. Use the
random marker's readback in the admitted child to establish persistence.
[Verified WebKit startup order](../native-origin-contract-verification.md#ios-startup-ordering-finding)

## Consequences

A different policy and incomplete current cookie evidence can be refused
independently without deleting any data. This experiment covers stores
created and continuously controlled by the fixture. Production writer
exclusion, adoption of other stores and contract approval remain open.
The observations concern SPEC §8 and §9.4.

### Cookie-present control

Extend the four-process sequence with a native writer and a separate
cold admission attempt. The writer independently checks its original
record and empty inventory under deny, writes one persistent public
HttpOnly cookie and verifies the exact value. The cold gate classifies
fresh whole-store cookie evidence. After refusal, a host-only view
bound to the original store loads a fixed read-only document with a
fresh nonce. The host reads the cookie on both sides of the marker
read and compares the saved record again.

For this iOS fixture retain a view bound to the selected store while
holding the writer open for 45 seconds and rereading the cookie. Earlier
writer callbacks and native readbacks succeeded even when the following
process reported an empty inventory. Only a positive inventory in the
new process counts toward the cookie-present experiment. This timing
choice applies to fixture preparation. Its effect on real application
shutdowns and other configurations remains unmeasured.
[Early preparation observations](../../experiments/native-cookie-paths-probe/follow-up/results/ios-cookie-preparation-diagnostics.json)
