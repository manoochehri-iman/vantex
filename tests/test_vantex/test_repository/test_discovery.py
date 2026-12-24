from pathlib import Path

import pytest

from vantex.repository.discovery import (
    WARNING_REGISTRY,
    DiscoveryWarning,
    RepositoryDiscovery,
    RepositoryDiscoveryError,
    RepositorySnapshot,
    WarningCode,
    WarningSeverity,
)


def has_warning(
    snapshot: RepositorySnapshot,
    code: WarningCode,
    path: str,
) -> bool:
    return any(
        warning.code is code and warning.path == path
        for warning in snapshot.warnings
    )


def test_discover_files_from_repository(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("print('hello')", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Project", encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert snapshot.file_count == 2
    assert {file.path for file in snapshot.files} == {
        "main.py",
        "README.md",
    }
    assert snapshot.warnings == ()


def test_detect_file_extensions(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "utils.py").write_text("", encoding="utf-8")
    (tmp_path / "README.md").write_text("", encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert snapshot.extension_counts == {
        ".md": 1,
        ".py": 2,
    }


def test_ignore_default_directories(tmp_path: Path) -> None:
    ignored = tmp_path / ".venv"
    ignored.mkdir()
    (ignored / "package.py").write_text("", encoding="utf-8")

    (tmp_path / "main.py").write_text("", encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert snapshot.file_count == 1
    assert snapshot.files[0].path == "main.py"


def test_ignore_egg_info_directories(tmp_path: Path) -> None:
    ignored = tmp_path / "example.egg-info"
    ignored.mkdir()
    (ignored / "PKG-INFO").write_text("metadata", encoding="utf-8")

    (tmp_path / "main.py").write_text("", encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert snapshot.file_count == 1
    assert snapshot.files[0].path == "main.py"


def test_ignore_generated_files(tmp_path: Path) -> None:
    (tmp_path / ".coverage").write_text("data", encoding="utf-8")
    (tmp_path / "module.pyc").write_bytes(b"compiled")
    (tmp_path / "main.py").write_text("print('hello')", encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert snapshot.file_count == 1
    assert snapshot.files[0].path == "main.py"


def test_support_custom_ignored_directories(tmp_path: Path) -> None:
    ignored = tmp_path / "generated"
    ignored.mkdir()
    (ignored / "output.py").write_text("", encoding="utf-8")

    (tmp_path / "main.py").write_text("", encoding="utf-8")

    discovery = RepositoryDiscovery(
        ignored_directories={"generated"}
    )
    snapshot = discovery.discover(tmp_path)

    assert snapshot.file_count == 1
    assert has_warning(
        snapshot, WarningCode.IGNORED_DIRECTORY, "generated"
    )


def test_custom_ignores_extend_defaults(tmp_path: Path) -> None:
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "dependency.py").write_text("", encoding="utf-8")
    (tmp_path / "generated").mkdir()
    (tmp_path / "generated" / "output.py").write_text("", encoding="utf-8")
    (tmp_path / ".coverage").write_text("data", encoding="utf-8")
    (tmp_path / "secrets.env").write_text("x=1", encoding="utf-8")
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    discovery = RepositoryDiscovery(
        ignored_directories={"generated"},
        ignored_files={"secrets.env"},
    )
    snapshot = discovery.discover(tmp_path)

    assert [file.path for file in snapshot.files] == ["main.py"]
    assert has_warning(snapshot, WarningCode.IGNORED_DIRECTORY, ".venv")
    assert has_warning(
        snapshot, WarningCode.IGNORED_DIRECTORY, "generated"
    )
    assert has_warning(snapshot, WarningCode.IGNORED_FILE, ".coverage")
    assert has_warning(snapshot, WarningCode.IGNORED_FILE, "secrets.env")


def test_empty_custom_ignores_keep_defaults(tmp_path: Path) -> None:
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "dependency.py").write_text("", encoding="utf-8")
    (tmp_path / ".coverage").write_text("data", encoding="utf-8")
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    discovery = RepositoryDiscovery(
        ignored_directories=set(),
        ignored_files=set(),
    )
    snapshot = discovery.discover(tmp_path)

    assert [file.path for file in snapshot.files] == ["main.py"]
    assert has_warning(snapshot, WarningCode.IGNORED_DIRECTORY, ".venv")
    assert has_warning(snapshot, WarningCode.IGNORED_FILE, ".coverage")


def test_include_directories_scans_named_defaults(tmp_path: Path) -> None:
    build = tmp_path / "build"
    build.mkdir()
    (build / "generated.py").write_text("", encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "bundle.py").write_text("", encoding="utf-8")
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    discovery = RepositoryDiscovery(include_directories={"build"})
    snapshot = discovery.discover(tmp_path)

    assert [file.path for file in snapshot.files] == [
        "build/generated.py",
        "main.py",
    ]
    assert not has_warning(
        snapshot, WarningCode.IGNORED_DIRECTORY, "build"
    )
    assert has_warning(snapshot, WarningCode.IGNORED_DIRECTORY, "dist")


def test_explicit_ignores_win_over_include_directories(
    tmp_path: Path,
) -> None:
    build = tmp_path / "build"
    build.mkdir()
    (build / "generated.py").write_text("", encoding="utf-8")
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    discovery = RepositoryDiscovery(
        ignored_directories={"build"},
        include_directories={"build"},
    )
    snapshot = discovery.discover(tmp_path)

    assert [file.path for file in snapshot.files] == ["main.py"]
    assert has_warning(snapshot, WarningCode.IGNORED_DIRECTORY, "build")


def test_include_directories_keeps_nested_skips_and_symlinks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    build = tmp_path / "build"
    build.mkdir()
    (build / "generated.py").write_text("", encoding="utf-8")
    (build / "__pycache__").mkdir()
    (build / "__pycache__" / "cached.pyc").write_bytes(b"compiled")
    linked = build / "linked"
    linked.mkdir()
    (linked / "inside.py").write_text("", encoding="utf-8")

    original_is_symlink = Path.is_symlink

    def fake_is_symlink(
        self: Path, *args: object, **kwargs: object
    ) -> bool:
        if self.name == "linked":
            return True
        return original_is_symlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)

    snapshot = RepositoryDiscovery(
        include_directories={"build"}
    ).discover(tmp_path)

    assert [file.path for file in snapshot.files] == ["build/generated.py"]
    assert has_warning(
        snapshot, WarningCode.IGNORED_DIRECTORY, "build/__pycache__"
    )
    assert has_warning(
        snapshot, WarningCode.SYMLINKED_DIRECTORY, "build/linked"
    )


def test_unknown_include_directories_are_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown default-ignored"):
        RepositoryDiscovery(include_directories={"src"})


def test_reject_nonexistent_repository() -> None:
    discovery = RepositoryDiscovery()

    with pytest.raises(RepositoryDiscoveryError):
        discovery.discover("nonexistent_repository_path")


def test_reject_file_as_repository(tmp_path: Path) -> None:
    file_path = tmp_path / "file.txt"
    file_path.write_text("test", encoding="utf-8")

    with pytest.raises(RepositoryDiscoveryError):
        RepositoryDiscovery().discover(file_path)


def test_discover_empty_repository(tmp_path: Path) -> None:
    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert snapshot.file_count == 0
    assert snapshot.files == ()
    assert snapshot.extension_counts == {}
    assert snapshot.warnings == ()


def test_report_default_ignored_entries(tmp_path: Path) -> None:
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "output.py").write_text("", encoding="utf-8")
    (tmp_path / ".coverage").write_text("", encoding="utf-8")
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert [file.path for file in snapshot.files] == ["main.py"]
    assert has_warning(snapshot, WarningCode.IGNORED_DIRECTORY, "build")
    assert has_warning(snapshot, WarningCode.IGNORED_FILE, ".coverage")


def test_report_unreadable_directory_without_aborting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    def fake_walk(top, onerror=None):
        error = OSError("Permission denied")
        error.filename = str(Path(top) / "locked")
        onerror(error)
        yield str(top), [], ["main.py"]

    monkeypatch.setattr(
        "vantex.repository.discovery.os.walk",
        fake_walk,
    )

    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert [file.path for file in snapshot.files] == ["main.py"]
    assert has_warning(
        snapshot, WarningCode.UNREADABLE_DIRECTORY, "locked"
    )


def test_report_symlinked_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "inside.py").write_text("", encoding="utf-8")
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    original_is_symlink = Path.is_symlink

    def fake_is_symlink(self, *args, **kwargs):
        if self.name == "linked":
            return True
        return original_is_symlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)

    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert [file.path for file in snapshot.files] == ["main.py"]
    assert has_warning(
        snapshot, WarningCode.SYMLINKED_DIRECTORY, "linked"
    )


