from pathlib import Path

from vantex.imports import ImportAnalyzer, ImportReport, module_names
from vantex.repository.discovery import RepositoryDiscovery


def analyze(files: dict[str, str], tmp_path: Path) -> ImportReport:
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    return ImportAnalyzer().analyze(RepositoryDiscovery().discover(tmp_path))


def test_module_names_cover_src_layout_and_packages() -> None:
    assert module_names("main.py") == ("main",)
    assert module_names("README.md") == ()
    assert module_names("src/demo/__init__.py") == (
        "src.demo",
        "demo",
    )
    assert module_names("src/demo/engine.py") == (
        "src.demo.engine",
        "demo.engine",
    )


def test_internal_and_external_imports(tmp_path: Path) -> None:
    report = analyze(
        {
            "src/demo/__init__.py": "",
            "src/demo/app.py": (
                "import os\n"
                "import json\n"
                "from demo import engine\n"
                "from . import helper\n"
                "from demo.engine import solve\n"
            ),
            "src/demo/engine.py": "def solve(): pass\n",
            "src/demo/helper.py": "",
        },
        tmp_path,
    )

    app_imports = [
        edge.target
        for edge in report.imports
        if edge.source == "src/demo/app.py" and edge.internal
    ]
    assert app_imports == [
        "demo",
        "demo.engine",
        "demo.helper",
    ]
    assert report.external_modules == ("json", "os")
    assert len(report.internal_imports) == len(app_imports)
    assert report.python_files == (
        "src/demo/__init__.py",
        "src/demo/app.py",
        "src/demo/engine.py",
        "src/demo/helper.py",
    )


def test_deep_external_module_uses_top_level_name(tmp_path: Path) -> None:
    report = analyze({"main.py": "import os.path\n"}, tmp_path)

    assert report.external_modules == ("os",)
    assert report.imports[0].target == "os.path"
    assert report.imports[0].internal is False


def test_unparseable_file_is_recorded_and_does_not_abort(
    tmp_path: Path,
) -> None:
    report = analyze(
        {
            "bad.py": "def broken(:\n",
            "main.py": "import os\n",
        },
        tmp_path,
    )

    assert report.unparsed_files == ("bad.py",)
    assert report.external_modules == ("os",)


def test_empty_repository_has_empty_report(tmp_path: Path) -> None:
    report = ImportAnalyzer().analyze(RepositoryDiscovery().discover(tmp_path))

    assert report.python_files == ()
    assert report.imports == ()
    assert report.external_modules == ()
    assert report.unparsed_files == ()
