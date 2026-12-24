import ast
import json
from pathlib import Path

import pytest

from vantex.cli import main
from vantex.extensions import AnalysisOptions
from vantex.ir import (
    CodeGraph,
    EdgeKind,
    GraphNode,
    NodeKind,
    build_module_graph,
    node_id,
)
from vantex.repository.discovery import RepositoryDiscovery
from vantex.security import (
    PythonSecurityAnalyzer,
    diff_findings,
    finding_digest,
    finding_key,
)
from vantex.security.analyzer import (
    _sink_match,
    _target_names,
    _truthy_constant,
    dotted_name,
)
from vantex.verification import verify_finding, verify_findings

FLOWS = """\
import marshal
import os
import subprocess
import sys
import yaml

def helper(value):
    return value.upper()

class Service:
    def run(self, data):
        return data

@app.get("/items/{item_id}")
async def handler(item_id, request):
    a: str = sys.argv[1]
    a += "!"
    b, c = a, "safe"
    payload = {"k": [b]}
    if item_id:
        compiled = compile(payload["k"][0], "<s>", "exec")
    else:
        joined = ",".join([request.args["q"]])
        exec(joined)
    for chunk in request.form.values():
        pass
    with open(chunk) as fh:
        fh.read()
    try:
        raise ValueError(input())
    except ValueError as err:
        assert str(err), "bad input"
    cursor.executemany("INSERT INTO t VALUES (" + a + ")", [])
    subprocess.run("echo " + a, shell=False)
    subprocess.Popen(os.popen("ls " + a))
    yaml.load(a)
    marshal.loads(b.encode())
    Path(a).write_text("x")
    return helper(request.headers.get("X-Input"))
"""


def analyze_source(source: str, tmp_path: Path, **kwargs: object):
    (tmp_path / "sample.py").write_text(source, encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)
    return PythonSecurityAnalyzer().analyze(snapshot, AnalysisOptions(**kwargs))


def test_complex_control_flow_and_expression_taint_is_witnessed(tmp_path: Path) -> None:
    report = analyze_source(FLOWS, tmp_path)

    assert {"VX-PY-001", "VX-PY-002", "VX-PY-003", "VX-PY-004", "VX-PY-006"} <= {
        item.rule_id for item in report.findings
    }
    results = verify_findings(list(report.findings), tmp_path)
    assert all(item.verified for item in results), [r.reason for r in results]
    assert all(len(item.evidence.all_steps()) >= 2 for item in report.findings)
    assert report.graph.nodes
    assert report.graph.edges


def test_negative_sink_arguments_are_not_reported(tmp_path: Path) -> None:
    safe = """\
import sys
import yaml

api_key: str = "changeme-placeholder"
constant = sys.argv[1]
eval("1 + 1")
yaml.safe_load("a: 1")
yaml.load("a: 1", Loader=yaml.SafeLoader)
open("fixed.txt").close()
subprocess.run("echo hello", shell=False)
"""
    report = analyze_source(safe, tmp_path)
    assert report.findings == ()


def test_ir_builds_stable_nodes_edges_and_serializes() -> None:
    tree = ast.parse("def f():\n    return 1\nclass C:\n    def m(self):\n        pass\n")
    graph = build_module_graph(tree, "pkg/mod.py")

    assert [node.kind for node in graph.nodes] == [
        NodeKind.FILE,
        NodeKind.MODULE,
        NodeKind.FUNCTION,
        NodeKind.CLASS,
        NodeKind.FUNCTION,
    ]
    assert graph.nodes[-1].qualifier == "C"
    assert graph.edges[0].kind == EdgeKind.CONTAINS
    assert graph.to_dict()["nodes"][0]["path"] == "pkg/mod.py"
    assert graph.edges[0].to_dict()["kind"] == "contains"
    assert node_id("a.py", "C", "m", 3) == "a.py::C::m@3"
    assert CodeGraph((), ()).to_dict() == {"nodes": [], "edges": []}
    assert GraphNode("n", NodeKind.CALL, "f", "a.py", 1).to_dict()["name"] == "f"


