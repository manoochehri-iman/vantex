"""Independent re-derivation of a finding's witness from source files.

`vantex verify` answers a narrow, testable question: does this finding's
evidence chain still match the exact lines in the declared model? A verified
finding is evidence *within that model*, not a guarantee that software is
secure.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from vantex.evidence import EvidenceStep, Finding, VerificationResult, digest_text
from vantex.security.analyzer import finding_digest

DIGEST_PATTERN = re.compile(r"^[0-9a-f]{16}$")


def _contained_path(root: Path, relative: str) -> Path | None:
    if not relative or Path(relative).is_absolute():
        return None
    try:
        candidate = (root / relative).resolve(strict=False)
        base = root.resolve(strict=False)
        candidate.relative_to(base)
    except (OSError, ValueError):
        return None
    return candidate


def _step_checks(root: Path, step: EvidenceStep, checks: list[str]) -> str | None:
    path = _contained_path(root, step.path)
    if path is None or step.line < 1:
        checks.append("path_containment")
        return "path_containment"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        checks.append("line_exists")
        return "line_exists"
    if step.line > len(lines):
        checks.append("line_exists")
        return "line_exists"
    checks.append("line_exists")
    if step.snippet_digest:
        if not DIGEST_PATTERN.fullmatch(step.snippet_digest):
            checks.append("digest_format")
            return "digest_format"
        if digest_text(lines[step.line - 1]) != step.snippet_digest:
            checks.append("line_digest")
            return "line_digest"
        checks.append("line_digest")
    return None


def verify_finding(finding: Finding, root: Path) -> VerificationResult:
    """Re-check digest, redaction, containment, exact lines and AST parseability."""

    checks: list[str] = []
    failures: list[str] = []

    if finding_digest(finding) == finding.verifier_digest:
        checks.append("digest")
    else:
        failures.append("digest_mismatch")

    if finding.redacted and all(
        not step.snippet_digest or DIGEST_PATTERN.fullmatch(step.snippet_digest)
        for step in finding.evidence.all_steps()
    ):
        checks.append("redaction")
    else:
        failures.append("redaction_failed")

    endpoints = (finding.evidence.source, finding.evidence.sink)
    if (
        finding.source.path == endpoints[0].path
        and finding.source.line == endpoints[0].line
        and finding.sink.path == endpoints[1].path
        and finding.sink.line == endpoints[1].line
    ):
        checks.append("endpoints")
    else:
        failures.append("endpoint_mismatch")

    for step in finding.evidence.all_steps():
        failure = _step_checks(root, step, checks)
        if failure is not None:
            failures.append(f"{failure}:{step.path}:{step.line}")
            break

    python_paths = sorted({
        step.path for step in finding.evidence.all_steps() if step.path.endswith(".py")
    })
    parsed_ok = True
    for relative in python_paths:
        path = _contained_path(root, relative)
        if path is None:
            parsed_ok = False
            break
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
            parsed_ok = False
            break
    checks.append("ast_parse" if parsed_ok else "ast_parse_failed")
    if not parsed_ok:
        failures.append("ast_parse_failed")

    verified = not failures
    return VerificationResult(
        rule_id=finding.rule_id,
        verified=verified,
        checks=tuple(dict.fromkeys(checks)),
        verifier_digest=finding.verifier_digest,
        reason="" if verified else "; ".join(failures),
    )


def verify_findings(
    findings: list[Finding],
    root: Path,
) -> tuple[VerificationResult, ...]:
    return tuple(verify_finding(finding, root) for finding in findings)
