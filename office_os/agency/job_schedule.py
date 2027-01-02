from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from typing import Any, Callable, Dict, List, Optional

from .store import Store, agency_root
from .triggers import parse_schedule, next_time


class JobScheduleError(RuntimeError):
    pass


def _store(settings) -> Store:
    return Store(agency_root(settings), "job_schedule")


def _tz(env: Optional[Dict[str, str]] = None) -> timezone:
    raw = (os.environ if env is None else env).get("OFFICE_TZ_OFFSET", "+05:30").strip()
    m = re.match(r"^([+-])(\d{1,2}):?(\d{2})$", raw)
    if not m:
        return timezone(timedelta(hours=5, minutes=30))
    mins = int(m.group(2)) * 60 + int(m.group(3))
    return timezone(timedelta(minutes=mins if m.group(1) == "+" else -mins))


def _now_ts(now: Optional[float] = None) -> float:
    return time.time() if now is None else now


def _date_str(ts: float, env: Optional[Dict[str, str]] = None) -> str:
    return datetime.fromtimestamp(ts, _tz(env)).strftime("%Y-%m-%d")


def _active_items(settings) -> List[Dict[str, Any]]:
    """Return all non-deleted schedules."""
    return [item for item in _store(settings).all() if not item.get("deleted", False)]


def add(
    settings,
    name: str,
    when: str,
    kind: str,
    title: str,
    inputs: Optional[Dict[str, Any]] = None,
    now: Optional[float] = None,
    env: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Add a job schedule. `when` uses trigger words: 'daily 09:00', 'weekdays 18:30',
    'every 2h', 'weekly mon,thu 10:00'. Times are in OFFICE_TZ_OFFSET (default IST)."""
    name = str(name or "").strip()[:80]
    if not name:
        raise JobScheduleError("give the schedule a name")
    kind = str(kind or "").strip()[:40]
    if not kind:
        raise JobScheduleError("give the job a kind")
    title = str(title or "").strip()[:120]
    if not title:
        raise JobScheduleError("give the job a title")

    rule = parse_schedule(when)
    now_ts = _now_ts(now)
    next_at = next_time(rule, now_ts, env)

    item: Dict[str, Any] = {
        "name": name,
        "when": when,
        "rule": rule,
        "kind": kind,
        "title": title,
        "inputs": dict(inputs or {}),
        "last_run": None,
        "next_at": next_at,
        "created_at": now_ts,
        "deleted": False,
    }
    saved = _store(settings).add(item)
    return saved


def due(
    settings,
    now: Optional[float] = None,
    env: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Return schedules due since their last run and mark them run. A missed time runs once."""
    now_ts = _now_ts(now)
    due_items: List[Dict[str, Any]] = []

    for item in _active_items(settings):
        if item["next_at"] > now_ts:
            continue
        nxt = next_time(item["rule"], now_ts, env)
        due_at = item["next_at"]
        _store(settings).update(
            item["id"],
            lambda x: dict(x, last_run=due_at, next_at=nxt),
        )
        due_items.append(dict(item, last_run=due_at, next_at=nxt))

    return due_items


def queue_due(
    settings,
    now: Optional[float] = None,
    add_job: Callable[[str, str, Dict[str, Any], str], Any] = None,
    env: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Call `add_job(kind, title, inputs, ref)` once per due schedule.
    `ref` is 'sched:<name>:<date>' so a restart never queues it twice."""
    if add_job is None:
        raise JobScheduleError("add_job callable is required")
    now_ts = _now_ts(now)
    queued: List[Dict[str, Any]] = []

    for item in _active_items(settings):
        if item["next_at"] > now_ts:
            continue
        nxt = next_time(item["rule"], now_ts, env)
        due_at = item["next_at"]
        ref = f"sched:{item['name']}:{_date_str(due_at, env)}"
        _store(settings).update(
            item["id"],
            lambda x: dict(x, last_run=due_at, next_at=nxt),
        )
        add_job(item["kind"], item["title"], dict(item["inputs"]), ref)
        queued.append(dict(item, last_run=due_at, next_at=nxt, ref=ref))

    return queued


def remove(settings, name: str) -> bool:
    """Remove a schedule by name. Returns True if removed."""
    store = _store(settings)
    for item in store.all():
        if item["name"] == name and not item.get("deleted", False):
            store.update(item["id"], lambda x: dict(x, deleted=True))
            return True
    return False


def listing(settings, env: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """List all schedules with next run time in local timezone."""
    tz = _tz(env)
    out = []
    for item in _active_items(settings):
        next_local = datetime.fromtimestamp(item["next_at"], tz).strftime("%d %b %Y %H:%M")
        last_local = (
            datetime.fromtimestamp(item["last_run"], tz).strftime("%d %b %Y %H:%M")
            if item["last_run"]
            else "never"
        )
        out.append(
            {
                "id": item["id"],
                "name": item["name"],
                "when": item["when"],
                "kind": item["kind"],
                "title": item["title"],
                "next": next_local,
                "last_run": last_local,
            }
        )
    return out
