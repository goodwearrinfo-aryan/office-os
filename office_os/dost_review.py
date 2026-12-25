"""Dost's weekly review and search across everything Dost keeps.

**Weekly review** (`dost review`): plain code over the last 7 days, the first
line saying what got done and what still needs the owner, then one short line
each for what's stopped or waiting longest, drafts he decided, scheduled
tasks and watches, reminders and the week's model use.

**Search** (`dost search TEXT`): finds text in Dost's tasks, their timelines,
drafts, memory and past chats, newest first, with where each hit is. Forgotten memory
lines have no words left, so they are never found.

Both only read Dost's own ``dost.db`` and think.py's token log.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

from . import dost
from .config import Settings
from .dost import DostError

DAY = 86400


def _ago(seconds: float) -> str:
    days = int(seconds // DAY)
    if days >= 1:
        return f"{days} day{'s' if days != 1 else ''}"
    hours = max(1, int(seconds // 3600))
    return f"{hours} hour{'s' if hours != 1 else ''}"


def _table(conn, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def gather(settings: Settings, now: Optional[float] = None, days: int = 7) -> Dict[str, Any]:
    now = time.time() if now is None else float(now)
    days = max(1, min(int(days), 31))
    since = now - days * DAY
    with dost._db(settings) as conn:
        created = conn.execute("SELECT count(*) FROM tasks WHERE created_at>=?", (since,)).fetchone()[0]
        done = [dict(r) for r in conn.execute(
            "SELECT id,title,updated_at FROM tasks WHERE state='done' AND updated_at>=? ORDER BY updated_at DESC",
            (since,))]
        open_rows = [dict(r) for r in conn.execute(
            "SELECT id,title,state,question,blocked_reason,waiting_on,waiting_for,updated_at FROM tasks "
            "WHERE state IN ('ready','waiting','stopped') ORDER BY updated_at ASC")]
        decided = [dict(r) for r in conn.execute(
            "SELECT id,status,kind,to_addr FROM drafts WHERE decided_at>=? ORDER BY decided_at", (since,))]
        sent_reminders = 0
        runs: List[Dict[str, Any]] = []
        if _table(conn, "reminders"):
            sent_reminders = conn.execute("SELECT count(*) FROM reminders WHERE sent_at>=?", (since,)).fetchone()[0]
        if _table(conn, "routines"):
            runs = [dict(r) for r in conn.execute(
                "SELECT id,kind,name,runs,last_result,state FROM routines WHERE last_run>=? ORDER BY name", (since,))]
        messages = conn.execute("SELECT count(*) FROM outbox WHERE ts>=?", (since,)).fetchone()[0]
    return {"now": now, "days": days, "created": created, "done": done, "open": open_rows,
            "decided": decided, "reminders": sent_reminders, "runs": runs, "messages": messages,
            "think": _think_week(settings, now, days)}


def _think_week(settings: Settings, now: float, days: int) -> Optional[Dict[str, int]]:
    try:
        from . import think
        rows = list(think._rows(settings))
    except Exception:
        return None
    first = time.strftime("%Y-%m-%d", time.localtime(now - (days - 1) * DAY))   # think.py's days are local
    calls = tokens = failed = 0
    for r in rows:
        if str(r.get("day") or "") >= first:
            calls += 1
            failed += 0 if r.get("ok") else 1
            tokens += int(r.get("tokens_in") or 0) + int(r.get("tokens_out") or 0)
    return {"calls": calls, "tokens": tokens, "failed": failed} if calls else None


def build(g: Dict[str, Any]) -> str:
    ready = [t for t in g["open"] if t["state"] == "ready"]
    n_done = len(g["done"])
    span = "This week" if g["days"] == 7 else f"The last {g['days']} days"
    first = f"{span}: {n_done} task{'s' if n_done != 1 else ''} done"
    first += f", and {len(ready)} still need{'s' if len(ready) == 1 else ''} you." if ready else ", and nothing waits on you."
    lines = [first, ""]
    if g["done"]:
        lines.append("Done: " + "; ".join(t["title"] for t in g["done"][:6])
                     + (f"; and {n_done - 6} more." if n_done > 6 else "."))
    for t in ready[:5]:
        lines.append(f"- {t['title']}: {t['question'] or 'ready to look over'} ({_ago(g['now'] - t['updated_at'])})")
    stuck = [t for t in g["open"] if t["state"] in ("stopped", "waiting")]
    if stuck:
        parts = []
        for t in stuck[:4]:
            why = t["blocked_reason"] if t["state"] == "stopped" else f"waiting on {t['waiting_on']}"
            parts.append(f"{t['title']} ({why}, {_ago(g['now'] - t['updated_at'])})")
        lines.append("Longest stopped or waiting: " + "; ".join(parts) + ".")
    if g["decided"]:
        yes = sum(1 for d in g["decided"] if d["status"] in ("approved", "sent"))
        went = sum(1 for d in g["decided"] if d["status"] == "sent")
        lines.append(f"Drafts: you approved {yes} and declined {len(g['decided']) - yes}"
                     + (f"; {went} went out." if went else "."))
    if g["runs"]:
        sched = [r for r in g["runs"] if r["kind"] == "routine"]
        met = [r for r in g["runs"] if r["kind"] == "watch" and r["state"] == "ended"]
        failed = [r for r in sched if str(r["last_result"]).startswith("failed")]
        bits = []
        if sched:
            bits.append(f"{len(sched)} scheduled task{'s' if len(sched) != 1 else ''} ran")
        if met:
            bits.append(f"{len(met)} watch{'es' if len(met) != 1 else ''} met")
        if failed:
            bits.append("last run failed for " + ", ".join(r["name"] for r in failed[:3]))
        if bits:
            lines.append("Schedules: " + "; ".join(bits) + ".")
    if g["reminders"]:
        lines.append(f"Reminders sent: {g['reminders']}.")
    if g["think"]:
        t = g["think"]
        lines.append(f"Model use: {t['calls']} calls, {t['tokens']:,} tokens"
                     + (f", {t['failed']} failed." if t["failed"] else "."))
    lines.append(f"New tasks: {g['created']}. Messages to you: {g['messages']}.")
    return "\n".join(lines).rstrip() + "\n"


def review(settings: Settings, now: Optional[float] = None, days: int = 7, queue: bool = False) -> Dict[str, Any]:
    g = gather(settings, now, days)
    text = build(g)
    queued = False
    if queue:
        from .dost_brief import _queue
        week = datetime.fromtimestamp(g["now"], timezone.utc).strftime("%G-W%V")
        queued = _queue(settings, f"review:{week}", "review", text, g["now"])
    return {"text": text, "days": g["days"], "done": len(g["done"]),
            "need_you": sum(1 for t in g["open"] if t["state"] == "ready"), "queued": queued}


def _snippet(text: str, needle: str, width: int = 120) -> str:
    text = " ".join(str(text or "").split())
    i = text.lower().find(needle.lower())
    if i < 0 or len(text) <= width:
        return text[:width]
    start = max(0, i - width // 3)
    out = text[start:start + width]
    return ("…" if start else "") + out + ("…" if start + width < len(text) else "")


def search(settings: Settings, text: str, limit: int = 30) -> List[Dict[str, Any]]:
    needle = " ".join(str(text or "").split())
    if len(needle) < 2:
        raise DostError("search for at least 2 characters")
    pat = "%" + needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    limit = max(1, min(int(limit), 200))
    hits: List[Dict[str, Any]] = []
    with dost._db(settings) as conn:
        for r in conn.execute("SELECT id,title,description,state,updated_at FROM tasks WHERE title LIKE ? "
                              "ESCAPE '\\' OR description LIKE ? ESCAPE '\\'", (pat, pat)):
            hits.append({"where": "task", "task_id": r["id"], "title": r["title"], "state": r["state"],
                         "ts": r["updated_at"], "text": _snippet(r["title"] + ". " + r["description"], needle)})
        for r in conn.execute("SELECT u.task_id,u.ts,u.text,t.title FROM updates u JOIN tasks t ON t.id=u.task_id "
                              "WHERE u.text LIKE ? ESCAPE '\\'", (pat,)):
            hits.append({"where": "timeline", "task_id": r["task_id"], "title": r["title"], "ts": r["ts"],
                         "text": _snippet(r["text"], needle)})
        for r in conn.execute("SELECT id,task_id,kind,to_addr,subject,body,status,updated_at FROM drafts "
                              "WHERE subject LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\' OR to_addr LIKE ? "
                              "ESCAPE '\\'", (pat, pat, pat)):
            hits.append({"where": "draft", "task_id": r["task_id"], "draft_id": r["id"], "status": r["status"],
                         "ts": r["updated_at"], "title": f"{r['kind']} to {r['to_addr']}",
                         "text": _snippet((r["subject"] + ". " if r["subject"] else "") + r["body"], needle)})
        if _table(conn, "memory"):
            for r in conn.execute("SELECT id,section,subject,text,updated_at FROM memory WHERE forgotten_at IS NULL "
                                  "AND (text LIKE ? ESCAPE '\\' OR subject LIKE ? ESCAPE '\\')", (pat, pat)):
                hits.append({"where": "memory", "memory_id": r["id"], "title": r["section"], "ts": r["updated_at"],
                             "text": _snippet((r["subject"] + ": " if r["subject"] else "") + r["text"], needle)})
        if _table(conn, "chat"):
            for r in conn.execute("SELECT ts,role,text FROM chat WHERE text LIKE ? ESCAPE '\\'", (pat,)):
                hits.append({"where": "chat", "title": "you said" if r["role"] == "owner" else "Dost said",
                             "ts": r["ts"], "text": _snippet(r["text"], needle)})
    hits.sort(key=lambda h: h["ts"], reverse=True)
    return hits[:limit]
