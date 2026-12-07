# 26. Bind native origins, loaders and bootstrap to trusted app registrations

Date: 2026-11-02
Status: Platform origin mapping, guest WebView store binding, iOS store
startup, native sender verification, local package loading, native navigation
and the C09 frame and worker policy accepted on 2026-12-07. The maintainer
also approved native bootstrap ownership in SPEC §9.1. Remaining resource
coverage is tracked in T38/T39 and document binding remains T30 work.

Supplementary measurements and support limits are recorded in the
[T28 verification report](../native-origin-contract-verification.md).

The maintainer subsequently required matching cookie behavior on Android/iOS.
The origin/store measurements inform the approved common async interface in
[ADR 0027](0027-unify-cookie-sessions-through-async-native-http.md). T28 still
requires the remaining native host decisions.


## Context

The original SPEC §8 required moonpool://<mini-app-id>/ on both native platforms. T23 measures
collapsed Android custom origins and shared A/B DOM/storage; T24 measures distinct
iOS custom origins but unavailable custom-scheme cookies. T25 shows that an
authenticated port handoff does not authenticate subsequent port senders. T27
already selects private native host runtimes; that decision is retained.

Distinct local origins alone also leave cookie domains and the integrating app's
default WebView cookie jar unresolved. The proposal therefore separates physical
origins, guest website-data stores and native bridge authority. The detailed
[contract draft](../native-origin-contract.md) defines the mapping, admission,
loader rules, evidence gaps and proposed SPEC amendments.

## Accepted platform origin mapping — 2026-12-07

