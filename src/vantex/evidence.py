"""Machine-verifiable evidence objects for VANTEX findings.

A finding is only published when its evidence chain names a declared source,
a declared sink, and the exact source lines that witness the flow. A verifier
can re-derive the digest and re-read those lines from the analyzed tree.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Confidence(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


TAINT_MODEL = "python-ast-taint-v1"

DEFAULT_BLIND_SPOTS: tuple[str, ...] = (
    "dynamic import and reflection (getattr, importlib)",
    "implicit control-flow taint and side channels",
    "native extensions and compiled binaries",
    "cross-process and external-service data flows",
    "non-Python source files (detected, not deeply analyzed)",
)


@dataclass(frozen=True, slots=True)
class SourceLocation:
    """A precise, relative file position in the analyzed tree."""

    path: str
    line: int
    column: int = 0
    symbol: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "line": self.line,
            "column": self.column,
            "symbol": self.symbol,
        }


@dataclass(frozen=True, slots=True)
class EvidenceStep:
    """One node/edge step in a data-flow witness. Never contains raw secrets."""

    kind: str
    node: str
    edge: str
    reason: str
    path: str
    line: int
    snippet_digest: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "node": self.node,
            "edge": self.edge,
            "reason": self.reason,
            "path": self.path,
            "line": self.line,
            "snippet_digest": self.snippet_digest,
        }


@dataclass(frozen=True, slots=True)
class EvidenceChain:
    """Ordered source -> intermediate steps -> sink witness."""

    source: EvidenceStep
    steps: tuple[EvidenceStep, ...]
    sink: EvidenceStep
    model: str = TAINT_MODEL

    def all_steps(self) -> tuple[EvidenceStep, ...]:
        return (self.source, *self.steps, self.sink)

    def to_dict(self) -> dict[str, object]:
        return {
            "model": self.model,
            "source": self.source.to_dict(),
            "steps": [step.to_dict() for step in self.steps],
            "sink": self.sink.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class Finding:
    """One provable issue with its witness and verifier digest."""

    rule_id: str
    title: str
    severity: Severity
    confidence: Confidence
    category: str
    source: SourceLocation
    sink: SourceLocation
    evidence: EvidenceChain
    verifier_digest: str
    limitations: tuple[str, ...] = DEFAULT_BLIND_SPOTS
    redacted: bool = True

    def to_dict(self) -> dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "title": self.title,
            "severity": self.severity.value,
            "confidence": self.confidence.value,
            "category": self.category,
            "source": self.source.to_dict(),
            "sink": self.sink.to_dict(),
            "evidence": self.evidence.to_dict(),
            "verifier_digest": self.verifier_digest,
            "limitations": list(self.limitations),
            "redacted": self.redacted,
        }


@dataclass(frozen=True, slots=True)
class CoverageManifest:
    """Explicit statement of what an analysis actually covers."""

    manifest_version: int = 1
    analyzer_version: str = "0.1.0"
    languages: tuple[str, ...] = ("Python",)
    rule_ids: tuple[str, ...] = ()
    node_kinds: tuple[str, ...] = ()
    edge_kinds: tuple[str, ...] = ()
    blind_spots: tuple[str, ...] = DEFAULT_BLIND_SPOTS

    def to_dict(self) -> dict[str, object]:
        return {
            "manifest_version": self.manifest_version,
            "analyzer_version": self.analyzer_version,
            "languages": list(self.languages),
            "rule_ids": list(self.rule_ids),
            "node_kinds": list(self.node_kinds),
            "edge_kinds": list(self.edge_kinds),
            "blind_spots": list(self.blind_spots),
        }


@dataclass(frozen=True, slots=True)
class VerificationResult:
    """Outcome of re-deriving one finding from the source tree."""

    rule_id: str
    verified: bool
    checks: tuple[str, ...]
    verifier_digest: str
    reason: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "verified": self.verified,
            "checks": list(self.checks),
            "verifier_digest": self.verifier_digest,
            "reason": self.reason,
        }


def digest_text(text: str) -> str:
    """Short SHA-256 digest of an untrusted text fragment (never raw text)."""

    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:16]


def compute_verifier_digest(
    rule_id: str,
    source: SourceLocation,
    sink: SourceLocation,
    evidence: EvidenceChain,
) -> str:
    """Canonical digest of a witness, independent of presentation fields."""

    payload = {
        "rule_id": rule_id,
        "source": source.to_dict(),
        "sink": sink.to_dict(),
        "evidence": evidence.to_dict(),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def make_finding(
    rule_id: str,
    title: str,
    severity: Severity,
    confidence: Confidence,
    category: str,
    evidence: EvidenceChain,
) -> Finding:
    """Create a finding with a computed digest and always-redacted content."""

    source = SourceLocation(
        path=evidence.source.path,
        line=evidence.source.line,
        symbol=evidence.source.node,
    )
    sink = SourceLocation(
        path=evidence.sink.path,
        line=evidence.sink.line,
        symbol=evidence.sink.node,
    )
    return Finding(
        rule_id=rule_id,
        title=title,
        severity=severity,
        confidence=confidence,
        category=category,
        source=source,
        sink=sink,
        evidence=evidence,
        verifier_digest=compute_verifier_digest(rule_id, source, sink, evidence),
        redacted=True,
    )
