# 34. Settle native pending calls at lifetime boundaries

Date: 2026-12-07
Status: Accepted by the maintainer. SPEC §4.9 and §6.5 record the T31 contract.

## Context

SPEC §4.6 already defines terminal local client close. SPEC §5.2 prevents a
retired native document from receiving new RPC traffic, and SPEC §6.5 defines
the separate app-owned session reset. A native adapter can observe some
terminal transitions while a guest is still alive. Other transitions destroy
the guest realm or leave delivery unverifiable.

## `0.2` closure behavior

Use the existing client close path when a trusted native adapter verifies a
terminal loss through a local control bound to the exact surviving client.
Keep the three-method Transport and the existing public RPC methods. The
terminal indication belongs to the old adapter and document generation, even
when it releases that generation's local transport resources. It is a
teardown-only local control and carries no RPC authority. The `-32008`
settlement is local to that Client.

| Condition | Pending calls and ownership |
| --- | --- |
| Live client closes locally or observes trusted terminal loss for its exact endpoint | Invoke its existing close path. Pending calls reject with `-32008`, timers clear, and later calls reject locally. |
| Realm survives without a verified local terminal indication | Apply the existing `-32003` timeout when the realm can run its timer. |
| Renderer or realm is gone | Retire affected host bindings and clean up native resources. Guest promise settlement is unavailable. |
| Replacement or restoration establishes a fresh document generation | Retire the old binding and keep its pending calls with the old client. A restored realm must close its old facade before enabling a fresh client. A local close control goes only to the verified retiring realm. |
| Pause or resume with a live continuing document | Preserve the active binding and its pending calls. |

Invalidate affected generations and any terminal Portal before cleanup. Remove
their listeners, tasks, views and owner references without letting one cleanup
failure block the remaining steps. Bound local controls cannot reactivate a
generation or close its successor's transport. A terminally retired Portal
requires explicit host recreation. An affected Process may own several
Portals; retain unrelated owners and all app-scoped data under their existing
authority.

## Dismissal, eviction and app sessions

Keep the `portal.close` submission-before-dismissal contract in SPEC §6.2.
When the adapter has an ordered path to the same surviving client, deliver a
successful acceptance ahead of the local terminal control. Receipt is
conditional on that path surviving. First settlement wins, and host teardown
does not wait for a client acknowledgement. For planned eviction, submit
`portal.lifecycle` `paused` through a verified initialized binding before
retirement where available. An abrupt loss has no final notification guarantee.
Eviction timing and resource limits remain T53 work.

`http.resetSession` advances its app session generation before clearing the
native jar. Complete `{}` only after the clear and fence are in effect.
Recheck that fence before cookie writes and service result submission. For old
work whose outcome has not been submitted on a still-current reply binding,
submit `-32007` with `{ "reason": "sessionReset" }`. A result submitted
before the fence is not recalled or replaced. Generation retirement drops
undeliverable work. A failed clear leaves the app's native
session unavailable, including for new cookie or HTTP operations. Trusted
recovery belongs to T48. Native session reset preserves WebView and provider
storage, and closing a Portal preserves the app's native session. Already
accepted provider or server effects are not reversed.

## Evidence and implementation gates

Client close, timeout, notification and dismissal tests cover shared
settlement behavior. The paired 72-case C11 reset-failure reports and
owner-restart archives validate the broker fence and app ownership in the
isolated fixture. T33 checks first settlement across reply, timeout and local
close. T40/T41 and T46/T47 must prove the local terminal signal is confined to
the original live endpoint and renderer loss retires exactly the affected
owners. T42/T43 repeat the session tests through the real bridge.
[ADR 0018](0018-define-terminal-client-closure-and-local-send-failures.md),
[ADR 0019](0019-acknowledge-portal-dismissal-before-ui-teardown.md),
[ADR 0033](0033-bind-native-frames-to-negotiated-document-generations.md),
[SPEC §4.9](../../SPEC.md#49-native-pending-calls-and-terminal-loss),
[C11 retained evidence](../native-cookie-c04-broker-verification.md#c11-reset-failure-closes-the-affected-broker-session)
