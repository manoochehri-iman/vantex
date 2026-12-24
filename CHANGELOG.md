# Changelog

All notable changes to VANTEX are recorded here. The project uses Semantic Versioning and keeps the JSON report contract additive within `schema_version: 1`.

## 0.1.0 — 2026-12-24

First standalone release, imported cleanly from `main` of `eight-queens-genetic-algorithm` at `1261496` (PRs #34–#49).

- Repository discovery with stable `WarningCode` registry, `info`/`warning` severity, custom ignores and `include_directories` / `--include-dir NAME`.
- Structural metadata: directories, depth, size, largest/important/test/documentation files.
- Curated language registry with 76 entries across code, data and docs (`docs/LANGUAGES.md`), with a registry-sync test.
- Section registry (15 sections), four audiences (`simple`, `standard`, `medium`, `advanced`), Markdown and JSON output with `"schema_version": 1` as the first key and an additive-only v1 contract.
- Demand-driven report context: Python `ast` analysis runs only for sections that need it, with a conservative fallback for unknown/custom `SectionDefinition` entries.
- Python-only static import inventory, import cycles (iterative Tarjan SCC) and branching-complexity hotspots.
- CLI exit codes `0`/`2`, module entry point `python -m vantex`, console command `vantex`.
- CI on Ubuntu (Python 3.10–3.14) and Windows (Python 3.14), Ruff, mypy and installed-wheel smoke check.
- Documentation: `README.md`, `docs/VANTEX.md`, `docs/LANGUAGES.md`, `docs/ARCHITECTURE.md`, `ADR/0001-standalone-vantex.md`.

Support levels remain honest: languages are *detected* by registry lookup; *deep static analysis* is currently Python-only.
