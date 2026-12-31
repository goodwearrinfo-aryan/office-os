"""Run plan for Office agency: load, refresh, pick next jobs, and render a page."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .store import agency_root

PLAN_FILE = "plan.json"
OWNER_KINDS = {"merge", "deploy", "delete", "spend", "message"}


def _plan_path(settings) -> Path:
    return Path(agency_root(settings)) / PLAN_FILE


def _load_plan(settings) -> List[Dict[str, Any]]:
    p = _plan_path(settings)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text())
        return data.get("items", [])
    except (json.JSONDecodeError, OSError):
        return []


def _save_plan(settings, items: List[Dict[str, Any]]) -> None:
    p = _plan_path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"items": items}))


def refresh(settings, jobs: List[Dict[str, Any]]) -> None:
    """Mark plan items done or doing based on job list."""
    items = _load_plan(settings)
    job_map: Dict[str, str] = {}
    for job in jobs:
        ref = job.get("ref", "")
        if ref.startswith("plan:"):
            key = ref.split(":", 1)[1]
            status = job.get("status", "")
            if status == "done":
                job_map[key] = "done"
            elif status in ("queued", "running"):
                # only set doing if not already done
                if key not in job_map:
                    job_map[key] = "doing"
    for item in items:
        key = item.get("key")
        if key in job_map:
            item["status"] = job_map[key]
    _save_plan(settings, items)


def next_jobs(
    settings,
    budget_left: int,
    max_new: int = 3,
    add: Callable[[str, str, Dict[str, Any], str], Optional[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Pick next items, queue them via add, return the queued job dicts."""
    if add is None:
        raise ValueError("add callable is required")
    if budget_left < 20:
        return []

    items = _load_plan(settings)
    # Build set of keys that already have a job queued/running/done
    # We read the job store to avoid repeats.
    from .orchestra import _jobs as _jobs_store  # local import to avoid cycles

    existing_keys = set()
    for job in _jobs_store(settings).all():
        ref = job.get("ref", "")
        if ref.startswith("plan:") and job.get("status") in ("queued", "running", "done"):
            existing_keys.add(ref.split(":", 1)[1])

    queued_jobs: List[Dict[str, Any]] = []
    for item in items:
        if len(queued_jobs) >= max_new:
            break
        if item.get("status") != "next":
            continue
        key = item.get("key")
        if key in existing_keys:
            continue
        kind = item.get("kind", "")
        if kind in OWNER_KINDS:
            item["status"] = "waits_for_owner"
            continue
        # Queue this item
        ref = f"plan:{key}"
        job = add(kind, item["title"], {"why": item.get("why", "")}, ref)
        if job is not None:
            queued_jobs.append(job)
            item["status"] = "doing"
            existing_keys.add(key)  # prevent duplicate in same run
    _save_plan(settings, items)
    return queued_jobs


def page(settings) -> str:
    """Render plan as Markdown with Done, Next, Waiting for Aryan sections."""
    items = _load_plan(settings)
    done = [i for i in items if i.get("status") == "done"]
    doing = [i for i in items if i.get("status") == "doing"]
    nxt = [i for i in items if i.get("status") == "next"]
    waiting = [i for i in items if i.get("status") == "waits_for_owner"]

    lines = []
    # Done
    lines.append("## Done")
    if done:
        for item in done:
            lines.append(f"- {item['title']} — {item.get('why', '')}")
    else:
        lines.append("Office has no completed tasks yet.")
    lines.append("")

    # Next (includes doing and next)
    lines.append("## Next")
    if doing or nxt:
        for item in doing + nxt:
            lines.append(f"- {item['title']} — {item.get('why', '')}")
    else:
        lines.append("Office has no upcoming tasks.")
    lines.append("")

    # Waiting for Aryan
    lines.append("## Waiting for Aryan")
    if waiting:
        for item in waiting:
            lines.append(f"- {item['title']} — {item.get('why', '')}")
    else:
        lines.append("Office has nothing waiting for Aryan.")
    return "\n".join(lines)
