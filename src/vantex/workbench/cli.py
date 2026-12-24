"""CLI for the optional local workbench layer."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from vantex.workbench.pages import default_page_registry
from vantex.workbench.settings import (
    ConsentLedger,
    SettingsError,
    SettingsStore,
    atomic_write_text,
)
from vantex.workbench.shell import render_shell


def _parse_value(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _store_for(app_root: Path | None) -> SettingsStore:
    root = app_root if app_root is not None else Path.home() / ".vantex"
    return SettingsStore(root)


def main(argv: Sequence[str] | None = None) -> int:
    """Run workbench settings, consent and shell commands."""

    parser = argparse.ArgumentParser(
        prog="vantex workbench",
        description="Local settings, consent ledger and declarative UI shell",
    )
    parser.add_argument(
        "--app-root",
        type=Path,
        help="Application data directory (default: ~/.vantex)",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    render = subcommands.add_parser("render", help="Render the shell HTML")
    render.add_argument("--route", default="/settings", help="Active page route")
    render.add_argument("--out", type=Path, help="Output HTML file")

    subcommands.add_parser("settings", help="Print the current settings JSON")

    set_cmd = subcommands.add_parser("set", help="Update one setting key")
    set_cmd.add_argument("--section", required=True)
    set_cmd.add_argument("--key", required=True)
    set_cmd.add_argument("--value", required=True)

    consent = subcommands.add_parser("consent", help="Manage explicit consent grants")
    consent_sub = consent.add_subparsers(dest="consent_command", required=True)
    grant = consent_sub.add_parser("grant", help="Grant a time-bounded consent")
    grant.add_argument("--scope", required=True)
    grant.add_argument("--ttl", type=int, help="Lifetime in seconds")
    revoke = consent_sub.add_parser("revoke", help="Revoke a consent scope")
    revoke.add_argument("--scope", required=True)
    consent_sub.add_parser("list", help="List active consent grants")

    args = parser.parse_args(argv)
    store = _store_for(args.app_root)

    try:
        if args.command == "settings":
            print(json.dumps(store.load_settings(), indent=2, ensure_ascii=False))
            return 0

        if args.command == "set":
            updated = store.update_setting(args.section, args.key, _parse_value(args.value))
            print(json.dumps(updated, indent=2, ensure_ascii=False))
            return 0

        ledger: ConsentLedger = store.load_consents()
        if args.command == "consent":
            if args.consent_command == "grant":
                record = ledger.grant(args.scope, ttl_seconds=args.ttl)
                store.save_consents(ledger)
                print(json.dumps(record.to_dict(), indent=2, ensure_ascii=False))
                return 0
            if args.consent_command == "revoke":
                removed = ledger.revoke(args.scope)
                if removed:
                    store.save_consents(ledger)
                print(json.dumps({"revoked": removed, "scope": args.scope}))
                return 0
            print(json.dumps(ledger.to_dict(), indent=2, ensure_ascii=False))
            return 0

        settings = store.load_settings()
        views = default_page_registry().views(settings, ledger)
        out = args.out if args.out is not None else store.root / "shell.html"
        content = render_shell(views, args.route, settings, ledger)
        atomic_write_text(out, content, store.root)
        print(str(out.resolve()))
        return 0
    except (SettingsError, OSError, ValueError) as exc:
        print(f"vantex: {exc}", file=sys.stderr)
        return 2
