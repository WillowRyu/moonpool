# 57. Read deeply nested texts without the engine's parser

Date: 2026-12-29
Status: Proposed. No rule of SPEC changes. It touches §9.6, because it is about what a guest's text can do to the kernel.

## Context

SPEC §4.2 sets no limit for the depth of a message. The kernel read each text of a mini app with `JSON.parse`.

On Android the kernels of all Portals run in one process, the sandbox of `androidx.javascriptengine` ([ADR 0035](0035-run-the-android-host-runtime-through-a-hash-checked-adapter.md)). On an emulator with Android 17 and
WebView 145, one text of a million opening brackets ended that process. The Portals of every mini app ended with it. The host app lived.

The process ended because its stack was full. [V8](https://github.com/v8/v8/blob/main/src/json/json-parser.cc) has a parser that calls itself for each level. When
the stack comes to V8's limit, it goes on with a second parser that does not. The limit does not suit the threads of the sandbox: 936 KB of about 1 MB were in use when the
process ended, and V8 had not changed over yet. Node reads the same text without trouble, so no unit test had shown it.

## Decision

- **The shared kernel counts the levels first.** Up to 100, `JSON.parse` reads the text as before.
- **A deeper text goes to a parser of our own** (`packages/protocol/src/nested-json.ts`). It keeps the open levels in a list. Each name and each
  value without parts still goes to `JSON.parse`, so there is no second reader for strings and numbers.
- **The result is the same as before:** the same values, and the same texts refused as malformed (`-32700`).
- This holds for every text that a mini app can shape: its messages, and stored values on their way back.

## Consequences

- Nothing changes for a mini app. A value of 100,000 levels can be stored and read again.
- A deep text takes longer: 115 ms instead of 6 ms for a million numbers in Node. It takes no more memory for arrays, and half as much again for
  objects. An ordinary message pays only for the count.
- The host's own configuration still goes to `JSON.parse`. The loader refuses a manifest with more than 512 levels before that.
- iOS gets the same bundle. No crash was seen there. T52 sends the same texts to it.
- A test makes sure that no text with more than 100 levels reaches `JSON.parse`. Without it, a later change could bring the crash back unnoticed.
- The cause is in the engine. If the sandbox gets a suitable limit one day, this parser can go.

## Not chosen

- **A limit for the depth,** with an error for deeper texts. It is less code, but SPEC allows such texts, and a limit would be a new rule for mini apps.
- **Only our own parser.** Every message would pay for the few deep ones.
- **A sandbox process for each Portal.** The engine library gives an app only one.
