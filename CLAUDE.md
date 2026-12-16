# Moonpool

An open-source runtime for embedding sandboxed web mini apps inside native
applications. A web view plus a permissioned bridge — the isolation model of
Ionic Portals, rebuilt as open source under MIT.

Read `SPEC.md` before writing any code. It is the normative document for this
project; this file is the working agreement.

**One file, three names.** `AGENTS.md` (Codex) and
`.github/copilot-instructions.md` (Copilot) are symlinks to this file, so every
coding agent reads the same agreement and it cannot drift. Edit this file. Do
not replace a symlink with a copy, and never redirect output into one of those
paths — the write follows the link and truncates this file.

---

## Architecture invariants

These are settled decisions. Do not propose alternatives without being asked,
and do not change them without explicit maintainer approval.

- **Protocol is JSON-RPC 2.0.** No custom message format. Profile restrictions
  are in `SPEC.md` §4.
- **Kernel is pure, transport is swappable.** Encoding, promise correlation,
  dispatch, and permission checks MUST NOT import any platform API. The
  `Transport` interface (`SPEC.md` §3.1) is the entire platform boundary.
- **Everything is async.** Every capability returns a Promise. Never add a
  synchronous bridge call, even for trivially cheap data — one synchronous API
  makes the iOS and Android transports unimplementable.
- **Method name is the permission scope.** `namespace.action`, where
  `namespace` is the scope. There is no separate scope registry.
- **`protocolVersion` is negotiated in the handshake.** Present from the first
  release; not retrofittable.
- **Never expose host credentials to a mini app.** No session tokens, cookies,
  or API keys cross the bridge.
- **Native origins follow the stable platform mapping in `SPEC.md` §8.**
  Android uses locally intercepted `https://mp-<key>.invalid/` and iOS
  uses `moonpool://<mini-app-id>/`. Never `file://`. Changing an existing
  app's origin re-keys its stored data.
- **Native guest WebView stores are persistent and app-specific.** Bind the
  store to the exact app id and validate it before guest loading under
  `SPEC.md` §8.2. A missing or conflicting existing binding blocks loading.
  On iOS, follow the verified startup sequence before enumerating identified
  stores under §8.2.1.
- **Native guest WebView cookie admission fails closed.** Verify the entire
  assigned store under `SPEC.md` §8.2.2. Refusal preserves data and retires
  Portals using the affected store.
- **Native hosts verify each bridge sender.** Check the active Portal's WebView,
  exact registered origin, and main frame using callback metadata before kernel
  delivery under `SPEC.md` §9.1.
- **Native bootstrap uses the trusted Portal binding.** Select the registration,
  runtime and grants before guest load, and verify the bootstrap recipient
  against that binding at delivery under `SPEC.md` §9.1.
- **Native local loaders stay inside the registered app's package.** Bind the
  loader to its exact origin and trusted root, verify the file it reads, and
  fail local requests locally under `SPEC.md` §8.3.
- **Native document navigation is guarded before guest load.** Enforce the
  registered origin and retire the affected Portal on forbidden navigation
  under `SPEC.md` §9.2. A system-browser handoff can preserve the Portal only
  under that section's external-link rule.
- **Native executable documents use the frame and worker policy.** Deliver
  the enforcing response policy from the trusted loader and verify the
  assigned guest store's eligibility before loading under `SPEC.md` §8.4.
- **Registered remote images use separate native routes.** Check every
  HTTPS hop and keep cookies and session credentials out of image requests
  under `SPEC.md` §8.5.
- **Native WebView connections and forms follow the request policy.** Install
  it before guest execution. Remote service APIs use an explicitly granted
  native client under `SPEC.md` §8.6.
- **Native cookie context comes from trusted service registration.** Select
  cookies for the exact app and approved HTTPS service origin under
  `SPEC.md` §8.7.
- **Native service framing uses one authenticated JSON text value.** Keep
  sender admission outside payload decoding and apply the service methods
  only in their negotiated profile under `SPEC.md` §4.8 and §6.5.
- **Native `0.2` work is bound to an admitted document generation.** Verify
  the binding before using the generation to correlate requests or replies
  under `SPEC.md` §5.2.

## Out of scope for v0

Do not implement, scaffold, or suggest these. They are the difference between
a project one person can maintain and one that dies:

live updates · CDN distribution · bundle signing · developer portal ·
plugin system · Flutter wrapper · native iOS/Android cores · analytics ·
capability discovery API

Native cores and additional transports come after the protocol is stable and
proven in the browser. That ordering is deliberate.

