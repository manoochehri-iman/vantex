# Layer 1 design: provable findings, optional extensions, MCP

- **Status:** Implemented (Layer 1, 2026-12-24)
- **Date:** 2026-12-24
- **Scope:** B1 (evidence core + extensibility), first Python-first 🔴 security rules, B5 (MCP `scan` / `attack_path` / `diff`)
- **Non-goal:** changing any existing v0 report, CLI default, warning code, section registry or JSON v1 key

This note defines the extension seams and contracts that let every future branch
(B1–B7) be added **optionally, independently and without rewriting the core**.
README prose is deliberately not updated here; readiness lives in the code and
in these contracts.

## 0. Guardrails (unchanged)

1. `vantex` core stays stdlib-only and deterministic. Optional capabilities are
   opt-in via an `AnalysisOptions` object or an explicit CLI/MCP flag; they add
   no mandatory runtime dependency.
2. Repository code is **data**, never executed, imported, installed or treated
   as instructions.
3. JSON v1 stays **additive only**. Default `analyze` output is byte-for-byte
   identical to v0. New keys appear only when an optional capability is enabled.
   A breaking change requires a separate decision and `schema_version: 2`.
4. `Detected != Analyzed`: a language table entry never implies a deep analyzer.
   Every capability publishes a `CoverageManifest` stating exactly what it does
   and does not cover.
5. "Proof" means **a machine-reproducible witness inside a declared model**,
   not a guarantee that software is secure. Every finding carries `rule_id`,
   `severity`, `confidence`, `source:line`, an ordered evidence chain and a
   verifier digest; `vantex verify` re-derives the witness from the source tree.
6. MCP follows three non-negotiable laws: human approval for any code change
   (the MCP tool set is strictly read-only), analyzed code handled as data,
   and no outbound transmission without explicit permission (no network code in
   core or MCP).

## 1. Extension architecture ("option-pazir" by construction)

All future branches attach to stable `Protocol` seams in `vantex.extensions`.
The core knows only the registry and the contracts, never concrete providers.

| Seam (`ExtensionKind`) | Contract | Future branches enabled |
|---|---|---|
| `discovery` | `DiscoveryExtension` | `.gitignore`, `.vantexignore`, `vantex.toml`, ignore/additional file sources |
| `language_profile` | `LanguageProfileExtension` | B3 inventory for JS/TS/Go/Rust/Java/SQL/Docker/CI, cross-language edges |
| `analyzer` | `AnalyzerExtension` | B2 symbol table, CFG/DFG, call graph, routes, DB surface, metrics; B1 cache/parallelism |
| `rule` | `RuleExtension` | B4 rule registry families, SARIF/CycloneDX/OSV mappings, policy rules |
| `output` | `OutputExtension` | B4/B7 SARIF 2.1.0, SPDX/CycloneDX SBOM, baseline/diff reports |
| `policy` | `PolicyExtension` | B4 zones ("public must not reach DB"), blast radius, hypothetical feature impact |
| `mcp_tool` | `MCPToolExtension` | B5 `explain`, `simulate`, `verify`, `policy_check` beyond the first three tools |
| `renderer` | `RendererExtension` | B6 Mermaid/DOT/HTML single-file map, clickable node inspector |

Each seam has a typed `Protocol` in `vantex.extensions` indexed by
`KIND_CONTRACTS`. `default_registry()` declares built-in v0 capabilities as
enabled-by-default descriptors (`DescriptorProvider`) and Layer 1 optional
capabilities as disabled-by-default descriptors.

`ExtensionRegistry` responsibilities:

- `register(provider)` validates a unique `ExtensionDescriptor` (`id`, `version`,
  `kind`, `capabilities`, `coverage_note`, `enabled_by_default`) and stores it.
- `get(kind, extension_id)` / `providers(kind)` return registered providers in
  deterministic order (sorted by `id`).
- `load_entry_points()` is **opt-in** and stdlib-only
  (`importlib.metadata.entry_points(group="vantex.extensions")`). External
  distributions can add branches without modifying `vantex` itself; when no
  extra distribution is installed the result is empty. Loading errors produce a
  structured warning rather than aborting a scan.
