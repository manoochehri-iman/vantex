# VANTEX roadmap: capabilities, pages and delivery order

- **Status:** Accepted scope, execution in progress
- **Date:** 2026-12-24
- **Authority:** [ADR 0001](../ADR/0001-standalone-vantex.md),
  [ADR 0002](../ADR/0002-workbench-architecture.md),
  [Layer 1 design](DESIGN-LAYER-1.md)

This is the single authoritative inventory of capabilities to be built into
VANTEX. Every capability is optional, additive and owns one dedicated page.
The target is a **lightweight, practical, accessible workbench** — simpler and
more direct than a VS Code-style IDE, not a clone of one.

## Invariants (never traded away)

1. Core analysis stays stdlib-only, deterministic, offline and read-only over
   analyzed repositories; core never imports `vantex.workbench`.
2. Default `vantex analyze` output is byte-for-byte identical to v0; JSON v1 is
   additive-only until an explicit `schema_version: 2` decision.
3. MCP exposes only `scan`, `attack_path` and `diff`: no edit, terminal,
   account or network tools.
4. Analyzed code is data, never executed or treated as instructions; secrets
   are redacted by default.
5. No source code or workspace content is transmitted outbound without an
   explicit per-action permission; all outbound consent flags default to
   `false`; no telemetry; Meta is excluded.

## Capability inventory

| ID | Capability | Page | Seam | Phase | Status |
|---|---|---|---|---|---|
| `C-01` | Repository discovery, metadata, language inventory, Python structure, reports | Overview / Repository Map | core analyzers | P0 | Shipped (0.1.0) |
| `C-02` | Evidence chains, witness verifier, `CoverageManifest`, redaction | Findings / Attack Paths / Coverage Manifest | `evidence`, `vantex verify` | P0 | Shipped (Layer 1) |
| `C-03` | Read-only MCP `scan` / `attack_path` / `diff` | MCP Tools | `MCPToolExtension` | P0 | Shipped (Layer 1) |
| `C-04` | Typed extension seams, built-in descriptors, versioned settings schema | Settings | `KIND_CONTRACTS`, `AnalysisOptions` | P1 | Partially shipped (seams); settings next |
| `C-05` | App shell, declarative `page_registry`, usable Settings page | Settings | `PageExtension` | P1 | Planned |
| `C-06` | Local account (Passkey / PIN), local profile and token storage | Account / Sign-in | `AuthExtension` | P2 | Planned |
| `C-07` | Sign-in and account creation via Google, Apple, GitHub, LinkedIn | Account / Sign-in | `AuthExtension` (OAuth 2.0/OIDC + PKCE) | P2 | Planned |
| `C-08` | GitHub repository import with explicit per-repo permission | Repositories | `AuthExtension` + `DiscoveryExtension` | P2 | Planned |
| `C-09` | Persistent code editor, autosave, atomic writes, version snapshots | Editor | `WorkspaceStorage` | P3 | Planned |
| `C-10` | Preview page (Markdown, HTML, text, sandboxed UI mockups) | Preview | `RendererExtension` | P3 | Planned |
| `C-11` | Local terminal with workspace confinement, confirmation and audit log | Terminal | `WorkspaceTerminal` | P3 | Planned |
| `C-12` | AI code transfer: paste/upload extraction, provenance, reviewable diff | Import from AI | `AIImportExtension` | P4 | Planned |
| `C-13` | User-declared programming languages and language profile registry | Languages | `LanguageProfileExtension` | P5 | Planned |
| `C-14` | Bidirectional language conversion matrix and staged diff proposals | Language Convert | `TransformExtension` | P5 | Planned |
| `C-15` | Later analysis branches B2–B7: deep analyzers, rule/policy families, extra MCP tools, UI renderers | Respective capability pages | existing seams | P6+ | Ongoing |

No capability is removed from scope. Ordering exists only to keep every branch
small, testable and reversible.

## Page map (one page per capability)

| Route | Title | Capability |
|---|---|---|
| `/overview` | Overview | `C-01`, `C-02` |
| `/repository` | Repository Map | `C-01` |
| `/findings` | Findings | `C-02` |
| `/attack-paths` | Attack Paths | `C-02` |
| `/coverage` | Coverage Manifest | `C-02` |
| `/mcp` | MCP Tools | `C-03` |
| `/settings` | Settings | `C-04`, `C-05` |
| `/account` | Account / Sign-in | `C-06`, `C-07` |
| `/repositories` | Repositories | `C-08` |
| `/editor` | Editor | `C-09` |
| `/preview` | Preview | `C-10` |
| `/terminal` | Terminal | `C-11` |
| `/ai-import` | Import from AI | `C-12` |
| `/languages` | Languages | `C-13` |
| `/convert` | Language Convert | `C-14` |

