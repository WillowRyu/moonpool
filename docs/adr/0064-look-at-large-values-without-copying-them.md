# 64. Look at large values without copying them

Date: 2027-01-02
Status: Proposed. It adds no rule to SPEC. It changes how the shared kernel does the checks of [SPEC §4.8](../../SPEC.md#48-native-json-text-profile) and §9.6, and so
touches §9. It replaces the "Implementation handover" of [ADR 0008](0008-reject-non-json-storage-values-without-conversion.md). What that ADR decides stays. T54 built it.

## Context

A text of a mini app can have 4,194,304 code units (ADR 0061). The kernel that reads it has little room: on Android the kernels of all mini apps share one
process, and one that needs too much ends the Portals of all of them (ADR 0051). On iOS each kernel lives inside the host app. T54 measured what the worst
texts need there, as live memory in Node:

- **One text needed up to 724 MB,** although the value that the engine makes of it takes 120 MB or less. `isJsonValue` kept a task and a state for each part.
  `encodeNativeText` checked the value, copied it, and kept a task for each part once more. The check for equal names made a set for each object, also for
  the 1.4 million empty ones that fit into one text.
- **A waiting call kept its request.** An `async` function holds its parameters until it ends, and functions that are made in one place share what any of them
  uses. So eight stored values of 1 MiB kept 51 MB while the provider worked, although the native side had them already.

## Decision

- **Nothing of a request stays once the provider has it.** What makes the reply is made outside of the function that reads the request, and the functions
  between the kernel and the native side are not `async`.
- **A value is checked with one set of all its arrays and records,** which is also the list of those to look at. Only if one of them has two places the check looks for a circle.
- **A value is written without a copy,** part by part, with a stack of the arrays and records that are open. The check comes first as before, and each part is
  inspected once more in the step that writes it, without getters and `toJSON`. So nothing that changes in between gets through.
- **Deeply nested texts are read into one list for all open levels** (the parser of ADR 0057), not into one list for each.
- **Names are compared with a set from the second name of an object on.**
- **A stored value is written only up to the size that an entry may have,** 1 MiB. It stopped at the end before.

The checks accept and refuse what they did before. Old and new code agreed on 1.8 million random values and 750,000 random texts, with holes, getters, symbols,
shared parts, circles and broken syntax among them.

## Consequences

- The worst text now needs 174 MB instead of 724. Of that the value itself takes up to 120.
- On the Android emulator three mini apps that send such texts without pause now bring the process of all kernels to 1 GB at most, and not to 1.8 GB. V8 collects late where there
  is room, so most of that is free already. The answer to one such text comes after 1.8 seconds at most, and not after 5.
- Eight waiting values of 1 MiB keep less than 1 MB.
- Who adds a provider or a reply has to keep it that way. Two tests in `packages/host/test/native-limits.test.ts` measure it, one with calls that wait and one
  with the worst texts.

## Not chosen

- **No check for values that `JSON.parse` has made.** It would need a mark for where a value comes from. A mistake there would let other data through, and
  the kernel also serves transports that bring objects (SPEC §3.1).
- **A limit for the number of parts of a value.** SPEC would need another number, and honest apps could reach it.
- **Recursion.** A text can have two million levels (ADR 0008, ADR 0057).
- **A parser of our own for all texts.** The engine's is smaller and faster for everything but deep nesting.