- `AnalysisOptions` is an additive, frozen dataclass:
  `include_directories`, `enabled_extensions`, `disabled_extensions`,
  `enabled_rule_ids`, `limits` (`max_files`, `max_bytes`, `max_findings`,
  `max_witness_steps`, `timeout_seconds`), `redaction: bool = True`.
  Every provider receives `(snapshot, options, registry)` and returns a typed
  artifact; no provider may mutate the snapshot.

Built-in v0 analyzers remain registered as default providers, so existing
behavior is preserved while new providers are pure additions.

## 2. Evidence, verifier and coverage contract

`vantex.evidence` (frozen dataclasses, deterministic `to_dict()`):

```text
EvidenceStep   { kind, node, edge, reason, path, line, snippet_digest }
EvidenceChain  { source: EvidenceStep, steps: tuple[EvidenceStep, ...],
                 sink: EvidenceStep, model: str }
Finding        { rule_id, title, severity, confidence, category,
                 source: SourceLocation, sink: SourceLocation,
                 evidence: EvidenceChain, verifier_digest,
                 limitations: tuple[str, ...], redacted: bool }
CoverageManifest { manifest_version, analyzer_version, languages,
                   rule_ids, node_kinds, edge_kinds, blind_spots }
VerificationResult { rule_id, verified, checks, verifier_digest, reason }
```

Rules:

- `verifier_digest` = SHA-256 of the canonical JSON of `(rule_id, chain,
  source:line, sink:line)`. The verifier recomputes the digest **and** re-reads
  the referenced source lines from disk, checking exact line digests, redaction
  format, path containment, endpoint alignment and AST parseability of the
  referenced Python files. A finding is `verified` only when all checks pass;
  otherwise `vantex verify` reports a mismatch and exits non-zero.
- `CoverageManifest` is attached to extended JSON output and to every MCP
  `scan` envelope. It names the model (`python-ast-taint-v1`), the exact rule
  IDs, file kinds, node/edge kinds and explicit blind spots (dynamic import,
  reflection, native extensions, non-Python files, cross-process flows).
- Confidence is a bounded enum (`low`, `medium`, `high`); no finding is emitted
  without a non-empty chain whose first step is a declared source and whose
  last step is a declared sink.

## 3. Python-first security model (`python-ast-taint-v1`)

Implemented with `ast` only, without executing code.

- **IR** (`vantex.ir`): `GraphNode`, `GraphEdge`, `CodeGraph` with `NodeKind`
  and `EdgeKind` enums, stable IDs (`path::[qualifier::]name@line`) and
  provenance (`path:line`). Deterministic ordering everywhere.
- **Sources**: `sys.argv`, `input()`, `os.environ[...]`, `os.getenv`,
  `request.args/form/json/data/headers/query_params`, `path_params`,
  `open(...).read()`, `socket.recv`, function parameters of route handlers.
- **Sinks**: `eval`/`exec`/`compile`, SQL string execution (`cursor.execute`,
  `session.execute`, `text(...)`), `os.system`/`os.popen`/
  `subprocess.*(shell=True)`, `pickle.loads`/`yaml.load` (unsafe),
  `open`/`Path.write_*` with untrusted path. SSRF URL sinks and
  secret-derived logging detection are deferred additive rule families and
  are outside the Layer 1 `CoverageManifest`.
- **Propagation**: conservative intraprocedural data-flow over assignments,
  f-strings, `%`/`+` formatting, `.format()`, joins, container literals and
  one-hop intra-module function calls; aliasing and attribute chains resolved
  by name. Implicit flows, reflection, `getattr` dispatch and cross-process
  data are **out of scope** and listed as blind spots, not guessed.
- **Redaction**: secret literals and tainted literal values are never included
  in output. Only `sha256` prefix, `path:line`, rule ID and witness shape are
  emitted (`redacted: true`).

First rule families (each with a golden fixture and a verifier test):

