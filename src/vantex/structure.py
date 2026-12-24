"""Deterministic structural signals for Python repositories."""

import ast
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from vantex.imports import ImportAnalyzer, ImportReport, module_map
from vantex.repository.discovery import RepositorySnapshot


@dataclass(frozen=True, slots=True)
class FunctionComplexity:
    """A simple AST branching score for one function definition."""

    file: str
    function: str
    line: int
    score: int


@dataclass(frozen=True, slots=True)
class StructureReport:
    """Import cycles and the highest branching functions of a snapshot."""

    cycles: tuple[tuple[str, ...], ...]
    complexity_hotspots: tuple[FunctionComplexity, ...]


_DECISION_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.IfExp,
    *((ast.match_case,) if hasattr(ast, "match_case") else ()),
)
_NESTED_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _strongly_connected_components(
    nodes: Sequence[str],
    adjacency: dict[str, set[str]],
) -> list[frozenset[str]]:
    """Iterative Tarjan SCC over a deterministic, sorted graph."""

    index = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    components: list[frozenset[str]] = []

    for root in sorted(nodes):
        if root in indices:
            continue

        indices[root] = lowlink[root] = index
        index += 1
        stack.append(root)
        on_stack.add(root)
        work: list[tuple[str, Iterator[str]]] = [
            (root, iter(sorted(adjacency.get(root, ()))))
        ]

        while work:
            node, neighbors = work[-1]
            try:
                nxt = next(neighbors)
            except StopIteration:
                work.pop()
                if lowlink[node] == indices[node]:
                    component: list[str] = []
                    while True:
                        popped = stack.pop()
                        on_stack.discard(popped)
                        component.append(popped)
                        if popped == node:
                            break
                    components.append(frozenset(component))
                if work:
                    parent = work[-1][0]
                    lowlink[parent] = min(lowlink[parent], lowlink[node])
                continue

            if nxt not in indices:
                indices[nxt] = lowlink[nxt] = index
                index += 1
                stack.append(nxt)
                on_stack.add(nxt)
                work.append((nxt, iter(sorted(adjacency.get(nxt, ())))))
            elif nxt in on_stack:
                lowlink[node] = min(lowlink[node], indices[nxt])

    return components


def _find_cycles(report: ImportReport) -> tuple[tuple[str, ...], ...]:
    modules = module_map(report.python_files)
    adjacency: dict[str, set[str]] = {
        path: set() for path in report.python_files
    }
    for edge in report.internal_imports:
        target = modules.get(edge.target)
        if target is not None:
            adjacency[edge.source].add(target)

    cycles: list[tuple[str, ...]] = []
    for component in _strongly_connected_components(
        report.python_files, adjacency
    ):
        ordered = tuple(sorted(component))
        if len(ordered) > 1 or (
            len(ordered) == 1 and ordered[0] in adjacency[ordered[0]]
        ):
            cycles.append(ordered)

    return tuple(sorted(cycles))


def _count_branches(function: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    score = 1
    stack: list[ast.AST] = list(function.body)

    while stack:
        node = stack.pop()
        if isinstance(node, _NESTED_DEFINITIONS):
            continue
        if isinstance(node, _DECISION_NODES):
            score += 1
        elif isinstance(node, ast.BoolOp):
            score += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            score += 1 + len(node.ifs)
        stack.extend(ast.iter_child_nodes(node))

    return score


class StructureAnalyzer:
    """Report import cycles and high-branching functions using only ``ast``."""

    def __init__(self, complexity_limit: int = 10) -> None:
        if not isinstance(complexity_limit, int) or isinstance(
            complexity_limit, bool
        ):
            raise TypeError("complexity_limit must be an int")
        if complexity_limit < 0:
            raise ValueError("complexity_limit must be non-negative")
        self.complexity_limit = complexity_limit

    def analyze(
        self,
        snapshot: RepositorySnapshot,
        import_report: ImportReport | None = None,
    ) -> StructureReport:
        imports = import_report or ImportAnalyzer().analyze(snapshot)
        return StructureReport(
            cycles=_find_cycles(imports),
            complexity_hotspots=self._complexity_hotspots(
                snapshot, imports.python_files
            ),
        )

    def _complexity_hotspots(
        self,
        snapshot: RepositorySnapshot,
        python_files: Sequence[str],
    ) -> tuple[FunctionComplexity, ...]:
        found: list[FunctionComplexity] = []
        for path in python_files:
            try:
                source = (snapshot.root / path).read_text(encoding="utf-8")
                tree = ast.parse(source, filename=path)
            except (OSError, SyntaxError, ValueError):
                continue

            for node in ast.walk(tree):
                if not isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef)
                ):
                    continue
                found.append(
                    FunctionComplexity(
                        file=path,
                        function=node.name,
                        line=node.lineno,
                        score=_count_branches(node),
                    )
                )

        found.sort(key=lambda item: (-item.score, item.file, item.function, item.line))
        return tuple(found[: self.complexity_limit])
