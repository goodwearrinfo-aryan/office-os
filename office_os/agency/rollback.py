from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .store import Store, agency_root


_VERSIONS_FILE = "versions.json"
_ROLLBACK_FILE = "rollback"
_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
_MAX_VERSIONS = 50
_REQUEST_TTL = 15 * 60  # 15 minutes in seconds


def _versions_path(settings) -> Path:
    return agency_root(settings) / _VERSIONS_FILE


def _read_versions(settings) -> List[Dict[str, Any]]:
    path = _versions_path(settings)
    try:
        data = json.loads(path.read_text())
        if isinstance(data, list):
            return data
    except (OSError, ValueError):
        pass
    return []


def _write_versions(settings, versions: List[Dict[str, Any]]) -> None:
    path = _versions_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(versions, indent=1))
    tmp.chmod(0o600)
    tmp.replace(path)


def _rollback_store(settings) -> Store:
    return Store(agency_root(settings), _ROLLBACK_FILE)


def record(settings, commit: str) -> None:
    """Add a version record; keep newest 50."""
    if not _COMMIT_RE.match(commit):
        raise ValueError("commit must be 7-40 lowercase hex characters")
    versions = _read_versions(settings)
    now = time.time()
    versions.append({"commit": commit, "at": now, "passed": 0, "failed": 0})
    if len(versions) > _MAX_VERSIONS:
        versions = versions[-_MAX_VERSIONS:]
    _write_versions(settings, versions)


def advice(settings) -> Dict[str, Any]:
    """Return {now, back_to, why} for the newest earlier passed version that differs, else {}."""
    versions = _read_versions(settings)
    if not versions:
        return {}
    now_ver = versions[-1]
    if now_ver.get("failed", 0) > 0:
        return {}
    now_commit = now_ver["commit"]
    for ver in reversed(versions[:-1]):
        if ver.get("failed", 0) == 0 and ver["commit"] != now_commit:
            return {
                "now": now_commit,
                "back_to": ver["commit"],
                "why": f"Version {ver['commit'][:7]} passed tests and differs from current.",
            }
    return {}


def ask(settings, now: float) -> Dict[str, Any]:
    """Create a rollback request; raises ValueError if no version to go back to."""
    adv = advice(settings)
    if not adv:
        raise ValueError("Nothing to go back to")
    store = _rollback_store(settings)
    item = store.add({
        "back_to": adv["back_to"],
        "asked_at": now,
        "state": "waiting",
    })
    return {
        "id": item["id"],
        "back_to": adv["back_to"],
        "asked_at": now,
        "state": "waiting",
    }


def press(settings, id: int, by: str, now: float) -> Dict[str, Any]:
    """Mark request pressed; only owner, only waiting <=15 min old."""
    if by != "owner":
        raise PermissionError("only the owner can press rollback")
    store = _rollback_store(settings)
    item = store.get(id)
    if item is None:
        raise ValueError("request not found")
    if item.get("state") != "waiting":
        raise ValueError("request is not waiting")
    if now - item.get("asked_at", 0) > _REQUEST_TTL:
        raise ValueError("request is too old")
    updated = store.update(id, lambda d: dict(d, state="pressed"))
    return {
        "id": updated["id"],
        "back_to": updated["back_to"],
        "asked_at": updated["asked_at"],
        "state": "pressed",
    }


def pending(settings) -> Optional[Dict[str, Any]]:
    """Return the pressed request not yet done, or None."""
    store = _rollback_store(settings)
    for item in store.all():
        if item.get("state") == "pressed":
            return {
                "id": item["id"],
                "back_to": item["back_to"],
                "asked_at": item["asked_at"],
                "state": "pressed",
            }
    return None


def done(settings, id: int, ok: bool, now: float) -> Dict[str, Any]:
    """Mark request done or failed."""
    store = _rollback_store(settings)
    updated = store.update(id, lambda d: dict(d, state="done" if ok else "failed", done_at=now))
    return {
        "id": updated["id"],
        "back_to": updated["back_to"],
        "asked_at": updated["asked_at"],
        "state": updated["state"],
    }


def tool(settings) -> Dict[str, Any]:
    """Return UI data: current version, rollback target, request state."""
    versions = _read_versions(settings)
    now_commit = versions[-1]["commit"] if versions else "unknown"
    adv = advice(settings)
    back_to = adv.get("back_to", "none")
    req = pending(settings)
    req_state = req["state"] if req else "none"
    line = f"Current: {now_commit[:7]}  →  Back to: {back_to[:7] if back_to != 'none' else 'none'}  ({req_state})"
    rows = [
        {"label": "Current version", "value": now_commit},
        {"label": "Rollback target", "value": back_to},
        {"label": "Request state", "value": req_state},
    ]
    return {"id": "rollback", "name": "Go back", "line": line, "rows": rows}
