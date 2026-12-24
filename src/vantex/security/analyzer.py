"""Conservative, deterministic Python taint analysis with machine-verifiable witness.

No analyzed code is executed or imported. Every emitted finding has an ordered
source -> ... -> sink chain of exact source lines, and every text fragment in
that chain is stored only as a SHA-256 digest (default redaction).
"""

from __future__ import annotations

import ast
import json
import re
import time
from dataclasses import dataclass
from typing import Any

from vantex.evidence import (
    TAINT_MODEL,
    EvidenceChain,
    EvidenceStep,
    Finding,
    SourceLocation,
    compute_verifier_digest,
    digest_text,
    make_finding,
)
from vantex.extensions import AnalysisOptions
from vantex.ir import CodeGraph, build_module_graph
from vantex.repository.discovery import RepositorySnapshot
from vantex.security.rules import RULES_BY_ID, RuleSpec, coverage_manifest

SECRET_NAME = re.compile(
    r"(?i)(password|passwd|secret|api[_-]?key|access[_-]?token|"
    r"auth[_-]?token|private[_-]?key|credential)"
)
PLACEHOLDER = re.compile(
    r"(?i)(changeme|example|placeholder|your[_-]|xxx+|dummy|redacted|<.*>)"
)
REQUEST_ATTRIBUTES = frozenset({
    "args", "form", "json", "data", "headers", "query_params",
    "cookies", "files", "values", "params", "body", "GET", "POST",
})
ROUTE_DECORATORS = frozenset({
    "route", "get", "post", "put", "delete", "patch", "api_view",
})
PATH_SINKS = frozenset({
    "open",
    "Path.open",
    "Path.read_text",
    "Path.write_text",
    "os.remove",
    "os.unlink",
    "shutil.rmtree",
    "send_file",
})


@dataclass(frozen=True, slots=True)
class SecurityReport:
    findings: tuple[Finding, ...]
    warnings: tuple[str, ...]
    coverage: dict[str, object]
    graph: CodeGraph

    def to_dict(self) -> dict[str, object]:
        return {
            "findings": [finding.to_dict() for finding in self.findings],
            "warnings": list(self.warnings),
            "coverage": self.coverage,
        }


def dotted_name(node: ast.AST) -> str:
    """Best-effort dotted name of a Name/Attribute/Call/Subscript expression."""

    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = dotted_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    if isinstance(node, ast.Call):
        return dotted_name(node.func)
    if isinstance(node, ast.Subscript):
        return dotted_name(node.value)
    return ""


