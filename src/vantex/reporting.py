import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypedDict

from vantex.imports import ImportAnalyzer, ImportReport
from vantex.languages.detector import (
    LanguageDetection,
    LanguageDetector,
    LanguageReport,
)
from vantex.repository.discovery import (
    DiscoveryWarning,
    RepositoryFile,
    RepositorySnapshot,
    WarningSeverity,
)
from vantex.repository.metadata import (
    RepositoryMetadata,
    RepositoryMetadataAnalyzer,
)
from vantex.structure import StructureAnalyzer, StructureReport


@dataclass(frozen=True, slots=True)
class ReportContext:
    """Shared, computed inputs passed to every report section."""

    snapshot: RepositorySnapshot
    metadata: RepositoryMetadata
    language_report: LanguageReport
    import_report: ImportReport
    structure_report: StructureReport


@dataclass(frozen=True, slots=True)
class SectionDefinition:
    """One row in the report registry: a stable name, title and renderers."""

    name: str
    title: str
    render: Callable[[ReportContext], list[str]]
    data: Callable[[ReportContext], object] | None = None


def _language_lines(items: Sequence[LanguageDetection]) -> list[str]:
    if not items:
        return ["_None._"]

    lines = [
        "| Language | Files | Percentage |",
        "|---|---:|---:|",
    ]
    lines.extend(
        f"| {item.language} | {item.file_count} "
        f"| {item.percentage}% |"
        for item in items
    )
    return lines


def _bullet_paths(files: Sequence[RepositoryFile]) -> list[str]:
    return [f"- `{file.path}`" for file in files] or ["_None._"]


def _render_plain_summary(context: ReportContext) -> list[str]:
    return [
        f"- Files: {context.snapshot.file_count}",
        f"- Folders: {context.metadata.directory_count}",
        f"- Things skipped: {len(context.snapshot.warnings)}",
    ]


class _PlainProfileData(TypedDict):
    main_language: str | None
    main_language_percentage: float | None
    test_files: int
    documentation_files: int


def _plain_profile_data(context: ReportContext) -> _PlainProfileData:
    languages = context.language_report.languages
    return {
        "main_language": languages[0].language if languages else None,
        "main_language_percentage": languages[0].percentage if languages else None,
        "test_files": len(context.metadata.test_files),
        "documentation_files": len(context.metadata.documentation_files),
    }


def _count_sentence(
    count: int,
    singular: str,
    plural: str,
    past_participle: str,
) -> str:
    if count == 0:
        return f"- No {plural} were {past_participle}."
    word = singular if count == 1 else plural
    auxiliary = "was" if count == 1 else "were"
    return f"- {count} {word} {auxiliary} {past_participle}."


def _render_plain_profile(context: ReportContext) -> list[str]:
    data = _plain_profile_data(context)
    language = data["main_language"]
    percentage = data["main_language_percentage"]
    first = (
        f"- Most detected code is {language} ({percentage}%)."
        if language is not None
        else "- No code files were detected."
    )
    return [
        first,
        _count_sentence(
            data["test_files"],
            "test file",
            "test files",
            "found",
        ),
        _count_sentence(
            data["documentation_files"],
            "documentation file",
            "documentation files",
            "found",
        ),
    ]


def _plain_warnings_data(context: ReportContext) -> dict[str, int]:
    ignored = sum(
        1
        for warning in context.snapshot.warnings
        if warning.code.value.startswith("ignored")
    )
    other = len(context.snapshot.warnings) - ignored
    counts: dict[str, int] = {}
    if ignored:
        counts["ignored_items_skipped"] = ignored
    if other:
        counts["other_items_skipped"] = other
    return counts


def _render_plain_warnings(context: ReportContext) -> list[str]:
    counts = _plain_warnings_data(context)
    lines: list[str] = []
    if counts.get("ignored_items_skipped"):
        lines.append(
            _count_sentence(
                counts["ignored_items_skipped"],
                "ignored item",
                "ignored items",
                "skipped",
            )
        )
    if counts.get("other_items_skipped"):
        lines.append(
            _count_sentence(
                counts["other_items_skipped"],
                "other item",
                "other items",
                "skipped",
            )
        )
    return lines or ["_None._"]


