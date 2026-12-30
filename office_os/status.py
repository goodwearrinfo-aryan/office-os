"""One picture of the office: brain, Duet, mini worker.

`health()` is cheap and safe to poll. It never raises: anything it can't read
shows up as a check with ok=False and a reason.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from . import __version__, bridge, insights
from .brain import BrainReader, BrainUnavailable
from .config import Settings

# The brain loop logs at least one event every few minutes when it runs.
BRAIN_QUIET_MINUTES = 30


def reader(settings: Settings) -> BrainReader:
    return BrainReader(settings.brain_db, settings.reports)


def health(settings: Settings, now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    checks: List[Dict[str, Any]] = []
    out: Dict[str, Any] = {"service": "office-os", "version": __version__, "checked_at": now}

    br = reader(settings)
    try:
        counts = br.task_counts()
        last = br.last_event_by_agent()
        approvals = br.pending_approvals()
        stuck = br.stuck_tasks(now=now)
        latest = max(last.values()) if last else None
        quiet_min = None if latest is None else round((now - latest) / 60, 1)
        out["brain"] = {
            "tasks": counts,
            "last_event_minutes_ago": quiet_min,
            "agents_seen": sorted(last),
            "stuck": len(stuck),
        }
        out["duet"] = {"pending_approvals": len(approvals)}
        checks.append({"name": "brain_db", "ok": True})
        alive = quiet_min is not None and quiet_min <= BRAIN_QUIET_MINUTES
        checks.append({
            "name": "brain_loop", "ok": alive,
            "reason": None if alive else (
                "no events logged yet" if quiet_min is None
                else f"last event {quiet_min} minutes ago"),
        })
        stale = insights.stale_locks(br, now=now)
        checks.append({"name": "stale_locks", "ok": not stale,
                       "reason": ", ".join(f"{l['name']} held {l['held_minutes']}m by {l['owner']}"
                                           for l in stale) or None})
        checks.append({"name": "stuck_tasks", "ok": not stuck,
                       "reason": f"{len(stuck)} task(s) in progress over 6h" if stuck else None})
    except BrainUnavailable as exc:
        out["brain"] = None
        out["duet"] = None
        checks.append({"name": "brain_db", "ok": False, "reason": str(exc)})

    try:
        q = bridge.mini_queue(settings, limit=5)
        out["mini"] = {k: q[k] for k in ("paused", "waiting", "answered")}
        out["mini_installed"] = settings.mini_installed
        if settings.mini_installed or q["paused"]:   # optional: say nothing when there isn't one
            checks.append({"name": "mini_worker", "ok": not q["paused"],
                           "reason": "STOP file present" if q["paused"] else None})
    except OSError as exc:
        out["mini"] = None
        checks.append({"name": "mini_worker", "ok": False, "reason": str(exc)})

    out["brain_inbox_waiting"] = len(bridge.pending_brain_files(settings))
    out["checks"] = checks
    out["ok"] = all(c["ok"] for c in checks)
    return out


def needs_you(settings: Settings, now: Optional[float] = None) -> Dict[str, Any]:
    """What's waiting on the owner: Duet approvals, failed and stuck tasks."""
    now = time.time() if now is None else now
    br = reader(settings)
    failed = [t for t in br.tasks("FAILED", limit=50) if t.get("updated_at", 0) > now - 86400]
    return {
        "approvals": br.pending_approvals(),
        "failed_last_24h": failed,
        "stuck": br.stuck_tasks(now=now),
    }
