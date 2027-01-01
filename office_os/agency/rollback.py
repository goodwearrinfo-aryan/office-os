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
_MAX_AGE_SECONDS = 15 * 60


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
    tmp.replace(path)


def _rollback_store(settings) -> Store:
    return Store(agency_root(settings), _ROLLBACK_FILE)


def record(settings, commit: str, now: float) -> None:
    """Add a version record; keep newest 50."""
    if not _COMMIT_RE.match(commit):
        raise ValueError("commit must be 7-40 lower-case hex characters")
    versions = _read_versions(settings)
    versions.append({"commit": commit, "at": now, "passed": 0, "failed": 0})
    if len(versions) > _MAX_VERSIONS:
        versions = versions[-_MAX_VERSIONS:]
    _write_versions(settings, versions)


def advice(settings) -> Dict[str, Any]:
    """Return {now, back_to, why} for the newest good earlier version, or {}."""
    versions = _read_versions(settings)
    if not versions:
        return {}
    now_commit = versions[-1]["commit"]
    for v in reversed(versions[:-1]):
        if v["failed"] == 0 and v["commit"] != now_commit:
            return {
                "now": now_commit,
                "back_to": v["commit"],
                "why": f"Version {v['commit'][:7]} passed tests and is older than current.",
            }
    return {}


def ask(settings, now: float) -> Dict[str, Any]:
    """Create a rollback request; raise if no good version to go back to."""
    adv = advice(settings)
    if not adv:
        raise ValueError("Nothing to go back to")
    store = _rollback_store(settings)
    item = store.add({
        "back_to": adv["back_to"],
        "asked_at": now,
        "state": "waiting",
    })
    return item


def press(settings, id: int, by: str, now: float) -> Dict[str, Any]:
    """Owner presses a waiting request no older than 15 minutes."""
    if by != "owner":
        raise PermissionError("Only the owner can press rollback")
    store = _rollback_store(settings)
    req = store.get(id)
    if req is None:
        raise ValueError("Request not found")
    if req.get("state") != "waiting":
        raise ValueError("Request is not waiting")
    if now - req.get("asked_at", 0) > _MAX_AGE_SECONDS:
        raise ValueError("Request is too old")
    updated = store.update(id, lambda r: dict(r, state="pressed", pressed_at=now, pressed_by=by))
    return updated


def pending(settings) -> Optional[Dict[str, Any]]:
    """Return the pressed request not yet done, or None."""
    store = _rollback_store(settings)
    for req in store.all():
        if req.get("state") == "pressed":
            return req
    return None


def done(settings, id: int, ok: bool, now: float) -> Dict[str, Any]:
    """Mark request done or failed."""
    store = _rollback_store(settings)
    new_state = "done" if ok else "failed"
    return store.update(id, lambda r: dict(r, state=new_state, done_at=now, ok=ok))


def _latest_active_request(settings) -> Optional[Dict[str, Any]]:
    """Return the most recent request that is not done/failed, or None."""
    store = _rollback_store(settings)
    for req in reversed(store.all()):
        if req.get("state") not in ("done", "failed"):
            return req
    return None


def tool(settings) -> Dict[str, Any]:
    """UI payload: current version, back_to version, request state."""
    versions = _read_versions(settings)
    now_commit = versions[-1]["commit"] if versions else "unknown"
    adv = advice(settings)
    back_to = adv.get("back_to") if adv else None
    req = _latest_active_request(settings)
    req_state = req.get("state") if req else "none"
    line = f"Current: {now_commit[:7]}  →  Back to: {back_to[:7] if back_to else 'none'}  ({req_state})"
    rows = [
        {"label": "Current version", "value": now_commit},
        {"label": "Rollback target", "value": back_to or "none"},
        {"label": "Request state", "value": req_state},
    ]
    return {"id": "rollback", "name": "Go back", "line": line, "rows": rows}
