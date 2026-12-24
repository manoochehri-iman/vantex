"""Stdlib-only MCP stdio server exposing read-only VANTEX tools.

Three security laws are enforced structurally:
1. The tool set is strictly read-only; no code edit or command tool exists.
2. Analyzed source code is handled as JSON data only, never as instructions.
3. No outbound network calls exist; redaction is always forced on.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from vantex.extensions import AnalysisLimits, AnalysisOptions, default_registry
from vantex.repository.discovery import RepositoryDiscovery
from vantex.security import (
    PythonSecurityAnalyzer,
    diff_findings,
    load_findings_from_report,
)

PROTOCOL = "vantex-mcp/1"
SERVER_VERSION = "0.1.0"

TOOL_DEFINITIONS: tuple[dict[str, object], ...] = (
    {
        "name": "scan",
        "description": (
            "Read-only deterministic scan. Returns witness-backed findings, "
            "coverage manifest and limits. Source values are redacted."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Directory to scan"},
                "options": {"type": "object", "description": "Optional limits and rule filters"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "attack_path",
        "description": (
            "Return ordered source -> sink evidence chains with per-edge reasons."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Directory to scan"},
                "rule_id": {"type": "string", "description": "Optional rule filter"},
                "options": {"type": "object", "description": "Optional limits and rule filters"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "diff",
        "description": (
            "Compare findings before and after a change (directories or a saved "
            "JSON report as before). Reports added, removed and unchanged witnesses."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "before": {"type": "string", "description": "Baseline directory or JSON report path"},
                "after": {"type": "string", "description": "Current directory"},
                "options": {"type": "object", "description": "Optional limits and rule filters"},
            },
            "required": ["before", "after"],
        },
    },
)


class MCPProtocolError(ValueError):
    """Structured JSON-RPC protocol error with a stable code."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


