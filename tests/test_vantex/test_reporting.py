import json
from pathlib import Path

import pytest

from vantex import reporting
from vantex.reporting import (
    JSON_SCHEMA_VERSION,
    REPORT_FORMATS,
    REPORT_LEVELS,
    SECTION_REGISTRY,
    STANDARD_SECTIONS,
    ReportContext,
    SectionDefinition,
    build_json_report,
    build_report,
    sections_for,
)
from vantex.repository.discovery import (
    DiscoveryWarning,
    RepositoryDiscovery,
    RepositorySnapshot,
    WarningCode,
)


def test_registry_has_unique_stable_names() -> None:
    names = [section.name for section in SECTION_REGISTRY]

    assert len(names) == len(set(names))
    assert all(section.title for section in SECTION_REGISTRY)


@pytest.mark.parametrize("level", REPORT_LEVELS)
def test_json_schema_version_is_first_key_at_every_level(
    level: str,
    tmp_path: Path,
) -> None:
    (tmp_path / "main.py").write_text("", encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)
    sections = sections_for(level)

    first = build_json_report(snapshot, sections)
    payload = json.loads(first)

    assert isinstance(JSON_SCHEMA_VERSION, int)
    assert next(iter(payload)) == "schema_version"
    assert payload["schema_version"] == JSON_SCHEMA_VERSION == 1
    assert list(payload)[1:] == [section.name for section in sections]
    assert first == build_json_report(snapshot, sections)
    assert "schema_version" not in build_report(snapshot, sections)