Additional capabilities append a new `PageDescriptor`; the shell navigation is
derived from the registry, never hard-coded per feature.

## Settings contract (`settings_version: 1`, additive-only)

```text
settings_version: 1
appearance:   { theme, compact_mode, locale }
workspace:    { root_dir, autosave, snapshot_retention, line_endings }
analysis:     { enabled_extensions, enabled_rule_ids, limits, redaction }
mcp:          { root, enabled_tools, max_witness_steps }
identity:     { provider, keychain_backend }
consents:     { github_repo_read, ai_outbound_transfer, cloud_sync, sandbox_preview }
terminal:     { shell, confirm_each_command, cwd_policy }
conversion:   { default_fidelity_floor, require_approval_before_apply }
ai_import:    { provenance_required, auto_extract_fenced_blocks }
```

Every field under `consents` defaults to `false`. No setting enables outbound
transmission of source code by itself; each transfer needs a per-action
confirmation. Settings never live inside an analyzed repository.

## Identity providers

| Provider | Purpose | Protocol | Status |
|---|---|---|---|
| `local.passkey` | Offline account unlock | WebAuthn / local PIN | Planned (`C-06`) |
| `oauth.google` | Sign-in / account creation | OAuth 2.0 / OIDC + PKCE | Planned (`C-07`) |
| `oauth.apple` | Sign-in / account creation | Sign in with Apple (OIDC + PKCE) | Planned (`C-07`) |
| `oauth.github` | Sign-in + opt-in repo import | OAuth 2.0 + PKCE | Planned (`C-07`, `C-08`) |
| `oauth.linkedin` | Sign-in / profile identity | OIDC + PKCE | Planned (`C-07`) |

Meta/Facebook is not in scope. Tokens are stored in the OS keychain. Identity
scopes are minimal by default; GitHub repository access requires an additional
explicit consent.

## Language conversion policy

- Language definitions are canonical (`LanguageSpec`) and may be supplied by
  the user at runtime (`C-13`); every declared language enters the registry
  immediately.
- Conversion is **bidirectional and pair-based**: a converter declares
  `source_language`, `target_language`, `direction` (`forward`, `reverse`,
  `both`), `fidelity` (`exact`, `structural`, `partial`, `unsupported`),
  supported/unsupported constructs and a deterministic version.
- The conversion matrix is derived from the reachability graph over declared
  languages and converters. Both `low ↔ low` and `high ↔ high` classes are
  first-class targets, as are cross-level pairs where a converter exists.
  Python ↔ Rust is the first concrete pair; Rust ↔ Python uses the same
  bidirectional contract. Pairs without a declared converter show
  `unsupported`, never a guessed translation.
- Conversion produces a **staged proposal**: unified diff, `CoverageManifest`
  listing supported and unsupported constructs and verification summary.
  Applying to the workspace requires explicit human approval; automatic
  rewrite is prohibited.

## Delivery order

| PR | Branch | Content |
|---|---|---|
| #6 | `docs/workbench-adr-and-roadmap` | ADR 0002, this roadmap, architecture doc sync, contract tests |
| #7 | `feat/settings-and-page-registry` | `PageExtension`, `PageDescriptor`, settings schema/store, Settings page |
| #8 | `feat/local-account` | Local Passkey/PIN account, keychain abstraction, Account page |
| #9 | `feat/oauth-providers` | Google, Apple, GitHub, LinkedIn OAuth/OIDC + PKCE |
| #10 | `feat/workspace-editor-preview` | Persistent editor, version snapshots, Preview page |
| #11 | `feat/local-terminal` | Confined local terminal, audit log, Terminal page |
| #12 | `feat/ai-code-import` | AI transcript extraction, provenance, Import from AI page |
| #13 | `feat/user-defined-languages` | Runtime `LanguageSpec` registration, Languages page |
| #14 | `feat/bidirectional-conversion` | `TransformExtension`, reachability matrix, staged diff, Language Convert page |
| #15+ | per capability | B2–B7 analyzers, rules, policies, outputs, extra MCP tools, renderers |

Each PR keeps the full gate green: ≥95% coverage, `ruff` clean, `mypy` clean,
CI 8/8, merge commit only, no history rewrite.

## Non-goals

- A VS Code clone or a plugin marketplace.
- Mandatory cloud accounts, telemetry or background synchronization.
- Meta/Facebook sign-in.
- MCP tools that write files, run commands or access accounts.
- Claiming lossless translation between arbitrary languages.
