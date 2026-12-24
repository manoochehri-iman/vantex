"""Versioned, additive Python rule registry for VANTEX."""

from __future__ import annotations

from dataclasses import dataclass

from vantex.evidence import (
    DEFAULT_BLIND_SPOTS,
    Confidence,
    CoverageManifest,
    Severity,
)


@dataclass(frozen=True, slots=True)
class RuleSpec:
    rule_id: str
    title: str
    severity: Severity
    confidence: Confidence
    category: str
    note: str


RULES: tuple[RuleSpec, ...] = (
    RuleSpec(
        "VX-PY-001",
        "Tainted value passed to code execution",
        Severity.CRITICAL,
        Confidence.HIGH,
        "code_injection",
        "A declared untrusted source reaches eval, exec or compile.",
    ),
    RuleSpec(
        "VX-PY-002",
        "Tainted value passed to SQL execution",
        Severity.CRITICAL,
        Confidence.MEDIUM,
        "sql_injection",
        "A declared untrusted source reaches a SQL execution call.",
    ),
    RuleSpec(
        "VX-PY-003",
        "Tainted value passed to shell command",
        Severity.CRITICAL,
        Confidence.HIGH,
        "command_injection",
        "A declared untrusted source reaches os.system, os.popen or shell=True.",
    ),
    RuleSpec(
        "VX-PY-004",
        "Tainted value passed to unsafe deserialization",
        Severity.HIGH,
        Confidence.HIGH,
        "deserialization",
        "A declared untrusted source reaches pickle, marshal or unsafe yaml.load.",
    ),
    RuleSpec(
        "VX-PY-005",
        "Hardcoded secret literal",
        Severity.HIGH,
        Confidence.MEDIUM,
        "secret_exposure",
        "A credential-shaped assignment holds a string literal; only its digest is emitted.",
    ),
    RuleSpec(
        "VX-PY-006",
        "Tainted value used as a filesystem path",
        Severity.HIGH,
        Confidence.MEDIUM,
        "path_traversal",
        "A declared untrusted source reaches a file or path sink.",
    ),
)

RULES_BY_ID: dict[str, RuleSpec] = {rule.rule_id: rule for rule in RULES}


def coverage_manifest(enabled_rule_ids: frozenset[str] = frozenset()) -> CoverageManifest:
    ids = tuple(
        rule.rule_id
        for rule in RULES
        if not enabled_rule_ids or rule.rule_id in enabled_rule_ids
    )
    return CoverageManifest(
        analyzer_version="0.1.0",
        languages=("Python",),
        rule_ids=ids,
        node_kinds=("source", "assignment", "call", "sink", "literal"),
        edge_kinds=("source", "data_flow", "call", "sink"),
        blind_spots=DEFAULT_BLIND_SPOTS,
    )
