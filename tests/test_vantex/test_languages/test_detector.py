from pathlib import Path

import pytest

from vantex.languages.detector import (
    LanguageCategory,
    LanguageDetector,
)
from vantex.repository.discovery import RepositoryDiscovery


def create_snapshot(tmp_path: Path, filenames: list[str]):
    for filename in filenames:
        file_path = tmp_path / filename
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text("", encoding="utf-8")

    return RepositoryDiscovery().discover(tmp_path)


def test_detect_python_and_javascript(tmp_path: Path) -> None:
    snapshot = create_snapshot(
        tmp_path,
        ["main.py", "utils.py", "app.js"],
    )

    report = LanguageDetector().detect(snapshot)

    assert report.total_files == 3
    assert report.detected_files == 3
    assert report.undetected_files == 0
    assert len(report.languages) == 2

    assert report.languages[0].language == "Python"
    assert report.languages[0].file_count == 2
    assert report.languages[0].percentage == 66.67

    assert report.languages[1].language == "JavaScript"
    assert report.languages[1].file_count == 1
    assert report.languages[1].percentage == 33.33


def test_detect_special_filenames(tmp_path: Path) -> None:
    snapshot = create_snapshot(
        tmp_path,
        ["Dockerfile", "Makefile", "Jenkinsfile"],
    )

    report = LanguageDetector().detect(snapshot)

    detected = {
        item.language: item.file_count
        for item in report.languages
    }

    assert detected == {
        "Dockerfile": 1,
        "Groovy": 1,
        "Makefile": 1,
    }


def test_detect_dockerfile_variants(tmp_path: Path) -> None:
    snapshot = create_snapshot(
        tmp_path,
        ["Dockerfile", "Dockerfile.dev", "Containerfile.prod"],
    )

    report = LanguageDetector().detect(snapshot)

    detected = {
        item.language: item.file_count
        for item in report.languages
    }

    assert detected == {"Dockerfile": 3}
    assert report.detected_files == 3
    assert report.undetected_files == 0


def test_ignore_unsupported_extensions(tmp_path: Path) -> None:
    snapshot = create_snapshot(
        tmp_path,
        ["main.py", "unknown.xyz", "notes.txt"],
    )

    report = LanguageDetector().detect(snapshot)

    assert report.total_files == 3
    assert report.detected_files == 1
    assert report.undetected_files == 2
    assert len(report.languages) == 1
    assert report.languages[0].language == "Python"


def test_detect_multiple_languages(tmp_path: Path) -> None:
    snapshot = create_snapshot(
        tmp_path,
        [
            "main.py",
            "app.js",
            "server.go",
            "Main.java",
            "style.css",
            "index.html",
        ],
    )

    report = LanguageDetector().detect(snapshot)

    assert report.detected_files == 6
    assert len(report.languages) == 6

    total_percentage = sum(
        item.percentage for item in report.languages
    )

    # Per-language rounding can shift the displayed total by a few
    # hundredths; it must stay within one rounding step per language.
    assert abs(total_percentage - 100) < 0.1


def test_detect_empty_repository(tmp_path: Path) -> None:
    snapshot = RepositoryDiscovery().discover(tmp_path)

    report = LanguageDetector().detect(snapshot)

    assert report.total_files == 0
    assert report.detected_files == 0
    assert report.undetected_files == 0
    assert report.languages == ()


def test_language_order_is_deterministic(tmp_path: Path) -> None:
    snapshot = create_snapshot(
        tmp_path,
        ["z.py", "a.js", "b.py", "c.js"],
    )

    report = LanguageDetector().detect(snapshot)

    assert [item.language for item in report.languages] == [
        "JavaScript",
        "Python",
    ]


def test_detect_lowercase_special_filenames(tmp_path: Path) -> None:
    snapshot = create_snapshot(
        tmp_path,
        ["dockerfile", "makefile", "containerfile.prod"],
    )

    report = LanguageDetector().detect(snapshot)

    detected = {
        item.language: item.file_count
        for item in report.languages
    }

    assert detected == {"Dockerfile": 2, "Makefile": 1}
    assert report.detected_files == 3


def test_similar_names_are_not_detected_as_dockerfiles(
    tmp_path: Path,
) -> None:
    snapshot = create_snapshot(
        tmp_path,
        [
            "DockerfileHelper.java",
            "Dockerfile.prod",
            "ContainerfileBuilder.go",
        ],
    )

    report = LanguageDetector().detect(snapshot)

    detected = {
        item.language: item.file_count
        for item in report.languages
    }

    assert detected == {
        "Dockerfile": 1,
        "Go": 1,
        "Java": 1,
    }


def test_code_and_data_docs_are_separate(tmp_path: Path) -> None:
    snapshot = create_snapshot(
        tmp_path,
        ["main.py", "data.json", "config.yaml", "README.md"],
    )

    report = LanguageDetector().detect(snapshot)

    assert [(item.language, item.file_count)
            for item in report.languages] == [("Python", 1)]
    assert [(item.language, item.file_count)
            for item in report.data_and_docs] == [
        ("JSON", 1),
        ("Markdown", 1),
        ("YAML", 1),
    ]
    assert all(
        item.category is LanguageCategory.CODE
        for item in report.languages
    )
    assert all(
        item.category is not LanguageCategory.CODE
        for item in report.data_and_docs
    )
    assert report.languages[0].percentage == 25.0
    assert all(item.percentage == 25.0 for item in report.data_and_docs)


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("core.s", "Assembly"),
        ("main.zig", "Zig"),
        ("app.carbon", "Carbon"),
        ("module.mojo", "Mojo"),
        ("main.odin", "Odin"),
        ("app.gleam", "Gleam"),
        ("main.v", "V"),
        ("types.d.ts", "TypeScript"),
    ],
)
def test_registry_covers_low_level_and_new_languages(
    tmp_path: Path,
    filename: str,
    expected: str,
) -> None:
    snapshot = create_snapshot(tmp_path, [filename])

    report = LanguageDetector().detect(snapshot)

    names = {
        item.language
        for item in report.languages + report.data_and_docs
    }
    assert names == {expected}
    assert report.detected_files == 1


def test_registry_is_internally_consistent() -> None:
    seen_extensions: dict[str, str] = {}
    seen_special_names: dict[str, str] = {}

    for definition in LanguageDetector.LANGUAGE_REGISTRY:
        assert definition.name
        assert definition.category in LanguageCategory

        for extension in definition.extensions:
            assert extension.startswith(".")
            assert extension == extension.lower()
            assert extension not in seen_extensions
            seen_extensions[extension] = definition.name

        for name in definition.special_names:
            lowercase = name.lower()
            assert lowercase not in seen_special_names
            seen_special_names[lowercase] = definition.name

    assert seen_extensions[".py"] == "Python"
    assert seen_extensions[".d.ts"] == "TypeScript"
    assert seen_special_names["dockerfile"] == "Dockerfile"