def _warning_counts(warnings: Sequence[DiscoveryWarning]) -> tuple[int, int]:
    actual = sum(
        warning.severity is WarningSeverity.WARNING
        for warning in warnings
    )
    skipped = sum(
        warning.severity is WarningSeverity.INFO
        for warning in warnings
    )
    return actual, skipped


def _render_summary(context: ReportContext) -> list[str]:
    warnings, skipped = _warning_counts(context.snapshot.warnings)
    return [
        f"- Files: {context.snapshot.file_count}",
        f"- Directories: {context.metadata.directory_count}",
        f"- Maximum depth: {context.metadata.maximum_depth}",
        f"- Total size (bytes): {context.metadata.total_size_bytes}",
        f"- Important files: {len(context.metadata.important_files)}",
        f"- Test files: {len(context.metadata.test_files)}",
        (
            f"- Documentation files: "
            f"{len(context.metadata.documentation_files)}"
        ),
        f"- Detected files: {context.language_report.detected_files}",
        f"- Undetected files: {context.language_report.undetected_files}",
        f"- Warnings: {warnings}",
        f"- Skipped items: {skipped}",
    ]


def _render_languages(context: ReportContext) -> list[str]:
    return _language_lines(context.language_report.languages)


def _render_data_and_docs(context: ReportContext) -> list[str]:
    return _language_lines(context.language_report.data_and_docs)


def _render_important_files(context: ReportContext) -> list[str]:
    return _bullet_paths(context.metadata.important_files)


def _render_test_files(context: ReportContext) -> list[str]:
    return _bullet_paths(context.metadata.test_files)


def _render_documentation_files(context: ReportContext) -> list[str]:
    return _bullet_paths(context.metadata.documentation_files)


def _render_warnings(context: ReportContext) -> list[str]:
    return [
        f"- {warning}"
        for warning in context.snapshot.warnings
        if warning.severity is WarningSeverity.WARNING
    ] or ["_None._"]


def _render_internal_imports(context: ReportContext) -> list[str]:
    return [
        f"- `{edge.source}` -> `{edge.target}`"
        for edge in context.import_report.internal_imports
    ] or ["_None._"]


def _render_external_packages(context: ReportContext) -> list[str]:
    return [
        f"- `{name}`" for name in context.import_report.external_modules
    ] or ["_None._"]


def _render_import_summary(context: ReportContext) -> list[str]:
    report = context.import_report
    return [
        f"- Python files: {len(report.python_files)}",
        f"- Internal imports: {len(report.internal_imports)}",
        f"- External packages: {len(report.external_modules)}",
        f"- Unparsed files: {len(report.unparsed_files)}",
    ]


def _data_plain_summary(context: ReportContext) -> dict[str, int]:
    return {
        "files": context.snapshot.file_count,
        "folders": context.metadata.directory_count,
        "skipped": len(context.snapshot.warnings),
    }


def _data_summary(context: ReportContext) -> dict[str, int]:
    warnings, skipped = _warning_counts(context.snapshot.warnings)
    return {
        "files": context.snapshot.file_count,
        "directories": context.metadata.directory_count,
        "maximum_depth": context.metadata.maximum_depth,
        "total_size_bytes": context.metadata.total_size_bytes,
        "important_files": len(context.metadata.important_files),
        "test_files": len(context.metadata.test_files),
        "documentation_files": len(context.metadata.documentation_files),
        "detected_files": context.language_report.detected_files,
        "undetected_files": context.language_report.undetected_files,
        "warnings": warnings,
        "skipped_items": skipped,
    }


def _data_languages(
    items: Sequence[LanguageDetection],
) -> list[dict[str, object]]:
    return [
        {
            "language": item.language,
            "files": item.file_count,
            "percentage": item.percentage,
        }
        for item in items
    ]


