# ADR 0001: VANTEX as an independent product

- **Status:** Accepted
- **Date:** 2026-12-24
- **Deciders:** Iman (project owner)

## Context

VANTEX was developed inside `eight-queens-genetic-algorithm`, a public repository whose name and `1.0.0` distribution describe a genetic-algorithm N-Queens solver. VANTEX reached a stable v0 (Phase 3 / DoD closed, `343 passed`, 97.53% coverage, CI 8/8) with a self-contained `src/vantex` package, zero external runtime dependencies and an explicit independence guard test (`tests/test_vantex_independence.py`).

The planned direction for VANTEX — a deterministic software-structure and security-mapping engine with MCP access for agents — is a distinct product with its own identity, release cadence and contract. Keeping it in the eight-queens distribution would misrepresent the package, couple its CI and version number to unrelated packages, and impede future expansion.

## Decision

1. VANTEX is split into its own public repository with a **clean initial commit** taken from `main = 1261496baf4e6922f226b1efe6633a5484e2e491` of the original repository. **No history is rewritten in either repository.**
2. The original repository is **archived, not deleted**: its code, README, releases and commit history stay publicly readable and cloneable, while active development stops there. A short notice points readers to the new repository.
3. The standalone distribution is named `vantex`, starts at `0.1.0`, declares only the `vantex` console script, and keeps `dependencies = []` for the core package.
4. All existing capabilities and contracts are preserved unchanged on import: discovery, warning/selection registries, 76-language registry, 15-section registry, four levels, Markdown/JSON output, JSON `schema_version: 1` (additive-only within v1), CLI exit codes `0`/`2`, demand-driven context and custom-section fallback.
5. Tests, docs and CI are adapted only to remove references to the two retired sibling packages (`queens_ga`, `project_updates`); no analysis behavior is weakened.

## Consequences

- VANTEX has its own identity, versioning, CI and release path; expansion can proceed without touching unrelated packages.
- The original repository remains available as a historical artifact, reversible via unarchive, with no loss of provenance.
- Future capability work must respect the guardrails in [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md): stdlib-only core, no execution of analyzed code, `Detected != Analyzed`, additive JSON v1 until an explicit major bump, small reversible PRs with merge commits, no history rewrite.

## Non-goals of this ADR

This decision does not approve new analyzers, security rules, MCP tools or a UI. Those require separate design notes and explicit acceptance criteria.