## v0.1 definition of done

Complete for the reference browser-development milestone on 2026-10-26.
Evidence and retained scope limits are in `docs/v0.1-conformance.md`.

- [x] `Transport` interface, with an iframe implementation for the browser
- [x] Client: JSON-RPC encoding, promise correlation, timeout, error mapping
- [x] Host: dispatcher, manifest parsing, scope enforcement
- [x] Handshake with version negotiation
- [x] Capabilities: `portal.*`, `profile.get`, `storage.*`
- [x] Mock host + hello-world mini app runnable in a browser
- [x] Test coverage for every error code in `SPEC.md` §4.4

---

## Working agreement

**`SPEC.md` wins.** If the implementation and the spec disagree, the
implementation is wrong. If the spec is genuinely wrong or underspecified, stop
and say so — propose a spec change and wait for approval. Do not resolve the
conflict by editing the spec to match the code.

**Tests before implementation.** Derive failing tests from the spec first, then
implement. Tests are the contract the maintainer reviews; keep them readable as
specification rather than as coverage.

**Record decisions.** When a non-obvious design choice is made, write a short
ADR in `docs/adr/NNNN-title.md`: context, decision, consequences. One page.
These double as onboarding docs for contributors.

**Explain, don't just produce.** This project is also a learning exercise for
the maintainer, and it is a security-sensitive component. When you make a
choice with a security or portability rationale, say why in one or two
sentences. If a change touches §9 of the spec, flag it explicitly.

**Small commits.** One logical change each. Conventional Commits
(`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`).

**Refactor with evidence.** First pin observable behavior at the existing
Interface. Add a failing regression test for any discovered bug, then fix it
separately from behavior-preserving cleanup. Extract common code only when
actual callers share a contract; similar-looking validation may have different
ordering or trust requirements. Use `switch` for alternatives of the same value
and guard clauses for ordered checks. Run `pnpm run check` before handoff;
platform changes also need their relevant native checks when that task is active.
See `docs/code-quality-workflow.md`. Never resume a paused device experiment
just to perform a cleanup check.

**Ask before scope growth.** Generation is cheap; maintenance is not. If a task
implies work beyond what was requested, surface it rather than building it.

---

## Repository layout

```
SPEC.md                     protocol specification (normative)
CLAUDE.md                   this file (symlinked as AGENTS.md, copilot-instructions.md)
HANDOFF.md                  session continuity: where work stopped, open decisions
packages/
  protocol/                 shared types, error codes, message validation (pure)
  client/                   runs inside the mini app
  host/                     dispatcher, permission gate, manifest parsing
  transport-iframe/         browser development transport
examples/
  mock-host/                dev host, runs in a browser
  hello-miniapp/            minimal mini app
native/
  android/                  Kotlin reference host runtime and app (T36)
  ios/                      Swift reference host runtime and app (T37)
docs/adr/                   architecture decision records
study/                      Korean learning guide and interactive notes
```

Nothing in `packages/protocol`, `packages/client`, or `packages/host` may
import a platform API. That rule is what keeps the native ports cheap later.

## Stack

TypeScript (strict), pnpm workspaces, Vitest, Biome.
Verified workspace toolchain: Node 22.19.0 and pnpm 11.1.3. Run commands from
the workspace root using that runtime environment.
Prefer zero runtime dependencies in `protocol`, `client`, and `host`.

## Commands

```bash
pnpm install          # corepack enable first on a fresh machine
pnpm test             # vitest
pnpm run typecheck    # tsc --noEmit
pnpm run lint         # biome check
pnpm run build
pnpm run dev          # serves examples/mock-host
```

## Language policy

- Project artifacts outside `study/` are in **English**: code,
  comments, commit messages, SPEC.md, ADRs, READMEs, issues, and PR
  descriptions. This keeps the project contributable for a global audience.
- **Exception approved by the maintainer on 2026-09-30:** Korean learning
  materials in `study/` are versioned with the repository. Keep their HTML
  guide updated as study progresses and preserve previous lessons.
- All **conversation with the maintainer is in Korean**: session dialogue,
  plans, explanations, and questions. When quoting spec text or code, keep
  the original English inline.

## Session continuity

Read `HANDOFF.md` at the start of every session and keep it updated as steps
complete. It records where work stopped, the current roadmap, and open
decisions. The maintainer switched to agent-led implementation on 2026-10-22:
the agent writes tests and code, verifies the result, then explains each small
task in Korean with useful code examples. Keep previous study lessons and update
their guide. Manual typing and comprehension checks are not prerequisites.
