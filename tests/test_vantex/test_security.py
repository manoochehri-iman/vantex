import json
from pathlib import Path

import pytest

from vantex.cli import main
from vantex.evidence import Severity
from vantex.extensions import AnalysisLimits, AnalysisOptions
from vantex.security import (
    PythonSecurityAnalyzer,
    diff_findings,
    load_findings_from_report,
)
from vantex.verification import verify_findings

GOLDEN = """\
import os
import pickle
import sys
import yaml

api_key = "SuperSecretValue123!"
user = sys.argv[1]

eval(user)
cursor.execute("SELECT * FROM t WHERE x='" + user + "'")
os.system("echo " + user)
pickle.loads(user.encode())
open(user).close()
"""

SAFE = """\
import hashlib
import yaml

API_KEY = "changeme-example"
query = "SELECT * FROM t WHERE id = 1"
cursor.execute(query)
yaml.safe_load("a: 1")
digest = hashlib.sha256(b"constant").hexdigest()
"""


def analyze_files(files: dict[str, str], tmp_path: Path, **kwargs: object):
    from vantex.repository.discovery import RepositoryDiscovery

    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)
    return PythonSecurityAnalyzer().analyze(snapshot, AnalysisOptions(**kwargs))


def test_golden_fixture_emits_all_six_rules_with_verified_witness(tmp_path: Path) -> None:
    report = analyze_files({"app.py": GOLDEN}, tmp_path)

    assert {item.rule_id for item in report.findings} == {
        "VX-PY-001",
        "VX-PY-002",
        "VX-PY-003",
        "VX-PY-004",
        "VX-PY-005",
        "VX-PY-006",
    }
    results = verify_findings(list(report.findings), tmp_path)
    assert len(results) == 6
    assert all(item.verified for item in results), [r.reason for r in results]
    assert all("digest" in item.checks and "line_digest" in item.checks for item in results)

    serialized = json.dumps(report.to_dict())
    assert "SuperSecretValue123!" not in serialized
    assert all(item.redacted for item in report.findings)
    assert all(item.severity in {Severity.CRITICAL, Severity.HIGH} for item in report.findings)
    assert report.coverage["rule_ids"] == [f"VX-PY-00{n}" for n in range(1, 7)]
    assert report.graph.nodes


def test_safe_fixture_has_no_findings_and_reports_blind_spots(tmp_path: Path) -> None:
    report = analyze_files({"safe.py": SAFE}, tmp_path)
    assert report.findings == ()
    assert report.coverage["blind_spots"]


def test_rule_filter_and_finding_limit_are_optional_and_bounded(tmp_path: Path) -> None:
    single = analyze_files(
        {"app.py": GOLDEN},
        tmp_path,
        enabled_rule_ids=frozenset({"VX-PY-001"}),
    )
    assert {item.rule_id for item in single.findings} == {"VX-PY-001"}
    assert single.coverage["rule_ids"] == ["VX-PY-001"]

    bounded = analyze_files(
        {"app.py": GOLDEN},
        tmp_path,
        limits=AnalysisLimits(max_findings=2, max_witness_steps=3),
    )
    assert len(bounded.findings) == 2
    assert "finding_limit_reached" in bounded.warnings
    assert all(len(item.evidence.all_steps()) <= 3 for item in bounded.findings)


def test_unparseable_python_is_reported_as_warning_not_crash(tmp_path: Path) -> None:
    report = analyze_files({"broken.py": "def broken(:\n"}, tmp_path)
    assert report.findings == ()
    assert report.warnings[0].startswith("unparsed:broken.py:SyntaxError")


def test_diff_detects_remediation_as_removed_witness(tmp_path: Path) -> None:
    before = analyze_files({"app.py": GOLDEN}, tmp_path).findings
    after = analyze_files({"app.py": SAFE}, tmp_path).findings
    comparison = diff_findings(list(before), list(after))

    assert len(comparison["removed"]) == 6
    assert comparison["added"] == []
    assert comparison["unchanged"] == []


def test_cli_security_json_is_additive_and_verify_reproduces_witness(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "app.py").write_text(GOLDEN, encoding="utf-8")

    default_exit = main(["analyze", str(tmp_path), "--format", "json"])
    default_payload = json.loads(capsys.readouterr().out)
    assert default_exit == 0
    assert "findings" not in default_payload

    secure_exit = main(["analyze", str(tmp_path), "--format", "json", "--security"])
    payload = json.loads(capsys.readouterr().out)
    assert secure_exit == 0
    assert payload["schema_version"] == 1
    assert len(payload["findings"]) == 6
    assert "coverage" in payload and "extensions" in payload
    assert "SuperSecretValue123!" not in json.dumps(payload)

    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(payload), encoding="utf-8")
    assert main(["verify", str(report_path), "--root", str(tmp_path)]) == 0
    verified_summary = json.loads(capsys.readouterr().out)
    assert verified_summary["all_verified"] is True
    assert verified_summary["count"] == 6

    payload["findings"][0]["verifier_digest"] = "0" * 64
    report_path.write_text(json.dumps(payload), encoding="utf-8")
    assert main(["verify", str(report_path), "--root", str(tmp_path)]) == 1
    failed_summary = json.loads(capsys.readouterr().out)
    assert failed_summary["all_verified"] is False
    assert "digest_mismatch" in failed_summary["results"][0]["reason"]


def test_cli_invalid_options_return_exit_code_2(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["analyze", str(tmp_path), "--max-findings", "0"]) == 2
    assert "max-findings" in capsys.readouterr().err
    assert main(["verify", str(tmp_path / "missing.json")]) == 2
    assert capsys.readouterr().err.startswith("vantex:")

    bad = tmp_path / "bad.json"
    bad.write_text("[]", encoding="utf-8")
    assert main(["verify", str(bad)]) == 2
    assert capsys.readouterr().err.startswith("vantex:")


def test_load_findings_rejects_malformed_chain() -> None:
    with pytest.raises(ValueError, match="missing source"):
        load_findings_from_report({"findings": [{"rule_id": "VX-PY-001"}]})
    with pytest.raises(ValueError, match="malformed evidence"):
        load_findings_from_report({
            "findings": [{
                "source": {"path": "a.py", "line": 1},
                "sink": {"path": "a.py", "line": 2},
                "evidence": {"steps": "bad"},
            }]
        })


def test_verify_cli_does_not_depend_on_cwd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "app.py").write_text(GOLDEN, encoding="utf-8")
    report = analyze_files({"app.py": GOLDEN}, tmp_path)
    path = tmp_path / "findings.json"
    path.write_text(json.dumps({"findings": [f.to_dict() for f in report.findings]}), encoding="utf-8")
    monkeypatch.chdir(Path(__file__).resolve().parents[2])
    assert main(["verify", str(path), "--root", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["all_verified"] is True
