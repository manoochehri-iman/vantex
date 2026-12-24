from pathlib import Path

import pytest

from vantex.repository.discovery import RepositoryDiscovery
from vantex.repository.metadata import RepositoryMetadataAnalyzer


def create_repository(tmp_path: Path) -> Path:
    (tmp_path / "src" / "app").mkdir(parents=True)
    (tmp_path / "tests").mkdir()
    (tmp_path / "docs").mkdir()

    (tmp_path / "pyproject.toml").write_text(
        "[project]\nname = 'example'\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# Example\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "app" / "main.py").write_text(
        "print('hello')\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "test_main.py").write_text(
        "def test_main(): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "guide.rst").write_text(
        "Project guide\n",
        encoding="utf-8",
    )

    return tmp_path


def test_analyze_directory_count_and_depth(tmp_path):
    repository = create_repository(tmp_path)

    snapshot = RepositoryDiscovery().discover(repository)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    assert metadata.directory_count == 4
    assert metadata.maximum_depth == 2


def test_calculate_total_size(tmp_path):
    repository = create_repository(tmp_path)

    snapshot = RepositoryDiscovery().discover(repository)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    expected_size = sum(file.size_bytes for file in snapshot.files)

    assert metadata.total_size_bytes == expected_size


def test_detect_important_files(tmp_path):
    repository = create_repository(tmp_path)

    snapshot = RepositoryDiscovery().discover(repository)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    assert [file.path for file in metadata.important_files] == [
        "pyproject.toml"
    ]


def test_detect_test_files(tmp_path):
    repository = create_repository(tmp_path)

    snapshot = RepositoryDiscovery().discover(repository)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    assert [file.path for file in metadata.test_files] == [
        "tests/test_main.py"
    ]


def test_detect_test_files_across_languages(tmp_path):
    (tmp_path / "example_test.go").write_text(
        "package example\n",
        encoding="utf-8",
    )

    snapshot = RepositoryDiscovery().discover(tmp_path)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    assert [file.path for file in metadata.test_files] == [
        "example_test.go"
    ]


def test_detect_documentation_files(tmp_path):
    repository = create_repository(tmp_path)

    snapshot = RepositoryDiscovery().discover(repository)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    assert {
        file.path for file in metadata.documentation_files
    } == {
        "README.md",
        "docs/guide.rst",
    }


def test_find_largest_files(tmp_path):
    repository = create_repository(tmp_path)

    snapshot = RepositoryDiscovery().discover(repository)
    metadata = RepositoryMetadataAnalyzer(
        largest_files_limit=2
    ).analyze(snapshot)

    assert len(metadata.largest_files) == 2

    sizes = [
        file.size_bytes for file in metadata.largest_files
    ]

    assert sizes == sorted(sizes, reverse=True)


def test_largest_files_limit_cannot_be_negative():
    with pytest.raises(ValueError):
        RepositoryMetadataAnalyzer(largest_files_limit=-1)


def test_analyze_empty_repository(tmp_path):
    snapshot = RepositoryDiscovery().discover(tmp_path)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    assert metadata.directory_count == 0
    assert metadata.maximum_depth == 0
    assert metadata.total_size_bytes == 0
    assert metadata.largest_files == ()
    assert metadata.important_files == ()
    assert metadata.test_files == ()
    assert metadata.documentation_files == ()


def test_largest_files_limit_can_be_zero(tmp_path):
    repository = create_repository(tmp_path)

    snapshot = RepositoryDiscovery().discover(repository)
    metadata = RepositoryMetadataAnalyzer(
        largest_files_limit=0
    ).analyze(snapshot)

    assert metadata.largest_files == ()


def test_detect_common_root_config_files(tmp_path: Path) -> None:
    filenames = (
        ".gitignore",
        ".gitattributes",
        ".editorconfig",
        "LICENSE",
        "tox.ini",
        "pytest.ini",
        ".pre-commit-config.yaml",
        "noxfile.py",
        "docker-compose.yaml",
        "manifest.in",
        "Dockerfile.dev",
    )

    for filename in filenames:
        (tmp_path / filename).write_text("", encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    assert {
        file.path for file in metadata.important_files
    } == set(filenames)


@pytest.mark.parametrize(
    ("relative_path", "expected"),
    [
        ("README.md", True),
        ("README.txt", True),
        ("CHANGELOG.md", True),
        ("docs/guide.rst", True),
        ("documentation/api.md", True),
        ("CHANGES.txt", True),
        ("src/changes.py", False),
        ("src/documentation.py", False),
        ("docs/data.json", False),
        ("src/notes.md", False),
        ("tests/fixtures/notes.md", False),
        ("tests/__mocks__/notes.md", False),
    ],
)
def test_documentation_classification(
    tmp_path: Path,
    relative_path: str,
    expected: bool,
) -> None:
    file_path = tmp_path / relative_path
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text("", encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    documented = [file.path for file in metadata.documentation_files]

    assert documented == ([relative_path] if expected else [])


def test_detect_container_and_makefile_variants(tmp_path: Path) -> None:
    filenames = (
        "Dockerfile.prod",
        "containerfile.dev",
        "dockerfile",
        "makefile",
        "GNUmakefile.dev",
        "DockerfileHelper.java",
    )

    for filename in filenames:
        (tmp_path / filename).write_text("", encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)
    metadata = RepositoryMetadataAnalyzer().analyze(snapshot)

    assert {file.path for file in metadata.important_files} == set(
        filenames[:-1]
    )


def test_analyze_requires_repository_snapshot() -> None:
    with pytest.raises(TypeError, match="RepositorySnapshot"):
        RepositoryMetadataAnalyzer().analyze(None)


@pytest.mark.parametrize("invalid_limit", [1.5, True, "2"])
def test_largest_files_limit_must_be_an_integer(
    invalid_limit: object,
) -> None:
    with pytest.raises(TypeError, match="integer"):
        RepositoryMetadataAnalyzer(largest_files_limit=invalid_limit)
