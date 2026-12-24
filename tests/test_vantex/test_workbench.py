"""Tests for the optional workbench layer declared in ADR 0002."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from vantex.cli import main as vantex_main
from vantex.extensions import AnalysisOptions, ExtensionDescriptor, ExtensionKind
from vantex.workbench.cli import _parse_value
from vantex.workbench.cli import main as workbench_main
from vantex.workbench.pages import (
    BUILTIN_PAGES,
    PageDescriptor,
    PageRegistry,
    PageRegistryError,
    PageView,
    StaticPageProvider,
    default_page_registry,
)
from vantex.workbench.settings import (
    ConsentLedger,
    ConsentRecord,
    SettingsError,
    SettingsMigrationError,
    SettingsStore,
    atomic_write_text,
    default_settings,
    validate_settings,
)
from vantex.workbench.shell import render_shell


def _page(**overrides: object) -> PageDescriptor:
    values: dict[str, object] = {
        "id": "vantex.page.custom",
        "version": "1.0.0",
        "kind": ExtensionKind.PAGE,
        "title": "Custom",
        "route": "/custom",
        "capability_id": "C-99",
        "description": "Custom page",
        "status": "shipped",
        "enabled_by_default": True,
    }
    values.update(overrides)
    return PageDescriptor(**values)  # type: ignore[arg-type]


def test_default_settings_are_independent_and_consents_default_false() -> None:
    first = default_settings()
    second = default_settings()
    assert first["settings_version"] == 1
    assert first["consents"] == {
        "github_repo_read": False,
        "ai_outbound_transfer": False,
        "cloud_sync": False,
        "sandbox_preview": False,
    }
    first["consents"]["cloud_sync"] = True
    assert second["consents"]["cloud_sync"] is False


def test_validate_settings_is_additive_and_rejects_breaking_versions() -> None:
    data = {
        "settings_version": 1,
        "appearance": {"theme": "light"},
        "future_section": {"enabled": True},
    }
    validated = validate_settings(data)
    assert validated["appearance"]["theme"] == "light"
    assert validated["appearance"]["compact_mode"] is False
    assert validated["future_section"] == {"enabled": True}
    assert validated["analysis"]["redaction"] is True
    assert next(iter(validated)) == "settings_version"

    with pytest.raises(SettingsMigrationError, match="schema_version: 2"):
        validate_settings({"settings_version": 2})
    with pytest.raises(SettingsError, match="must be a JSON object"):
        validate_settings([])
    with pytest.raises(SettingsError, match="must be an object"):
        validate_settings({"settings_version": 1, "appearance": "dark"})
    with pytest.raises(SettingsError, match="non-empty strings"):
        validate_settings({"settings_version": 1, "": {}})
    with pytest.raises(SettingsError, match="must be a boolean"):
        validate_settings({"settings_version": 1, "consents": {"cloud_sync": "yes"}})


def test_consent_record_validation_and_active_window() -> None:
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    record = ConsentRecord(
        scope="github_repo_read",
        granted_at=now.isoformat(),
        expires_at=(now + timedelta(minutes=5)).isoformat(),
    )
    assert record.is_active(now)
    assert record.is_active(now + timedelta(minutes=4))
    assert not record.is_active(now + timedelta(minutes=6))
    assert ConsentRecord.from_dict(record.to_dict()) == record

    with pytest.raises(SettingsError, match="non-empty string"):
        ConsentRecord(scope="", granted_at=now.isoformat())
    with pytest.raises(SettingsError, match="Invalid granted_at"):
        ConsentRecord(scope="x", granted_at="not-a-date")
    with pytest.raises(SettingsError, match="timezone-aware"):
        ConsentRecord(scope="x", granted_at="2026-12-24T12:00:00")
    with pytest.raises(SettingsError, match="after granted_at"):
        ConsentRecord(
            scope="x",
            granted_at=now.isoformat(),
            expires_at=(now - timedelta(seconds=1)).isoformat(),
        )
    with pytest.raises(SettingsError, match="timezone-aware"):
        record.is_active(datetime(2026, 12, 24, 12, 0))
    with pytest.raises(SettingsError, match="must be an object"):
        ConsentRecord.from_dict("x")


def test_consent_ledger_per_action_consume_revoke_and_serialization() -> None:
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    ledger = ConsentLedger()
    with pytest.raises(SettingsError, match="positive"):
        ledger.grant("x", ttl_seconds=0, now=now)

    ledger.grant("one_time", ttl_seconds=60, now=now)
    ledger.grant("persistent", per_action=False, now=now)
    assert ledger.scopes() == ("one_time", "persistent")
    assert ledger.missing(("one_time", "persistent", "absent"), now) == ("absent",)
    assert ledger.consume("one_time", now) is True
    assert ledger.allows("one_time", now + timedelta(seconds=61)) is False
    assert ledger.consume("one_time", now) is False
    assert ledger.consume("persistent", now) is True
    assert ledger.allows("persistent", now) is True

    restored = ConsentLedger.from_dict(ledger.to_dict())
    assert restored.scopes() == ("persistent",)
    assert ledger.revoke("absent") is False
    assert ledger.revoke("persistent") is True
    assert ledger.scopes() == ()

    with pytest.raises(SettingsError, match="must be an object"):
        ConsentLedger.from_dict([])
    with pytest.raises(SettingsMigrationError, match="ledger_version"):
        ConsentLedger.from_dict({"ledger_version": 9})
    with pytest.raises(SettingsError, match="records must be an object"):
        ConsentLedger.from_dict({"ledger_version": 1, "records": []})
    with pytest.raises(SettingsError, match="does not match its key"):
        ConsentLedger.from_dict(
            {
                "ledger_version": 1,
                "records": {"a": {"scope": "b", "granted_at": now.isoformat()}},
            }
        )


def test_atomic_write_text_enforces_containment_and_cleans_temp(tmp_path: Path) -> None:
    root = tmp_path / "app"
    target = root / "nested" / "file.txt"
    atomic_write_text(target, "payload\n", root)
    assert target.read_text(encoding="utf-8") == "payload\n"

    with pytest.raises(SettingsError, match="outside the application root"):
        atomic_write_text(tmp_path / "escape.txt", "bad\n", root)
    (root / "a-directory").mkdir()
    with pytest.raises(OSError):
        atomic_write_text(root / "a-directory", "bad\n", root)
    assert not list(root.glob(".vantex-*"))


def test_settings_store_persistence_validation_and_updates(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "app")
    assert store.load_settings() == default_settings()
    assert store.load_consents().scopes() == ()

    assert store.update_setting("appearance", "compact_mode", True)["appearance"]["compact_mode"] is True
    assert store.load_settings()["appearance"]["compact_mode"] is True
    assert store.update_setting("analysis", "limits", {"max_findings": 5})["analysis"]["limits"]["max_findings"] == 5
    assert store.update_setting("consents", "cloud_sync", True)["consents"]["cloud_sync"] is True

    for section, key, value, message in (
        ("unknown", "x", 1, "Unknown settings section"),
        ("appearance", "missing", 1, "Unknown setting key"),
        ("consents", "cloud_sync", "yes", "Consent settings must be booleans"),
        ("appearance", "compact_mode", "yes", "must be a boolean"),
        ("workspace", "snapshot_retention", "many", "must be an integer"),
    ):
        with pytest.raises(SettingsError, match=message):
            store.update_setting(section, key, value)

    ledger = store.load_consents()
    ledger.grant("cloud_sync", ttl_seconds=60)
    store.save_consents(ledger)
    assert store.load_consents().allows("cloud_sync")

    store.settings_path.write_text("not json", encoding="utf-8")
    with pytest.raises(SettingsError, match="Cannot read"):
        store.load_settings()
    store.settings_path.write_text("[]", encoding="utf-8")
    with pytest.raises(SettingsError, match="must contain a JSON object"):
        store.load_settings()
    store.consents_path.write_text("[]", encoding="utf-8")
    with pytest.raises(SettingsError, match="must contain a JSON object"):
        store.load_consents()


def test_page_descriptor_and_registry_validation() -> None:
    page = _page(required_consents=("github_repo_read",))
    provider = StaticPageProvider(page)
    assert provider.page() is page
    assert isinstance(provider.descriptor, ExtensionDescriptor)
    assert page.to_dict()["route"] == "/custom"
    assert page.to_dict()["required_consents"] == ["github_repo_read"]

    registry = PageRegistry([page])
    assert registry.descriptors() == (page,)
    with pytest.raises(PageRegistryError, match="PageDescriptor"):
        registry.register(object())  # type: ignore[arg-type]
    with pytest.raises(PageRegistryError, match="ExtensionKind.PAGE"):
        registry.register(_page(kind=ExtensionKind.RULE))
    with pytest.raises(PageRegistryError, match="absolute route"):
        registry.register(_page(route="relative"))
    with pytest.raises(PageRegistryError, match="Duplicate page id"):
        registry.register(page)
    with pytest.raises(PageRegistryError, match="Duplicate page route"):
        registry.register(_page(id="vantex.page.other"))


def test_default_page_registry_views_and_consents() -> None:
    registry = default_page_registry()
    assert len(registry.descriptors()) == 15
    assert [page.route for page in registry.descriptors()] == sorted(
        page.route for page in registry.descriptors()
    )
    assert set(registry.descriptors()) == set(BUILTIN_PAGES)

    settings = default_settings()
    ledger = ConsentLedger()
    views = registry.views(settings, ledger)
    routes = {view.descriptor.route for view in views}
    assert routes == {
        "/overview", "/repository", "/findings", "/attack-paths", "/coverage",
        "/mcp", "/settings", "/account", "/repositories", "/editor",
        "/preview", "/terminal", "/ai-import", "/languages", "/convert",
    }
    settings_view = next(view for view in views if view.descriptor.route == "/settings")
    assert settings_view.enabled and settings_view.available and not settings_view.locked
    planned = next(view for view in views if view.descriptor.route == "/editor")
    assert not planned.enabled and not planned.available and not planned.locked
    planned_settings = default_settings()
    planned_settings["analysis"]["enabled_extensions"] = ["vantex.page.editor"]
    enabled_planned = next(
        view
        for view in registry.views(planned_settings, ledger)
        if view.descriptor.route == "/editor"
    )
    assert enabled_planned.enabled and not enabled_planned.available
    repos = next(view for view in views if view.descriptor.route == "/repositories")
    assert repos.locked and not repos.available
    assert repos.missing_consents == ("github_repo_read",)
    assert repos.to_dict()["missing_consents"] == ["github_repo_read"]

    ledger.grant("github_repo_read", ttl_seconds=60)
    unlocked = registry.views(settings, ledger, AnalysisOptions())
    repos_unlocked = next(
        view for view in unlocked if view.descriptor.route == "/repositories"
    )
    assert not repos_unlocked.locked and repos_unlocked.missing_consents == ()
    assert not repos_unlocked.available  # planned until C-08 ships

    shipped_registry = PageRegistry([_page(required_consents=("github_repo_read",))])
    assert not shipped_registry.views(settings, ConsentLedger())[0].available
    assert shipped_registry.views(settings, ledger)[0].available

    disabled = registry.views(
        {"analysis": {"enabled_extensions": [], "disabled_extensions": ["vantex.page.settings"]}},
        ledger,
    )
    assert not next(view for view in disabled if view.descriptor.route == "/settings").enabled
    assert not next(
        view
        for view in registry.views(
            default_settings(),
            ledger,
            AnalysisOptions(disabled_extensions=frozenset({"vantex.page.findings"})),
        )
        if view.descriptor.route == "/findings"
    ).enabled


def test_shell_render_is_escaped_script_free_and_registry_driven() -> None:
    page = _page(title="<img src=x onerror=alert(1)>", description="<script>bad()</script>")
    views = (next(v for v in default_page_registry().views(default_settings(), ConsentLedger()) if v.descriptor.route == "/settings"),)
    settings_html = render_shell(views, "/settings", default_settings(), ConsentLedger())
    assert "default-src 'none'" in settings_html
    assert "<script" not in settings_html
    assert "Explicit consent ledger" in settings_html
    assert "Registered pages" in settings_html
    assert "?route=%2Fsettings" in settings_html
    assert "settings_version: 1" in settings_html

    custom_views = default_page_registry().views(default_settings(), ConsentLedger())
    detail = render_shell(custom_views, "/repositories", default_settings(), ConsentLedger())
    assert "Missing explicit consent: github_repo_read" in detail
    assert "locked</span>" in detail

    injected = PageView(page, True, True, False, ())
    escaped = render_shell((injected,), "/custom", default_settings(), ConsentLedger())
    assert "&lt;script&gt;bad()&lt;/script&gt;" in escaped
    assert "<script>bad()</script>" not in escaped
    assert "Consumes shipped JSON v1 / MCP contracts" in escaped

    fallback = render_shell((injected,), "/missing", default_settings(), ConsentLedger())
    assert "<title>VANTEX — &lt;img" in fallback
    assert render_shell((), "/settings", default_settings(), ConsentLedger()).startswith("<!doctype html>")


def test_workbench_cli_roundtrip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    app_root = tmp_path / "app"
    base = ["--app-root", str(app_root)]

    assert workbench_main([*base, "settings"]) == 0
    assert json.loads(capsys.readouterr().out)["settings_version"] == 1

    assert workbench_main([*base, "set", "--section", "appearance", "--key", "theme", "--value", '"light"']) == 0
    assert json.loads(capsys.readouterr().out)["appearance"]["theme"] == "light"
    assert workbench_main([*base, "set", "--section", "workspace", "--key", "autosave", "--value", "false"]) == 0
    assert json.loads(capsys.readouterr().out)["workspace"]["autosave"] is False
    assert _parse_value("plain") == "plain"

    assert workbench_main([*base, "consent", "grant", "--scope", "cloud_sync", "--ttl", "60"]) == 0
    grant = json.loads(capsys.readouterr().out)
    assert grant["scope"] == "cloud_sync" and grant["expires_at"]
    assert workbench_main([*base, "consent", "list"]) == 0
    assert "cloud_sync" in json.loads(capsys.readouterr().out)["records"]
    assert workbench_main([*base, "consent", "revoke", "--scope", "cloud_sync"]) == 0
    assert json.loads(capsys.readouterr().out)["revoked"] is True

    assert workbench_main([*base, "consent", "revoke", "--scope", "absent"]) == 0
    assert json.loads(capsys.readouterr().out)["revoked"] is False

    out = app_root / "shell.html"
    assert workbench_main([*base, "render", "--route", "/settings", "--out", str(out)]) == 0
    assert capsys.readouterr().out.strip() == str(out.resolve())
    assert "Explicit consent ledger" in out.read_text(encoding="utf-8")
    assert workbench_main([*base, "render"]) == 0
    assert (app_root / "shell.html").exists()

    assert workbench_main([*base, "set", "--section", "nope", "--key", "x", "--value", "1"]) == 2
    assert "Unknown settings section" in capsys.readouterr().err
    assert workbench_main([*base, "consent", "grant", "--scope", "x", "--ttl", "0"]) == 2
    assert "positive" in capsys.readouterr().err


def test_core_cli_dispatches_workbench_without_changing_default_analyze(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    app_root = tmp_path / "app"
    assert vantex_main(["workbench", "--app-root", str(app_root), "settings"]) == 0
    assert json.loads(capsys.readouterr().out)["settings_version"] == 1

    sample = tmp_path / "repo"
    sample.mkdir()
    (sample / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (sample / "README.md").write_text("# Sample\n", encoding="utf-8")
    assert vantex_main(["analyze", str(sample), "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["schema_version"] == 1
    assert report["summary"]["files"] == 2
