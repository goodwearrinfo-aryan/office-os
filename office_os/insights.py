"""Deeper views of the office: agent roster, throughput, stale locks, mini stats.

All read-only. Agent "last seen" comes from the brain's event log. Some brain
agents only log when they have work, so a quiet agent is shown as quiet, not
as dead, and quiet agents don't fail the health check.
"""
from __future__ import annotations

import json
import time
from collections import Counter
from typing import Any, Dict, List, Optional

from .brain import BrainReader
from .config import Settings, brain_agent_cycles

DAY = 86400
STALE_LOCK_MINUTES = 60


def agents(settings: Settings, br: BrainReader, now: Optional[float] = None) -> List[Dict[str, Any]]:
    now = time.time() if now is None else now
    cycles = brain_agent_cycles(settings.office_tree)
    last = br.last_event_by_agent()
    with br._conn() as conn:
        busy = {}
        if br._has_table(conn, "tasks"):
            for r in conn.execute(
                    "SELECT assigned_to, COUNT(*) AS n FROM tasks WHERE status='IN_PROGRESS' "
                    "AND assigned_to IS NOT NULL GROUP BY assigned_to"):
                busy[r["assigned_to"]] = r["n"]
    out = []
    for name in sorted(set(cycles) | set(last) | set(busy)):
        seen = last.get(name)
        cycle = cycles.get(name)
        age = None if seen is None else now - seen
        if seen is None:
            state = "never seen"
        elif cycle is None or age <= max(3 * cycle, 600):
            state = "active"
        else:
            state = "quiet"
        out.append({
            "agent": name, "cycle_seconds": cycle, "state": state,
            "last_event_minutes_ago": None if age is None else round(age / 60, 1),
            "in_progress": busy.get(name, 0),
        })
    return out


def throughput(br: BrainReader, hours: float = 24, now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    since = now - hours * 3600
    with br._conn() as conn:
        if not br._has_table(conn, "tasks"):
            return {"hours": hours, "created": 0, "done": 0, "failed": 0,
                    "failure_rate": None, "by_category": {}, "by_agent": {}}
        created = conn.execute("SELECT COUNT(*) FROM tasks WHERE created_at>=?",
                               (since,)).fetchone()[0]
        rows = conn.execute(
            "SELECT status, category, assigned_to FROM tasks "
            "WHERE status IN ('DONE','FAILED') AND updated_at>=?", (since,)).fetchall()
    done = sum(1 for r in rows if r["status"] == "DONE")
    failed = len(rows) - done
    by_cat: Dict[str, Dict[str, int]] = {}
    by_agent: Dict[str, Dict[str, int]] = {}
    for r in rows:
        key = r["status"].lower()
        by_cat.setdefault(r["category"] or "?", {"done": 0, "failed": 0})[key] += 1
        by_agent.setdefault(r["assigned_to"] or "?", {"done": 0, "failed": 0})[key] += 1
    return {
        "hours": hours, "created": created, "done": done, "failed": failed,
        "failure_rate": round(failed / len(rows), 3) if rows else None,
        "by_category": by_cat, "by_agent": by_agent,
    }


def stale_locks(br: BrainReader, minutes: float = STALE_LOCK_MINUTES,
                now: Optional[float] = None) -> List[Dict[str, Any]]:
    now = time.time() if now is None else now
    out = []
    for lock in br.locks():
        age = (now - lock["taken_at"]) / 60
        if age > minutes:
            out.append({**lock, "held_minutes": round(age, 1)})
    return out


def mini_stats(settings: Settings, hours: float = 24, now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    since = now - hours * 3600
    status: Counter = Counter()
    models: Counter = Counter()
    types: Counter = Counter()
    total = 0
    folder = settings.mini_outbox
    if folder.is_dir():
        for p in folder.glob("*.json"):
            try:
                if p.stat().st_mtime < since:
                    continue
                data = json.loads(p.read_text())
            except (OSError, ValueError):
                continue
            total += 1
            status[str(data.get("status") or "?")] += 1
            if data.get("model"):
                models[str(data["model"])] += 1
            if data.get("type"):
                types[str(data["type"])] += 1
    completed = status.get("completed", 0)
    return {
        "hours": hours, "answered": total,
        "completion_rate": round(completed / total, 3) if total else None,
        "by_status": dict(status), "by_model": dict(models), "by_type": dict(types),
    }
