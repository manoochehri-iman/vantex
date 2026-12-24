"""Guard that ADR 0002 and the roadmap encode every accepted capability."""

import ast
import re
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
ADR_0002 = REPOSITORY_ROOT / "ADR" / "0002-workbench-architecture.md"
ROADMAP = REPOSITORY_ROOT / "docs" / "ROADMAP.md"
ARCHITECTURE = REPOSITORY_ROOT / "docs" / "ARCHITECTURE.md"
VANTEX_SOURCE = REPOSITORY_ROOT / "src" / "vantex"

EXPECTED_CAPABILITIES = frozenset(f"C-{index:02d}" for index in range(1, 16))
EXPECTED_PROVIDERS = frozenset({
    "local.passkey",
    "oauth.google",
    "oauth.apple",
    "oauth.github",
    "oauth.linkedin",
})
EXPECTED_SEAMS = frozenset({
    "PageExtension",
    "AuthExtension",
    "TransformExtension",
    "AIImportExtension",
    "LanguageProfileExtension",
    "WorkspaceStorage",
    "WorkspaceTerminal",
})


def test_adr_0002_declares_boundary_seams_and_providers() -> None:
    text = ADR_0002.read_text(encoding="utf-8")

    assert "- **Status:** Accepted" in text
    assert "Two-layer boundary" in text
    assert "vantex.workbench" in text
    assert "MCP exposes only `scan`, `attack_path` and `diff`" in text
    assert "byte-for-byte identical to v0" in text
    assert "explicit per-action permission" in text
    assert "per-action user permission" in text
    assert all(seam in text for seam in EXPECTED_SEAMS)
    assert all(provider in text for provider in EXPECTED_PROVIDERS)
    assert "Meta is explicitly excluded" in text
    assert "`exact`, `structural`, `partial`, `unsupported`" in text
    assert "proposal artifact" in text
    assert "explicit human approval" in text
    assert "dependencies = []" in text


def test_roadmap_covers_every_capability_with_a_dedicated_page() -> None:
    text = ROADMAP.read_text(encoding="utf-8")
    inventory = {
        match.group(1)
        for match in re.finditer(r"^\| `(C-\d{2})` \|", text, re.MULTILINE)
    }
    assert inventory == EXPECTED_CAPABILITIES

    page_section = text.split("## Page map (one page per capability)", 1)[1].split(
        "## Settings contract", 1
    )[0]
    routes = re.findall(r"^\| `(/[^`]+)` \|", page_section, re.MULTILINE)
    assert len(routes) == len(set(routes)) == 15
    assert "/mcp" in routes
    assert "/settings" in routes
    assert "/account" in routes
    assert "/editor" in routes
    assert "/preview" in routes
    assert "/terminal" in routes
    assert "/ai-import" in routes
    assert "/languages" in routes
    assert "/convert" in routes

    referenced = set(re.findall(r"`(C-\d{2})`", page_section))
    assert referenced == EXPECTED_CAPABILITIES - {"C-15"}
    assert "/convert" in routes


def test_roadmap_settings_identity_and_conversion_contracts() -> None:
    text = ROADMAP.read_text(encoding="utf-8")

    assert "settings_version: 1" in text
    assert "Every field under `consents` defaults to `false`" in text
    assert "no telemetry" in text.lower()
    assert "Meta/Facebook is not in scope" in text
    assert all(provider in text for provider in EXPECTED_PROVIDERS)
    assert "WebAuthn" in text and "PKCE" in text
    assert "bidirectional" in text
    assert "Python ↔ Rust" in text
    assert "low ↔ low" in text and "high ↔ high" in text
    assert "user at runtime" in text
    assert "unified diff" in text
    assert "explicit human approval" in text


def test_architecture_doc_reflects_layer_1_and_adr_0002() -> None:
    text = ARCHITECTURE.read_text(encoding="utf-8")

    assert "vantex verify" in text
    assert "vantex mcp serve" in text
    assert "DESIGN-LAYER-1.md" in text
    assert "EXTENSION-GUIDES.md" in text
    assert "ADR 0002" in text


def test_core_modules_never_import_workbench() -> None:
    files = sorted(
        path
        for path in VANTEX_SOURCE.rglob("*.py")
        if "workbench" not in path.relative_to(VANTEX_SOURCE).parts
    )
    assert files
    violations: list[str] = []
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith("vantex.workbench")
            ) or (
                isinstance(node, ast.Import)
                and any(alias.name.startswith("vantex.workbench") for alias in node.names)
            ):
                violations.append(path.as_posix())
    assert not violations, violations
