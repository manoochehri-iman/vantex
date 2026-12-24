from vantex.evidence import (
    DEFAULT_BLIND_SPOTS,
    TAINT_MODEL,
    Confidence,
    CoverageManifest,
    EvidenceChain,
    EvidenceStep,
    Severity,
    SourceLocation,
    compute_verifier_digest,
    digest_text,
    make_finding,
)


def _chain() -> EvidenceChain:
    source = EvidenceStep(
        kind="source",
        node="sys.argv",
        edge="source",
        reason="Untrusted command-line argument",
        path="app.py",
        line=3,
        snippet_digest=digest_text("user = sys.argv[1]"),
    )
    middle = EvidenceStep(
        kind="assignment",
        node="user",
        edge="data_flow",
        reason="Assigned from source",
        path="app.py",
        line=3,
        snippet_digest=digest_text("user = sys.argv[1]"),
    )
    sink = EvidenceStep(
        kind="sink",
        node="eval",
        edge="call",
        reason="Tainted value reaches eval",
        path="app.py",
        line=4,
        snippet_digest=digest_text("eval(user)"),
    )
    return EvidenceChain(source=source, steps=(middle,), sink=sink)


def test_finding_has_stable_digest_and_never_embeds_raw_source() -> None:
    chain = _chain()
    finding = make_finding(
        "VX-PY-001",
        "Code injection",
        Severity.CRITICAL,
        Confidence.HIGH,
        "injection",
        chain,
    )

    assert chain.model == TAINT_MODEL
    assert finding.verifier_digest == compute_verifier_digest(
        finding.rule_id, finding.source, finding.sink, chain
    )
    assert chain.model == TAINT_MODEL
    assert finding.redacted is True
    assert finding.limitations == DEFAULT_BLIND_SPOTS
    assert finding.source.to_dict() == {
        "path": "app.py",
        "line": 3,
        "column": 0,
        "symbol": "sys.argv",
    }
    data = finding.to_dict()
    assert "sys.argv[1]" not in str(data)
    assert len(chain.all_steps()) == 3


def test_coverage_manifest_and_verification_serialize_additively() -> None:
    manifest = CoverageManifest(rule_ids=("VX-PY-001",))
    assert manifest.to_dict() == {
        "manifest_version": 1,
        "analyzer_version": "0.1.0",
        "languages": ["Python"],
        "rule_ids": ["VX-PY-001"],
        "node_kinds": [],
        "edge_kinds": [],
        "blind_spots": list(DEFAULT_BLIND_SPOTS),
    }
    assert SourceLocation("a.py", 7, 2, "f").to_dict() == {
        "path": "a.py",
        "line": 7,
        "column": 2,
        "symbol": "f",
    }
