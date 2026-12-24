# VANTEX

VANTEX is an independent repository-analysis toolkit. It reads a local directory, summarises its structure, test files, documentation and detected languages, and is designed to grow into a broader static analysis platform.

## Current status

VANTEX currently implements repository discovery, structural metadata analysis, a curated language registry, registry-driven report sections for four audiences, a standard-library-only Python import inventory, and static structural signals (import cycles and branching complexity). Import inventory and structural signals are **Python-only**: they parse `.py` files with `ast` and do not inspect imports or structure in other languages. Security analysis, sandboxing, remediation and advanced reporting are **not** implemented.

| Capability | Status |
|---|---|
| Repository discovery | Implemented |
| Structural metadata | Implemented |
| Language registry | Implemented |
| Report sections and audience levels | Implemented |
| Python import inventory | Implemented |
| Static structural signals for Python (import cycles, branching complexity) | Implemented |
| Static linters, security, sandboxing, remediation, advanced reporting | Not implemented |

`vantex analyze <path>` exposes these capabilities, with `--level simple`, `--level standard` (default), `--level medium` and `--level advanced`. The same data is available through the Python API as immutable dataclasses.

VANTEX is self-contained and distributed independently: it has no external runtime dependencies, and its tests use only temporary paths rather than any surrounding repository layout. These invariants are guarded by `tests/test_vantex_independence.py`.

The current runtime architecture and guardrails are documented in [ARCHITECTURE.md](ARCHITECTURE.md). Support levels are intentionally explicit: **detected** means the filename/extension matched the curated language registry (`docs/LANGUAGES.md`); **deep static analysis** currently means Python-only AST analysis (import inventory, import cycles, branching complexity). Detection is not the same as analysis.

## Installation

From the repository root:

```bash
python -m pip install .           # user install
python -m pip install -e ".[dev]" # editable development install with tests
```

No external runtime dependencies are required. Installing the package declares the `vantex` console command; `python -m vantex` works directly from the source tree without installing console scripts (useful if an existing editable environment is stale).

## Command line

```bash
vantex analyze .                  # standard report to stdout (after install)
python -m vantex analyze .        # equivalent module invocation
vantex analyze . --level simple   # short version for non-technical users
vantex analyze . --level medium   # standard + import summary
vantex analyze . --level advanced # imports, cycles and branching complexity
vantex analyze . --format json    # machine-readable output (any level)
vantex analyze . -o report.md     # write it to a file
vantex analyze . --include-dir build --include-dir dist
                                  # scan named default-ignored directories
```

`--format json` emits one JSON object whose first key is `"schema_version"` (integer `1`), followed by the selected section names, with the same contents and level filtering as the Markdown report. Warnings include `code`, `path`, `severity` and `message`. The Python equivalent is `build_json_report(snapshot, sections_for("medium"))` from `vantex.reporting`.

### JSON contract (version 1)

`schema_version` is emitted by `build_json_report` at every level (`simple`, `standard`, `medium`, `advanced`) and for custom section lists; it is always the first key in the payload. Markdown output does not contain it.

Within major version `1`, the contract is stable and **additive only**: section names, their order, and existing key names and value types do not change; new keys, sections or values may be added. Removing or renaming a section or key, changing a value's type, or changing the meaning of an existing value is a breaking change and requires bumping `schema_version` to `2`. `summary.warnings` (real `warning`-severity entries only) and `summary.skipped_items` are version 1 semantics. `SECTION_REGISTRY` remains the single source of truth for section names in both formats, and registry-driven tests keep the documented tables in sync; no separate JSON Schema file is maintained.

Exit codes are the same for `vantex` and `python -m vantex`:

| Code | Meaning |
|---|---|
| `0` | Success: report printed to stdout or written to `--output` |
| `2` | User error: invalid arguments, missing or non-directory path, or unwritable `--output` |

User errors print a short diagnostic to stderr and no Python traceback. The Python API `vantex.cli.main(argv)` returns the same code.

The report is deterministic: files, directories, depth, size, important/test/documentation files, code and data/docs counts, and the sorted discovery warnings. Abridged real output from this repository on 2026-12-23:

```text
# VANTEX repository report

## Summary

- Files: 59
- Directories: 14
- Maximum depth: 3
- Important files: 4
- Test files: 24
- Documentation files: 2
- Detected files: 56
- Undetected files: 3
- Warnings: 0
- Skipped items: 20

## Languages

| Language | Files | Percentage |
|---|---:|---:|
| Python | 52 | 92.86% |

## Data & docs

| Language | Files | Percentage |
|---|---:|---:|
| Markdown | 2 | 3.57% |
| TOML | 1 | 1.79% |
| YAML | 1 | 1.79% |
```

The counts reflect that snapshot and change as the repository changes.

## Usage

```python
from pathlib import Path

from vantex.languages.detector import LanguageDetector
from vantex.repository.discovery import RepositoryDiscovery, WarningCode
from vantex.repository.metadata import RepositoryMetadataAnalyzer

snapshot = RepositoryDiscovery().discover(Path("."))

print("Files:", snapshot.file_count)
print("Extensions:", snapshot.extension_counts)
print("Warnings:", [warning.message for warning in snapshot.warnings])
print("Ignored directories:", [
    warning.path
    for warning in snapshot.warnings
    if warning.code is WarningCode.IGNORED_DIRECTORY
])

metadata = RepositoryMetadataAnalyzer().analyze(snapshot)
print("Directories:", metadata.directory_count)
print("Maximum depth:", metadata.maximum_depth)
print("Test files:", [file.path for file in metadata.test_files])
print("Documentation:", [file.path for file in metadata.documentation_files])
print("Important files:", [file.path for file in metadata.important_files])

report = LanguageDetector().detect(snapshot)
print("Code languages:")
for item in report.languages:
    print(f"{item.language}: {item.file_count} ({item.percentage}%)")
print("Data & docs:")
for item in report.data_and_docs:
    print(f"{item.language}: {item.file_count} ({item.percentage}%)")
print("Undetected files:", report.undetected_files)
```

### Custom ignores

```python
from pathlib import Path

from vantex.repository.discovery import RepositoryDiscovery

discovery = RepositoryDiscovery(
    ignored_directories={"generated", "vendor"},
    ignored_files={"secrets.env"},
)
snapshot = discovery.discover(Path("."))
```

Custom sets **extend** the defaults; they never remove them. Passing an empty set still keeps the defaults. Files ending in `.pyc` and directories ending in `.egg-info` are always ignored.

### Including default-ignored directories

`include_directories` removes named defaults from `DEFAULT_IGNORED_DIRECTORIES` for one `RepositoryDiscovery` instance. The CLI exposes this as repeatable `--include-dir NAME`, where `NAME` is a directory basename such as `build` or `dist` (not a path or a glob). An explicit `ignored_directories` set passed by the caller still wins over `include_directories`; unknown names raise `ValueError` (exit code `2` on the CLI, with a short stderr diagnostic and no traceback). Symlinks, `.pyc` files, `.egg-info` suffixes and `DEFAULT_IGNORED_FILES` remain skipped, and nested ignored directories inside an included directory still produce `info`-severity skips.

```python
from pathlib import Path

from vantex.repository.discovery import RepositoryDiscovery

discovery = RepositoryDiscovery(include_directories={"build", "dist"})
snapshot = discovery.discover(Path("."))
```

The matching CLI invocation is `vantex analyze . --include-dir build --include-dir dist`.

## Language registry

All detection comes from one curated registry in
`LanguageDetector.LANGUAGE_REGISTRY`. Each entry has a category (`code`,
`data` or `docs`), zero or more extensions, zero or more special filenames,
and a note when an extension is ambiguous. The full registry table lives in
[LANGUAGES.md](LANGUAGES.md); `languages` contains only `code` entries and
`data_and_docs` contains `data` and `docs` entries.

To add a language, add one `LanguageDefinition` row, add a detection test,
and update the table in `docs/LANGUAGES.md`. A test keeps that table in sync
with the registry.

## Warning registry

Every skipped or unreadable path produces a `DiscoveryWarning` with a stable `code`, the relative `path`, an optional `detail`, and a `message` rendered from `WARNING_REGISTRY`. The printed text is unchanged; the code is the durable contract, so filtering never depends on prose. Severity (`WarningSeverity.INFO` or `WarningSeverity.WARNING`) is derived from the registry: expected skips are `info`, while unreadable paths are `warning` because the snapshot is incomplete.

