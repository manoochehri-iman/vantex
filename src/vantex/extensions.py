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
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from vantex.repository.discovery import RepositorySnapshot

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
    PAGE = "page"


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

    @property
    def descriptor(self) -> ExtensionDescriptor: ...


@dataclass(frozen=True, slots=True)
class DescriptorProvider:
    """Declaration-only provider for capabilities executed by the v0 core.

    Optional providers implement one of the typed ``*Extension`` protocols
    below instead; the core never imports a concrete optional provider.
    """

    descriptor: ExtensionDescriptor


class DiscoveryExtension(Protocol):
    """Add or filter discovery inputs without mutating the snapshot."""

    @property
    def descriptor(self) -> ExtensionDescriptor: ...

    def discover(
        self,
        snapshot: RepositorySnapshot,
        options: AnalysisOptions,
        registry: ExtensionRegistry,
    ) -> object: ...


class LanguageProfileExtension(Protocol):
    """Declare language capabilities and cross-language inventory edges."""

    @property
    def descriptor(self) -> ExtensionDescriptor: ...

    def profile(
        self,
        snapshot: RepositorySnapshot,
        options: AnalysisOptions,
        registry: ExtensionRegistry,
    ) -> object: ...


class AnalyzerExtension(Protocol):
    """Produce a deterministic typed analysis artifact from a snapshot."""

    @property
    def descriptor(self) -> ExtensionDescriptor: ...

    def analyze(
        self,
        snapshot: RepositorySnapshot,
        options: AnalysisOptions,
        registry: ExtensionRegistry,
    ) -> object: ...


class RuleExtension(Protocol):
    """Evaluate one rule family against an analysis artifact."""

    @property
    def descriptor(self) -> ExtensionDescriptor: ...

    def evaluate(
        self,
        snapshot: RepositorySnapshot,
        options: AnalysisOptions,
        registry: ExtensionRegistry,
    ) -> object: ...


class OutputExtension(Protocol):
    """Produce an additive report or export artifact."""

    @property
    def descriptor(self) -> ExtensionDescriptor: ...

    def render(
        self,
        snapshot: RepositorySnapshot,
        options: AnalysisOptions,
        registry: ExtensionRegistry,
    ) -> object: ...


class PolicyExtension(Protocol):
    """Check declared zones and policy constraints."""

    @property
    def descriptor(self) -> ExtensionDescriptor: ...

    def check(
        self,
        snapshot: RepositorySnapshot,
        options: AnalysisOptions,
        registry: ExtensionRegistry,
    ) -> object: ...


class MCPToolExtension(Protocol):
    """Add an optional, strictly read-only MCP tool."""

    @property
    def descriptor(self) -> ExtensionDescriptor: ...

    def call(
        self,
        snapshot: RepositorySnapshot,
        options: AnalysisOptions,
        registry: ExtensionRegistry,
    ) -> object: ...


class RendererExtension(Protocol):
    """Render an existing artifact for a UI without duplicating analysis."""

    @property
    def descriptor(self) -> ExtensionDescriptor: ...

    def render(
        self,
        snapshot: RepositorySnapshot,
        options: AnalysisOptions,
        registry: ExtensionRegistry,
    ) -> object: ...


class PageExtension(Protocol):
    """Declare one dedicated workbench page without editing the UI shell."""

    @property
    def descriptor(self) -> ExtensionDescriptor: ...

    def page(self) -> ExtensionDescriptor: ...


KIND_CONTRACTS: dict[ExtensionKind, type] = {
    ExtensionKind.DISCOVERY: DiscoveryExtension,
    ExtensionKind.LANGUAGE_PROFILE: LanguageProfileExtension,
    ExtensionKind.ANALYZER: AnalyzerExtension,
    ExtensionKind.RULE: RuleExtension,
    ExtensionKind.OUTPUT: OutputExtension,
    ExtensionKind.POLICY: PolicyExtension,
    ExtensionKind.MCP_TOOL: MCPToolExtension,
    ExtensionKind.RENDERER: RendererExtension,
    ExtensionKind.PAGE: PageExtension,
}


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


BUILTIN_DESCRIPTORS: tuple[ExtensionDescriptor, ...] = (
    ExtensionDescriptor(
        id="vantex.core.discovery",
        version="0.1.0",
        kind=ExtensionKind.DISCOVERY,
        capabilities=("local-repository", "warning-registry"),
        coverage_note="v0 local discovery executed by core; no remote sources",
        enabled_by_default=True,
    ),
    ExtensionDescriptor(
        id="vantex.core.languages",
        version="0.1.0",
        kind=ExtensionKind.LANGUAGE_PROFILE,
        capabilities=("detected-languages",),
        coverage_note="v0 language inventory only; detection does not imply analysis",
        enabled_by_default=True,
    ),
    ExtensionDescriptor(
        id="vantex.core.structure",
        version="0.1.0",
        kind=ExtensionKind.ANALYZER,
        capabilities=("sections", "metrics"),
        coverage_note="v0 deterministic Python structure and import analysis",
        enabled_by_default=True,
    ),
    ExtensionDescriptor(
        id="vantex.core.reporting",
        version="0.1.0",
        kind=ExtensionKind.OUTPUT,
        capabilities=("markdown", "json-v1"),
        coverage_note="v0 additive JSON v1 and Markdown sections",
        enabled_by_default=True,
    ),
    ExtensionDescriptor(
        id="vantex.security.python_taint",
        version="0.1.0",
        kind=ExtensionKind.ANALYZER,
        capabilities=("python-ast-taint-v1", "witness", "redaction"),
        coverage_note="opt-in Python AST-only taint model; code is never executed",
    ),
    ExtensionDescriptor(
        id="vantex.security.rules",
        version="0.1.0",
        kind=ExtensionKind.RULE,
        capabilities=("VX-PY-001", "VX-PY-002", "VX-PY-003", "VX-PY-004", "VX-PY-005", "VX-PY-006"),
        coverage_note="opt-in first Python rule family with golden fixtures",
    ),
    ExtensionDescriptor(
        id="vantex.verification.witness",
        version="0.1.0",
        kind=ExtensionKind.POLICY,
        capabilities=("digest", "line-digest", "path-containment"),
        coverage_note="opt-in witness re-derivation from declared source lines",
    ),
    ExtensionDescriptor(
        id="vantex.mcp.stdio",
        version="0.1.0",
        kind=ExtensionKind.MCP_TOOL,
        capabilities=("scan", "attack_path", "diff"),
        coverage_note="opt-in read-only local MCP stdio tools; no outbound network",
    ),
)


def default_registry() -> ExtensionRegistry:
    """Return the registry with built-in v0 and optional capability descriptors."""

    return ExtensionRegistry(
        DescriptorProvider(descriptor) for descriptor in BUILTIN_DESCRIPTORS
    )