def test_ast_helpers_and_sink_matching() -> None:
    tree = ast.parse("eval(x)\nsubprocess.run(x, shell=True)\nsubprocess.run(x, shell=False)\n")
    calls = [node for node in tree.body if isinstance(node, ast.Expr)]
    assert dotted_name(ast.Constant(1)) == ""
    assert _target_names(ast.parse("a, (b, *c) = 1, 2, 3").body[0].targets[0]) == ("a", "b", "c")  # type: ignore[union-attr]
    assert _truthy_constant(ast.Constant(False)) is False
    assert _truthy_constant(ast.Name("x")) is False
    assert _sink_match(calls[0].value)[0] == "VX-PY-001"  # type: ignore[arg-type]
    assert _sink_match(calls[1].value)[0] == "VX-PY-003"  # type: ignore[arg-type]
    assert _sink_match(calls[2].value) is None  # type: ignore[arg-type]


def test_verifier_rejects_tampered_lines_paths_and_metadata(tmp_path: Path) -> None:
    report = analyze_source('import sys\neval(sys.argv[1])\n', tmp_path)
    finding = report.findings[0]
    assert verify_finding(finding, tmp_path).verified is True
    assert finding_digest(finding) == finding.verifier_digest
    assert finding_key(finding)["rule_id"] == "VX-PY-001"

    assert diff_findings([finding], [finding])["unchanged"] != []

    # Tampered source line invalidates line_digest while digest stays intact.
    (tmp_path / "sample.py").write_text('import sys\neval("safe")\n', encoding="utf-8")
    tampered = verify_finding(finding, tmp_path)
    assert tampered.verified is False
    assert "line_digest" in tampered.reason

    # Bad digest format / redaction flag / endpoints / containment.
    from dataclasses import replace

    assert verify_finding(replace(finding, redacted=False), tmp_path).verified is False
    assert verify_finding(
        replace(finding, evidence=replace(finding.evidence, source=replace(
            finding.evidence.source, path="../outside.py"
        ))),
        tmp_path,
    ).verified is False
    assert verify_finding(
        replace(finding, evidence=replace(finding.evidence, source=replace(
            finding.evidence.source, snippet_digest="bad!"
        ))),
        tmp_path,
    ).verified is False
    assert verify_finding(
        replace(finding, evidence=replace(finding.evidence, sink=replace(
            finding.evidence.sink, line=99
        ))),
        tmp_path,
    ).verified is False
    assert verify_finding(
        replace(finding, source=replace(finding.source, line=99)),
        tmp_path,
    ).verified is False
    assert verify_finding(
        replace(finding, evidence=replace(finding.evidence, source=replace(
            finding.evidence.source, path="sample.py"
        ))),
        tmp_path,
    ).verified is False


def test_cli_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == "vantex 0.1.0"


def test_cli_security_markdown_and_extension_flags(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "app.py").write_text('import sys\neval(sys.argv[1])\n', encoding="utf-8")

    assert main([
        "analyze", str(tmp_path), "--security", "--rule", "VX-PY-001",
        "--enable", "custom.rule", "--disable", "default.on",
    ]) == 0
    markdown = capsys.readouterr().out
    assert "## Security findings" in markdown
    assert "`VX-PY-001`" in markdown
    assert "Scope: Python/AST only" in markdown

    assert main([
        "analyze", str(tmp_path), "--format", "json", "--security",
        "--max-findings", "1",
    ]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["findings"]) == 1
    assert main([
        "analyze", str(tmp_path), "--format", "json", "--security",
        "--max-findings", "1", "--output", str(tmp_path / "out.json"),
    ]) == 0
    assert capsys.readouterr().out == ""
    assert json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["findings"]

    assert main([
        "analyze", str(tmp_path), "--format", "markdown", "--output",
        str(tmp_path / "out.md"),
    ]) == 0
    assert (tmp_path / "out.md").read_text(encoding="utf-8").startswith("# VANTEX")


def test_malformed_finding_decode_paths() -> None:
    from vantex.security.analyzer import _finding_from_dict

    with pytest.raises(ValueError, match="malformed evidence"):
        _finding_from_dict({
            "source": {"path": "a.py", "line": 1},
            "sink": {"path": "a.py", "line": 2},
            "evidence": {"source": "bad", "steps": (), "sink": {}},
        })
    step = {
        "kind": "source", "node": "sys.argv", "edge": "source",
        "reason": "Command-line argument", "path": "a.py", "line": 1,
        "snippet_digest": "",
    }
    with pytest.raises(ValueError, match="Malformed line"):
        _finding_from_dict({
            "source": {"path": "a.py", "line": "x"},
            "sink": {"path": "a.py", "line": 2},
            "evidence": {"source": step, "steps": [], "sink": step},
        })
