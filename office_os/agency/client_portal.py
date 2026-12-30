"""Client portal: a read-only view of one client's jobs and reports.

Switched off unless the owner sets OFFICE_CLIENT_PORTAL=on. When on, it
only prepares drafts or Approvals-tab requests; nothing is sent, paid or
changed without the owner's yes. Office, never crew.
"""
from __future__ import annotations

import hmac
import os
from typing import Any, Dict, Iterable, List, Mapping, Optional

EMPTY_STATE = "Nothing here yet — no jobs or reports for this client."


def is_enabled() -> bool:
    """True only when the owner turned the portal on."""
    return os.environ.get("OFFICE_CLIENT_PORTAL", "").strip().lower() == "on"


def _tenant_of(client: Any) -> str:
    if isinstance(client, Mapping):
        return str(client.get("tenant") or client.get("id") or "")
    return str(getattr(client, "tenant", None) or getattr(client, "id", "") or "")


def _item(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "title": str(row.get("title", "")),
        "status": str(row.get("status", "")),
        "finished": str(row.get("finished", row.get("finished_date", ""))),
    }


def view(client: Any, jobs: Iterable[Mapping[str, Any]],
         reports: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    """Only this client's jobs and reports, with title/status/finished date."""
    if not is_enabled():
        return {"tenant": "", "jobs": [], "reports": [], "enabled": False}
    tid = _tenant_of(client)
    mine_jobs = [_item(j) for j in jobs
                if isinstance(j, Mapping) and str(j.get("tenant", "")) == tid]
    mine_reports = [_item(r) for r in reports
                    if isinstance(r, Mapping) and str(r.get("tenant", "")) == tid]
    return {"tenant": tid, "jobs": mine_jobs, "reports": mine_reports, "enabled": True}


def token_ok(client: Any, token: Any, tokens: Mapping[str, Any]) -> bool:
    """Check the client's access token with a constant-time compare."""
    if not is_enabled():
        return False
    tid = _tenant_of(client)
    expected = tokens.get(tid) if isinstance(tokens, Mapping) else None
    if not tid or expected is None or token is None:
        return False
    return hmac.compare_digest(str(token), str(expected))


def page(view_data: Mapping[str, Any]) -> str:
    """Markdown for the client's view."""
    if not view_data or not view_data.get("enabled"):
        return "Client portal is switched off."
    jobs = view_data.get("jobs") or []
    reports = view_data.get("reports") or []
    lines = ["# Client portal", ""]
    if not jobs and not reports:
        lines.append(EMPTY_STATE)
        return "\n".join(lines)
    lines.append("## Jobs")
    for j in jobs:
        lines.append(f"- {j.get('title', '')} — {j.get('status', '')} (finished: {j.get('finished', '')})")
    lines.append("")
    lines.append("## Reports")
    for r in reports:
        lines.append(f"- {r.get('title', '')} — {r.get('status', '')} (finished: {r.get('finished', '')})")
    return "\n".join(lines)


def prepare_draft(client: Any, kind: str, detail: str = "") -> Optional[Dict[str, Any]]:
    """Prepare a draft / Approvals-tab request. Never sends or changes anything."""
    if not is_enabled():
        return None
    return {
        "tenant": _tenant_of(client),
        "kind": str(kind),
        "detail": str(detail),
        "status": "draft",
        "approval_required": True,
        "sent": False,
    }
