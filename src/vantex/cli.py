import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from vantex.extensions import AnalysisLimits, AnalysisOptions, default_registry
from vantex.reporting import (
    REPORT_FORMATS,
    REPORT_LEVELS,
    build_json_report,
    build_report,
    sections_for,
)
from vantex.repository.discovery import (
    RepositoryDiscovery,
    RepositoryDiscoveryError,
)
from vantex.security import PythonSecurityAnalyzer, load_findings_from_report
from vantex.verification import verify_findings


def _parse_options(args: argparse.Namespace) -> AnalysisOptions:
    return AnalysisOptions(
        include_directories=frozenset(args.include_dirs or ()),
        enabled_extensions=frozenset(args.enable or ()),
        disabled_extensions=frozenset(args.disable or ()),
        enabled_rule_ids=frozenset(args.rule or ()),
        limits=AnalysisLimits(max_findings=args.max_findings),
    )


def _append_security_markdown(report: str, security: dict[str, object]) -> str:
    findings = security["findings"]
    assert isinstance(findings, list)
    lines = ["", "## Security findings", ""]
    if not findings:
        lines.append("_No verified findings in the declared model._")
    else:
        lines.extend(
            f"- `{item['rule_id']}` ({item['severity']}, {item['confidence']}): "
            f"`{item['source']['path']}:{item['source']['line']}` -> "
            f"`{item['sink']['path']}:{item['sink']['line']}` "
            f"[{item['verifier_digest'][:12]}]"
            for item in findings
            if isinstance(item, dict)
        )
    lines.extend([
        "",
        "Scope: Python/AST only; every finding has a reproducible witness.",
        "See `docs/DESIGN-LAYER-1.md` for the declared model and blind spots.",
    ])
    return report.rstrip("\n") + "\n" + "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Run the VANTEX command-line interface."""

    parser = argparse.ArgumentParser(
        prog="vantex",
        description=(
            "Analyse a local repository and produce a Markdown or JSON report."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version="vantex 0.1.0",
    )
    subcommands = parser.add_subparsers(
        dest="command",
        required=True,
    )
    analyze = subcommands.add_parser(
        "analyze",
        help="Analyse a local repository",
    )
    analyze.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Repository path (default: .)",
    )
    analyze.add_argument(
        "--level",
        choices=REPORT_LEVELS,
        default="standard",
        help="Report detail level (default: standard)",
    )
    analyze.add_argument(
        "--format",
        choices=REPORT_FORMATS,
        default="markdown",
        help="Report format (default: markdown)",
    )
    analyze.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Write the report to this file instead of stdout",
    )
    analyze.add_argument(
        "--include-dir",
        action="append",
        metavar="NAME",
        dest="include_dirs",
        help=(
            "Scan a default-ignored directory NAME "
            "(repeatable, for example build or dist)"
        ),
    )
    analyze.add_argument(
        "--security",
        action="store_true",
        help="Enable optional Python taint findings and coverage manifest",
    )
    analyze.add_argument(
        "--enable",
        action="append",
        metavar="EXTENSION_ID",
        help="Enable an optional extension by id (repeatable)",
    )
    analyze.add_argument(
        "--disable",
        action="append",
        metavar="EXTENSION_ID",
        help="Disable an extension by id (repeatable)",
    )
    analyze.add_argument(
        "--rule",
        action="append",
        metavar="RULE_ID",
        help="Restrict security analysis to rule ids (repeatable)",
    )
    analyze.add_argument(
        "--max-findings",
        type=int,
        default=200,
        help="Maximum number of emitted security findings (default: 200)",
    )

    verify = subcommands.add_parser(
        "verify",
        help="Re-derive every finding's witness from the source tree",
    )
    verify.add_argument(
        "report",
        type=Path,
        help="VANTEX JSON report file",
    )
    verify.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Root of the analyzed source tree (default: .)",
    )

    mcp = subcommands.add_parser(
        "mcp",
        help="Start the local, read-only MCP stdio server",
    )
    mcp_sub = mcp.add_subparsers(dest="mcp_command", required=True)
    mcp_serve = mcp_sub.add_parser("serve", help="Serve JSON-RPC 2.0 on stdio")
    mcp_serve.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Directory that all tool paths must stay inside (default: .)",
    )

    subcommands.add_parser(
        "workbench",
        help="Optional local workbench settings, consents and UI shell",
    )

    raw = list(sys.argv[1:] if argv is None else argv)
    if raw and raw[0] == "workbench":
        import importlib

        module = importlib.import_module("vantex.workbench.cli")
        return int(module.main(raw[1:]))

    args = parser.parse_args(raw)

    if args.command == "mcp":
        from vantex.mcp import MCPServer

        return MCPServer(args.root).serve_stdio()

    if args.command == "verify":
        try:
            payload = json.loads(args.report.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Report must be a JSON object")
            findings = load_findings_from_report(payload)
            results = verify_findings(findings, args.root)
        except (OSError, ValueError, json.JSONDecodeError, KeyError) as exc:
            print(f"vantex: {exc}", file=sys.stderr)
            return 2
        summary = {
            "all_verified": all(item.verified for item in results),
            "count": len(results),
            "results": [item.to_dict() for item in results],
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0 if summary["all_verified"] else 1

    if args.max_findings < 1:
        print("vantex: --max-findings must be >= 1", file=sys.stderr)
        return 2

    try:
        options = _parse_options(args)
        snapshot = RepositoryDiscovery(
            include_directories=set(args.include_dirs or ()),
        ).discover(args.path)
    except (RepositoryDiscoveryError, ValueError) as exc:
        print(f"vantex: {exc}", file=sys.stderr)
        return 2

    sections = sections_for(args.level)
    builder = build_json_report if args.format == "json" else build_report
    report = builder(snapshot, sections)

    if args.security:
        security = PythonSecurityAnalyzer().analyze(snapshot, options)
        data = security.to_dict()
        registry = default_registry()
        extensions = [
            descriptor.to_dict()
            for descriptor in registry.descriptors(options=options)
        ]
        if args.format == "json":
            payload = json.loads(report)
            payload["findings"] = data["findings"]
            payload["coverage"] = data["coverage"]
            payload["extensions"] = extensions
            report = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        else:
            report = _append_security_markdown(report, data)

    if args.output is None:
        print(report, end="")
        return 0

    try:
        args.output.write_text(report, encoding="utf-8")
    except OSError as exc:
        print(f"vantex: {exc}", file=sys.stderr)
        return 2

    return 0
