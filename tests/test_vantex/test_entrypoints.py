import json
import runpy
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from vantex.reporting import REPORT_LEVELS

LEVEL_HEADINGS = {
    "simple": "## What this looks like",
    "standard": "## Summary",
    "medium": "## Import summary",
    "advanced": "## Import cycles",
}


def create_repository(root: Path) -> None:
    (root / "main.py").write_text("import os\n", encoding="utf-8")
    (root / "README.md").write_text("# Example\n", encoding="utf-8")


def run_module(
    *args: str,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "vantex", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def console_script() -> Path:
    name = "vantex.exe" if sys.platform == "win32" else "vantex"
    return Path(sysconfig.get_path("scripts")) / name


def run_console(
    *args: str,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(console_script()), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def test_module_help_succeeds() -> None:
    result = run_module("--help")

    assert result.returncode == 0
    assert "usage: vantex" in result.stdout
    assert result.stderr == ""


def test_module_analyze_valid_repository(tmp_path: Path) -> None:
    create_repository(tmp_path)

    result = run_module("analyze", str(tmp_path))

    assert result.returncode == 0
    assert "# VANTEX repository report" in result.stdout
    assert result.stderr == ""


def test_module_json_format_is_parseable(tmp_path: Path) -> None:
    create_repository(tmp_path)

    result = run_module("analyze", str(tmp_path), "--format", "json")

    assert result.returncode == 0
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["schema_version"] == 1
    assert payload["summary"]["files"] == 2


@pytest.mark.parametrize("level", REPORT_LEVELS)
def test_module_accepts_every_level(level: str, tmp_path: Path) -> None:
    create_repository(tmp_path)

    result = run_module("analyze", str(tmp_path), "--level", level)

    assert result.returncode == 0
    assert LEVEL_HEADINGS[level] in result.stdout
    assert result.stderr == ""


def test_module_output_writes_file(tmp_path: Path) -> None:
    create_repository(tmp_path)
    output = tmp_path.parent / "vantex-report.md"

    result = run_module("analyze", str(tmp_path), "--output", str(output))

    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""
    assert output.read_text(encoding="utf-8").startswith(
        "# VANTEX repository report"
    )


def test_module_user_errors_exit_two_without_traceback(tmp_path: Path) -> None:
    create_repository(tmp_path)
    missing = tmp_path / "missing"
    file_path = tmp_path / "main.py"
    unwritable = tmp_path / "absent-dir" / "report.md"

    cases = [
        (("analyze", str(missing)), "does not exist"),
        (("analyze", str(file_path)), "is not a directory"),
        (
            ("analyze", str(tmp_path), "--level", "unknown"),
            "invalid choice: 'unknown'",
        ),
        (
            ("analyze", str(tmp_path), "--format", "yaml"),
            "invalid choice: 'yaml'",
        ),
        ((), "the following arguments are required"),
        (("analyze", str(tmp_path), "--output", str(unwritable)), "vantex:"),
        (
            ("analyze", str(tmp_path), "--include-dir", "src"),
            "Unknown default-ignored",
        ),
    ]

    for args, expected in cases:
        result = run_module(*args)
        assert result.returncode == 2, args
        assert result.stdout == "", args
        assert expected in result.stderr, args
        assert "Traceback" not in result.stderr, args
        assert len(result.stderr) < 600, args


def test_module_include_dir_scans_default_ignored_directory(
    tmp_path: Path,
) -> None:
    create_repository(tmp_path)
    build = tmp_path / "build"
    build.mkdir()
    (build / "generated.py").write_text("", encoding="utf-8")

    result = run_module(
        "analyze",
        str(tmp_path),
        "--include-dir",
        "build",
        "--format",
        "json",
    )

    assert result.returncode == 0
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    default_payload = json.loads(
        run_module("analyze", str(tmp_path), "--format", "json").stdout
    )

    assert payload["schema_version"] == 1
    assert default_payload["summary"]["files"] == 2
    assert default_payload["summary"]["skipped_items"] == 1
    assert payload["summary"]["files"] == 3
    assert payload["summary"]["skipped_items"] == 0
    assert payload["languages"] == [
        {"language": "Python", "files": 2, "percentage": 66.67},
    ]
    assert payload["data_and_docs"] == [
        {"language": "Markdown", "files": 1, "percentage": 33.33},
    ]


def test_console_script_matches_module_invocation(tmp_path: Path) -> None:
    create_repository(tmp_path)
    script = console_script()
    assert script.is_file(), f"console script not installed: {script}"

    help_result = run_console("--help")
    module_result = run_module("analyze", str(tmp_path), "--format", "json")
    console_result = run_console("analyze", str(tmp_path), "--format", "json")

    assert help_result.returncode == 0
    assert "usage: vantex" in help_result.stdout
    assert module_result.returncode == 0
    assert console_result.returncode == 0
    assert console_result.stderr == ""
    assert console_result.stdout == module_result.stdout


def test_python_m_main_sets_exit_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_repository(tmp_path)

    monkeypatch.setattr(
        sys, "argv", ["vantex", "analyze", str(tmp_path)]
    )
    with pytest.raises(SystemExit) as success:
        runpy.run_module("vantex", run_name="__main__")
    assert success.value.code == 0

    monkeypatch.setattr(
        sys, "argv", ["vantex", "analyze", str(tmp_path / "missing")]
    )
    with pytest.raises(SystemExit) as failure:
        runpy.run_module("vantex", run_name="__main__")
    assert failure.value.code == 2
