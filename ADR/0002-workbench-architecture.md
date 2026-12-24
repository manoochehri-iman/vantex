# ADR 0002: Optional workbench layer and capability roadmap

- **Status:** Accepted
- **Date:** 2026-12-24
- **Deciders:** Iman (project owner)
- **Supersedes:** nothing; extends [ADR 0001](0001-standalone-vantex.md) and [Layer 1 design](../docs/DESIGN-LAYER-1.md)

## Context

Layer 1 delivered the optional extension registry, evidence contracts, six
Python taint rules with a witness verifier, and a read-only local MCP server.
The product owner has now defined the wider target: a lightweight, approachable
multi-page workbench that keeps every shipped capability and adds many more,
each on its own page, with a practical Settings page, accounts, language
conversion, AI-to-app code transfer, persistent editing, preview and a strong
terminal.

Requirements are explicit and binding:

1. Every capability owns a dedicated page; a highly usable Settings page is
   mandatory. The application must be simpler and more accessible than a
   VS Code-style IDE, not a clone of one.
2. Sign-in/account creation through **Google, Apple, GitHub and LinkedIn**.
   Meta is explicitly excluded.
3. Bidirectional language conversion across every pair where conversion is
   feasible, including Python ↔ Rust, low-level ↔ low-level and
   high-level ↔ high-level. A newly declared programming language must be able
   to join the conversion matrix in both directions where feasible.
4. Transfer of code produced by an AI into the application (paste, upload or
   explicitly approved connector), because code authoring is shifting from
   human-written to AI-assisted.
5. Persistent code writing/editing, a viewing/preview page and a capable local
   terminal.
6. Further capabilities will be added over time through the same optional
   seams, without rewriting the core.

The existing non-negotiable laws (from ADR 0001 and Layer 1 design) remain in
force: stdlib-only deterministic core, analyzed code as data and never
executed or treated as instructions, strictly read-only MCP tool set, no
outbound transmission of source code without explicit per-action permission,
and default redaction of secrets.

## Decision

### 1. Two-layer boundary (core vs optional workbench)

`vantex.core` is the already-shipped analysis surface in `src/vantex/`:
discovery, metadata, language registry, Python structural analyzers, IR,
evidence/verification, additive reporting, extension contracts and stdio MCP.
It remains stdlib-only, deterministic, offline and read-only over analyzed
repositories.

All capabilities introduced by this ADR live in an optional
`vantex.workbench` layer and its UI shell. Core modules **must never import**
`vantex.workbench`; a guard test enforces this direction. Workbench capabilities
are disabled unless explicitly enabled by the user or a dedicated entry point.

### 2. Unchanged invariants

- Default `vantex analyze` output stays byte-for-byte identical to v0.
- JSON v1 stays additive-only; breaking changes require explicit approval and
  `schema_version: 2`.
- MCP exposes only `scan`, `attack_path` and `diff`. No file-writing, terminal,
  account or network tool is ever added to MCP.
- No analyzed source code is executed, imported or installed by analysis.
- No source code or workspace content leaves the machine without an explicit,
  per-action user permission; redaction stays on by default.

### 3. Capability and page registry

`PageExtension` joins `KIND_CONTRACTS` in `vantex.extensions`. A
`PageDescriptor` declares `id`, `title`, `route`, `capability_id`,
`settings_section`, `required_consents`, `coverage_note` and
`enabled_by_default`. The UI shell builds its navigation exclusively from
registered descriptors, so adding a capability adds its page without editing
the shell.

Settings are versioned (`settings_version: 1`), additive-only, local-first and
stored in an application data directory outside any analyzed repository.
Authentication tokens live in the OS keychain, never in workspace files.
Every outbound action requires an explicit consent entry that defaults to
`false`; there is no telemetry and no silent synchronization.

### 4. Identity seam (`AuthExtension`)

`AuthExtension` defines provider descriptors and a common account contract:

| Provider id | Protocol | Default scope | Extra consent |
|---|---|---|---|
| `local.passkey` | WebAuthn / local PIN | none | none |
| `oauth.google` | OAuth 2.0 / OIDC + PKCE | `openid email profile` | none |
| `oauth.apple` | Sign in with Apple (OIDC + PKCE) | `name email` | none |
| `oauth.github` | OAuth 2.0 + PKCE | `read:user user:email` | repository read |
| `oauth.linkedin` | OIDC + PKCE | `openid profile email` | none |