def _data_paths(files: Sequence[RepositoryFile]) -> list[str]:
    return [file.path for file in files]


def _data_warnings(context: ReportContext) -> list[dict[str, str]]:
    return [
        {
            "code": warning.code.value,
            "path": warning.path,
            "severity": warning.severity.value,
            "message": warning.message,
        }
        for warning in context.snapshot.warnings
    ]


def _data_internal_imports(context: ReportContext) -> list[dict[str, str]]:
    return [
        {"source": edge.source, "target": edge.target}
        for edge in context.import_report.internal_imports
    ]


def _render_import_cycles(context: ReportContext) -> list[str]:
    return [
        "- " + ", ".join(f"`{path}`" for path in cycle)
        for cycle in context.structure_report.cycles
    ] or ["_None._"]


def _data_import_cycles(context: ReportContext) -> list[list[str]]:
    return [list(cycle) for cycle in context.structure_report.cycles]


def _render_branching_complexity(context: ReportContext) -> list[str]:
    return [
        f"- `{item.file}`: `{item.function}` "
        f"(line {item.line}, score {item.score})"
        for item in context.structure_report.complexity_hotspots
    ] or ["_None._"]


def _data_branching_complexity(
    context: ReportContext,
) -> list[dict[str, object]]:
    return [
        {
            "file": item.file,
            "function": item.function,
            "line": item.line,
            "score": item.score,
        }
        for item in context.structure_report.complexity_hotspots
    ]


def _data_import_summary(context: ReportContext) -> dict[str, int]:
    report = context.import_report
    return {
        "python_files": len(report.python_files),
        "internal_imports": len(report.internal_imports),
        "external_packages": len(report.external_modules),
        "unparsed_files": len(report.unparsed_files),
    }


SECTION_REGISTRY: tuple[SectionDefinition, ...] = (
    SectionDefinition(
        "plain_summary",
        "At a glance",
        _render_plain_summary,
        _data_plain_summary,
    ),
    SectionDefinition(
        "plain_profile",
        "What this looks like",
        _render_plain_profile,
        _plain_profile_data,
    ),
    SectionDefinition("summary", "Summary", _render_summary, _data_summary),
    SectionDefinition(
        "languages",
        "Languages",
        _render_languages,
        lambda context: _data_languages(context.language_report.languages),
    ),
    SectionDefinition(
        "data_and_docs",
        "Data & docs",
        _render_data_and_docs,
        lambda context: _data_languages(
            context.language_report.data_and_docs
        ),
    ),
    SectionDefinition(
        "important_files",
        "Important files",
        _render_important_files,
        lambda context: _data_paths(context.metadata.important_files),
    ),
    SectionDefinition(
        "test_files",
        "Test files",
        _render_test_files,
        lambda context: _data_paths(context.metadata.test_files),
    ),
    SectionDefinition(
        "documentation_files",
        "Documentation files",
        _render_documentation_files,
        lambda context: _data_paths(context.metadata.documentation_files),
    ),
    SectionDefinition(
        "warnings", "Warnings", _render_warnings, _data_warnings
    ),
    SectionDefinition(
        "plain_warnings",
        "Warnings",
        _render_plain_warnings,
        _plain_warnings_data,
    ),
    SectionDefinition(
        "import_summary",
        "Import summary",
        _render_import_summary,
        _data_import_summary,
    ),
    SectionDefinition(
        "internal_imports",
        "Internal imports",
        _render_internal_imports,
        _data_internal_imports,
    ),
    SectionDefinition(
        "external_packages",
        "External packages",
        _render_external_packages,
        lambda context: list(context.import_report.external_modules),
    ),
    SectionDefinition(
        "import_cycles",
        "Import cycles",
        _render_import_cycles,
        _data_import_cycles,
    ),
    SectionDefinition(
        "branching_complexity",
        "Branching complexity",
        _render_branching_complexity,
        _data_branching_complexity,
    ),
)