def test_report_unreadable_file_and_continue(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "broken.py").write_text("", encoding="utf-8")
    (tmp_path / "main.py").write_text("", encoding="utf-8")

    original_stat = Path.stat

    def fake_stat(self, *args, **kwargs):
        if self.name == "broken.py":
            error = OSError("Permission denied")
            error.strerror = "Permission denied"
            raise error
        return original_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fake_stat)

    snapshot = RepositoryDiscovery().discover(tmp_path)

    assert [file.path for file in snapshot.files] == ["main.py"]
    assert has_warning(snapshot, WarningCode.UNREADABLE_FILE, "broken.py")
    unreadable = next(
        warning
        for warning in snapshot.warnings
        if warning.code is WarningCode.UNREADABLE_FILE
    )
    assert unreadable.detail == "Permission denied"


@pytest.mark.parametrize(
    ("code", "detail", "expected"),
    [
        (
            WarningCode.UNREADABLE_DIRECTORY,
            "",
            "Unreadable directory skipped: .venv",
        ),
        (
            WarningCode.SYMLINKED_DIRECTORY,
            "",
            "Symlinked directory skipped: .venv",
        ),
        (
            WarningCode.IGNORED_DIRECTORY,
            "",
            "Ignored directory skipped: .venv",
        ),
        (
            WarningCode.IGNORED_FILE,
            "",
            "Ignored file skipped: .venv",
        ),
        (
            WarningCode.NON_REGULAR_FILE,
            "",
            "Non-regular file skipped: .venv",
        ),
        (
            WarningCode.UNREADABLE_FILE,
            "Permission denied",
            "Unreadable file skipped: .venv (Permission denied)",
        ),
    ],
)
def test_warning_messages_match_previous_output(
    code: WarningCode,
    detail: str,
    expected: str,
) -> None:
    warning = DiscoveryWarning(code, ".venv", detail)

    assert warning.message == expected
    assert str(warning) == expected