def _truthy_constant(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and bool(node.value)


def _target_names(target: ast.AST) -> tuple[str, ...]:
    if isinstance(target, ast.Name):
        return (target.id,)
    if isinstance(target, (ast.Tuple, ast.List)):
        names: list[str] = []
        for element in target.elts:
            names.extend(_target_names(element))
        return tuple(names)
    if isinstance(target, ast.Starred):
        return _target_names(target.value)
    return ()


def _build_step(
    kind: str,
    node: str,
    edge: str,
    reason: str,
    path: str,
    line: int,
    expr: ast.AST | None = None,
    lines: list[str] | None = None,
) -> EvidenceStep:
    if lines is not None and 1 <= line <= len(lines):
        snippet_digest = digest_text(lines[line - 1])
    elif expr is not None:
        snippet_digest = digest_text(ast.unparse(expr))
    else:
        snippet_digest = ""
    return EvidenceStep(
        kind=kind,
        node=node,
        edge=edge,
        reason=reason,
        path=path,
        line=line,
        snippet_digest=snippet_digest,
    )


def _is_route_handler(decorators: list[ast.expr]) -> bool:
    return any(
        dotted_name(decorator).split(".")[-1] in ROUTE_DECORATORS
        for decorator in decorators
    )


def _source_reason(expr: ast.AST, source_names: frozenset[str]) -> str | None:
    if isinstance(expr, ast.Call):
        name = dotted_name(expr.func)
        if name == "input":
            return "User-supplied input() value"
        if name in {"os.getenv", "os.environ.get"}:
            return "Environment variable value"
        if name == "open":
            return "File content read via open()"
        if name.endswith((".recv", ".recvfrom")):
            return "Network data received from socket"
    if isinstance(expr, ast.Subscript):
        name = dotted_name(expr.value)
        if name == "sys.argv":
            return "Command-line argument"
        if name == "os.environ":
            return "Environment variable"
        if name.startswith("request.") and name.split(".")[-1] in REQUEST_ATTRIBUTES:
            return "Incoming HTTP request data"
    if isinstance(expr, ast.Name) and expr.id in source_names:
        return "HTTP route parameter"
    return None


def _sink_match(call: ast.Call) -> tuple[str, str, str] | None:
    """Return (rule_id, sink_name, reason) if this call is a declared sink."""

    name = dotted_name(call.func)
    short = name.split(".")[-1]
    args = call.args
    has_shell_true = any(
        kw.arg == "shell" and _truthy_constant(kw.value) for kw in call.keywords
    )

    if short in {"eval", "exec", "compile"} and args:
        return ("VX-PY-001", short, "Tainted value reaches code execution")
    if short in {"execute", "executemany"} and args:
        return ("VX-PY-002", name, "Tainted value reaches SQL execution")
    if (name in {"os.system", "os.popen"} or (
        name.startswith("subprocess.") and has_shell_true
    )) and args:
        return ("VX-PY-003", name, "Tainted value reaches shell command")
    if (name in {"pickle.loads", "marshal.loads"} or (
        name == "yaml.load" and not any(
            kw.arg == "Loader" and "SafeLoader" in dotted_name(kw.value)
            for kw in call.keywords
        )
    )) and args:
        return ("VX-PY-004", name, "Tainted value reaches unsafe deserialization")
    if name in PATH_SINKS and args:
        return ("VX-PY-006", name, "Tainted value reaches filesystem path sink")
    return None


class _ModuleScanner:
    def __init__(
        self,
        path: str,
        options: AnalysisOptions,
        lines: list[str],
    ) -> None:
        self.path = path
        self.lines = lines
        self.options = options
        self.local_returns: dict[str, ast.expr] = {}
        self.local_params: dict[str, list[ast.arg]] = {}
        self.findings: list[Finding] = []
        self._seen: set[tuple[str, int, int, str]] = set()
        self.warnings: list[str] = []
        self.env: dict[str, EvidenceStep] = {}
        self.origins: dict[EvidenceStep, EvidenceStep] = {}

    def _step(
        self,
        kind: str,
        node: str,
        edge: str,
        reason: str,
        line: int,
        expr: ast.AST | None = None,
    ) -> EvidenceStep:
        return _build_step(
            kind, node, edge, reason, self.path, line, expr, self.lines,
        )

    def visit_module(self, tree: ast.Module) -> None:
        for statement in tree.body:
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.local_params[statement.name] = list(statement.args.args)
                returns = [
                    node.value
                    for node in ast.walk(statement)
                    if isinstance(node, ast.Return) and node.value is not None
                ]
                if len(returns) == 1:
                    self.local_returns[statement.name] = returns[0]
        self._block(tree.body, {})

    def _block(
        self,
        body: list[ast.stmt],
        route_params: dict[str, EvidenceStep],
    ) -> None:
        for statement in body:
            self._statement(statement, route_params)

    def _statement(
        self,
        node: ast.stmt,
        route_params: dict[str, EvidenceStep],
    ) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            saved = self.env
            self.env = {}
            if _is_route_handler(node.decorator_list):
                for arg in node.args.args:
                    if arg.arg not in {"self", "cls"}:
                        self.env[arg.arg] = self._step(
                            "source", arg.arg, "source",
                            "HTTP route parameter", node.lineno,
                        )
            self.env.update(route_params)
            self._block(node.body, self.env.copy())
            self.env = saved
            return
        if isinstance(node, ast.ClassDef):
            self._block(node.body, route_params)
            return
        if isinstance(node, (ast.If, ast.While)):
            self._check_call(node.test, route_params)
            for field in ("body", "orelse"):
                nested = getattr(node, field, [])
                if nested:
                    self._block(nested, route_params)
            return
        if isinstance(node, (ast.For, ast.AsyncFor, ast.With, ast.AsyncWith, ast.Try)):
            for field in ("body", "orelse", "finalbody"):
                nested = getattr(node, field, [])
                if nested:
                    self._block(nested, route_params)
            for handler in getattr(node, "handlers", []):
                self._block(handler.body, route_params)
            if isinstance(node, (ast.For, ast.AsyncFor)):
                self._assign_targets(node.target, node.iter, node.lineno, route_params)
                self._check_call(node.iter, route_params)
            if isinstance(node, (ast.With, ast.AsyncWith)):
                for item in node.items:
                    if item.optional_vars is not None:
                        self._assign_targets(
                            item.optional_vars, item.context_expr, node.lineno, route_params
                        )
                    self._check_call(item.context_expr, route_params)
            return
        if isinstance(node, ast.Assign):
            for target in node.targets:
                self._assign_targets(target, node.value, node.lineno, route_params)
            self._secret_assignment(node)
            self._check_call(node.value, route_params)
            return
        if isinstance(node, ast.AnnAssign) and node.value is not None:
            self._assign_targets(node.target, node.value, node.lineno, route_params)
            self._secret_assignment(node)
            self._check_call(node.value, route_params)
            return
        if isinstance(node, ast.AugAssign):
            for name in _target_names(node.target):
                taint = self._expression_taint(node.value, route_params, node.lineno)
                if taint is not None or name in self.env:
                    self.env[name] = self._step(
                        "assignment", name, "data_flow",
                        "Augmented assignment propagates taint",
                        node.lineno, node,
                    )
            self._check_call(node.value, route_params)
            return
        if isinstance(node, ast.Expr):
            self._check_call(node.value, route_params)
            return
        if isinstance(node, ast.Return) and node.value is not None:
            self._check_call(node.value, route_params)
            return
        if isinstance(node, ast.Assert):
            self._check_call(node.test, route_params)
            if node.msg is not None:
                self._check_call(node.msg, route_params)
            return
        if isinstance(node, ast.Raise):
            if node.exc is not None:
                self._check_call(node.exc, route_params)
            if node.cause is not None:
                self._check_call(node.cause, route_params)
            return

    def _assign_targets(
        self,
        target: ast.AST,
        value: ast.expr,
        line: int,
        route_params: dict[str, EvidenceStep],
    ) -> None:
        taint = self._expression_taint(value, route_params, line)
        origin = self.origins.get(taint, taint) if taint is not None else None
        for name in _target_names(target):
            if taint is not None and origin is not None:
                assignment = self._step(
                    "assignment", name, "data_flow",
                    f"Tainted value assigned to {name}",
                    line, value,
                )
                self.origins[assignment] = origin
                self.env[name] = assignment
            else:
                self.env.pop(name, None)

    def _secret_assignment(self, node: ast.Assign | ast.AnnAssign) -> None:
        if self.options.enabled_rule_ids and "VX-PY-005" not in self.options.enabled_rule_ids:
            return
        if not isinstance(node.value, ast.Constant) or not isinstance(node.value.value, str):
            return
        value = node.value.value
        if len(value) < 8 or PLACEHOLDER.search(value):
            return
        targets = (
            [name for target in node.targets for name in _target_names(target)]
            if isinstance(node, ast.Assign)
            else _target_names(node.target)
        )
        for name in targets:
            if not SECRET_NAME.search(name):
                continue
            source = self._step(
                "literal", "secret_literal", "source",
                "Credential-shaped string literal",
                node.value.lineno, node.value,
            )
            sink = self._step(
                "sink", name, "sink",
                "Secret literal stored in source code",
                node.lineno, node.value,
            )
            self._emit("VX-PY-005", EvidenceChain(source=source, steps=(), sink=sink))

    def _expression_taint(
        self,
        expr: ast.AST,
        route_params: dict[str, EvidenceStep],
        line: int,
    ) -> EvidenceStep | None:
        names = frozenset(route_params.keys())
        reason = _source_reason(expr, names)
        if reason is not None:
            return self._step(
                "source", dotted_name(expr) or "source", "source",
                reason, getattr(expr, "lineno", line), expr,
            )
        if isinstance(expr, ast.Name):
            return route_params.get(expr.id) or self.env.get(expr.id)
        if isinstance(expr, (ast.List, ast.Tuple, ast.Set)):
            for element in expr.elts:
                if self._expression_taint(element, route_params, line) is not None:
                    return self._step(
                        "assignment", dotted_name(expr) or "container", "data_flow",
                        "Tainted value inside container",
                        line, expr,
                    )
            return None
        if isinstance(expr, ast.Dict):
            for key, value in zip(expr.keys, expr.values):
                for part in (key, value):
                    if part is not None and self._expression_taint(part, route_params, line) is not None:
                        return self._step(
                            "assignment", "dict", "data_flow",
                            "Tainted value inside dictionary",
                            line, expr,
                        )
            return None
        if isinstance(expr, ast.JoinedStr):
            for part in expr.values:
                if self._expression_taint(part, route_params, line) is not None:
                    return self._step(
                        "assignment", "f_string", "data_flow",
                        "Tainted value interpolated in f-string",
                        line, expr,
                    )
            return None
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, (ast.Add, ast.Mod)):
            for operand in (expr.left, expr.right):
                if self._expression_taint(operand, route_params, line) is not None:
                    return self._step(
                        "assignment", "string_format", "data_flow",
                        "Tainted value concatenated into string",
                        line, expr,
                    )
            return None
        if isinstance(expr, ast.Call):
            name = dotted_name(expr.func)
            if name.endswith(".format") or isinstance(expr.func, ast.Attribute):
                candidates: list[ast.AST] = [expr.func, *expr.args]
            else:
                candidates = list(expr.args)
                if name in self.local_returns:
                    param_env: dict[str, EvidenceStep] = {}
                    for arg, value in zip(self.local_params.get(name, []), expr.args):
                        taint = self._expression_taint(value, route_params, line)
                        if taint is not None:
                            param_env[arg.arg] = taint
                    if self._expression_taint(self.local_returns[name], param_env, line) is not None:
                        return self._step(
                            "call", name, "call",
                            "Tainted value returned by local function",
                            line, expr,
                        )
            for candidate in candidates:
                if self._expression_taint(candidate, route_params, line) is not None:
                    return self._step(
                        "call", name or "call", "data_flow",
                        "Tainted value passed through call",
                        line, expr,
                    )
            return None
        if isinstance(expr, (ast.Subscript, ast.Attribute, ast.Await)):
            return self._expression_taint(expr.value, route_params, line)
        if isinstance(expr, ast.IfExp):
            for part in (expr.body, expr.orelse):
                taint = self._expression_taint(part, route_params, line)
                if taint is not None:
                    return taint
        return None

    def _check_call(self, expr: ast.AST, route_params: dict[str, EvidenceStep]) -> None:
        for node in ast.walk(expr):
            if not isinstance(node, ast.Call):
                continue
            match = _sink_match(node)
            if match is None:
                continue
            rule_id, sink_name, reason = match
            if self.options.enabled_rule_ids and rule_id not in self.options.enabled_rule_ids:
                continue
            source = self._expression_taint(node.args[0], route_params, node.lineno)
            if source is None and isinstance(node.func, ast.Attribute):
                receiver = node.func.value
                if isinstance(receiver, ast.Call) and receiver.args:
                    source = self._expression_taint(
                        receiver.args[0], route_params, node.lineno
                    )
            if source is None:
                continue
            origin = self.origins.get(source, source)
            sink = self._step("sink", sink_name, "sink", reason, node.lineno, node)
            middle = tuple(
                step for step in self.env.values()
                if step.line <= node.lineno and step.path == self.path
            )
            if origin != source:
                middle = (source, *middle)
            chain = self._bounded_chain(origin, middle, sink)
            self._emit(rule_id, chain)

    def _bounded_chain(
        self,
        source: EvidenceStep,
        middle: tuple[EvidenceStep, ...],
        sink: EvidenceStep,
    ) -> EvidenceChain:
        limit = max(2, self.options.limits.max_witness_steps)
        deduped: list[EvidenceStep] = []
        seen: set[tuple[str, int, str, str]] = {
            (source.path, source.line, source.kind, source.node)
        }
        for step in middle:
            key = (step.path, step.line, step.kind, step.node)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(step)
        deduped = deduped[-(limit - 2):]
        return EvidenceChain(
            source=source,
            steps=tuple(deduped),
            sink=sink,
            model=TAINT_MODEL,
        )

    def _emit(self, rule_id: str, chain: EvidenceChain) -> None:
        spec: RuleSpec | None = RULES_BY_ID.get(rule_id)
        if spec is None:
            return
        key = (rule_id, chain.source.line, chain.sink.line, chain.sink.node)
        if key in self._seen:
            return
        if len(self.findings) >= self.options.limits.max_findings:
            if "finding_limit_reached" not in self.warnings:
                self.warnings.append("finding_limit_reached")
            return
        self._seen.add(key)
        self.findings.append(
            make_finding(
                rule_id=spec.rule_id,
                title=spec.title,
                severity=spec.severity,
                confidence=spec.confidence,
                category=spec.category,
                evidence=chain,
            )
        )


