import ast
from collections.abc import Sequence
from dataclasses import dataclass

from vantex.repository.discovery import RepositorySnapshot


@dataclass(frozen=True, slots=True)
class ImportEdge:
    """One import statement target, with its source file and resolution."""

    source: str
    target: str
    internal: bool


@dataclass(frozen=True, slots=True)
class ImportReport:
    """Deterministic import inventory for the Python files of a snapshot."""

    python_files: tuple[str, ...]
    imports: tuple[ImportEdge, ...]
    external_modules: tuple[str, ...]
    unparsed_files: tuple[str, ...]

    @property
    def internal_imports(self) -> tuple[ImportEdge, ...]:
        return tuple(edge for edge in self.imports if edge.internal)


def module_names(path: str) -> tuple[str, ...]:
    """Candidate import names for a repository-relative Python file path."""

    if not path.endswith(".py"):
        return ()

    stem = path[:-3].replace("/", ".")
    if stem.endswith(".__init__"):
        stem = stem[:-len(".__init__")]
    elif stem == "__init__":
        stem = ""

    names: list[str] = []
    if stem:
        names.append(stem)
    if stem.startswith("src."):
        names.append(stem[len("src."):])

    return tuple(names)


def package_parts(path: str, module: str) -> list[str]:
    """Package containing a module, accounting for package __init__ files."""

    if not module:
        return []

    parts = module.split(".")
    if path.endswith("__init__.py"):
        return parts
    return parts[:-1]


def relative_targets(
    node: ast.ImportFrom,
    path: str,
    module: str,
) -> list[str]:
    """Resolve an import-from node to absolute module names."""

    base = package_parts(path, module) if node.level else []
    if node.level:
        keep = len(base) - (node.level - 1)
        base = base[:max(keep, 0)]

    if node.module:
        return [".".join([*base, *node.module.split(".")])]

    return [".".join([*base, alias.name]) for alias in node.names]


def module_map(python_files: Sequence[str]) -> dict[str, str]:
    """Map importable module names to repository-relative Python paths."""

    modules: dict[str, str] = {}
    for path in python_files:
        for name in module_names(path):
            modules.setdefault(name, path)
    return modules


class ImportAnalyzer:
    """Inventory Python imports using only the standard-library AST."""

    def analyze(self, snapshot: RepositorySnapshot) -> ImportReport:
        python_files = tuple(
            file.path
            for file in snapshot.files
            if file.extension == ".py"
        )
        modules = self._module_map(python_files)

        edges: set[tuple[str, str, bool]] = set()
        external: set[str] = set()
        unparsed: list[str] = []

        for path in python_files:
            source_module = self._source_module(path, modules)
            try:
                source = (snapshot.root / path).read_text(encoding="utf-8")
                tree = ast.parse(source, filename=path)
            except (OSError, SyntaxError, ValueError):
                unparsed.append(path)
                continue

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    targets = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    targets = relative_targets(node, path, source_module)
                else:
                    continue

                for target in targets:
                    if not target:
                        continue

                    resolved = self._resolve(target, modules)
                    if resolved is None:
                        edges.add((path, target, False))
                        external.add(target.split(".")[0])
                    else:
                        edges.add((path, resolved, True))

        return ImportReport(
            python_files=python_files,
            imports=tuple(
                ImportEdge(source, target, internal)
                for source, target, internal in sorted(edges)
            ),
            external_modules=tuple(sorted(external)),
            unparsed_files=tuple(sorted(unparsed)),
        )

    @staticmethod
    def _module_map(python_files: tuple[str, ...]) -> dict[str, str]:
        return module_map(python_files)

    @staticmethod
    def _source_module(path: str, modules: dict[str, str]) -> str:
        candidates = module_names(path)
        for candidate in candidates:
            if not candidate.startswith("src.") and candidate in modules:
                return candidate
        return candidates[0] if candidates else ""

    @staticmethod
    def _resolve(target: str, modules: dict[str, str]) -> str | None:
        parts = target.split(".")
        for index in range(len(parts), 0, -1):
            candidate = ".".join(parts[:index])
            if candidate in modules:
                return candidate
        return None
