import json
from pathlib import Path

import pytest

from vantex.imports import ImportAnalyzer
from vantex.reporting import (
    build_json_report,
    build_report,
    sections_for,
)
from vantex.repository.discovery import RepositoryDiscovery
from vantex.structure import StructureAnalyzer


def analyze(files: dict[str, str], tmp_path: Path):
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)
    return StructureAnalyzer().analyze(
        snapshot, ImportAnalyzer().analyze(snapshot)
    )


def test_three_file_import_cycle_is_detected(tmp_path: Path) -> None:
    report = analyze(
        {
            "src/demo/__init__.py": "",
            "src/demo/a.py": "import demo.b\n",
            "src/demo/b.py": "import demo.c\n",
            "src/demo/c.py": "import demo.a\n",
        },
        tmp_path,
    )

    assert report.cycles == (
        ("src/demo/a.py", "src/demo/b.py", "src/demo/c.py"),
    )


def test_acyclic_imports_produce_no_cycles(tmp_path: Path) -> None:
    report = analyze(
        {
            "main.py": "import helper\n",
            "helper.py": "",
        },
        tmp_path,
    )

    assert report.cycles == ()


def test_self_import_is_reported_as_a_cycle(tmp_path: Path) -> None:
    report = analyze({"main.py": "import main\n"}, tmp_path)

    assert report.cycles == (("main.py",),)


def test_branching_score_counts_decisions_and_separates_nested_functions(
    tmp_path: Path,
) -> None:
    source = (
        "def outer(x):\n"
        "    total = 0\n"
        "    for i in range(x):\n"
        "        if i and i > 1 or i < 0:\n"
        "            total += 1\n"
        "        elif i == 5:\n"
        "            total += 2\n"
        "    def inner(y):\n"
        "        return 1 if y else 0\n"
        "    try:\n"
        "        return total\n"
        "    except ValueError:\n"
        "        return 0\n"
    )

    report = analyze({"main.py": source}, tmp_path)

    assert [(item.function, item.score) for item in report.complexity_hotspots] == [
        ("outer", 7),
        ("inner", 2),
    ]
    assert report.complexity_hotspots[0].line == 1
    assert report.complexity_hotspots[1].line == 8


def test_comprehensions_and_match_cases_contribute_to_score(
    tmp_path: Path,
) -> None:
    source = (
        "def score(values):\n"
        "    items = [v for v in values if v > 0 if v < 10]\n"
        "    match len(items):\n"
        "        case 0:\n"
        "            return 0\n"
        "        case _:\n"
        "            return 1\n"
    )

    report = analyze({"main.py": source}, tmp_path)

    assert report.complexity_hotspots[0].score == 6


def test_unparsable_file_is_skipped(tmp_path: Path) -> None:
    report = analyze(
        {
            "bad.py": "def broken(:\n",
            "good.py": "def fine():\n    return 1\n",
        },
        tmp_path,
    )

    assert [(item.file, item.function) for item in report.complexity_hotspots] == [
        ("good.py", "fine")
    ]


def test_complexity_limit_and_input_validation(tmp_path: Path) -> None:
    files = {"main.py": "def fine():\n    return 1\n"}
    assert StructureAnalyzer(0).analyze(
        RepositoryDiscovery().discover(tmp_path)
    ).complexity_hotspots == ()
    assert analyze(files, tmp_path).complexity_hotspots

    with pytest.raises(ValueError, match="non-negative"):
        StructureAnalyzer(-1)
    with pytest.raises(TypeError, match="must be an int"):
        StructureAnalyzer(True)


def test_empty_repository_has_no_structural_findings(tmp_path: Path) -> None:
    report = StructureAnalyzer().analyze(RepositoryDiscovery().discover(tmp_path))

    assert report.cycles == ()
    assert report.complexity_hotspots == ()


def test_advanced_report_exposes_structural_sections(tmp_path: Path) -> None:
    for name, content in {
        "main.py": "import other\n",
        "other.py": "import main\n\ndef run(flag):\n    if flag:\n        return 1\n    return 0\n",
    }.items():
        (tmp_path / name).write_text(content, encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)

    markdown = build_report(snapshot, sections_for("advanced"))
    payload = json.loads(
        build_json_report(snapshot, sections_for("advanced"))
    )
    standard = build_report(snapshot, sections_for("standard"))

    assert "## Import cycles" in markdown
    assert "- `main.py`, `other.py`" in markdown
    assert "## Branching complexity" in markdown
    assert "`other.py`: `run` (line 3, score 2)" in markdown
    assert payload["import_cycles"] == [["main.py", "other.py"]]
    assert payload["branching_complexity"] == [
        {"file": "other.py", "function": "run", "line": 3, "score": 2}
    ]
    assert "## Import cycles" not in standard
    assert "## Branching complexity" not in standard
