import json
from pathlib import Path

import pytest

from vantex.cli import build_report, main
from vantex.repository.discovery import RepositoryDiscovery


def create_repository(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Example\n", encoding="utf-8")
    (tmp_path / "Dockerfile").write_text("FROM python\n", encoding="utf-8")
    (tmp_path / "tests" / "test_main.py").write_text(
        "def test_main(): pass\n",
        encoding="utf-8",
    )


def test_build_report_contains_documented_sections(tmp_path: Path) -> None:
    create_repository(tmp_path)
    snapshot = RepositoryDiscovery().discover(tmp_path)

    report = build_report(snapshot)

    assert report.startswith("# VANTEX repository report")
    assert "- Files: 4" in report
    assert "## Languages" in report
    assert "| Python | 2 | 50.0% |" in report
    assert "## Data & docs" in report
    assert "| Markdown | 1 | 25.0% |" in report
    assert "- `Dockerfile`" in report
    assert "- `tests/test_main.py`" in report
    assert "- `README.md`" in report
    assert "## Warnings" in report


def test_build_report_separates_warnings_from_skipped_items(
    tmp_path: Path,
) -> None:
    (tmp_path / ".coverage").write_text("data", encoding="utf-8")
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    report = build_report(RepositoryDiscovery().discover(tmp_path))

    assert "- Warnings: 0" in report
    assert "- Skipped items: 1" in report
    assert "## Warnings\n\n_None._\n" in report
    assert "- Ignored file skipped: .coverage" not in report


def test_build_report_is_deterministic(tmp_path: Path) -> None:
    create_repository(tmp_path)
    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert build_report(snapshot) == build_report(snapshot)


def test_build_report_for_empty_repository(tmp_path: Path) -> None:
    snapshot = RepositoryDiscovery().discover(tmp_path)

    report = build_report(snapshot)

    assert "- Files: 0" in report
    assert "## Data & docs" in report
    assert "_No files detected._" not in report
    assert report.count("_None._") == 6


def test_main_prints_report(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    create_repository(tmp_path)

    exit_code = main(["analyze", str(tmp_path)])

    assert exit_code == 0
    assert "# VANTEX repository report" in capsys.readouterr().out


def test_simple_level_hides_file_lists_and_raw_warnings(
    tmp_path: Path,
    capsys: pytest.CaptureFixture,
) -> None:
    create_repository(tmp_path)

    exit_code = main(["analyze", str(tmp_path), "--level", "simple"])

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "## At a glance" in out
    assert "## What this looks like" in out
    assert "- 1 test file was found." in out
    assert "- 1 documentation file was found." in out
    assert "## Summary" not in out
    assert "## Data & docs" not in out
    assert "## Test files" not in out
    assert "## Import summary" not in out
    assert "## Internal imports" not in out


def test_medium_level_shows_import_summary_only(
    tmp_path: Path,
    capsys: pytest.CaptureFixture,
) -> None:
    create_repository(tmp_path)

    exit_code = main(["analyze", str(tmp_path), "--level", "medium"])

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "## Summary" in out
    assert "## Import summary" in out
    assert "- Python files: 2" in out
    assert "## Internal imports" not in out
    assert "## External packages" not in out


def test_advanced_level_shows_import_sections(
    tmp_path: Path,
    capsys: pytest.CaptureFixture,
) -> None:
    create_repository(tmp_path)

    exit_code = main(["analyze", str(tmp_path), "--level", "advanced"])

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "## Import summary" in out
    assert "## Internal imports" in out
    assert "## External packages" in out


def test_module_entry_point_runs_cli(tmp_path: Path) -> None:
    import subprocess
    import sys

    create_repository(tmp_path)

    result = subprocess.run(
        [sys.executable, "-m", "vantex", "analyze", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "# VANTEX repository report" in result.stdout


def test_json_format_respects_level(
    tmp_path: Path,
    capsys: pytest.CaptureFixture,
) -> None:
    create_repository(tmp_path)

    exit_code = main(
        ["analyze", str(tmp_path), "--level", "medium", "--format", "json"]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert "import_summary" in payload
    assert "internal_imports" not in payload
    assert payload["import_summary"]["python_files"] == 2


def test_json_format_can_be_written_to_output(tmp_path: Path) -> None:
    create_repository(tmp_path)
    output = tmp_path.parent / "report.json"

    exit_code = main(
        [
            "analyze",
            str(tmp_path),
            "--format",
            "json",
            "--output",
            str(output),
        ]
    )

    assert exit_code == 0
    assert "summary" in json.loads(output.read_text(encoding="utf-8"))


def test_main_writes_report_to_output(tmp_path: Path) -> None:
    create_repository(tmp_path)
    output = tmp_path / "report.md"

    exit_code = main(
        ["analyze", str(tmp_path), "--output", str(output)]
    )

    assert exit_code == 0
    assert output.read_text(encoding="utf-8").startswith(
        "# VANTEX repository report"
    )


def test_main_reports_nonexistent_path(
    tmp_path: Path,
    capsys: pytest.CaptureFixture,
) -> None:
    missing = tmp_path / "missing"

    exit_code = main(["analyze", str(missing)])

    assert exit_code == 2
    assert "does not exist" in capsys.readouterr().err


def test_main_reports_unwritable_output(tmp_path: Path) -> None:
    create_repository(tmp_path)
    output = tmp_path / "missing-dir" / "report.md"

    exit_code = main(
        ["analyze", str(tmp_path), "--output", str(output)]
    )

    assert exit_code == 2


def test_include_dir_scans_named_default_directory(
    tmp_path: Path,
    capsys: pytest.CaptureFixture,
) -> None:
    build = tmp_path / "build"
    build.mkdir()
    (build / "generated.py").write_text("", encoding="utf-8")
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    exit_code = main(
        [
            "analyze",
            str(tmp_path),
            "--include-dir",
            "build",
            "--format",
            "json",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert payload["schema_version"] == 1
    assert payload["summary"]["files"] == 2
    assert payload["languages"] == [
        {"language": "Python", "files": 2, "percentage": 100.0}
    ]
    assert not [
        warning
        for warning in payload["warnings"]
        if warning["path"] == "build"
    ]


def test_main_rejects_unknown_include_dir(
    tmp_path: Path,
    capsys: pytest.CaptureFixture,
) -> None:
    create_repository(tmp_path)

    exit_code = main(
        ["analyze", str(tmp_path), "--include-dir", "src"]
    )

    assert exit_code == 2
    assert "Unknown default-ignored directory names: src" in (
        capsys.readouterr().err
    )
