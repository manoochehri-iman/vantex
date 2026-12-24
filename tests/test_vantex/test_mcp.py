import io
import json
from pathlib import Path

import pytest

from vantex.cli import main
from vantex.mcp import TOOL_DEFINITIONS, MCPServer

from .test_security import GOLDEN, SAFE


def _call(server: MCPServer, name: str, arguments: dict[str, object]) -> dict[str, object]:
    response = server.handle_request({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    })
    assert response is not None
    assert "result" in response, response
    result = response["result"]
    assert isinstance(result, dict)
    return result["structuredContent"]


def test_initialize_and_tool_registry(tmp_path: Path) -> None:
    server = MCPServer(tmp_path)
    init = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init is not None
    assert init["result"]["serverInfo"] == {"name": "vantex", "version": "0.1.0"}
    assert init["result"]["capabilities"] == {"tools": {}}
    assert server.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    listed = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert listed is not None
    assert [tool["name"] for tool in TOOL_DEFINITIONS] == ["scan", "attack_path", "diff"]
    assert [tool["name"] for tool in listed["result"]["tools"]] == ["scan", "attack_path", "diff"]


def test_protocol_errors_and_parse_errors(tmp_path: Path) -> None:
    server = MCPServer(tmp_path)
    bad_method = server.handle_request({"jsonrpc": "2.0", "id": 7, "method": "nope"})
    assert bad_method is not None and bad_method["error"]["code"] == -32601
    invalid = server.handle_request("not a dict")
    assert invalid is not None and invalid["error"]["code"] == -32600
    bad_tool = server.handle_request({
        "jsonrpc": "2.0", "id": 8, "method": "tools/call",
        "params": {"name": "unknown", "arguments": {}},
    })
    assert bad_tool is not None and bad_tool["error"]["code"] == -32601
    bad_args = server.handle_request({
        "jsonrpc": "2.0", "id": 9, "method": "tools/call",
        "params": {"name": "scan", "arguments": []},
    })
    assert bad_args is not None and bad_args["error"]["code"] == -32602

    out = io.StringIO()
    assert server.serve_stdio(io.StringIO("{bad\n"), out) == 0
    assert json.loads(out.getvalue())["error"]["code"] == -32700


def test_scan_returns_redacted_findings_and_enforces_limits_and_redaction(
    tmp_path: Path,
) -> None:
    unsafe = tmp_path / "unsafe"
    unsafe.mkdir()
    (unsafe / "app.py").write_text(GOLDEN, encoding="utf-8")
    (unsafe / "README.md").write_text("# Sample\n", encoding="utf-8")
    server = MCPServer(tmp_path)

    envelope = _call(server, "scan", {"path": "unsafe"})
    assert envelope["protocol"] == "vantex-mcp/1"
    assert len(envelope["result"]["findings"]) == 6
    assert "SuperSecretValue123!" not in json.dumps(envelope)
    assert envelope["coverage"]["rule_ids"]
    extension_ids = [
        item["id"]
        for item in envelope["result"]["extensions"]
        if isinstance(item, dict)
    ]
    assert "vantex.core.discovery" in extension_ids
    assert "vantex.security.python_taint" not in extension_ids

    limited = _call(server, "scan", {
        "path": "unsafe",
        "options": {"limits": {"max_files": 1}},
    })
    assert "limit_exceeded:max_files" in limited["warnings"]
    assert limited["result"]["findings"] == []

    refused = server.handle_request({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "scan", "arguments": {"path": "unsafe", "options": {"redaction": False}}},
    })
    assert refused is not None and refused["error"]["code"] == -32602