def test_custom_section_can_be_appended(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("", encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)

    def render_custom(context: ReportContext) -> list[str]:
        return [f"- custom: {context.snapshot.file_count}"]

    custom = SectionDefinition("custom", "Custom", render_custom)

    report = build_report(snapshot, (*SECTION_REGISTRY, custom))

    assert report.endswith("## Custom\n\n- custom: 1\n")
    assert report.count("# VANTEX repository report") == 1


def test_report_levels_select_the_right_sections() -> None:
    assert REPORT_LEVELS == ("simple", "standard", "medium", "advanced")
    assert [section.name for section in sections_for("simple")] == [
        "plain_summary",
        "plain_profile",
        "languages",
        "plain_warnings",
    ]
    assert sections_for("standard") == STANDARD_SECTIONS
    assert [section.name for section in sections_for("medium")] == [
        "summary",
        "languages",
        "data_and_docs",
        "important_files",
        "test_files",
        "documentation_files",
        "warnings",
        "import_summary",
    ]
    assert sections_for("advanced") == SECTION_REGISTRY


def test_unknown_report_level_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown report level"):
        sections_for("unknown")


def test_build_context_skips_python_analysis_when_not_requested(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "main.py").write_text("import os\n", encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)

    def fail(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("Python analysis must not run")

    monkeypatch.setattr(reporting.ImportAnalyzer, "analyze", fail)
    monkeypatch.setattr(reporting.StructureAnalyzer, "analyze", fail)

    context = reporting._build_context(snapshot, sections_for("simple"))

    assert context.import_report == reporting._empty_import_report()
    assert context.structure_report == reporting._empty_structure_report()
    assert context.language_report.total_files == 1


def test_build_context_runs_python_analysis_when_requested(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "main.py").write_text("import os\n", encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)
    calls = {"imports": 0, "structure": 0}

    real_import = reporting.ImportAnalyzer.analyze
    real_structure = reporting.StructureAnalyzer.analyze

    def track_import(self: reporting.ImportAnalyzer, snapshot_arg: object) -> object:
        calls["imports"] += 1
        return real_import(self, snapshot_arg)

    def track_structure(
        self: reporting.StructureAnalyzer,
        snapshot_arg: object,
        import_report: object = None,
    ) -> object:
        calls["structure"] += 1
        return real_structure(self, snapshot_arg, import_report)

    monkeypatch.setattr(reporting.ImportAnalyzer, "analyze", track_import)
    monkeypatch.setattr(reporting.StructureAnalyzer, "analyze", track_structure)

    context = reporting._build_context(snapshot, sections_for("medium"))

    assert calls == {"imports": 1, "structure": 1}
    assert context.import_report.python_files == ("main.py",)


def test_build_context_runs_python_analysis_for_unknown_custom_sections(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "main.py").write_text("import os\n", encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)
    calls = {"imports": 0, "structure": 0}

    real_import = reporting.ImportAnalyzer.analyze
    real_structure = reporting.StructureAnalyzer.analyze

    def track_import(self: reporting.ImportAnalyzer, snapshot_arg: object) -> object:
        calls["imports"] += 1
        return real_import(self, snapshot_arg)

    def track_structure(
        self: reporting.StructureAnalyzer,
        snapshot_arg: object,
        import_report: object = None,
    ) -> object:
        calls["structure"] += 1
        return real_structure(self, snapshot_arg, import_report)

    monkeypatch.setattr(reporting.ImportAnalyzer, "analyze", track_import)
    monkeypatch.setattr(reporting.StructureAnalyzer, "analyze", track_structure)

    custom = SectionDefinition(
        "custom_imports",
        "Custom imports",
        lambda context: [f"- imports: {len(context.import_report.imports)}"],
        lambda context: {"imports": len(context.import_report.imports)},
    )
    report = build_report(snapshot, (custom,))
    payload = json.loads(build_json_report(snapshot, (custom,)))

    assert calls == {"imports": 2, "structure": 2}
    assert "- imports: 1" in report
    assert payload["custom_imports"] == {"imports": 1}


def test_default_sections_produce_expected_titles(tmp_path: Path) -> None:
    snapshot = RepositoryDiscovery().discover(tmp_path)

    report = build_report(snapshot)

    assert [line for line in report.splitlines() if line.startswith("## ")] == [
        f"## {section.title}" for section in STANDARD_SECTIONS
    ]


def test_json_report_follows_selected_level(tmp_path: Path) -> None:
    (tmp_path / ".coverage").write_text("data", encoding="utf-8")
    (tmp_path / "main.py").write_text("import os\n", encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)

    report = build_json_report(snapshot, sections_for("advanced"))
    payload = json.loads(report)

    assert list(payload) == [
        "schema_version",
        *(section.name for section in SECTION_REGISTRY),
    ]
    assert payload["schema_version"] == JSON_SCHEMA_VERSION == 1
    assert payload["plain_summary"] == {
        "files": 1,
        "folders": 0,
        "skipped": 1,
    }
    assert payload["languages"] == [
        {"language": "Python", "files": 1, "percentage": 100.0}
    ]
    assert payload["import_summary"]["external_packages"] == 1
    assert payload["external_packages"] == ["os"]
    assert payload["summary"]["warnings"] == 0
    assert payload["summary"]["skipped_items"] == 1
    warning = payload["warnings"][0]
    assert set(warning) == {"code", "path", "severity", "message"}
    assert warning["code"] == "ignored-file"
    assert warning["path"] == ".coverage"
    assert warning["severity"] == "info"
    assert warning["message"] == snapshot.warnings[0].message
    assert report == build_json_report(snapshot, sections_for("advanced"))


def test_clean_repository_reports_zero_warnings_and_skipped_items(
    tmp_path: Path,
) -> None:
    (tmp_path / ".coverage").write_text("data", encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)

    report = build_report(snapshot)
    payload = json.loads(build_json_report(snapshot, sections_for("standard")))

    assert "- Warnings: 0" in report
    assert "- Skipped items: 1" in report
    assert "## Warnings\n\n_None._\n" in report
    assert payload["summary"]["warnings"] == 0
    assert payload["summary"]["skipped_items"] == 1
    assert payload["warnings"] == [
        {
            "code": "ignored-file",
            "path": ".coverage",
            "severity": "info",
            "message": "Ignored file skipped: .coverage",
        }
    ]


def test_unreadable_path_reports_warning_and_other_skips_are_info(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / ".coverage").write_text("data", encoding="utf-8")
    (tmp_path / "broken.py").write_text("", encoding="utf-8")
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    original_stat = Path.stat

    def fake_stat(self: Path, *args: object, **kwargs: object) -> object:
        if self.name == "broken.py":
            error = OSError("Permission denied")
            error.strerror = "Permission denied"
            raise error
        return original_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fake_stat)
    snapshot = RepositoryDiscovery().discover(tmp_path)

    report = build_report(snapshot)
    payload = json.loads(build_json_report(snapshot, sections_for("standard")))

    assert "- Warnings: 1" in report
    assert "- Skipped items: 1" in report
    assert "- Unreadable file skipped: broken.py (Permission denied)" in report
    assert "- Ignored file skipped: .coverage" not in report
    assert payload["summary"]["warnings"] == 1
    assert payload["summary"]["skipped_items"] == 1
    assert {
        (entry["code"], entry["path"], entry["severity"])
        for entry in payload["warnings"]
    } == {
        ("ignored-file", ".coverage", "info"),
        ("unreadable-file", "broken.py", "warning"),
    }


def test_json_report_respects_simple_level_and_custom_section(
    tmp_path: Path,
) -> None:
    (tmp_path / "main.py").write_text("", encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)

    custom = SectionDefinition(
        "custom",
        "Custom",
        lambda context: [f"- custom: {context.snapshot.file_count}"],
    )

    payload = json.loads(
        build_json_report(snapshot, (*sections_for("simple"), custom))
    )

    assert list(payload) == [
        "schema_version",
        "plain_summary",
        "plain_profile",
        "languages",
        "plain_warnings",
        "custom",
    ]
    assert payload["schema_version"] == 1
    assert payload["plain_profile"] == {
        "main_language": "Python",
        "main_language_percentage": 100.0,
        "test_files": 0,
        "documentation_files": 0,
    }
    assert payload["plain_warnings"] == {}
    assert payload["custom"] == {"lines": ["- custom: 1"]}


def test_plain_sections_summarize_warnings_without_raw_paths(
    tmp_path: Path,
) -> None:
    warnings = (
        DiscoveryWarning(WarningCode.IGNORED_DIRECTORY, ".git"),
        DiscoveryWarning(WarningCode.IGNORED_FILE, ".coverage"),
        DiscoveryWarning(WarningCode.UNREADABLE_FILE, "locked.txt"),
    )
    snapshot = RepositorySnapshot(tmp_path, (), warnings)

    report = build_report(snapshot, sections_for("simple"))
    payload = json.loads(
        build_json_report(snapshot, sections_for("simple"))
    )

    assert "- 2 ignored items were skipped." in report
    assert "- 1 other item was skipped." in report
    assert ".git" not in report
    assert "locked.txt" not in report
    assert payload["plain_warnings"] == {
        "ignored_items_skipped": 2,
        "other_items_skipped": 1,
    }
    assert payload["plain_profile"] == {
        "main_language": None,
        "main_language_percentage": None,
        "test_files": 0,
        "documentation_files": 0,
    }
    assert "- No code files were detected." in report
    assert "- No test files were found." in report
    assert "- No documentation files were found." in report


def test_plain_profile_uses_singular_for_one_file(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Example\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_main.py").write_text("", encoding="utf-8")
    snapshot = RepositoryDiscovery().discover(tmp_path)

    report = build_report(snapshot, sections_for("simple"))

    assert "- Most detected code is Python (66.67%)." in report
    assert "- 1 test file was found." in report
    assert "- 1 documentation file was found." in report
    assert "_None._" in report


def test_report_formats_are_stable() -> None:
    assert REPORT_FORMATS == ("markdown", "json")
