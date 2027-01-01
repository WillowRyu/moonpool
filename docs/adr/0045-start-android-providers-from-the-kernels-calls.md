# 45. Start Android providers from the kernel's calls

Date: 2026-12-24
Status: Accepted by the maintainer on 2026-12-24 for T42, part 1. The choices below
change no SPEC rule. They carry out §5.2, §6.3, §7, §9.1, §9.3 and §9.6 on Android.
`HostProviders`, `ProfileProvider` and `StorageProvider` are new names that host apps
will see.

## Context

Since T40 a mini app's page reaches the shared kernel, but no provider stood behind
it, so every capability answered `-32001`. T42 connects the first ones. SPEC §3 puts
providers outside the kernel, and ADR 0025 wants credentials to stay in native code.
The kernel runs in the Portal's private isolate, and a provider is Kotlin code of
the host app. So each call leaves the isolate and its answer comes back.

- **A call can come too late.** The isolate may still evaluate text of a document
  that has already been replaced in Kotlin (ADR 0043). For an answer that is
  harmless. A provider call would start new work for a retired generation, which
  §5.2 forbids.
- **Nobody had checked the whole manifest.** The package check reads four of its
  members. Names, the version and the scopes went into the kernel unread (§7).
- **One long text can end every Portal.** The engine takes at most 20 MiB of text
  out of an isolate. The app's end answers a longer one with an exception, and the
  sandbox process does not catch it (source of JavaScriptEngine 1.1.1 and of
  Chromium's service). All Portals of the app share that process (ADR 0025).

## Decision

- **The kernel decides and Kotlin starts.** A shared adapter,
  `createNativeProviders`, turns each provider method into one call with a name and
  strings. Kotlin maps the four names to the host's provider and does nothing else:
  no second check of a scope or a parameter, and no dispatcher.
- **A call names no app.** Kotlin takes the app id from the registration that the
  Portal was prepared with (§9.1).
- **Stored values stay text.** A value crosses as its JSON text, and the host keeps
  that text. Kotlin's JSON classes would change some values, such as `-0`.
- **One port and one lock.** Calls take the port of the host text, so Kotlin sees
  both in the kernel's order. The check that the asking document is the current one
  and the start of the provider run together under the lock that a replacement
  takes. After a replacement no provider starts for the old document.
- **Work that has begun goes on.** Its effect stays and its answer is dropped
  (§5.2). The library does not cancel a provider.
- **Providers are asynchronous.** They return a `CompletionStage`, on the Portal
  runtime's own thread and without waiting. That needs no library in the host app
  and works from Kotlin and Java.
- **A failure stays in the host.** An exception, a failed stage and an answer that
  is not JSON all give the kernel's fixed `-32603`. The library only counts them.
- **The kernel's parser reads the whole manifest** when the runtime is configured,
  before a WebView is bound. A manifest that breaks a rule gives
  `MANIFEST_INVALID`, which the package check already used.
- **A text that is too long is not sent.** The adapter compares each text with the
  engine's own limit and fails the request it belongs to.

## Consequences

- A provider that blocks holds up its own Portal, and the UI thread too as soon as a
  document starts or ends, because both take the same lock. The interface says so.
- The host developer does not learn from the library why a call failed. SPEC is
  silent on that. A host that needs it logs in its provider.
- An error message that repeats a method name beyond the limit cannot be sent
  either. The runtime of that Portal then ends, and only that one.
- Only the size of a single text was limited here. [ADR 0061](0061-limit-what-a-mini-app-can-send-and-leave-waiting.md)
  limits how many of them a mini app can leave waiting.
- `storage.*` has no quota and no durability yet. [ADR 0053](0053-keep-what-a-mini-app-was-told-is-stored.md) decides both, and T49 builds them.
- iOS needs the same shape in T43. The shared adapter and the vectors are ready for
  it. JavaScriptCore runs in the app's process and has no such limit for a text.

Evidence: [T42 verification](../android-provider-verification.md).
