# VANTEX

VANTEX is a deterministic, standard-library-only repository analysis toolkit. It reads a local directory and reports structural metadata, documentation and test files, detected languages and formats, and static structural signals for Python code.

VANTEX is its own product with one CLI, one report registry and one JSON contract. Analysis is static and local: it never executes repository code, installs dependencies or modifies the target repository.

## Status

Implemented:

- Repository discovery with stable warning codes and `info` vs `warning` severity.
- Structural metadata (directories, depth, size, important/test/documentation files).
- Curated language registry (76 entries across code, data and docs).
- Section registry with four report levels (`simple`, `standard`, `medium`, `advanced`) and Markdown/JSON output (`schema_version: 1`).
- Python-only static import inventory, import cycles and branching-complexity hotspots via `ast`.

**Support levels are explicit:** a language being *detected* (filename/extension registry lookup) is not the same as being *deep analyzed*. Deep static analysis is currently Python-only (`.py`). Security analysis, sandboxing, remediation and non-Python analyzers are not implemented yet; see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/VANTEX.md](docs/VANTEX.md#known-limitations).

## Installation

Requirements: Python 3.10 or higher and pip. No external runtime dependencies.

```bash
python -m pip install .
python -m pip install -e ".[dev]"  # editable development install with tests
```

Installing declares the `vantex` console command; `python -m vantex` also works directly from the source tree.

## Command line

```bash
python -m vantex analyze .
python -m vantex analyze . --level simple
python -m vantex analyze . --level medium
python -m vantex analyze . --level advanced
python -m vantex analyze . --format json
python -m vantex analyze . --output report.md
python -m vantex analyze . --include-dir build --include-dir dist
```

Exit codes: `0` success, `2` user error (short stderr diagnostic, no traceback). `--format json` emits `"schema_version": 1` as its first key; within version 1 the contract is additive only.

## Python API

```python
from pathlib import Path

from vantex.languages.detector import LanguageDetector
from vantex.repository.discovery import RepositoryDiscovery
from vantex.repository.metadata import RepositoryMetadataAnalyzer

snapshot = RepositoryDiscovery().discover(Path("."))
metadata = RepositoryMetadataAnalyzer().analyze(snapshot)
report = LanguageDetector().detect(snapshot)

print("Files:", snapshot.file_count)
print("Test files:", [file.path for file in metadata.test_files])
print("Languages:", [(item.language, item.file_count) for item in report.languages])
print("Data & docs:", [(item.language, item.file_count) for item in report.data_and_docs])
```

## Documentation

- [docs/VANTEX.md](docs/VANTEX.md) — full API, CLI contract, JSON v1 contract, warning/section registries, runnable examples and known limitations.
- [docs/LANGUAGES.md](docs/LANGUAGES.md) — full 76-entry language registry table (kept in sync by tests).
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — runtime architecture, support-level model and guardrails.
- [ADR/0001-standalone-vantex.md](ADR/0001-standalone-vantex.md) — why VANTEX became an independent product.
- [CHANGELOG.md](CHANGELOG.md) — release history.

## Testing

```bash
python -m pytest
python -m ruff check .
python -m mypy
```

`tests/test_documentation_examples.py` runs every fenced Python example in `README.md` and `docs/VANTEX.md` and checks that the language, section and warning tables stay in sync with their registries.

## Repository structure

```text
src/vantex/       # package (stdlib-only runtime)
tests/            # test suite and registry/documentation guards
docs/             # status, language registry, architecture
ADR/              # architecture decision records
.github/workflows # CI: Python 3.10-3.14 Ubuntu + 3.14 Windows, Ruff/mypy, wheel smoke
pyproject.toml
LICENSE
README.md
```

## License

MIT. See [LICENSE](LICENSE).