class PythonSecurityAnalyzer:
    """Run optional, opt-in Python-only security analysis over a snapshot."""

    def analyze(
        self,
        snapshot: RepositorySnapshot,
        options: AnalysisOptions | None = None,
    ) -> SecurityReport:
        opts = options or AnalysisOptions()
        findings: list[Finding] = []
        warnings: list[str] = []
        nodes: list[Any] = []
        edges: list[Any] = []
        started = time.monotonic()

        for file in snapshot.files:
            if time.monotonic() - started > opts.limits.timeout_seconds:
                warnings.append("time_limit_reached")
                break
            if not file.path.endswith(".py"):
                continue
            try:
                source = (snapshot.root / file.path).read_text(encoding="utf-8")
                tree = ast.parse(source, filename=file.path)
            except (OSError, UnicodeDecodeError, SyntaxError, ValueError) as exc:
                warnings.append(f"unparsed:{file.path}:{type(exc).__name__}")
                continue
            graph = build_module_graph(tree, file.path)
            nodes.extend(graph.nodes)
            edges.extend(graph.edges)
            scanner = _ModuleScanner(file.path, opts, source.splitlines())
            scanner.visit_module(tree)
            findings.extend(scanner.findings)
            warnings.extend(scanner.warnings)

        findings.sort(
            key=lambda item: (
                item.source.path,
                item.source.line,
                item.sink.line,
                item.rule_id,
                item.verifier_digest,
            )
        )
        findings = findings[: opts.limits.max_findings]
        return SecurityReport(
            findings=tuple(findings),
            warnings=tuple(warnings),
            coverage=coverage_manifest(opts.enabled_rule_ids).to_dict(),
            graph=CodeGraph(nodes=tuple(nodes), edges=tuple(edges)),
        )


