"""Versioned local settings and explicit consent ledger for the workbench."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SETTINGS_VERSION = 1
LEDGER_VERSION = 1
SETTINGS_FILENAME = "settings.json"
CONSENTS_FILENAME = "consents.json"

DEFAULT_SETTINGS: dict[str, dict[str, Any]] = {
    "appearance": {"theme": "dark", "compact_mode": False, "locale": "en"},
    "workspace": {
        "root_dir": "",
        "autosave": True,
        "snapshot_retention": 20,
        "line_endings": "lf",
    },
    "analysis": {
        "enabled_extensions": [],
        "enabled_rule_ids": [],
        "limits": {
            "max_files": 2000,
            "max_bytes": 20_000_000,
            "max_findings": 200,
            "max_witness_steps": 16,
            "timeout_seconds": 30.0,
        },
        "redaction": True,
    },
    "mcp": {
        "root": "",
        "enabled_tools": ["scan", "attack_path", "diff"],
        "max_witness_steps": 16,
    },
    "identity": {"provider": "local.passkey", "keychain_backend": "os"},
    "consents": {
        "github_repo_read": False,
        "ai_outbound_transfer": False,
        "cloud_sync": False,
        "sandbox_preview": False,
    },
    "terminal": {
        "shell": "",
        "confirm_each_command": True,
        "cwd_policy": "workspace",
    },
    "conversion": {
        "default_fidelity_floor": "structural",
        "require_approval_before_apply": True,
    },
    "ai_import": {
        "provenance_required": True,
        "auto_extract_fenced_blocks": True,
    },
}


class SettingsError(ValueError):
    """Raised when a settings document or consent record is invalid."""


class SettingsMigrationError(SettingsError):
    """Raised when a settings version is incompatible without approval."""


def default_settings() -> dict[str, Any]:
    """Return an independent copy of the declared v1 settings defaults."""

    result: dict[str, Any] = {"settings_version": SETTINGS_VERSION}
    result.update(copy.deepcopy(DEFAULT_SETTINGS))
    return result


def validate_settings(data: object) -> dict[str, Any]:
    """Validate additive-only v1 settings, filling missing defaults."""

    if not isinstance(data, dict):
        raise SettingsError("Settings must be a JSON object")
    version = data.get("settings_version")
    if version != SETTINGS_VERSION:
        raise SettingsMigrationError(
            f"Unsupported settings_version {version!r}; v1 is additive-only "
            "and a breaking change requires explicit approval and schema_version: 2"
        )

    result: dict[str, Any] = {"settings_version": SETTINGS_VERSION}
    defaults = copy.deepcopy(DEFAULT_SETTINGS)
    for key, value in data.items():
        if key == "settings_version":
            continue
        if not isinstance(key, str) or not key:
            raise SettingsError("Settings section names must be non-empty strings")
        if not isinstance(value, dict):
            raise SettingsError(f"Settings section {key!r} must be an object")
        if key in defaults and isinstance(defaults[key], dict):
            merged = dict(defaults[key])
            for inner_key, inner_value in value.items():
                if not isinstance(inner_key, str) or not inner_key:
                    raise SettingsError("Settings keys must be non-empty strings")
                merged[inner_key] = copy.deepcopy(inner_value)
            defaults[key] = merged
        else:
            defaults[key] = copy.deepcopy(value)

    result.update(defaults)
    consents = result["consents"]
    if not isinstance(consents, dict):
        raise SettingsError("Settings section 'consents' must be an object")
    for scope, granted in consents.items():
        if not isinstance(granted, bool):
            raise SettingsError(f"Consent {scope!r} must be a boolean, defaulting to false")
    return result


def _parse_timestamp(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise SettingsError(f"Invalid {field} timestamp: {value!r}") from exc
    if parsed.tzinfo is None:
        raise SettingsError(f"{field} timestamp must be timezone-aware")
    return parsed.astimezone(timezone.utc)


@dataclass(frozen=True, slots=True)
class ConsentRecord:
    """A single explicit, time-bounded consent entry."""

    scope: str
    granted_at: str
    expires_at: str | None = None
    per_action: bool = True

    def __post_init__(self) -> None:
        if not self.scope or not isinstance(self.scope, str):
            raise SettingsError("Consent scope must be a non-empty string")
        start = _parse_timestamp(self.granted_at, "granted_at")
        if self.expires_at is not None:
            end = _parse_timestamp(self.expires_at, "expires_at")
            if end <= start:
                raise SettingsError("Consent expires_at must be after granted_at")

    def is_active(self, now: datetime | None = None) -> bool:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise SettingsError("Current time must be timezone-aware")
        if self.expires_at is None:
            return current >= _parse_timestamp(self.granted_at, "granted_at")
        return current < _parse_timestamp(self.expires_at, "expires_at")

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "granted_at": self.granted_at,
            "expires_at": self.expires_at,
            "per_action": self.per_action,
        }

    @classmethod
    def from_dict(cls, data: object) -> ConsentRecord:
        if not isinstance(data, dict):
            raise SettingsError("Consent record must be an object")
        return cls(
            scope=str(data.get("scope", "")),
            granted_at=str(data.get("granted_at", "")),
            expires_at=(
                None if data.get("expires_at") is None else str(data["expires_at"])
            ),
            per_action=bool(data.get("per_action", True)),
        )


class ConsentLedger:
    """Explicit per-action grants, never implied by a settings toggle."""

    def __init__(self, records: dict[str, ConsentRecord] | None = None) -> None:
        self._records: dict[str, ConsentRecord] = dict(records or {})

    def grant(
        self,
        scope: str,
        ttl_seconds: int | None = None,
        per_action: bool = True,
        now: datetime | None = None,
    ) -> ConsentRecord:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        if ttl_seconds is not None and ttl_seconds <= 0:
            raise SettingsError("Consent ttl_seconds must be positive")
        expires_at = (
            (current + timedelta(seconds=ttl_seconds)).isoformat()
            if ttl_seconds is not None
            else None
        )
        record = ConsentRecord(
            scope=scope,
            granted_at=current.isoformat(),
            expires_at=expires_at,
            per_action=per_action,
        )
        self._records[scope] = record
        return record

    def revoke(self, scope: str) -> bool:
        return self._records.pop(scope, None) is not None

    def allows(self, scope: str, now: datetime | None = None) -> bool:
        record = self._records.get(scope)
        return record is not None and record.is_active(now)

    def consume(self, scope: str, now: datetime | None = None) -> bool:
        """Authorize one action and consume a per-action grant."""

        record = self._records.get(scope)
        if record is None or not record.is_active(now):
            return False
        if record.per_action:
            del self._records[scope]
        return True

    def missing(self, scopes: tuple[str, ...], now: datetime | None = None) -> tuple[str, ...]:
        return tuple(scope for scope in scopes if not self.allows(scope, now))

    def scopes(self) -> tuple[str, ...]:
        return tuple(sorted(self._records))

    def to_dict(self) -> dict[str, Any]:
        return {
            "ledger_version": LEDGER_VERSION,
            "records": {
                scope: self._records[scope].to_dict() for scope in self.scopes()
            },
        }

    @classmethod
    def from_dict(cls, data: object) -> ConsentLedger:
        if not isinstance(data, dict):
            raise SettingsError("Consent ledger must be an object")
        if data.get("ledger_version") != LEDGER_VERSION:
            raise SettingsMigrationError(
                f"Unsupported ledger_version {data.get('ledger_version')!r}"
            )
        raw_records = data.get("records", {})
        if not isinstance(raw_records, dict):
            raise SettingsError("Consent records must be an object")
        records: dict[str, ConsentRecord] = {}
        for scope, item in raw_records.items():
            record = ConsentRecord.from_dict(item)
            if record.scope != scope:
                raise SettingsError("Consent record scope does not match its key")
            records[scope] = record
        return cls(records)


def atomic_write_text(path: Path, text: str, allowed_root: Path | None = None) -> None:
    """Write UTF-8 text atomically, refusing paths outside allowed_root."""

    target = path.resolve()
    if allowed_root is not None:
        root = allowed_root.resolve()
        if not target.is_relative_to(root):
            raise SettingsError("Refusing to write outside the application root")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(
        prefix=".vantex-", suffix=".tmp", dir=target.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


class SettingsStore:
    """Local-only, contained, additive-only settings persistence."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.settings_path = self.root / SETTINGS_FILENAME
        self.consents_path = self.root / CONSENTS_FILENAME

    def _read_json(self, path: Path) -> dict[str, Any]:
        if not path.resolve().is_relative_to(self.root):
            raise SettingsError("Refusing to read outside the application root")
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SettingsError(f"Cannot read {path.name}: {exc}") from exc
        if not isinstance(data, dict):
            raise SettingsError(f"{path.name} must contain a JSON object")
        return data

    def load_settings(self) -> dict[str, Any]:
        data = self._read_json(self.settings_path)
        if not data:
            return default_settings()
        return validate_settings(data)

    def save_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        validated = validate_settings(settings)
        atomic_write_text(
            self.settings_path,
            json.dumps(validated, indent=2, ensure_ascii=False) + "\n",
            self.root,
        )
        return validated

    def update_setting(self, section: str, key: str, value: Any) -> dict[str, Any]:
        settings = self.load_settings()
        if section not in DEFAULT_SETTINGS:
            raise SettingsError(f"Unknown settings section: {section!r}")
        current = settings[section]
        if not isinstance(current, dict):
            raise SettingsError(f"Settings section {section!r} is not an object")
        if key not in current:
            raise SettingsError(f"Unknown setting key: {section}.{key}")
        expected = DEFAULT_SETTINGS[section][key]
        if section == "consents":
            if not isinstance(value, bool):
                raise SettingsError("Consent settings must be booleans")
        elif isinstance(expected, bool) and not isinstance(value, bool):
            raise SettingsError(f"Setting {section}.{key} must be a boolean")
        elif isinstance(expected, int) and not isinstance(value, bool) and not isinstance(value, int):
            raise SettingsError(f"Setting {section}.{key} must be an integer")
        current[key] = value
        return self.save_settings(settings)

    def load_consents(self) -> ConsentLedger:
        data = self._read_json(self.consents_path)
        if not data:
            return ConsentLedger()
        return ConsentLedger.from_dict(data)

    def save_consents(self, ledger: ConsentLedger) -> None:
        atomic_write_text(
            self.consents_path,
            json.dumps(ledger.to_dict(), indent=2, ensure_ascii=False) + "\n",
            self.root,
        )
