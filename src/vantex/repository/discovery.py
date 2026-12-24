import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class RepositoryDiscoveryError(Exception):
    """Raised when repository discovery cannot be completed."""


class WarningCode(str, Enum):
    """Stable, machine-readable identity of a discovery warning."""

    UNREADABLE_DIRECTORY = "unreadable-directory"
    SYMLINKED_DIRECTORY = "symlinked-directory"
    IGNORED_DIRECTORY = "ignored-directory"
    IGNORED_FILE = "ignored-file"
    NON_REGULAR_FILE = "non-regular-file"
    UNREADABLE_FILE = "unreadable-file"


class WarningSeverity(str, Enum):
    """Data-only classification; derived from the registry, never stored."""

    INFO = "info"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class WarningDefinition:
    """One row in the warning registry: identity, prose and classification."""

    template: str
    severity: WarningSeverity = WarningSeverity.INFO


WARNING_REGISTRY: dict[WarningCode, WarningDefinition] = {
    WarningCode.UNREADABLE_DIRECTORY: WarningDefinition(
        "Unreadable directory skipped: {path}",
        WarningSeverity.WARNING,
    ),
    WarningCode.SYMLINKED_DIRECTORY: WarningDefinition(
        "Symlinked directory skipped: {path}",
    ),
    WarningCode.IGNORED_DIRECTORY: WarningDefinition(
        "Ignored directory skipped: {path}",
    ),
    WarningCode.IGNORED_FILE: WarningDefinition(
        "Ignored file skipped: {path}",
    ),
    WarningCode.NON_REGULAR_FILE: WarningDefinition(
        "Non-regular file skipped: {path}",
    ),
    WarningCode.UNREADABLE_FILE: WarningDefinition(
        "Unreadable file skipped: {path} ({detail})",
        WarningSeverity.WARNING,
    ),
}


@dataclass(frozen=True, slots=True)
class DiscoveryWarning:
    """A skipped path with a stable code and registry-derived message."""

    code: WarningCode
    path: str
    detail: str = ""

    @property
    def definition(self) -> WarningDefinition:
        return WARNING_REGISTRY[self.code]

    @property
    def message(self) -> str:
        return self.definition.template.format(
            path=self.path,
            detail=self.detail,
        )

    @property
    def severity(self) -> WarningSeverity:
        return self.definition.severity

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True, slots=True)
class RepositoryFile:
    path: str
    extension: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class RepositorySnapshot:
    root: Path
    files: tuple[RepositoryFile, ...]
    warnings: tuple[DiscoveryWarning, ...] = ()

    @property
    def file_count(self) -> int:
        return len(self.files)

    @property
    def extension_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}

        for file in self.files:
            extension = file.extension or "[no extension]"
            counts[extension] = counts.get(extension, 0) + 1

        return dict(sorted(counts.items()))


class RepositoryDiscovery:
    """Discover relevant files and basic structure of a repository."""

    DEFAULT_IGNORED_DIRECTORIES = frozenset({
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "node_modules",
        "dist",
        "build",
        ".tox",
    })

    IGNORED_DIRECTORY_SUFFIXES = (".egg-info",)

    DEFAULT_IGNORED_FILES = frozenset({
        ".coverage",
    })

    def __init__(
        self,
        ignored_directories: set[str] | None = None,
        ignored_files: set[str] | None = None,
        include_directories: set[str] | None = None,
    ) -> None:
        # Custom ignores extend the defaults; include_directories removes
        # named defaults for this discovery instance only. Explicit ignores
        # passed by the caller always win over include_directories.
        included = frozenset(include_directories or ())
        unknown = included - self.DEFAULT_IGNORED_DIRECTORIES
        if unknown:
            raise ValueError(
                "Unknown default-ignored directory names: "
                + ", ".join(sorted(unknown))
            )

        self.include_directories = included
        self.ignored_directories = (
            self.DEFAULT_IGNORED_DIRECTORIES - included
        ) | frozenset(ignored_directories or ())

        self.ignored_files = (
            self.DEFAULT_IGNORED_FILES
            | frozenset(ignored_files or ())
        )

    def discover(
        self,
        repository_path: str | Path = ".",
    ) -> RepositorySnapshot:
        root = Path(repository_path).resolve()

        if not root.exists():
            raise RepositoryDiscoveryError(
                f"Repository path does not exist: {root}"
            )

        if not root.is_dir():
            raise RepositoryDiscoveryError(
                f"Repository path is not a directory: {root}"
            )

        discovered_files: list[RepositoryFile] = []
        warnings: list[DiscoveryWarning] = []

        def relative(path: str | Path) -> str:
            candidate = Path(path)
            try:
                return candidate.relative_to(root).as_posix()
            except ValueError:
                return candidate.as_posix()

        def on_walk_error(error: OSError) -> None:
            path = (
                relative(str(error.filename))
                if error.filename is not None
                else "<unknown>"
            )
            warnings.append(
                DiscoveryWarning(
                    WarningCode.UNREADABLE_DIRECTORY,
                    path,
                )
            )

        try:
            for current_root, directories, filenames in os.walk(
                root,
                onerror=on_walk_error,
            ):
                kept_directories: list[str] = []

                for directory in sorted(directories):
                    directory_path = Path(current_root) / directory

                    if directory_path.is_symlink():
                        warnings.append(
                            DiscoveryWarning(
                                WarningCode.SYMLINKED_DIRECTORY,
                                relative(directory_path),
                            )
                        )
                        continue

                    if (
                        directory in self.ignored_directories
                        or directory.endswith(
                            self.IGNORED_DIRECTORY_SUFFIXES
                        )
                    ):
                        warnings.append(
                            DiscoveryWarning(
                                WarningCode.IGNORED_DIRECTORY,
                                relative(directory_path),
                            )
                        )
                        continue

                    kept_directories.append(directory)

                directories[:] = kept_directories

                for filename in sorted(filenames):
                    file_path = Path(current_root) / filename

                    if (
                        filename in self.ignored_files
                        or filename.endswith(".pyc")
                    ):
                        warnings.append(
                            DiscoveryWarning(
                                WarningCode.IGNORED_FILE,
                                relative(file_path),
                            )
                        )
                        continue

                    try:
                        if (
                            file_path.is_symlink()
                            or not file_path.is_file()
                        ):
                            warnings.append(
                                DiscoveryWarning(
                                    WarningCode.NON_REGULAR_FILE,
                                    relative(file_path),
                                )
                            )
                            continue

                        size_bytes = file_path.stat().st_size
                    except OSError as exc:
                        reason = exc.strerror or exc.__class__.__name__
                        warnings.append(
                            DiscoveryWarning(
                                WarningCode.UNREADABLE_FILE,
                                relative(file_path),
                                reason,
                            )
                        )
                        continue

                    relative_path = file_path.relative_to(root)

                    discovered_files.append(
                        RepositoryFile(
                            path=relative_path.as_posix(),
                            extension=file_path.suffix.lower(),
                            size_bytes=size_bytes,
                        )
                    )

        except OSError as exc:
            raise RepositoryDiscoveryError(
                f"Failed to inspect repository: {exc}"
            ) from exc

        discovered_files.sort(key=lambda file: file.path)

        return RepositorySnapshot(
            root=root,
            files=tuple(discovered_files),
            warnings=tuple(
                sorted(warnings, key=lambda warning: warning.message)
            ),
        )
