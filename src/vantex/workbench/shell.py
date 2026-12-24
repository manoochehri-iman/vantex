"""Deterministic, script-free HTML shell rendered from the page registry."""

from __future__ import annotations

import html
import json
from collections.abc import Sequence
from typing import Any
from urllib.parse import quote

from vantex.workbench.pages import PageView
from vantex.workbench.settings import SETTINGS_VERSION, ConsentLedger


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _render_settings(
    views: Sequence[PageView], settings: dict[str, Any], ledger: ConsentLedger
) -> str:
    sections: list[str] = []
    for name, values in sorted(settings.items()):
        if name == "settings_version" or not isinstance(values, dict):
            continue
        rows = "".join(
            f"<tr><td><code>{_escape(key)}</code></td>"
            f"<td><code>{_escape(json.dumps(value, ensure_ascii=False, sort_keys=True))}</code></td></tr>"
            for key, value in sorted(values.items())
        )
        sections.append(
            "<section class='card'>"
            f"<h3>{_escape(name)}</h3>"
            "<table><thead><tr><th>Key</th><th>Value</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></section>"
        )

    consent_rows = "".join(
        f"<tr><td><code>{_escape(scope)}</code></td>"
        f"<td>{'granted' if ledger.allows(scope) else 'not granted'}</td></tr>"
        for scope in sorted(settings.get("consents", {}))
    )
    page_rows = "".join(
        f"<tr><td><code>{_escape(view.descriptor.route)}</code></td>"
        f"<td>{_escape(view.descriptor.title)}</td>"
        f"<td>{_escape(view.descriptor.status)}</td>"
        f"<td>{'yes' if view.enabled else 'no'}</td>"
        f"<td>{'yes' if view.locked else 'no'}</td></tr>"
        for view in views
    )
    return (
        "<div class='grid'>"
        + "".join(sections)
        + "<section class='card'><h3>Explicit consent ledger</h3>"
        "<p>Toggles in settings never transmit data. Each outbound action needs "
        "a separate per-action grant recorded in the local consent ledger.</p>"
        "<table><thead><tr><th>Scope</th><th>Grant</th></tr></thead>"
        f"<tbody>{consent_rows or '<tr><td colspan=2>none</td></tr>'}</tbody></table>"
        "<p class='mono'>vantex workbench consent grant --scope NAME --ttl 300<br>"
        "vantex workbench set --section appearance --key compact_mode --value true</p>"
        "</section>"
        "<section class='card'><h3>Registered pages</h3>"
        "<table><thead><tr><th>Route</th><th>Title</th><th>Status</th>"
        "<th>Enabled</th><th>Locked</th></tr></thead>"
        f"<tbody>{page_rows}</tbody></table></section>"
        "</div>"
    )


def _render_page(
    view: PageView, settings: dict[str, Any], ledger: ConsentLedger
) -> str:
    page = view.descriptor
    notices: list[str] = []
    if not view.enabled:
        notices.append("<p class='notice'>This page is disabled in settings.</p>")
    if view.locked:
        scopes = ", ".join(_escape(scope) for scope in view.missing_consents)
        notices.append(f"<p class='notice'>Missing explicit consent: {scopes}</p>")
    if page.status != "shipped":
        notices.append(
            "<p class='notice'>Planned capability: declared in "
            "<code>docs/ROADMAP.md</code>; implementation is not shipped yet.</p>"
        )
    else:
        notices.append(
            "<p class='muted'>Consumes shipped JSON v1 / MCP contracts. "
            "No analysis logic is duplicated in the UI.</p>"
        )
    coverage = (
        f"<div class='coverage'><strong>Coverage note</strong><p>{_escape(page.coverage_note)}</p></div>"
        if page.coverage_note
        else ""
    )
    meta = (
        f"<span class='pill'>{_escape(page.capability_id)}</span> "
        f"<span class='pill'>{_escape(page.status)}</span> "
        f"<span class='pill'>settings_version: {SETTINGS_VERSION}</span> "
        f"<span class='pill'>consents: {len(ledger.scopes())}</span>"
    )
    return (
        "<section class='card'>"
        f"<h2>{_escape(page.title)}</h2>"
        f"<p class='mono'>{_escape(page.route)}</p>"
        f"<div class='pills'>{meta}</div>"
        f"<p>{_escape(page.description)}</p>"
        + "".join(notices)
        + coverage
        + "</section>"
    )