def finding_key(finding: Finding) -> dict[str, str | int]:
    """Stable identity of a finding for before/after comparison."""

    return {
        "rule_id": finding.rule_id,
        "source_path": finding.source.path,
        "source_line": finding.source.line,
        "sink_path": finding.sink.path,
        "sink_line": finding.sink.line,
        "verifier_digest": finding.verifier_digest,
    }


def _stable_key(finding: Finding) -> str:
    return json.dumps(finding_key(finding), sort_keys=True, separators=(",", ":"))


def diff_findings(
    before: list[Finding],
    after: list[Finding],
) -> dict[str, list[dict[str, str | int]]]:
    """Compare two findings sets by stable witness identity (additive report)."""

    prior = {_stable_key(item): finding_key(item) for item in before}
    current = {_stable_key(item): finding_key(item) for item in after}
    return {
        "added": [current[key] for key in sorted(current.keys() - prior.keys())],
        "removed": [prior[key] for key in sorted(prior.keys() - current.keys())],
        "unchanged": [current[key] for key in sorted(prior.keys() & current.keys())],
    }


def finding_digest(finding: Finding) -> str:
    """Recompute the canonical digest of an existing finding."""

    return compute_verifier_digest(
        finding.rule_id, finding.source, finding.sink, finding.evidence
    )