def test_warning_registry_is_complete() -> None:
    assert set(WARNING_REGISTRY) == set(WarningCode)

    for code, definition in WARNING_REGISTRY.items():
        rendered = definition.template.format(path="p", detail="d")
        assert "{" not in rendered
        assert definition.severity in WarningSeverity
        assert DiscoveryWarning(code, "p", "d").severity is (
            definition.severity
        )


def test_warning_severities_split_expected_skips_from_problems() -> None:
    assert {
        code: definition.severity
        for code, definition in WARNING_REGISTRY.items()
    } == {
        WarningCode.IGNORED_DIRECTORY: WarningSeverity.INFO,
        WarningCode.IGNORED_FILE: WarningSeverity.INFO,
        WarningCode.SYMLINKED_DIRECTORY: WarningSeverity.INFO,
        WarningCode.NON_REGULAR_FILE: WarningSeverity.INFO,
        WarningCode.UNREADABLE_DIRECTORY: WarningSeverity.WARNING,
        WarningCode.UNREADABLE_FILE: WarningSeverity.WARNING,
    }


def test_warning_definition_is_shared() -> None:
    warning = DiscoveryWarning(WarningCode.IGNORED_DIRECTORY, ".venv")

    assert warning.definition is WARNING_REGISTRY[warning.code]