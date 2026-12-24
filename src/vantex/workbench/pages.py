"""Declarative page registry derived from optional PageExtension providers."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from vantex.extensions import AnalysisOptions, ExtensionDescriptor, ExtensionKind
from vantex.workbench.settings import ConsentLedger


@dataclass(frozen=True, slots=True)
class PageDescriptor(ExtensionDescriptor):
    """One dedicated workbench page, also a core extension descriptor."""

    title: str = ""
    route: str = "/"
    capability_id: str = ""
    description: str = ""
    settings_section: str | None = None
    required_consents: tuple[str, ...] = ()
    status: str = "planned"

    def to_dict(self) -> dict[str, object]:
        # Explicit base call: frozen slotted dataclasses recreate the subclass on
        # Python 3.10-3.12, which breaks zero-argument super() in that class body.
        base = ExtensionDescriptor.to_dict(self)
        base.update(
            {
                "title": self.title,
                "route": self.route,
                "capability_id": self.capability_id,
                "description": self.description,
                "settings_section": self.settings_section,
                "required_consents": list(self.required_consents),
                "status": self.status,
            }
        )
        return base


@dataclass(frozen=True, slots=True)
class StaticPageProvider:
    """Declaration-only provider for a built-in or planned workbench page."""

    page_descriptor: PageDescriptor

    @property
    def descriptor(self) -> ExtensionDescriptor:
        return self.page_descriptor

    def page(self) -> PageDescriptor:
        return self.page_descriptor


@dataclass(frozen=True, slots=True)
class PageView:
    """Resolved runtime state of one registered page."""

    descriptor: PageDescriptor
    enabled: bool
    available: bool
    locked: bool
    missing_consents: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = self.descriptor.to_dict()
        data.update(
            {
                "enabled": self.enabled,
                "available": self.available,
                "locked": self.locked,
                "missing_consents": list(self.missing_consents),
            }
        )
        return data


BUILTIN_PAGES: tuple[PageDescriptor, ...] = (
    PageDescriptor(
        id="vantex.page.overview",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-01", "C-02"),
        coverage_note="Read-only overview from shipped analysis contracts",
        enabled_by_default=True,
        title="Overview",
        route="/overview",
        capability_id="C-01",
        description="Repository snapshot, findings and witness summary",
        status="shipped",
    ),
    PageDescriptor(
        id="vantex.page.repository",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-01",),
        coverage_note="Read-only repository map",
        enabled_by_default=True,
        title="Repository Map",
        route="/repository",
        capability_id="C-01",
        description="Discovered files, languages and warnings",
        status="shipped",
    ),
    PageDescriptor(
        id="vantex.page.findings",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-02",),
        coverage_note="Read-only findings from witness-verified reports",
        enabled_by_default=True,
        title="Findings",
        route="/findings",
        capability_id="C-02",
        description="Rules, severity, locations and redacted evidence digests",
        status="shipped",
    ),
    PageDescriptor(
        id="vantex.page.attack-paths",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-02",),
        coverage_note="Read-only source-to-sink witness chains",
        enabled_by_default=True,
        title="Attack Paths",
        route="/attack-paths",
        capability_id="C-02",
        description="Directed evidence chains with verifier status",
        status="shipped",
    ),
    PageDescriptor(
        id="vantex.page.coverage",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-02",),
        coverage_note="Declared CoverageManifest and blind spots",
        enabled_by_default=True,
        title="Coverage Manifest",
        route="/coverage",
        capability_id="C-02",
        description="Declared scope, rule families and blind spots",
        status="shipped",
    ),
    PageDescriptor(
        id="vantex.page.mcp",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-03",),
        coverage_note="Read-only MCP tools: scan, attack_path, diff",
        enabled_by_default=True,
        title="MCP Tools",
        route="/mcp",
        capability_id="C-03",
        description="Local stdio tools and their containment limits",
        status="shipped",
    ),
    PageDescriptor(
        id="vantex.page.settings",
        version="1.0.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-04", "C-05"),
        coverage_note="Versioned local settings and explicit consent ledger",
        enabled_by_default=True,
        title="Settings",
        route="/settings",
        capability_id="C-05",
        description="Appearance, workspace, analysis, MCP, identity, consents",
        settings_section="settings",
        status="shipped",
    ),
    PageDescriptor(
        id="vantex.page.account",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-06", "C-07"),
        coverage_note="Planned: local passkey plus Google, Apple, GitHub, LinkedIn",
        title="Account / Sign-in",
        route="/account",
        capability_id="C-06",
        description="Local passkey and opt-in OAuth/OIDC providers",
        settings_section="identity",
        status="planned",
    ),
    PageDescriptor(
        id="vantex.page.repositories",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-08",),
        coverage_note="Planned: GitHub repository import with per-repo consent",
        title="Repositories",
        route="/repositories",
        capability_id="C-08",
        description="Connected repositories and explicit import approval",
        required_consents=("github_repo_read",),
        status="planned",
    ),
    PageDescriptor(
        id="vantex.page.editor",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-09",),
        coverage_note="Planned: persistent local editor with snapshots",
        title="Editor",
        route="/editor",
        capability_id="C-09",
        description="Autosave, atomic writes and version snapshots",
        settings_section="workspace",
        status="planned",
    ),
    PageDescriptor(
        id="vantex.page.preview",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-10",),
        coverage_note="Planned: inert-by-default preview renderer",
        title="Preview",
        route="/preview",
        capability_id="C-10",
        description="Markdown, HTML, text and sandboxed mockups",
        status="planned",
    ),
    PageDescriptor(
        id="vantex.page.terminal",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-11",),
        coverage_note="Planned: confined local terminal with audit log",
        title="Terminal",
        route="/terminal",
        capability_id="C-11",
        description="Confirmed local commands inside the workspace",
        settings_section="terminal",
        status="planned",
    ),
    PageDescriptor(
        id="vantex.page.ai-import",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-12",),
        coverage_note="Planned: AI transcript extraction with provenance",
        title="Import from AI",
        route="/ai-import",
        capability_id="C-12",
        description="Paste or upload AI code and review the diff before saving",
        required_consents=("ai_outbound_transfer",),
        settings_section="ai_import",
        status="planned",
    ),
    PageDescriptor(
        id="vantex.page.languages",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-13",),
        coverage_note="Planned: user-declared language profiles",
        title="Languages",
        route="/languages",
        capability_id="C-13",
        description="Declare programming languages and their capabilities",
        status="planned",
    ),
    PageDescriptor(
        id="vantex.page.convert",
        version="0.1.0",
        kind=ExtensionKind.PAGE,
        capabilities=("C-14",),
        coverage_note="Planned: bidirectional staged conversion proposals",
        title="Language Convert",
        route="/convert",
        capability_id="C-14",
        description="Pair-based conversion matrix and approval-gated diffs",
        settings_section="conversion",
        status="planned",
    ),
)


class PageRegistryError(ValueError):
    """Raised when a page descriptor is invalid or duplicated."""


class PageRegistry:
    """Deterministic registry of declared workbench pages."""

    def __init__(self, providers: Iterable[PageDescriptor] = BUILTIN_PAGES) -> None:
        self._pages: dict[str, PageDescriptor] = {}
        self._routes: dict[str, str] = {}
        for page in providers:
            self.register(page)

    def register(self, page: PageDescriptor) -> PageDescriptor:
        if not isinstance(page, PageDescriptor):
            raise PageRegistryError("Page provider must expose a PageDescriptor")
        if page.kind != ExtensionKind.PAGE:
            raise PageRegistryError("Page descriptor requires ExtensionKind.PAGE")
        if not page.id or not page.version or not page.route.startswith("/"):
            raise PageRegistryError("Page descriptor requires id, version and absolute route")
        if page.id in self._pages:
            raise PageRegistryError(f"Duplicate page id: {page.id}")
        if page.route in self._routes:
            raise PageRegistryError(
                f"Duplicate page route {page.route}: {self._routes[page.route]}"
            )
        self._pages[page.id] = page
        self._routes[page.route] = page.id
        return page

    def descriptors(self) -> tuple[PageDescriptor, ...]:
        return tuple(sorted(self._pages.values(), key=lambda page: page.route))

    def views(
        self,
        settings: dict[str, Any],
        ledger: ConsentLedger,
        options: AnalysisOptions | None = None,
    ) -> tuple[PageView, ...]:
        analysis = settings.get("analysis", {})
        enabled_ids = set(analysis.get("enabled_extensions", ()))
        disabled_ids = set(analysis.get("disabled_extensions", ()))
        views: list[PageView] = []
        for page in self.descriptors():
            enabled = (
                page.id not in disabled_ids
                and (page.enabled_by_default or page.id in enabled_ids)
                and (options is None or options.allows(page))
            )
            missing = ledger.missing(page.required_consents)
            locked = bool(missing)
            available = enabled and page.status == "shipped" and not locked
            views.append(PageView(page, enabled, available, locked, missing))
        return tuple(views)


def default_page_registry() -> PageRegistry:
    """Return the registry of all roadmap pages (shipped and planned)."""

    return PageRegistry(BUILTIN_PAGES)
