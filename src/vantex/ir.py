"""Small, deterministic intermediate representation for Python static analysis.

The IR is intentionally explicit and serializable so that future analyzers,
rule packs, UI maps and MCP tools can share nodes, edges and stable IDs without
depending on AST objects or on each other.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from enum import Enum


class NodeKind(str, Enum):
    FILE = "file"
    MODULE = "module"
    FUNCTION = "function"
    CLASS = "class"
    ASSIGNMENT = "assignment"
    CALL = "call"
    SOURCE = "source"
    SINK = "sink"
    LITERAL = "literal"


class EdgeKind(str, Enum):
    CONTAINS = "contains"
    DATA_FLOW = "data_flow"
    CALL = "call"
    SOURCE = "source"
    SINK = "sink"


@dataclass(frozen=True, slots=True)
class GraphNode:
    id: str
    kind: NodeKind
    name: str
    path: str
    line: int
    column: int = 0
    qualifier: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "kind": self.kind.value,
            "name": self.name,
            "path": self.path,
            "line": self.line,
            "column": self.column,
            "qualifier": self.qualifier,
        }


@dataclass(frozen=True, slots=True)
class GraphEdge:
    source_id: str
    target_id: str
    kind: EdgeKind
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source_id,
            "target": self.target_id,
            "kind": self.kind.value,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class CodeGraph:
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "nodes": [node.to_dict() for node in self.nodes],
            "edges": [edge.to_dict() for edge in self.edges],
        }


def node_id(path: str, qualifier: str, name: str, line: int) -> str:
    """Stable, human-readable ID independent of absolute checkout location."""

    prefix = f"{qualifier}::" if qualifier else ""
    return f"{path}::{prefix}{name}@{line}"


def build_module_graph(tree: ast.Module, path: str) -> CodeGraph:
    """Extract file/module/symbol structure from a parsed Python module."""

    nodes: list[GraphNode] = [
        GraphNode(node_id(path, "", "file", 1), NodeKind.FILE, path, path, 1),
        GraphNode(node_id(path, "", "module", 1), NodeKind.MODULE, "<module>", path, 1),
    ]
    edges: list[GraphEdge] = [
        GraphEdge(nodes[0].id, nodes[1].id, EdgeKind.CONTAINS, "module file")
    ]
    module_id = nodes[1].id

    for statement in tree.body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            child = GraphNode(
                node_id(path, "", statement.name, statement.lineno),
                NodeKind.FUNCTION,
                statement.name,
                path,
                statement.lineno,
                statement.col_offset,
            )
            nodes.append(child)
            edges.append(
                GraphEdge(module_id, child.id, EdgeKind.CONTAINS, "function definition")
            )
        elif isinstance(statement, ast.ClassDef):
            child = GraphNode(
                node_id(path, "", statement.name, statement.lineno),
                NodeKind.CLASS,
                statement.name,
                path,
                statement.lineno,
                statement.col_offset,
            )
            nodes.append(child)
            edges.append(
                GraphEdge(module_id, child.id, EdgeKind.CONTAINS, "class definition")
            )
            for member in statement.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    method = GraphNode(
                        node_id(path, statement.name, member.name, member.lineno),
                        NodeKind.FUNCTION,
                        member.name,
                        path,
                        member.lineno,
                        member.col_offset,
                        statement.name,
                    )
                    nodes.append(method)
                    edges.append(
                        GraphEdge(child.id, method.id, EdgeKind.CONTAINS, "method")
                    )
    return CodeGraph(nodes=tuple(nodes), edges=tuple(edges))
