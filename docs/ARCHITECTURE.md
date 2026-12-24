# VANTEX architecture

This document describes the current VANTEX implementation as shipped on `main`.
It is a factual architecture note, not a roadmap.

## Product boundary

VANTEX is a standalone product with one public surface:

- CLI: `vantex analyze ...`, `vantex verify ...`, `vantex mcp serve ...` and
  `python -m vantex ...` (`src/vantex/cli.py`)
- Python API: discovery, metadata, language detection, import/structure
  analyzers, report builders, optional extension registry, evidence/verifier
  and Python taint analyzer (`src/vantex/`)
- Output contract: Markdown sections and additive JSON `schema_version: 1`
  (`src/vantex/reporting.py`), plus opt-in `findings`/`coverage`/`extensions`
  keys and the read-only MCP envelope (`vantex.mcp`)
- Extension contracts: [docs/DESIGN-LAYER-1.md](DESIGN-LAYER-1.md) and
  [docs/EXTENSION-GUIDES.md](EXTENSION-GUIDES.md)

VANTEX is self-contained: it has no external runtime dependencies and its tests
do not depend on any surrounding repository layout, enforced by
`tests/test_vantex_independence.py`.

## Runtime flow

```text
path / CLI args
  -> RepositoryDiscovery.discover()      # src/vantex/repository/discovery.py
  -> RepositorySnapshot                  # files + warnings
  -> sections_for(level)                 # src/vantex/reporting.py
  -> _build_context(snapshot, sections)  # demand-driven
       -> RepositoryMetadataAnalyzer     # always
       -> LanguageDetector               # always
       -> ImportAnalyzer + StructureAnalyzer  # only when Python analysis is needed
  -> build_report / build_json_report
```

The CLI only parses arguments, handles user errors (exit code `2`), selects a
level/format, and writes output. It does not contain analysis logic.

## Core components

### 1. Repository discovery (`src/vantex/repository/`)

`RepositoryDiscovery` walks a local directory with `os.walk`, returns a sorted
immutable `RepositorySnapshot`, and records skipped paths as
`DiscoveryWarning` entries. Warnings carry a stable `WarningCode` and a
registry-derived `WarningSeverity` (`info` for expected skips, `warning` for
real read problems). Discovery never follows symlinked directories and never
depends on Git.

### 2. Repository metadata (`src/vantex/repository/metadata.py`)

`RepositoryMetadataAnalyzer` derives structural facts from a snapshot:
directories, depth, total size, largest/important/test/documentation files.
It uses explicit filename rules and conservative test/documentation
classification; it does not execute code.

### 3. Language detection (`src/vantex/languages/detector.py`)

`LanguageDetector` maps files through a curated, deterministic
`LANGUAGE_REGISTRY` (extensions and special names). The full registry is
documented in `docs/LANGUAGES.md`. Detection is registry lookup, not content
analysis.

### 4. Python deep analysis (`src/vantex/imports.py`, `src/vantex/structure.py`)

These are the only deep analyzers today:

- `ImportAnalyzer` (stdlib `ast`): Python files, import edges,
  internal/external classification, external module names, unparsed files.
- `StructureAnalyzer` (stdlib `ast`): import cycles (iterative Tarjan SCC) and
  simple branching-complexity hotspots. It accepts an optional `ImportReport`
  to avoid recomputing imports.

Both are Python-only and static (`.py` files only, no runtime import/loading).

### 5. Reporting (`src/vantex/reporting.py`)

`SECTION_REGISTRY` is the single source of truth for section names, titles,
Markdown rendering, and JSON data. Report levels are fixed:

- `simple`: plain summary/profile, languages, plain warnings.
- `standard`: summary, languages, data & docs, important/test/docs files,
  warnings.
- `medium`: standard + import summary.
- `advanced`: full registry (includes Python internal/external imports, cycles,
  branching complexity).

`_build_context()` is demand-driven: metadata and language detection always run;
Python import/structure analysis runs only when selected sections need it.
Known non-Python sections skip AST work. Unknown/custom sections take the
conservative path and still receive computed Python analysis, preserving
backward-compatible custom `SectionDefinition` behavior.

## Support levels (honest model)

| Level | Meaning | Current scope |
|---|---|---|
| Detected | File is recognized by `LANGUAGE_REGISTRY`. | Languages/formats listed in `docs/LANGUAGES.md`. |
| General repository facts | Counted in discovery/metadata/language totals. | All discovered files. |
| Deep static analysis | Analyzer computes language-specific structure. | Python only (`.py`): import inventory, import cycles, branching complexity. |

`Detected` is not the same as `Deep static analysis`. A language can be present
in the registry without having a dedicated analyzer.

## Contracts and invariants

- **JSON v1**: top-level `schema_version` is integer `1` and is always first.
  Within v1, changes are additive only. Removing/renaming keys or sections,
  changing types, or changing meaning requires a schema major bump.
- **Section stability**: section names/order and existing field semantics are
  compatibility contracts; registry-driven tests keep docs and code in sync.
- **CLI stability**: exit code `0` success, `2` user error with short stderr
  diagnostic and no traceback.
- **Determinism**: discovery and reports sort paths/items; same input yields the
  same output.
- **No runtime side effects**: analysis reads files; it does not execute
  repository code, install dependencies, or modify the target repository.
- **Stdlib-only runtime**: project runtime dependencies are empty (`[]`).

## Guardrails for future changes

These are recorded decisions for later work, not active implementation:

- Keep Python analysis fully capable; do not weaken it for genericity.
- Keep one VANTEX product/CLI/report/discovery core.
- Extension seams are limited to the typed contracts in `vantex.extensions`;
  workbench capabilities attach outside core per [ADR 0002](../ADR/0002-workbench-architecture.md).
- Do not treat "detected language" as "analyzed language" in docs or reports.
- Any new analyzer/language support needs an explicit design note first
  (value, accuracy level, limits, tests, docs, stdlib/dependency impact).
- Any report/JSON contract change needs an explicit decision before code.
- Prefer small, reversible PRs from `main`; never rewrite history.