| Code | Message template | Severity |
|---|---|---|
| `unreadable-directory` | `Unreadable directory skipped: {path}` | warning |
| `symlinked-directory` | `Symlinked directory skipped: {path}` | info |
| `ignored-directory` | `Ignored directory skipped: {path}` | info |
| `ignored-file` | `Ignored file skipped: {path}` | info |
| `non-regular-file` | `Non-regular file skipped: {path}` | info |
| `unreadable-file` | `Unreadable file skipped: {path} ({detail})` | warning |

In `standard`, `medium` and `advanced`, the summary reports `- Warnings: <warning count>` and `- Skipped items: <info count>`; `## Warnings` lists only `warning`-severity entries (`_None._` when there are none). In JSON, `summary.warnings` and `summary.skipped_items` carry those counts, while `warnings[]` keeps every entry with its `code`, `path`, `severity` and `message` for auditing. A clean repository therefore reports `Warnings: 0` and `Skipped items: N`. The `simple` level keeps its grouped skipped-item counts.

Adding a new warning means one registry row plus the call site that emits it; no CLI, test or downstream consumer has to change. Severity is data in the registry, not a field on the warning, so changing or adding a classification later is also a one-row edit. A test keeps this table in sync with `WarningCode` and checks the severity map.

## Report levels

One core, four audiences. Use `vantex analyze . --level <level>`:

| Audience | Level | What they get |
|---|---|---|
| Non-technical people | `simple` | A plain-language snapshot (main language, test/doc counts), languages and one-line skipped-item counts; no file lists or raw warning paths |
| Junior | `standard` | The full default report, including file lists |
| Medium | `medium` or API | The standard report plus a Python import summary (counts and top-level external packages, no full edge list) |
| Senior | `advanced` or API | Everything above, plus the full internal import edges, external package list, Python import cycles and branching-complexity hotspots |

`standard` is the default, so the warning/skipped-item counts and the warning-only `## Warnings` section appear in the default report. The Python API (`ImportAnalyzer().analyze(snapshot)`) returns the same import data for tooling and tests.

For `simple`, the profile sentences and grouped warning counts are derived only from detected file counts and `DiscoveryWarning.code`; no interpretation or quality judgement is added. In JSON the same data appears under `plain_profile` and `plain_warnings` (`ignored_items_skipped`, `other_items_skipped`), while the raw warning list remains under `warnings` in the other levels.

## Report sections

The CLI report is assembled from `SECTION_REGISTRY`. Each section has a stable `name`, a display `title`, and a renderer that receives a shared `ReportContext`. The registered order is:

| Name | Title | Levels |
|---|---|---|
| `plain_summary` | At a glance | simple |
| `plain_profile` | What this looks like | simple |
| `summary` | Summary | standard, medium, advanced |
| `languages` | Languages | all |
| `data_and_docs` | Data & docs | standard, medium, advanced |
| `important_files` | Important files | standard, medium, advanced |
| `test_files` | Test files | standard, medium, advanced |
| `documentation_files` | Documentation files | standard, medium, advanced |
| `warnings` | Warnings | standard, medium, advanced |
| `plain_warnings` | Warnings | simple |
| `import_summary` | Import summary | medium, advanced |
| `internal_imports` | Internal imports | advanced |
| `external_packages` | External packages | advanced |
| `import_cycles` | Import cycles | advanced |
| `branching_complexity` | Branching complexity | advanced |

Adding a section needs one `SectionDefinition` plus its renderer; no CLI or existing section changes. A test keeps this table in sync with the registry.

```python
from pathlib import Path

from vantex.reporting import SECTION_REGISTRY, SectionDefinition, build_report
from vantex.repository.discovery import RepositoryDiscovery


def render_custom(context):
    return [f"- custom: {context.snapshot.file_count}"]


snapshot = RepositoryDiscovery().discover(Path("."))
custom = SectionDefinition("custom", "Custom", render_custom)
report = build_report(snapshot, (*SECTION_REGISTRY, custom))
assert "## Custom" in report
```

## Data model