| ID | Family | Severity |
|---|---|---|
| `VX-PY-001` | Code injection (`eval`/`exec` on tainted input) | critical |
| `VX-PY-002` | SQL injection (tainted query string into execute) | critical |
| `VX-PY-003` | Command injection (`shell=True`, `os.system`) | critical |
| `VX-PY-004` | Unsafe deserialization (`pickle.loads`, unsafe `yaml.load`) | high |
| `VX-PY-005` | Hardcoded secret literal (redacted) | high |
| `VX-PY-006` | Path traversal (tainted path into file sink) | high |

## 4. MCP contract (`vantex.mcp`, stdio JSON-RPC 2.0)

Optional capability, stdlib-only, exposed as `vantex mcp serve` and
`vantex-mcp`. Same JSON v1 additive payload inside a tool envelope:

```json
{
  "protocol": "vantex-mcp/1",
  "scope": {"root": "...", "limits": {...}},
  "warnings": [],
  "coverage": {...},
  "result": {...}
}
```

Tools:

| Tool | Input | Output |
|---|---|---|
| `scan` | `path`, optional `options` | findings with witness + `CoverageManifest`, redacted |
| `attack_path` | `path`, optional `rule_id` | ordered source→sink chains with per-edge reasons |
| `diff` | `before` (snapshot JSON or path) and `after` (path) | `added`, `removed`, `unchanged` findings by stable `(rule_id, source:line, sink:line, verifier_digest)` |

Safety controls enforced before any analysis:

- Path containment resolves symlinks and refuses paths outside the declared
  root; default-ignore and `include_directories` rules are reused unchanged.
- Limits on file count, total bytes, findings, witness steps and wall time;
  exceeding a limit returns a structured `limit_exceeded` warning, never an
  unbounded payload.
- No tool accepts or applies code edits. No module in `vantex.mcp` imports a
  network client. Source code appears only inside JSON data fields and is never
  concatenated into prompts or instructions.

## 5. Mapping to later branches (all optional)

- **B1**: `analyzer` seam for cache/parallelism and baseline diff; `evidence`
  core + `vantex verify` in Layer 1.
- **B2**: Python `analyzer` providers for symbol table, routes, DB surface,
  standard metrics; rule providers for B4 families.
- **B3**: `language_profile` providers, one language per PR; `Detected` /
  `Inventory` / `Analyzed` recorded in `CoverageManifest`.
- **B4**: `rule`, `policy`, `output` seams (SARIF, SBOM, zones, blast radius,
  suppression with reason and expiry).
- **B5**: `mcp_tool` seam for `explain`, `simulate`, `verify`; LSP and GitHub
  Action consume the same contracts.
- **B6**: `renderer` seam; UI is a pure consumer of JSON/MCP with no analysis
  logic duplicated.
- **B7**: versioned rule registry with changelog + golden tests; optional
  `entry_points` allow external rule packs.

## 6. Delivery plan and acceptance criteria

Small, reversible PRs from `main`, each with merge commit, targeted tests before
commit, then full `pytest` + `ruff` + `mypy` before merge:

1. **PR 1 — `feat/extensions-and-evidence`**: `extensions.py`, `evidence.py`,
   `AnalysisOptions`, `CoverageManifest`, registry tests. Zero change to default
   `analyze` output.
2. **PR 2 — `feat/python-taint-and-verifier`**: `ir.py`, `security/` rules,
   `verification.py`, `vantex verify`, golden fixtures, redaction tests.
3. **PR 3 — `feat/mcp-server`**: `vantex.mcp` stdio server with `scan`,
   `attack_path`, `diff`, limits, path containment, redaction, protocol tests.
4. **`docs/extension-guides`**: typed seam contracts (`KIND_CONTRACTS`),
   built-in descriptors and contributor guide for adding providers
   (`docs/EXTENSION-GUIDES.md`). README refresh deferred until a release
   bundles the new capabilities.

Acceptance: ≥95% coverage, `ruff` and `mypy` clean, CI 8/8, all default v0
reports unchanged, every emitted finding is verified by `vantex verify`, no
raw secret in any output, and no core contract change without a new ADR.
