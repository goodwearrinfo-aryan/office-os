"""Job schedule: keep a list of schedules and fire them when due.

Schedules are stored in store.agency_root(settings)/job_schedule.json.
due returns schedules due since last run and marks them run.
queue_due calls add_job once per due schedule.
remove deletes a schedule.
listing shows all schedules.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .store import agency_root
from .triggers import parse_schedule, next_time


def _schedule_path(settings) -> Path:
    root = agency_root(settings)
    root.mkdir(parents=True, exist_ok=True)
    return root / "job_schedule.json"


def _load(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def _save(path: Path, data: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def add(settings, name: str, when: str, kind: str, title: str, inputs: Dict[str, Any]) -> None:
    """Add a schedule to the store."""
    path = _schedule_path(settings)
    data = _load(path)
    # parse to validate
    parse_schedule(when)
    entry: Dict[str, Any] = {
        "name": name,
        "when": when,
        "kind": kind,
        "title": title,
        "inputs": dict(inputs or {}),
        "last_run": 0,
    }
    data.append(entry)
    _save(path, data)


def due(settings, now: float, env: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """Return schedules due since their last run and mark them run."""
    path = _schedule_path(settings)
    data = _load(path)
    due_list: List[Dict[str, Any]] = []
    for entry in data:
        rule = parse_schedule(entry["when"])
        last = entry.get("last_run", 0)
        nxt = next_time(rule, last, env)
        if nxt <= now:
            due_list.append({
                "name": entry["name"],
                "title": entry["title"],
                "when": entry["when"],
                "kind": entry["kind"],
                "inputs": entry["inputs"],
            })
            entry["last_run"] = now
    _save(path, data)
    return due_list


def queue_due(settings, now: float, add_job: Callable[[str, str, Dict[str, Any], str], None],
              env: Optional[Dict[str, str]] = None) -> None:
    """Call add_job once for each schedule due since last run."""
    due_schedules = due(settings, now, env)
    for sched in due_schedules:
        # ref format: sched:<name>:<date> where date is YYYY-MM-DD of the run time
        run_date = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")
        ref = f"sched:{sched['name']}:{run_date}"
        add_job(sched["kind"], sched["title"], sched["inputs"], ref)


def remove(settings, name: str) -> None:
    """Remove the schedule with the given name."""
    path = _schedule_path(settings)
    data = _load(path)
    filtered = [e for e in data if e.get("name") != name]
    _save(path, filtered)


def listing(settings) -> List[Dict[str, Any]]:
    """Return all schedules stored."""
    path = _schedule_path(settings)
    return _load(path)