- `RepositorySnapshot` holds the root path, the sorted tuple of `RepositoryFile` entries (`path`, `extension`, `size_bytes`), the derived `file_count` and `extension_counts`, and a sorted tuple of `DiscoveryWarning` entries for skipped or unreadable paths.
- `RepositoryMetadata` holds directory count, maximum depth, total size, largest files, important files, test files and documentation files.
- `LanguageReport` holds total/detected file counts and the per-language counts with percentages.
- `ImportReport` holds the Python files found, deduplicated `ImportEdge` entries (`source`, `target`, `internal`), sorted top-level external module names, and sorted files whose source could not be parsed.
- `StructureReport` holds sorted import-cycle groups (`tuple[tuple[str, ...], ...]`, found via iterative Tarjan SCC on the import graph) and up to 10 `FunctionComplexity` entries (`file`, `function`, `line`, `score`) ordered by descending score. `StructureAnalyzer(complexity_limit=...)` produces it from a snapshot using only `ast`.

Discovery does not depend on Git, sorts its output, and returns immutable objects.

Important files are matched against the explicit `RepositoryMetadataAnalyzer.IMPORTANT_FILENAMES` set, extended by case-insensitive `Dockerfile`, `Containerfile`, `Makefile` and `GNUmakefile` names with an exact basename or a dot-separated suffix (for example `Dockerfile.prod`); extend the set if your project uses other manifests. Documentation files are known basenames such as `README` or `CHANGELOG` with `.md`, `.rst`, `.txt` or no extension anywhere, plus other `.md`/`.rst` files at the repository root or under `docs`/`documentation`; a source file such as `src/changes.py` is not documentation. Files under test-support directories such as `fixtures` or `__mocks__` are excluded from both the test and documentation lists; generic `helper`/`util` modules inside test directories are also excluded from the test list.

## Known limitations

- Unreadable directories and files are skipped and recorded in `RepositorySnapshot.warnings` with `warning` severity; they are not included in `files`. A snapshot can still be incomplete, but never silently.
- Ignored directories (including `build` and `dist`), symlinks, `.pyc` files and custom-ignored files are excluded, but each skipped path is recorded in `warnings` with `info` severity; a symlinked directory is reported with code `symlinked-directory` and the message `Symlinked directory skipped`. Custom ignore patterns are merged with the defaults and cannot unignore a default name; use `include_directories` or `--include-dir NAME` to scan a named default-ignored directory on purpose, while explicit `ignored_directories` still take precedence. `.egg-info` suffixes, `.pyc` files and symlinks are still skipped inside an included directory.
- Language detection is a deterministic registry lookup, not content analysis. `languages` contains only `code` entries; `data_and_docs` contains `data` and `docs` entries such as JSON, YAML, TOML and Markdown. Ambiguous extensions such as `.h` → C, `.m` → Objective-C, `.pl` → Perl and `.v` → V use a single fixed mapping recorded in the registry. `Dockerfile`/`Containerfile` names are matched case-insensitively with an exact basename or a dot-separated suffix (for example `Dockerfile.prod`), so `DockerfileHelper.java` is detected as Java, not Dockerfile. Percentages are computed over all detected files and rounded per entry, so they do not always sum to exactly 100%.
- Python import analysis uses the standard-library `ast`, not runtime imports. Only `.py` files are analyzed; imports and structure in other languages are not inspected. An import is internal when its longest matching module prefix is a local Python file; a `src/` prefix is stripped, and `from . import x` resolves against the containing package. Files that cannot be parsed are listed in `ImportReport.unparsed_files` and do not abort the analysis. Detection is static and does not prove that a dependency is actually used.
- `StructureAnalyzer` reports static import cycles and a simple branching score (1 + decision nodes, boolean operands, comprehension filters and `match_case` branches, excluding nested function/class bodies) over `.py` files only. It is not a cyclomatic-complexity standard, a linter, or a quality judgement; dynamic imports are not followed, and files that cannot be parsed are skipped. `complexity_limit` must be a non-negative `int`.
- `RepositoryMetadataAnalyzer` requires a `RepositorySnapshot` and a non-negative integer `largest_files_limit`; invalid inputs raise `TypeError` or `ValueError`.

## Running the tests

```bash
python -m pytest tests/test_vantex -q
```

`tests/test_documentation_examples.py` discovers every fenced `python` block in `README.md` and `docs/VANTEX.md` and runs each one as a subprocess, so runnable examples stay executable. It also checks that the language table in `docs/LANGUAGES.md` and the section and warning tables in this file stay in sync with their registries.