def render_shell(
    views: Sequence[PageView],
    active_route: str,
    settings: dict[str, Any],
    ledger: ConsentLedger,
) -> str:
    """Render the workbench shell with navigation derived solely from views."""

    active = next((item for item in views if item.descriptor.route == active_route), None)
    if active is None:
        active = views[0] if views else None
    nav = "".join(
        f"<a class='{'active' if item is active else ''} "
        f"{'disabled' if not item.enabled else ''}' "
        f"href='?route={quote(item.descriptor.route, safe='')}'>"
        f"<span class='dot {item.descriptor.status}'></span>"
        f"{_escape(item.descriptor.title)}"
        f"{'<span class=lock>locked</span>' if item.locked else ''}"
        "</a>"
        for item in views
    )
    body = (
        _render_settings(views, settings, ledger)
        if active is not None and active.descriptor.route == "/settings" and active.available
        else (_render_page(active, settings, ledger) if active is not None else "")
    )
    title = active.descriptor.title if active is not None else "VANTEX"
    route = active.descriptor.route if active is not None else "/"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>VANTEX — {_escape(title)}</title>
<style>
:root {{ --bg:#0d1117; --panel:#161b22; --border:#30363d; --text:#e6edf3;
  --muted:#8b949e; --blue:#58a6ff; --green:#3fb950; --amber:#d29922;
  --mono:ui-monospace,Consolas,monospace; --sans:Inter,Segoe UI,sans-serif; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--text); font:13px/1.5 var(--sans); }}
.app {{ display:grid; grid-template-columns:224px 1fr; min-height:100vh; }}
aside {{ background:var(--panel); border-right:1px solid var(--border); padding:18px 12px; }}
.brand {{ display:flex; align-items:center; gap:10px; padding:0 8px 20px; }}
.logo {{ width:28px; height:28px; border-radius:8px; display:grid; place-items:center;
  background:linear-gradient(135deg,#238636,#1f6feb); font-weight:800; }}
.brand b {{ letter-spacing:.14em; font-size:15px; }}
.brand small {{ display:block; color:var(--muted); font-size:10px; letter-spacing:.08em; }}
.nav-label {{ color:var(--muted); font-size:10px; text-transform:uppercase;
  letter-spacing:.12em; padding:0 10px 6px; }}
nav {{ display:flex; flex-direction:column; gap:2px; }}
nav a {{ display:flex; align-items:center; gap:8px; padding:7px 10px; border-radius:6px;
  color:var(--muted); text-decoration:none; }}
nav a:hover, nav a.active {{ background:#1f2937; color:var(--text); }}
nav a.active {{ box-shadow:inset 2px 0 var(--green); }}
nav a.disabled {{ opacity:.55; }}
.dot {{ width:7px; height:7px; border-radius:50%; background:var(--blue); }}
.dot.shipped {{ background:var(--green); }}
.dot.planned {{ background:var(--muted); }}
.lock {{ margin-left:auto; font-size:9px; color:var(--amber); }}
header {{ display:flex; align-items:center; gap:12px; padding:14px 22px;
  border-bottom:1px solid var(--border); background:var(--panel); }}
header strong {{ font-size:14px; }}
.pill {{ font-family:var(--mono); font-size:10px; padding:3px 8px; border-radius:999px;
  border:1px solid var(--border); color:var(--muted); }}
.pill.ok {{ color:var(--green); border-color:#1f4d31; background:#12261b; }}
.spacer {{ flex:1; }}
main {{ padding:18px 22px; min-width:0; }}
.card {{ background:var(--panel); border:1px solid var(--border); border-radius:8px;
  padding:14px 16px; margin-bottom:14px; }}
h2, h3 {{ margin:0 0 8px; font-size:15px; }}
h3 {{ font-size:12px; text-transform:uppercase; letter-spacing:.08em; color:var(--muted); }}
.pills {{ display:flex; gap:6px; flex-wrap:wrap; margin:8px 0 12px; }}
.muted {{ color:var(--muted); }}
.mono {{ font-family:var(--mono); font-size:11px; color:var(--blue); }}
.notice {{ border:1px solid #5a4314; background:#2a2110; color:var(--amber);
  border-radius:6px; padding:8px 12px; }}
.coverage {{ border-top:1px solid var(--border); margin-top:12px; padding-top:10px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:14px; }}
.grid .card {{ margin-bottom:0; }}
table {{ width:100%; border-collapse:collapse; font-size:12px; }}
th, td {{ text-align:left; padding:6px 8px; border-bottom:1px solid #21262d; }}
th {{ color:var(--muted); font-size:10px; text-transform:uppercase; letter-spacing:.06em; }}
code {{ font-family:var(--mono); font-size:11px; color:var(--blue); }}
</style>
</head>
<body>
<div class="app">
  <aside>
    <div class="brand"><div class="logo">V</div>
      <div><b>VANTEX</b><small>WORKBENCH · 0.1.0</small></div></div>
    <div class="nav-label">Capabilities</div>
    <nav>{nav}</nav>
  </aside>
  <main>
    <header>
      <strong>VANTEX</strong>
      <span class="pill mono">{_escape(route)}</span>
      <span class="pill ok">Read-only · Local · Deterministic</span>
      <span class="spacer"></span>
      <span class="pill">settings_version: {SETTINGS_VERSION}</span>
    </header>
    {body}
  </main>
</div>
</body>
</html>
"""