class MCPServer:
    """Deterministic, bounded, local-only MCP request handler."""

    def __init__(self, allowed_root: Path | None = None) -> None:
        self.allowed_root = (allowed_root or Path.cwd()).resolve(strict=False)

    def _resolve_target(self, candidate: str) -> Path:
        if not isinstance(candidate, str) or not candidate:
            raise MCPProtocolError(-32602, "path must be a non-empty string")
        path = Path(candidate)
        resolved = (self.allowed_root / path).resolve(strict=False) if not path.is_absolute() else path.resolve(strict=False)
        try:
            resolved.relative_to(self.allowed_root)
        except ValueError as exc:
            raise MCPProtocolError(-32602, "path escapes allowed root") from exc
        if not resolved.exists():
            raise MCPProtocolError(-32602, "path does not exist")
        return resolved

    @staticmethod
    def _options(raw: object) -> AnalysisOptions:
        if raw is None:
            return AnalysisOptions()
        if not isinstance(raw, dict):
            raise MCPProtocolError(-32602, "options must be an object")
        limits_raw = raw.get("limits", {})
        if not isinstance(limits_raw, dict):
            raise MCPProtocolError(-32602, "options.limits must be an object")
        base = AnalysisLimits()
        try:
            limits = AnalysisLimits(
                max_files=int(limits_raw.get("max_files", base.max_files)),
                max_bytes=int(limits_raw.get("max_bytes", base.max_bytes)),
                max_findings=int(limits_raw.get("max_findings", base.max_findings)),
                max_witness_steps=int(limits_raw.get("max_witness_steps", base.max_witness_steps)),
                timeout_seconds=float(limits_raw.get("timeout_seconds", base.timeout_seconds)),
            )
        except (TypeError, ValueError) as exc:
            raise MCPProtocolError(-32602, f"invalid limits: {exc}") from exc
        if limits.max_files < 1 or limits.max_bytes < 1 or limits.max_findings < 1:
            raise MCPProtocolError(-32602, "limits must be positive")
        if raw.get("redaction") is False:
            raise MCPProtocolError(-32602, "redaction cannot be disabled")
        return AnalysisOptions(
            enabled_rule_ids=frozenset(
                str(item) for item in (raw.get("rule_ids") or ())
            ),
            limits=limits,
            redaction=True,
        )

    def _scan_target(
        self,
        target: Path,
        options: AnalysisOptions,
    ) -> tuple[dict[str, object], list[str], dict[str, object]]:
        if not target.is_dir():
            raise MCPProtocolError(-32602, "path must be a directory")
        snapshot = RepositoryDiscovery(
            include_directories=set(options.include_directories),
        ).discover(target)
        warnings = [warning.message for warning in snapshot.warnings]
        total_bytes = sum(file.size_bytes for file in snapshot.files)
        scope: dict[str, object] = {
            "root": str(target),
            "limits": options.limits.to_dict(),
        }
        if snapshot.file_count > options.limits.max_files:
            warnings.append("limit_exceeded:max_files")
            return {"summary": {"files": snapshot.file_count, "findings": 0}, "findings": []}, warnings, scope
        if total_bytes > options.limits.max_bytes:
            warnings.append("limit_exceeded:max_bytes")
            return {"summary": {"files": snapshot.file_count, "findings": 0}, "findings": []}, warnings, scope

        report = PythonSecurityAnalyzer().analyze(snapshot, options)
        findings = [item.to_dict() for item in report.findings]
        warnings.extend(report.warnings)
        extensions = [
            descriptor.to_dict()
            for descriptor in default_registry().descriptors(options=options)
        ]
        result: dict[str, object] = {
            "summary": {
                "files": snapshot.file_count,
                "python_files": sum(
                    1 for item in snapshot.files if item.path.endswith(".py")
                ),
                "findings": len(findings),
            },
            "findings": findings,
            "coverage": report.coverage,
            "extensions": extensions,
        }
        return result, warnings, scope

    def _envelope(
        self,
        result: Mapping[str, object],
        warnings: list[str],
        scope: dict[str, object],
        coverage: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        return {
            "protocol": PROTOCOL,
            "scope": scope,
            "warnings": warnings,
            "coverage": coverage or {},
            "result": result,
        }

    def call_tool(self, name: str, arguments: object) -> dict[str, object]:
        if not isinstance(arguments, dict):
            raise MCPProtocolError(-32602, "arguments must be an object")
        options = self._options(arguments.get("options"))
        warnings: list[str] = []
        scope: dict[str, object] = {"limits": options.limits.to_dict()}

        if name == "scan":
            target = self._resolve_target(str(arguments.get("path", "")))
            result, warnings, scope = self._scan_target(target, options)
            raw_coverage = result.get("coverage")
            coverage = raw_coverage if isinstance(raw_coverage, Mapping) else None
            envelope = self._envelope(result, warnings, scope, coverage)
            return self._tool_response(envelope)

        if name == "attack_path":
            target = self._resolve_target(str(arguments.get("path", "")))
            result, warnings, scope = self._scan_target(target, options)
            findings = result["findings"]
            assert isinstance(findings, list)
            rule_filter = arguments.get("rule_id")
            if rule_filter is not None:
                findings = [
                    item for item in findings
                    if isinstance(item, dict) and item.get("rule_id") == rule_filter
                ]
            paths = [
                {
                    "rule_id": item["rule_id"],
                    "severity": item["severity"],
                    "confidence": item["confidence"],
                    "verifier_digest": item["verifier_digest"],
                    "steps": [item["evidence"]["source"], *item["evidence"]["steps"], item["evidence"]["sink"]],
                }
                for item in findings
                if isinstance(item, dict)
            ]
            envelope = self._envelope({"paths": paths}, warnings, scope)
            return self._tool_response(envelope)

        if name == "diff":
            before_raw = str(arguments.get("before", ""))
            after_raw = str(arguments.get("after", ""))
            before_path = self._resolve_target(before_raw)
            after_path = self._resolve_target(after_raw)
            if not after_path.is_dir():
                raise MCPProtocolError(-32602, "after must be a directory")

            if before_path.is_file() and before_path.suffix == ".json":
                try:
                    payload = json.loads(before_path.read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    raise MCPProtocolError(-32602, f"invalid baseline report: {exc}") from exc
                if not isinstance(payload, dict):
                    raise MCPProtocolError(-32602, "baseline report must be a JSON object")
                before_findings = load_findings_from_report(payload)
            else:
                before_result, before_warnings, _ = self._scan_target(before_path, options)
                warnings.extend(before_warnings)
                before_findings = load_findings_from_report(before_result)

            after_result, after_warnings, scope = self._scan_target(after_path, options)
            warnings.extend(after_warnings)
            after_findings = load_findings_from_report(after_result)
            comparison = diff_findings(before_findings, after_findings)
            envelope = self._envelope(comparison, warnings, scope)
            return self._tool_response(envelope)

        raise MCPProtocolError(-32601, f"Unknown tool: {name}")

    @staticmethod
    def _tool_response(envelope: dict[str, object]) -> dict[str, object]:
        text = json.dumps(envelope, indent=2, ensure_ascii=False)
        return {
            "content": [{"type": "text", "text": text}],
            "structuredContent": envelope,
            "isError": False,
        }

    def handle_request(self, request: object) -> dict[str, object] | None:
        """Handle one JSON-RPC message; notifications return None."""

        if not isinstance(request, dict):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})
        try:
            if method == "initialize":
                result: dict[str, object] = {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "vantex", "version": SERVER_VERSION},
                }
            elif method in {"notifications/initialized", "notifications/cancelled"}:
                return None
            elif method == "tools/list":
                result = {"tools": list(TOOL_DEFINITIONS)}
            elif method == "tools/call":
                if not isinstance(params, dict):
                    raise MCPProtocolError(-32602, "params must be an object")
                tool_name = params.get("name")
                if not isinstance(tool_name, str):
                    raise MCPProtocolError(-32602, "tool name must be a string")
                result = self.call_tool(tool_name, params.get("arguments", {}))
            else:
                raise MCPProtocolError(-32601, f"Unknown method: {method}")
        except MCPProtocolError as exc:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": exc.code, "message": str(exc)},
            }
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def serve_stdio(self, stream_in: Any = None, stream_out: Any = None) -> int:
        """Serve newline-delimited JSON-RPC 2.0 on stdio until EOF."""

        reader = sys.stdin if stream_in is None else stream_in
        writer = sys.stdout if stream_out is None else stream_out
        for line in reader:
            if not line.strip():
                continue
            try:
                request: object = json.loads(line)
            except ValueError:
                response: dict[str, object] | None = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Parse error"},
                }
            else:
                response = self.handle_request(request)
            if response is not None:
                writer.write(json.dumps(response, ensure_ascii=False) + "\n")
                writer.flush()
        return 0


def main(argv: list[str] | None = None) -> int:
    """Console entry point for `vantex-mcp`."""

    import argparse

    parser = argparse.ArgumentParser(prog="vantex-mcp")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Directory that all tool paths must stay inside (default: .)",
    )
    args = parser.parse_args(argv)
    return MCPServer(args.root).serve_stdio()
