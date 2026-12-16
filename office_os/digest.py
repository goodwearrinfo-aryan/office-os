"""A markdown snapshot of the whole office, for reading or pasting anywhere.

Built only from read-only views. `python3 -m office_os digest` prints it;
`--out FILE` writes it (temp file + rename). It never writes into the brain's
reports folder unless you point --out there yourself.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from . import bridge, insights, status
from .brain import BrainUnavailable
from .config import Settings


def _ago(ts: Optional[float], now: float) -> str:
    if not ts:
        return "-"
    s = max(0, int(now - ts))
    if s < 3600:
        return f"{s // 60}m ago"
    if s < 86400:
        return f"{s // 3600}h ago"
    return f"{s // 86400}d ago"


def _one(text: Any, limit: int = 90) -> str:
    text = " ".join(str(text or "").split()).replace("|", "/")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build(settings: Settings, hours: float = 24, now: Optional[float] = None) -> str:
    now = time.time() if now is None else now
    out: List[str] = [f"# Office digest, {datetime.fromtimestamp(now):%d %b %Y %H:%M}", ""]
    h = status.health(settings, now=now)
    out.append("All checks pass." if h["ok"] else "Some checks need attention:")
    for c in h["checks"]:
        if not c["ok"]:
            out.append(f"- **{c['name']}**: {c.get('reason') or 'failing'}")
    out.append("")

    br = status.reader(settings)
    try:
        n = status.needs_you(settings, now=now)
        out.append("## Needs you")
        if not any(n.values()):
            out.append("Nothing is waiting on you.")
        for a in n["approvals"]:
            out.append(f"- Approval #{a['id']} ({a['kind']}): {_one(a['summary'])}, "
                       f"asked by {a['requested_by'] or 'an agent'} {_ago(a['created_at'], now)}")
        for t in n["failed_last_24h"]:
            out.append(f"- Failed: {_one(t['title'])} ({t['task_id']}): {_one(t.get('result'), 60)}")
        for t in n["stuck"]:
            out.append(f"- Stuck: {_one(t['title'])} with {t['assigned_to'] or '?'} "
                       f"since {_ago(t['updated_at'], now)}")
        out.append("")

        tp = insights.throughput(br, hours, now=now)
        rate = "" if tp["failure_rate"] is None else f", {round(tp['failure_rate'] * 100)}% failed"
        out.append(f"## Last {int(hours)} hours")
        out.append(f"{tp['created']} tasks created, {tp['done']} done, {tp['failed']} failed{rate}.")
        if tp["by_agent"]:
            out.append("")
            out.append("| Agent | Done | Failed |")
            out.append("|---|---|---|")
            for agent, v in sorted(tp["by_agent"].items()):
                out.append(f"| {agent} | {v['done']} | {v['failed']} |")
        out.append("")

        roster = insights.agents(settings, br, now=now)
        quiet = [a for a in roster if a["state"] != "active"]
        out.append("## Agents")
        out.append(f"{len(roster) - len(quiet)} of {len(roster)} active.")
        for a in quiet:
            if a["last_event_minutes_ago"] is None:
                line = f"- {a['agent']}: no events logged yet"
            else:
                line = f"- {a['agent']}: quiet, last event {a['last_event_minutes_ago']}m ago"
            if a["in_progress"]:
                line += f", {a['in_progress']} task(s) in progress"
            out.append(line)
        out.append("")
    except BrainUnavailable as exc:
        out += ["## Brain", f"Can't read the brain database: {exc}", ""]

    q = bridge.mini_queue(settings, limit=5)
    ms = insights.mini_stats(settings, hours, now=now)
    out.append("## Mini worker")
    state = "paused (STOP file)" if q["paused"] else "running"
    rate = "" if ms["completion_rate"] is None else f", {round(ms['completion_rate'] * 100)}% completed"
    out.append(f"{state.capitalize()}. {q['waiting']} waiting, {ms['answered']} answered in "
               f"the last {int(hours)} hours{rate}.")
    out.append("")

    brief = br.latest_brief()
    if brief:
        out.append(f"_Latest Duet brief: {brief['day']}._")
    return "\n".join(out).rstrip() + "\n"


def summary(settings: Settings, hours: float = 24) -> Dict[str, Any]:
    return {"markdown": build(settings, hours)}