Meta/Facebook is excluded. Accounts unlock the workbench and associate local
settings; GitHub repository import and any cloud sync require separate,
explicit permission. Providers are opt-in and workbench-only.

### 5. Language and conversion seams

`LanguageProfileExtension` is extended to allow **user-declared languages**:

```text
LanguageSpec { id, display_name, extensions, aliases, level_class,
               parser_profile, declared_capabilities, version }
```

`level_class` is one of `low`, `high`, `data`, `markup`. A `TransformExtension`
publishes a `ConverterDescriptor`:

```text
ConverterDescriptor { source_language, target_language, direction, fidelity,
                      supported_constructs, unsupported_constructs,
                      deterministic, version }
```

`fidelity` is one of `exact`, `structural`, `partial`, `unsupported`. The
registry derives a reachability graph over declared languages and converters,
so a newly declared language becomes available for conversion to and from
every reachable language in both directions where a converter exists.

Conversion is deterministic for the declared subset and produces a
**proposal artifact** in a staging buffer: unified diff, `CoverageManifest` of supported
and unsupported constructs, and verification summary. Applying the proposal to
the workspace requires explicit human approval. No converter may silently
rewrite files or claim lossless translation of arbitrary programs; infeasible
pairs are declared `unsupported`, never guessed.

### 6. AI code transfer seam (`AIImportExtension`)

An import provider extracts fenced/labelled code blocks from pasted or uploaded
AI transcripts, records provenance (`source_label`, timestamp, SHA-256), and
presents a reviewable diff before saving into the persistent workspace.
External AI connectors are disabled by default; any transmission of local code
to an external AI service requires explicit per-action approval.

### 7. Persistent workspace, preview, terminal

- **Workspace (`WorkspaceStorage`)**: local directory with path containment,
  atomic writes, autosave and version snapshots; files are never stored inside
  analyzed target trees unless the user explicitly chooses that directory.
- **Preview**: dedicated page for rendered Markdown, HTML, text and UI
  mockups; untrusted HTML scripts are inert unless the user explicitly enables
  sandboxed preview.
- **Terminal (`WorkspaceTerminal`)**: user-initiated local commands with cwd
  confined to the workspace, explicit command confirmation, and an append-only
  audit log. The terminal is a workbench capability and is never exposed to
  MCP or invoked by analysis.

### 8. Dependencies and packaging

Core keeps `dependencies = []`. Workbench-only dependencies may be declared
under a separate optional extra (`[project.optional-dependencies] workbench`)
after an explicit dependency and license review; a stdlib-only local shell is
preferred where practical. Adding a mandatory runtime dependency to core is
not permitted by this ADR.

### 9. Delivery rules

Each capability lands in a small, reversible branch from `main` with a
Conventional commit, dedicated page + settings section, coverage declaration,
golden tests, ≥95% coverage, clean `ruff` and `mypy`, CI 8/8 and a merge commit.
The authoritative capability inventory, page map and phase order are in
[docs/ROADMAP.md](../docs/ROADMAP.md).

## Consequences

- All requested capabilities have a concrete seam and page without weakening
  the shipped security engine or MCP laws.
- Dual-layer separation adds an explicit import-direction guard and optional
  packaging complexity.
- OAuth providers add account/token handling and provider lifecycle duties;
  limiting scopes and keeping tokens in the OS keychain contains the risk.
- Conversion fidelity is bounded and declared; the workbench surfaces
  unsupported constructs rather than emitting misleading translations.

## Alternatives considered

| Alternative | Reason rejected |
|---|---|
| VS Code-like monolithic editor with plugins | Conflicts with the requested simple, accessible, lightweight product shape. |
| Expose edit/terminal/account tools through MCP | Breaks the strictly read-only MCP law and the human-approval boundary. |
| Mandatory cloud account before local analysis | Breaks offline-first determinism and stdlib-only core. |
| Promise lossless arbitrary language translation | Not sound; coverage and fidelity must be declared per converter pair. |