def test_attack_path_and_diff_compare_before_after(tmp_path: Path) -> None:
    before = tmp_path / "before"
    after = tmp_path / "after"
    before.mkdir()
    after.mkdir()
    (before / "app.py").write_text(GOLDEN, encoding="utf-8")
    (after / "app.py").write_text(SAFE, encoding="utf-8")
    server = MCPServer(tmp_path)

    paths = _call(server, "attack_path", {"path": "before", "rule_id": "VX-PY-001"})
    assert len(paths["result"]["paths"]) == 1
    chain = paths["result"]["paths"][0]["steps"]
    assert chain[0]["kind"] == "source"
    assert chain[-1]["kind"] == "sink"
    assert all(step["reason"] for step in chain)

    diff = _call(server, "diff", {"before": "before", "after": "after"})
    assert len(diff["result"]["removed"]) == 6
    assert diff["result"]["added"] == []

    baseline = tmp_path / "baseline.json"
    baseline.write_text(
        json.dumps({"findings": _call(server, "scan", {"path": "before"})["result"]["findings"]}),
        encoding="utf-8",
    )
    diff_from_report = _call(server, "diff", {
        "before": "baseline.json",
        "after": "after",
    })
    assert len(diff_from_report["result"]["removed"]) == 6


def test_path_containment_and_invalid_targets(tmp_path: Path) -> None:
    (tmp_path / "inside").mkdir()
    outside = tmp_path.parent / "vantex-outside-probe"
    outside.mkdir(exist_ok=True)
    (outside / "app.py").write_text(GOLDEN, encoding="utf-8")
    try:
        server = MCPServer(tmp_path / "inside")
        for target in ("..", "../app.py", "missing"):
            response = server.handle_request({
                "jsonrpc": "2.0", "id": 4, "method": "tools/call",
                "params": {"name": "scan", "arguments": {"path": target}},
            })
            assert response is not None and response["error"]["code"] == -32602

        (tmp_path / "inside" / "note.txt").write_text("hi", encoding="utf-8")
        response = server.handle_request({
            "jsonrpc": "2.0", "id": 5, "method": "tools/call",
            "params": {"name": "scan", "arguments": {"path": "note.txt"}},
        })
        assert response is not None and response["error"]["code"] == -32602
    finally:
        (outside / "app.py").unlink(missing_ok=True)
        outside.rmdir()


def test_cli_mcp_serve_and_bad_baseline_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "app.py").write_text(GOLDEN, encoding="utf-8")
    bad_report = tmp_path / "bad.json"
    bad_report.write_text("[]", encoding="utf-8")
    server = MCPServer(tmp_path)
    response = server.handle_request({
        "jsonrpc": "2.0", "id": 10, "method": "tools/call",
        "params": {"name": "diff", "arguments": {"before": "bad.json", "after": "."}},
    })
    assert response is not None and response["error"]["code"] == -32602

    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n"),
    )
    assert main(["mcp", "serve", "--root", str(tmp_path)]) == 0
    assert "attack_path" in capsys.readouterr().out

    from vantex.mcp import main as mcp_main

    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO("\n" + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"),
    )
    assert mcp_main(["--root", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""


def test_mcp_option_validation_and_byte_limits(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(GOLDEN, encoding="utf-8")
    server = MCPServer(tmp_path)

    for bad_options in (
        "bad",
        {"limits": "bad"},
        {"limits": {"max_files": "x"}},
        {"limits": {"max_files": 0}},
        {"limits": {"max_bytes": 0}},
        {"limits": {"max_findings": 0}},
    ):
        response = server.handle_request({
            "jsonrpc": "2.0", "id": 11, "method": "tools/call",
            "params": {"name": "scan", "arguments": {"path": ".", "options": bad_options}},
        })
        assert response is not None and response["error"]["code"] == -32602

    envelope = _call(server, "scan", {
        "path": ".",
        "options": {"limits": {"max_bytes": 1}, "rule_ids": ["VX-PY-001"]},
    })
    assert "limit_exceeded:max_bytes" in envelope["warnings"]

    diff_error = server.handle_request({
        "jsonrpc": "2.0", "id": 12, "method": "tools/call",
        "params": {"name": "diff", "arguments": {"before": ".", "after": "missing"}},
    })
    assert diff_error is not None and diff_error["error"]["code"] == -32602