SIMPLE_SECTION_NAMES = frozenset({
    "plain_summary",
    "plain_profile",
    "languages",
    "plain_warnings",
})
STANDARD_SECTION_NAMES = frozenset({
    "summary",
    "languages",
    "data_and_docs",
    "important_files",
    "test_files",
    "documentation_files",
    "warnings",
})
MEDIUM_SECTION_NAMES = frozenset({
    "summary",
    "languages",
    "data_and_docs",
    "important_files",
    "test_files",
    "documentation_files",
    "warnings",
    "import_summary",
})


def sections_for(level: str) -> tuple[SectionDefinition, ...]:
    """Select the section set for a report level."""

    if level == "simple":
        names = SIMPLE_SECTION_NAMES
    elif level == "standard":
        names = STANDARD_SECTION_NAMES
    elif level == "medium":
        names = MEDIUM_SECTION_NAMES
    elif level == "advanced":
        return SECTION_REGISTRY
    else:
        raise ValueError(f"Unknown report level: {level}")

    return tuple(
        section for section in SECTION_REGISTRY if section.name in names
    )


STANDARD_SECTIONS = sections_for("standard")
REPORT_LEVELS = ("simple", "standard", "medium", "advanced")
REPORT_FORMATS = ("markdown", "json")
JSON_SCHEMA_VERSION = 1


PYTHON_ANALYSIS_SECTION_NAMES = frozenset({
    "import_summary",
    "internal_imports",
    "external_packages",
    "import_cycles",
    "branching_complexity",
})
NON_PYTHON_SECTION_NAMES = frozenset(
    section.name
    for section in SECTION_REGISTRY
    if section.name not in PYTHON_ANALYSIS_SECTION_NAMES
)


def _needs_python_analysis(sections: Sequence[SectionDefinition]) -> bool:
    # Known non-Python sections can skip AST work. Unknown/custom sections
    # fall back to the conservative path so existing custom renderers keep the
    # same context they received before demand-driven analysis existed.
    return any(
        section.name not in NON_PYTHON_SECTION_NAMES
        for section in sections
    )


def _empty_import_report() -> ImportReport:
    return ImportReport(
        python_files=(),
        imports=(),
        external_modules=(),
        unparsed_files=(),
    )


def _empty_structure_report() -> StructureReport:
    return StructureReport(cycles=(), complexity_hotspots=())


def _build_context(
    snapshot: RepositorySnapshot,
    sections: Sequence[SectionDefinition] = SECTION_REGISTRY,
) -> ReportContext:
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)
    language_report = LanguageDetector().detect(snapshot)

    if _needs_python_analysis(sections):
        import_report = ImportAnalyzer().analyze(snapshot)
        structure_report = StructureAnalyzer().analyze(
            snapshot, import_report
        )
    else:
        import_report = _empty_import_report()
        structure_report = _empty_structure_report()

    return ReportContext(
        snapshot=snapshot,
        metadata=metadata,
        language_report=language_report,
        import_report=import_report,
        structure_report=structure_report,
    )


def build_report(
    snapshot: RepositorySnapshot,
    sections: Sequence[SectionDefinition] = STANDARD_SECTIONS,
) -> str:
    """Render a deterministic Markdown report from registered sections."""

    context = _build_context(snapshot, sections)

    lines = ["# VANTEX repository report", ""]
    for index, section in enumerate(sections):
        if index:
            lines.append("")
        lines.extend([f"## {section.title}", ""])
        lines.extend(section.render(context))

    return "\n".join(lines) + "\n"


def build_json_report(
    snapshot: RepositorySnapshot,
    sections: Sequence[SectionDefinition] = STANDARD_SECTIONS,
) -> str:
    """Render the selected sections as deterministic machine-readable JSON."""

    context = _build_context(snapshot, sections)
    payload: dict[str, object] = {
        "schema_version": JSON_SCHEMA_VERSION,
    }
    for section in sections:
        payload[section.name] = (
            section.data(context)
            if section.data is not None
            else {"lines": section.render(context)}
        )

    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
