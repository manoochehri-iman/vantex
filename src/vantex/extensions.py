"""Optional extension seams for every future VANTEX capability.

The core depends only on the contracts in this module. Analysis packages,
language profiles, rule families, output formats, policies, MCP tools and UI
renderers register themselves here; nothing in the core imports a concrete
provider.
"""

from __future__ import annotations

import importlib.metadata
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

ENTRY_POINT_GROUP = "vantex.extensions"


class ExtensionKind(str, Enum):
    """Stable categories of optional capabilities."""

    DISCOVERY = "discovery"
    LANGUAGE_PROFILE = "language_profile"
    ANALYZER = "analyzer"
    RULE = "rule"
    OUTPUT = "output"
    POLICY = "policy"
    MCP_TOOL = "mcp_tool"
    RENDERER = "renderer"


@dataclass(frozen=True, slots=True)
class ExtensionDescriptor:
    """Machine-readable identity and support scope of an extension."""

    id: str
    version: str
    kind: ExtensionKind
    capabilities: tuple[str, ...] = ()
    coverage_note: str = ""
    enabled_by_default: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "version": self.version,
            "kind": self.kind.value,
            "capabilities": list(self.capabilities),
            "coverage_note": self.coverage_note,
            "enabled_by_default": self.enabled_by_default,
        }


@dataclass(frozen=True, slots=True)
class AnalysisLimits:
    """Bounded resource limits enforced before and during an extended scan."""

    max_files: int = 2000
    max_bytes: int = 20_000_000
    max_findings: int = 200
    max_witness_steps: int = 16
    timeout_seconds: float = 30.0

    def to_dict(self) -> dict[str, object]:
        return {
            "max_files": self.max_files,
            "max_bytes": self.max_bytes,
            "max_findings": self.max_findings,
            "max_witness_steps": self.max_witness_steps,
            "timeout_seconds": self.timeout_seconds,
        }


@dataclass(frozen=True, slots=True)
class AnalysisOptions:
    """Additive options shared by all providers; defaults keep v0 unchanged."""

    include_directories: frozenset[str] = frozenset()
    enabled_extensions: frozenset[str] = frozenset()
    disabled_extensions: frozenset[str] = frozenset()
    enabled_rule_ids: frozenset[str] = frozenset()
    limits: AnalysisLimits = field(default_factory=AnalysisLimits)
    redaction: bool = True

    def allows(self, descriptor: ExtensionDescriptor) -> bool:
        if descriptor.id in self.disabled_extensions:
            return False
        return descriptor.enabled_by_default or descriptor.id in self.enabled_extensions


class ExtensionProvider(Protocol):
    """Any object exposing a validated :class:`ExtensionDescriptor`."""

    descriptor: ExtensionDescriptor


@dataclass(frozen=True, slots=True)
class ExtensionWarning:
    """Structured, non-fatal failure while loading an optional extension."""

    extension_id: str
    code: str
    message: str

    def to_dict(self) -> dict[str, object]:
        return {
            "extension_id": self.extension_id,
            "code": self.code,
            "message": self.message,
        }


class ExtensionRegistrationError(ValueError):
    """Raised when an extension descriptor is invalid or duplicated."""


class ExtensionRegistry:
    """Deterministic, opt-in registry of optional providers."""

    def __init__(self, providers: Iterable[ExtensionProvider] = ()) -> None:
        self._providers: dict[str, ExtensionProvider] = {}
        for provider in providers:
            self.register(provider)

    def register(self, provider: ExtensionProvider) -> ExtensionDescriptor:
        descriptor = getattr(provider, "descriptor", None)
        if not isinstance(descriptor, ExtensionDescriptor):
            raise ExtensionRegistrationError(
                "Extension provider must expose an ExtensionDescriptor"
            )
        if not descriptor.id or not descriptor.version:
            raise ExtensionRegistrationError(
                "Extension descriptor requires a non-empty id and version"
            )
        if not isinstance(descriptor.kind, ExtensionKind):
            raise ExtensionRegistrationError("Extension descriptor requires a valid kind")
        if descriptor.id in self._providers:
            raise ExtensionRegistrationError(
                f"Duplicate extension id: {descriptor.id}"
            )
        self._providers[descriptor.id] = provider
        return descriptor

    def get(self, extension_id: str) -> ExtensionProvider:
        try:
            return self._providers[extension_id]
        except KeyError as exc:
            raise KeyError(f"Unknown extension: {extension_id}") from exc

    def descriptors(
        self,
        kind: ExtensionKind | None = None,
        options: AnalysisOptions | None = None,
    ) -> tuple[ExtensionDescriptor, ...]:
        return tuple(
            provider.descriptor
            for provider in self.providers(kind, options)
        )

    def providers(
        self,
        kind: ExtensionKind | None = None,
        options: AnalysisOptions | None = None,
    ) -> tuple[ExtensionProvider, ...]:
        items = sorted(self._providers.values(), key=lambda p: p.descriptor.id)
        return tuple(
            provider
            for provider in items
            if (kind is None or provider.descriptor.kind == kind)
            and (options is None or options.allows(provider.descriptor))
        )

    def load_entry_points(
        self,
        group: str = ENTRY_POINT_GROUP,
    ) -> tuple[ExtensionWarning, ...]:
        """Load externally installed providers. Never called unless requested.

        Errors are reported as structured warnings instead of aborting a scan.
        """

        warnings: list[ExtensionWarning] = []
        entries: list[tuple[str, Any]] = []
        try:
            discovered = importlib.metadata.entry_points(group=group)
            entries = [(entry.name, entry) for entry in discovered]
        except Exception as exc:  # noqa: BLE001 - broken third-party metadata is non-fatal
            warnings.append(
                ExtensionWarning(
                    extension_id=group,
                    code="entry_point_discovery_failed",
                    message=str(exc),
                )
            )
            return tuple(warnings)

        for name, entry in sorted(entries, key=lambda item: item[0]):
            try:
                loaded = entry.load()
                provider = loaded() if callable(loaded) else loaded
                self.register(provider)
            except ExtensionRegistrationError as exc:
                warnings.append(
                    ExtensionWarning(name, "duplicate_or_invalid", str(exc))
                )
            except Exception as exc:  # noqa: BLE001 - one bad plugin must not abort a scan
                warnings.append(
                    ExtensionWarning(name, "load_failed", str(exc))
                )
        return tuple(warnings)


def default_registry() -> ExtensionRegistry:
    """Return the registry with built-in optional providers registered."""

    return ExtensionRegistry()
