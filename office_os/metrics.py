"""Prometheus text format for the office's numbers, served at GET /metrics.

Only counts and states: no task titles, prompts or names beyond agent names.
"""
from __future__ import annotations

import time
from typing import List, Optional

from . import insights
from .config import Settings
from .status import health, needs_you, reader

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"


def _label(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", " ").replace('"', '\\"')


def render(settings: Settings, now: Optional[float] = None) -> str:
    now = time.time() if now is None else now
    lines: List[str] = []

    def metric(name: str, kind: str, help_: str, samples) -> None:
        lines.append(f"# HELP {name} {help_}")
        lines.append(f"# TYPE {name} {kind}")
        for labels, value in samples:
            lab = ",".join(f'{k}="{_label(v)}"' for k, v in labels.items())
            lines.append(f"{name}{{{lab}}} {value}" if lab else f"{name} {value}")

    h = health(settings, now=now)
    metric("office_os_up", "gauge", "1 when every Office OS check passes.", [({}, int(h["ok"]))])
    metric("office_os_check", "gauge", "Each health check, 1 ok and 0 problem.",
           [({"name": c["name"]}, int(c["ok"])) for c in h["checks"]])
    brain = h.get("brain")
    if brain:
        metric("office_brain_tasks", "gauge", "Brain tasks by status.",
               [({"status": k}, v) for k, v in sorted(brain["tasks"].items())])
        if brain.get("last_event_minutes_ago") is not None:
            metric("office_brain_last_event_minutes", "gauge",
                   "Minutes since the brain last logged an event.",
                   [({}, brain["last_event_minutes_ago"])])
        n = needs_you(settings, now=now)
        metric("office_needs_you", "gauge", "Things waiting on the owner, by kind.",
               [({"kind": "approvals"}, len(n["approvals"])),
                ({"kind": "failed_24h"}, len(n["failed_last_24h"])),
                ({"kind": "stuck"}, len(n["stuck"]))])
        t = insights.throughput(reader(settings), hours=24, now=now)
        metric("office_tasks_24h", "gauge", "Brain tasks in the last 24 hours.",
               [({"kind": k}, t[k]) for k in ("created", "done", "failed")])
        metric("office_agent_tasks_24h", "gauge", "Tasks per agent in the last 24 hours.",
               [({"agent": a, "kind": k}, v[k]) for a, v in sorted(t["by_agent"].items())
                for k in ("done", "failed")])
    mini = h.get("mini")
    if mini:
        metric("office_mini_paused", "gauge", "1 when the mini worker's STOP file is present.",
               [({}, int(bool(mini["paused"])))])
        metric("office_mini_jobs", "gauge", "Mini worker jobs by state.",
               [({"state": "waiting"}, mini["waiting"]), ({"state": "answered"}, mini["answered"])])
    metric("office_brain_inbox_waiting", "gauge", "Brain inbox files not picked up yet.",
           [({}, h.get("brain_inbox_waiting", 0))])
    return "\n".join(lines) + "\n"
