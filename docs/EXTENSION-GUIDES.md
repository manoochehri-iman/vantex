# Extension guide: adding optional capabilities

VANTEX is stdlib-only and deterministic. Every future branch attaches through a
stable optional seam; the core does not import concrete optional providers.
Readiness lives in `vantex.extensions` (`KIND_CONTRACTS`, `AnalysisOptions`,
`ExtensionRegistry`, `default_registry`) and in `vantex.evidence`.

## Seams

| `ExtensionKind` | Protocol | Required method |
|---|---|---|
| `discovery` | `DiscoveryExtension` | `discover(snapshot, options, registry)` |
| `language_profile` | `LanguageProfileExtension` | `profile(snapshot, options, registry)` |
| `analyzer` | `AnalyzerExtension` | `analyze(snapshot, options, registry)` |
| `rule` | `RuleExtension` | `evaluate(snapshot, options, registry)` |
| `output` | `OutputExtension` | `render(snapshot, options, registry)` |
| `policy` | `PolicyExtension` | `check(snapshot, options, registry)` |
| `mcp_tool` | `MCPToolExtension` | `call(snapshot, options, registry)` |
| `renderer` | `RendererExtension` | `render(snapshot, options, registry)` |
| `page` | `PageExtension` | `page()` (optional workbench, [ADR 0002](../ADR/0002-workbench-architecture.md)) |

Every provider exposes an `ExtensionDescriptor` with a unique `id`, `version`,
`kind`, `capabilities`, `coverage_note` and `enabled_by_default`. Providers
receive `(snapshot, options, registry)`, return a typed artifact and never
mutate the snapshot. `default_registry()` declares built-in v0 capabilities as
enabled-by-default descriptors and Layer 1 optional capabilities as
disabled-by-default descriptors.

## Adding a provider

1. Implement the protocol for your seam and set `enabled_by_default=False`
   unless it is a drop-in v0 replacement.
2. Register it in-process with `registry.register(provider)`, or ship it as a
   separate distribution with:
   ```toml
   [project.entry-points."vantex.extensions"]
   my_provider = "my_package.module:provider_factory"
   ```
   External providers load only when `ExtensionRegistry.load_entry_points()` is
   explicitly called. Loading errors become `ExtensionWarning` records.
3. Gate activation with `AnalysisOptions` (`enabled_extensions`,
   `disabled_extensions`, `enabled_rule_ids`, `limits`, `redaction`).
4. Publish a `CoverageManifest` naming languages, file kinds, rule IDs,
   node/edge kinds and explicit blind spots. `Detected` never implies `Analyzed`.
5. Keep JSON v1 additive: default `analyze` output stays byte-for-byte
   identical to v0. Breaking changes require explicit approval and
   `schema_version: 2`.
6. Emit findings only with `make_finding()` and a nonempty ordered evidence
   chain. Store text fragments as `snippet_digest` (SHA-256 prefix), never raw
   source or secret literals.
7. Add golden fixtures and verifier tests (`vantex verify`), keep coverage
   >= 95%, `ruff` and `mypy` clean, and never execute analyzed code or add
   outbound network transmission.

Runnable in-tree registration example:

```python
from vantex.extensions import (
    AnalysisOptions,
    ExtensionDescriptor,
    ExtensionKind,
    ExtensionRegistry,
)


class CustomRule:
    descriptor = ExtensionDescriptor(
        id="acme.custom_rule",
        version="1.0.0",
        kind=ExtensionKind.RULE,
        capabilities=("acme-rule-v1",),
        coverage_note="Example provider, no analysis performed",
        enabled_by_default=False,
    )

    def evaluate(self, snapshot, options, registry):
        return {"files": snapshot.file_count, "enabled": self.descriptor.id in options.enabled_extensions}


registry = ExtensionRegistry([CustomRule()])
options = AnalysisOptions(enabled_extensions=frozenset({"acme.custom_rule"}))
assert [d.id for d in registry.descriptors(options=options)] == ["acme.custom_rule"]
```

## Local checks

```bash
python -m pytest --cov=vantex --cov-report=term --cov-fail-under=95 -q
python -m ruff check . --output-format concise
python -m mypy
```