Keep the exact manifest id as app/provider identity. Android uses a
stable, locally intercepted HTTPS origin under `.invalid`. Its host
label is `mp-` followed by the lowercase, unpadded base32 encoding of
the full SHA-256 digest of the exact ASCII id. iOS retains
`moonpool://<mini-app-id>/` and requires exact native origin representation.
Registrations reject unsupported origins, collisions and remapping. The
maintainer approved this mapping, and [SPEC §8](../../SPEC.md#8-origin-and-isolation)
records it with the local interception requirement.

## Accepted guest WebView store binding — 2026-12-07

Bind the exact manifest id to a persistent guest-only website store. Android
requires `MULTI_PROFILE` and selects `moonpool-v1-<key>` before using the
WebView. iOS records a nonzero UUID and uses its identified persistent
`WKWebsiteDataStore` in the WebView configuration. Same-app Portals reuse
the store across recreation, updates and host restarts. Other apps, the
platform default store and host-authenticated WebViews stay separate.

Verify the trusted registration before loading guest content. A missing,
conflicting or unverifiable existing binding, or an unavailable store, refuses
loading and preserves existing data. The isolated probes verify stable store
ownership and cold reopening. The integrated loaders and durable registration
recovery remain T38/T39 and T48 work. [SPEC §8.2](../../SPEC.md#82-native-guest-website-stores)
records the binding. [ADR 0027](0027-unify-cookie-sessions-through-async-native-http.md)
records the accepted WebView cookie admission baseline and common native API.

## Accepted iOS identified-store startup — 2026-12-07

Complete a verified WebKit startup sequence for each supported configuration
before enumerating identified persistent stores for guest admission. Keep
initialization free of guest content and authority. If safe startup cannot be
verified or completed, refuse admission locally before enumeration or guest
load. [SPEC §8.2.1](../../SPEC.md#821-ios-identified-store-startup)

The retained iOS 26.4.1 simulator and Xcode/SDK 27 build passed enumeration
after a temporary never-loaded `WKWebView` initialized the engine. That
initializer is a measured option for this configuration. T39 verifies its
integration with the assigned persistent guest store, and T53 measures
startup overhead. [Six startup controls](../native-origin-contract-verification.md#ios-startup-ordering-finding)

## Accepted native sender verification — 2026-12-07

Android uses `WebMessageListener` for inbound bridge messages, registered for
the Portal's exact origin before guest load. iOS retains
`WKScriptMessageHandlerWithReply`. On each callback, verify the WebView binding,
exact registered source origin and main-frame status using platform metadata.
Drop a message if verification fails or the Portal is no longer active before
kernel delivery. The host still checks capability grants at dispatch.

Native origin/frame metadata identifies the callback sender. T30 still owns
document binding for same-origin replacements, T31 owns pending behavior, and
T40/T41 verify the integrated transports. [SPEC §3.1](../../SPEC.md#31-transport-contract)
and [§9.1](../../SPEC.md#9-security-requirements) record the accepted rule.

## Accepted native local package loader — 2026-12-07

Bind each native Portal's local loader to its exact registered origin and
trusted package root before loading the guest. Use `GET` and `HEAD` for
regular packaged files. Decode the URL's encoded path segments once and
verify containment of the file actually read. Denied and missing local
resources, including requests for another app's package origin, fail locally.

T23/T24 establish bounded local delivery. O07 at T38/T39 verifies actual
package confinement and observes network behavior for local failures.
[SPEC §8.3](../../SPEC.md#83-native-local-package-loader)

## Accepted native navigation and Portal retirement — 2026-12-07

Install document navigation guards before loading the guest. Block foreign
main-frame and subframe documents. Retire only the affected Portal on forbidden
navigation, even when the destination was blocked. Invalidate the Portal before
bridge and WebView cleanup. Fresh authority requires an explicit host action.

A user-activated external link handled by the system browser can preserve the
current document and Portal when the host definitively cancels the in-Portal
navigation before replacement and retirement. Popups gain no existing Portal
authority. T44/T45 verify guard coverage and the handoff on each claimed native
configuration. [SPEC §9.2](../../SPEC.md#9-security-requirements)

## Accepted native frame and worker policy — 2026-12-07

The trusted local loader serves executable HTML with enforcing CSP. Use the
exact registered app origin as the sole `frame-src` source and set
`worker-src 'none'`. Inherited and replacement `about:blank` and `srcdoc`
subframes require verified origin and policy retention. Before guest load,
verify that the assigned store is eligible and that a retained service worker
cannot supply the document in place of the guarded loader. Refuse load and
preserve data when eligibility cannot be verified.

The recorded Android and iOS frame cases and Android cold checks support the
decision. T38/T39 verify integrated enforcement and existing-store eligibility
for each claimed configuration. [SPEC §8.4](../../SPEC.md#84-native-frame-and-worker-policy),
[C09 frame and worker evidence](../native-cookie-http-conformance-plan.md#accepted-c09-frame-and-worker-policy)

[ADR 0029](0029-check-static-resource-redirects-in-the-native-probe.md#accepted-native-remote-image-policy--2026-12-07)
records the approved, separate route for host-registered remote images in
SPEC §8.5.

[ADR 0027](0027-unify-cookie-sessions-through-async-native-http.md#accepted-native-webview-connection-and-form-policy--2026-12-07)
records the accepted direct WebView connection and form policy in SPEC §8.6.

## Accepted native bootstrap ownership

The host chooses the trusted registration, WebView, private runtime and grants
before loading. It derives the public bootstrap snapshot from that binding and
verifies the receiving document and private runtime at delivery. Payload claims
cannot select identity, grants or provider data. T29 owns the codec, T30 owns
document binding and T31 owns pending work. [SPEC §9.1](../../SPEC.md#9-security-requirements)

T38/T39 verify remaining browser resource coverage. T39 also covers outstanding
iOS scheme-task cleanup. Integrated native bootstrap follows at T40–T43.

## Consequences and alternatives

SPEC and CLAUDE.md record the accepted origin, store, sender, local package
loader, navigation, bootstrap and frame-policy invariants.
Browser §8.1.1 and the pure Transport/kernel boundary apply independently.

The extra website-data partitions prevent a shared external service's cookies
from becoming a cross-app or host-to-guest shortcut. They add platform feature,
storage and lifecycle costs; a numeric support baseline and resource limits are
not established. The new namespace, profile/store APIs and parent/remote-cookie
cases now have bounded supplementary measurements. T28 still needs review of
the remaining contract.
The tested iOS26.4.1 store-enumeration-first path crashes; an empty nonpersistent
WebView initialization control succeeds without any guest load. Retain that
startup condition for the tested configuration and verify other configurations
independently; no universal workaround or underlying root cause is claimed.

Keeping Android moonpool origins would retain the measured isolation failure.
Sharing a default cookie store would leave credentials and remote-cookie
isolation unproven. A common HTTPS scheme on iOS would need a different loading
architecture; WKURLSchemeHandler cannot replace an already-handled scheme.
Changing iOS hosts to digests would cover more manifest ids but unnecessarily
change its existing origin rule; explicit native registration failure is chosen
instead. No global CookieManager switch, private API or per-app process fallback
is proposed.