def load_findings_from_report(payload: dict[str, object]) -> list[Finding]:
    """Decode findings from a VANTEX JSON report into evidence objects."""

    raw = payload.get("findings")
    if not isinstance(raw, list):
        return []
    return [_finding_from_dict(item) for item in raw if isinstance(item, dict)]


def _finding_from_dict(data: dict[str, object]) -> Finding:
    source_data = data.get("source")
    sink_data = data.get("sink")
    evidence_data = data.get("evidence")
    if not isinstance(source_data, dict) or not isinstance(sink_data, dict):
        raise ValueError("Finding is missing source or sink location")
    if not isinstance(evidence_data, dict):
        raise ValueError("Finding is missing evidence chain")
    raw_steps = evidence_data.get("steps", [])
    raw_limitations = data.get("limitations", [])
    if not isinstance(raw_steps, list) or not isinstance(raw_limitations, list):
        raise ValueError("Finding has malformed evidence steps or limitations")

    def as_int(value: object) -> int:
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        raise ValueError("Malformed line or column number")

    def location(mapping: dict[str, object]) -> SourceLocation:
        return SourceLocation(
            path=str(mapping["path"]),
            line=as_int(mapping["line"]),
            column=as_int(mapping.get("column", 0)),
            symbol=str(mapping.get("symbol", "")),
        )

    def step(mapping: object) -> EvidenceStep:
        if not isinstance(mapping, dict):
            raise ValueError("Malformed evidence step")
        return EvidenceStep(
            kind=str(mapping["kind"]),
            node=str(mapping["node"]),
            edge=str(mapping["edge"]),
            reason=str(mapping["reason"]),
            path=str(mapping["path"]),
            line=as_int(mapping["line"]),
            snippet_digest=str(mapping.get("snippet_digest", "")),
        )

    chain = EvidenceChain(
        source=step(evidence_data.get("source")),
        steps=tuple(step(item) for item in raw_steps),
        sink=step(evidence_data.get("sink")),
        model=str(evidence_data.get("model", TAINT_MODEL)),
    )
    source_loc = location(source_data)
    sink_loc = location(sink_data)
    return Finding(
        rule_id=str(data["rule_id"]),
        title=str(data["title"]),
        severity=data["severity"],  # type: ignore[arg-type]
        confidence=data["confidence"],  # type: ignore[arg-type]
        category=str(data["category"]),
        source=source_loc,
        sink=sink_loc,
        evidence=chain,
        verifier_digest=str(data["verifier_digest"]),
        limitations=tuple(str(item) for item in raw_limitations),
        redacted=bool(data.get("redacted", True)),
    )
