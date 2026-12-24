"""Guard VANTEX independence from any sibling application package."""

import ast
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
VANTEX_SOURCE = REPOSITORY_ROOT / "src" / "vantex"
VANTEX_TESTS = REPOSITORY_ROOT / "tests" / "test_vantex"

FORBIDDEN_PACKAGES = frozenset({"queens_ga", "project_updates"})
DYNAMIC_IMPORT_FUNCTIONS = frozenset({"import_module", "__import__"})
PATH_FUNCTIONS = frozenset({
    "Path",
    "open",
    "join",
    "listdir",
    "scandir",
    "stat",
    "chdir",
})


def python_files(root: Path) -> list[Path]:
    return sorted(root.rglob("*.py"))


def parse_file(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def imported_top_levels(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(
                alias.name.split(".", 1)[0] for alias in node.names
            )
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module
        ):
            names.add(node.module.split(".", 1)[0])
    return names


def dynamic_import_targets(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, (ast.Name, ast.Attribute))
            and (
                node.func.id
                if isinstance(node.func, ast.Name)
                else node.func.attr
            ) in DYNAMIC_IMPORT_FUNCTIONS
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            names.add(node.args[0].value.split(".", 1)[0])
    return names


def call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def test_vantex_source_never_imports_other_packages() -> None:
    files = python_files(VANTEX_SOURCE)
    assert files, f"no Python files found under {VANTEX_SOURCE}"

    violations: list[str] = []
    for path in files:
        tree = parse_file(path)
        found = (
            imported_top_levels(tree) | dynamic_import_targets(tree)
        ) & FORBIDDEN_PACKAGES
        if found:
            violations.append(
                f"{path.relative_to(REPOSITORY_ROOT).as_posix()}: "
                f"{', '.join(sorted(found))}"
            )

    assert not violations, (
        "VANTEX source imports other packages:\n"
        + "\n".join(violations)
    )


def test_vantex_tests_do_not_import_other_packages() -> None:
    files = python_files(VANTEX_TESTS)
    assert files, f"no Python files found under {VANTEX_TESTS}"

    violations: list[str] = []
    for path in files:
        tree = parse_file(path)
        found = (
            imported_top_levels(tree) | dynamic_import_targets(tree)
        ) & FORBIDDEN_PACKAGES
        if found:
            violations.append(
                f"{path.relative_to(REPOSITORY_ROOT).as_posix()}: "
                f"{', '.join(sorted(found))}"
            )

    assert not violations, (
        "VANTEX tests import other packages:\n"
        + "\n".join(violations)
    )


def test_vantex_tests_do_not_depend_on_repository_root_layout() -> None:
    files = python_files(VANTEX_TESTS)
    assert files, f"no Python files found under {VANTEX_TESTS}"

    violations: list[str] = []
    for path in files:
        tree = parse_file(path)
        relative = path.relative_to(REPOSITORY_ROOT).as_posix()

        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in {
                "__file__",
                "cwd",
                "getcwd",
            }:
                violations.append(
                    f"{relative}:{node.lineno}: references {node.attr}"
                )

            if isinstance(node, ast.Call):
                name = call_name(node)
                if name in PATH_FUNCTIONS:
                    arguments = [
                        *node.args,
                        *(kw.value for kw in node.keywords),
                    ]
                    for argument in arguments:
                        if (
                            isinstance(argument, ast.Constant)
                            and isinstance(argument.value, str)
                        ):
                            violations.append(
                                f"{relative}:{argument.lineno}: literal path "
                                f"{argument.value!r} passed to {name}()"
                            )
                for keyword in node.keywords:
                    if (
                        keyword.arg == "cwd"
                        and isinstance(keyword.value, ast.Constant)
                        and isinstance(keyword.value.value, str)
                    ):
                        violations.append(
                            f"{relative}:{keyword.value.lineno}: literal "
                            f"cwd={keyword.value.value!r}"
                        )

    assert not violations, (
        "VANTEX tests depend on the repository root layout:\n"
        + "\n".join(violations)
    )
