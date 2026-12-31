"""Dost's answer to "update": real figures from Office's work today, or a plain "I can't see it".

Dost never promises an update for later: it answers now with what the records hold.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from .config import Settings

ASKS = {"update", "updates", "give update", "give updates", "give me an update", "give the update",
        "live update", "give the live update", "give live update", "any update", "any updates", "status",
        "office status", "office update", "what's the update", "whats the update", "progress",
        "how is office", "how's office", "hows office", "what is office doing", "what's office doing",
        "whats office doing", "where are we", "what's happening", "whats happening"}


def is_ask(low: str) -> bool:
    return low in ASKS


def figures(settings: Settings, now: Optional[float] = None, tz=None) -> Optional[Dict[str, Any]]:
    """Today's counts from Office's job records, or None when they can't be read here."""
    now = time.time() if now is None else float(now)
    try:
        from .agency import orchestra
        jobs: List[Dict[str, Any]] = orchestra._jobs(settings).all()
    except Exception:  # Office's workers aren't installed or their records can't be read here
        return None
    day = datetime.fromtimestamp(now, tz).date()

    def today(j: Dict[str, Any]) -> bool:
        ts = float(j.get("updated_at") or j.get("created_at") or 0)
        return ts > 0 and datetime.fromtimestamp(ts, tz).date() == day

    done = [j for j in jobs if j.get("status") == "done" and today(j)]
    failed = [j for j in jobs if j.get("status") == "failed" and today(j)]
    return {"done": len(done), "failed": len(failed),
            "running": sum(1 for j in jobs if j.get("status") == "running"),
            "queued": sum(1 for j in jobs if j.get("status") == "queued"),
            "queued_builds": sum(1 for j in jobs if j.get("status") == "queued" and j.get("kind") == "build"),
            "prs": sum(1 for j in done if (j.get("pr") or {}).get("number")),
            "last_done": max((str(j.get("title") or "")[:80] for j in done[-1:]), default="")}


def update(settings: Settings, now: Optional[float] = None, tz=None) -> str:
    from . import dost
    f = figures(settings, now, tz)
    ready = len(dost.board(settings)["ready"])
    mine = f"{ready} thing{'s' if ready != 1 else ''} of yours need{'s' if ready == 1 else ''} you." if ready \
        else "Nothing of yours needs you right now."
    if f is None:
        return "I can't see Office's work from here, so I have no build figures. " + mine
    line = (f"Office today: {f['done']} job{'s' if f['done'] != 1 else ''} done"
            f"{' (' + str(f['prs']) + ' with a draft PR)' if f['prs'] else ''}, {f['failed']} failed, "
            f"{f['running']} running and {f['queued']} waiting"
            f"{' (' + str(f['queued_builds']) + ' of them builds)' if f.get('queued') and 'queued_builds' in f else ''}.")
    if f["last_done"]:
        line += f" Last finished: {f['last_done']}."
    return line + " " + mine
