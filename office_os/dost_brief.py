"""Dost's morning brief and check-ins, the Claude Duet way.

The **brief** is one short page for the start of the day: how many things need
the owner and the nearest deadline first, then each ask on its own numbered
line, then one line each on what's stopped, what waits on others and what the
office did. It reads Dost's task list (dost.py), the office brain's needs-you
(read-only) and today's model use.

A **check-in** runs every few hours. It compares what needs the owner now with
what the last check-in saw and queues one message only when something is new.
During quiet hours it holds the news back, and the next check-in after them
sends it.

Both are written by plain code. ``phrase=True`` asks Nemotron (the ``fast``
level of think.py) to reword the brief, and the wording is kept only when every
number, date and id from the code's version is still in it; otherwise the
code's version goes out. The model never sees anything but the brief itself.

Settings (environment):
  OFFICE_DOST_TZ      the owner's time zone, like Asia/Kolkata (default: this
                      machine's local time)
  OFFICE_DOST_QUIET   quiet hours as START-END in 24-hour clock, default 22-9;
                      "off" for none
  OFFICE_DOST_REVIEW  when `tick` sends the weekly review, default "sun 18";
                      "off" for never
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from . import dost
from .config import Settings

MAX_ITEMS = 8
KEEP_SEEN = 500


# --- time ----------------------------------------------------------------------------

def owner_tz(env: Optional[Mapping[str, str]] = None) -> Optional[tzinfo]:
    env = os.environ if env is None else env
    name = (env.get("OFFICE_DOST_TZ") or "").strip()
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception as exc:  # unknown zone, or no tz database on this machine
        raise dost.DostError(f"OFFICE_DOST_TZ: unknown time zone {name}") from exc


def _local(ts: float, tz: Optional[tzinfo]) -> datetime:
    return datetime.fromtimestamp(ts, tz) if tz else datetime.fromtimestamp(ts)


def quiet_hours(env: Optional[Mapping[str, str]] = None) -> Optional[Tuple[int, int]]:
    env = os.environ if env is None else env
    raw = (env.get("OFFICE_DOST_QUIET") or "22-9").strip().lower()
    if raw in ("off", "none", ""):
        return None
    m = re.fullmatch(r"(\d{1,2})\s*-\s*(\d{1,2})", raw)
    if not m or not all(0 <= int(x) <= 23 for x in m.groups()) or m.group(1) == m.group(2):
        raise dost.DostError("OFFICE_DOST_QUIET must look like 22-9 (start-end hours), or off")
    return int(m.group(1)), int(m.group(2))


_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def review_time(env: Optional[Mapping[str, str]] = None) -> Optional[Tuple[int, int]]:
    """OFFICE_DOST_REVIEW, like "sun 18" (the default): weekday and hour for the weekly review; "off" for none."""
    env = os.environ if env is None else env
    raw = (env.get("OFFICE_DOST_REVIEW") or "sun 18").strip().lower()
    if raw in ("off", "none"):
        return None
    m = re.fullmatch(r"([a-z]{3})[a-z]*\s+(\d{1,2})", raw)
    if not m or m.group(1) not in _WEEKDAYS or not 0 <= int(m.group(2)) <= 23:
        raise dost.DostError("OFFICE_DOST_REVIEW must look like sun 18 (weekday and hour), or off")
    return _WEEKDAYS.index(m.group(1)), int(m.group(2))


def is_quiet(hour: int, quiet: Optional[Tuple[int, int]]) -> bool:
    if quiet is None:
        return False
    start, end = quiet
    return start <= hour < end if start < end else (hour >= start or hour < end)


# --- what needs the owner ----------------------------------------------------------------

def _short(text: Any, n: int = 110) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _office(settings: Settings, now: float) -> Dict[str, Any]:
    """The brain's side, read-only. A brain that can't be read is reported, not fatal."""
    from .brain import BrainUnavailable
    from .status import needs_you
    if os.environ.get("SPACE_ID") and not Path(settings.brain_db).is_file():
        # on the Hugging Face Space there is no office brain: nothing to report, nothing broken
        return {"ok": True, "approvals": [], "failed_last_24h": [], "stuck": [], "here": False}
    try:
        return {"ok": True, **needs_you(settings, now=now)}
    except BrainUnavailable:
        return {"ok": False, "approvals": [], "failed_last_24h": [], "stuck": []}


def gather(settings: Settings, now: Optional[float] = None,
           env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    """Everything the brief and the check-in speak of, each ask with a stable key."""
    now = time.time() if now is None else float(now)
    tz = owner_tz(env)
    today = _local(now, tz).date()
    board = dost.board(settings, done_limit=50)
    office = _office(settings, now)

    asks: List[Dict[str, Any]] = []
    for t in board["ready"]:
        what = t.get("question") or ("Ready to look over" if t.get("proposed_done") else "Needs you")
        mark = hashlib.sha256(what.encode()).hexdigest()[:10]
        asks.append({"key": f"ready:{t['id']}:{mark}", "task": t["id"],
                     "title": t["title"], "text": f"{t['title']}: {_short(what)}",
                     "due_on": t.get("due_on"), "priority": t.get("priority", "medium")})
    for a in office["approvals"]:
        asks.append({"key": f"approval:{a['id']}", "task": None, "title": f"Duet request #{a['id']}",
                     "text": f"Duet request #{a['id']}: {_short(a.get('summary'))} "
                             f"(from {a.get('requested_by') or 'an agent'})",
                     "due_on": None, "priority": "high"})
    for t in board["working"] + board["waiting"] + board["stopped"]:
        due = t.get("due_on")
        if due and due <= today.isoformat() and t.get("whose") == "owner":
            when = "today" if due == today.isoformat() else f"since {due}"
            asks.append({"key": f"due:{t['id']}:{due}", "task": t["id"], "title": t["title"],
                         "text": f"{t['title']}: yours to do, due {when}", "due_on": due,
                         "priority": t.get("priority", "medium")})

    order = {"high": 0, "medium": 1, "low": 2}
    asks.sort(key=lambda a: (a["due_on"] or "9999-12-31", order.get(a["priority"], 1)))

    since = now - 86400
    done = [t for t in board["done"] if t["updated_at"] >= since]
    return {
        "now": now, "day": today.isoformat(), "asks": asks,
        "stopped": [{"key": f"stopped:{t['id']}:{t.get('blocked_reason')}", "task": t["id"],
                     "text": f"{t['title']} ({t.get('blocked_reason')})"} for t in board["stopped"]],
        "waiting": [{"task": t["id"], "text": f"{t['title']} on {t.get('waiting_on')}"}
                    for t in board["waiting"]],
        "working": len(board["working"]),
        "done": [t["title"] for t in done],
        "office": {"readable": office["ok"],
                   "failed": [{"key": f"failed:{t['task_id']}:{t.get('updated_at')}",
                               "text": _short(t.get("title"), 60)} for t in office["failed_last_24h"]],
                   "stuck": [_short(t.get("title"), 60) for t in office["stuck"]]},
        "think": _think_line(settings),
    }


def _think_line(settings: Settings) -> Optional[str]:
    try:
        from . import think
        u = think.usage(settings)
    except Exception:
        return None
    if not u.get("enabled") and not u.get("tokens"):
        return None
    calls = sum(b["calls"] for b in u["levels"].values())
    return f"Model use today: {calls} calls, {u['tokens']:,} of {u['tokens_cap']:,} tokens."


# --- the brief ----------------------------------------------------------------------------

def _due_word(due: Optional[str], day: str) -> str:
    if not due:
        return ""
    if due < day:
        return f"one was due {due}"
    if due == day:
        return "one is due today"
    return f"the nearest is due {due}"


def build(g: Dict[str, Any]) -> str:
    """The brief as plain text, written by code."""
    asks = g["asks"]
    lines: List[str] = []
    if asks:
        n = len(asks)
        first = f"{n} thing{'s' if n != 1 else ''} need{'s' if n == 1 else ''} you today"
        due = _due_word(next((a["due_on"] for a in asks if a["due_on"]), None), g["day"])
        lines.append(first + (f", and {due}." if due else "."))
        lines.append("")
        for i, a in enumerate(asks[:MAX_ITEMS], 1):
            lines.append(f"{i}. {a['text']}")
        if len(asks) > MAX_ITEMS:
            lines.append(f"…and {len(asks) - MAX_ITEMS} more on the Tasks page.")
    else:
        lines.append("Nothing needs you today.")
    rest: List[str] = []
    if g["stopped"]:
        rest.append("Stopped: " + "; ".join(s["text"] for s in g["stopped"][:4]) + ".")
    if g["waiting"]:
        rest.append("Waiting on others: " + "; ".join(w["text"] for w in g["waiting"][:4]) + ".")
    office = g["office"]
    if not office["readable"]:
        rest.append("The office brain's database couldn't be read.")
    else:
        bits = []
        if office["failed"]:
            bits.append(f"{len(office['failed'])} run{'s' if len(office['failed']) != 1 else ''} failed "
                        f"in the last day ({', '.join(f['text'] for f in office['failed'][:3])})")
        if office["stuck"]:
            bits.append(f"{len(office['stuck'])} stuck ({', '.join(office['stuck'][:3])})")
        if bits:
            rest.append("Office: " + "; ".join(bits) + ".")
    if g["done"]:
        rest.append("Done since yesterday: " + "; ".join(g["done"][:5]) + ".")
    if g["working"]:
        rest.append(f"Dost is working on {g['working']} task{'s' if g['working'] != 1 else ''}.")
    if g.get("think"):
        rest.append(g["think"])
    if rest:
        lines.append("")
        lines.extend(rest)
    return "\n".join(lines).rstrip() + "\n"


_FACTS = re.compile(r"dt-[0-9a-f]{8}|#\d+|\d[\d:,./-]*\d|\d")

PHRASE_SYSTEM = (
    "You reword a short daily brief for one busy person. Keep it as short or shorter. "
    "Keep the first line on its own, then the numbered list, then the rest. Keep every "
    "number, date, id and name exactly as written. Add nothing that isn't in the brief, "
    "give no advice, and don't greet. Reply with the brief only.")


def phrase(settings: Settings, text: str, think_fn=None) -> Tuple[str, str]:
    """Reword with Nemotron when it keeps every fact; otherwise keep the code's text."""
    from . import think
    think_fn = think_fn or think.think
    try:
        out = think_fn(settings, text, level="fast", system=PHRASE_SYSTEM,
                       max_tokens=400, caller="dost-brief")
    except think.ThinkError:
        return text, "code"
    new = str(out.get("text") or "").strip()
    if not new or len(new) > len(text) * 1.3 + 40:
        return text, "code"
    if not all(f in new for f in set(_FACTS.findall(text))):
        return text, "code"
    return new + "\n", out.get("model") or "model"


def brief(settings: Settings, now: Optional[float] = None, phrase_it: bool = False,
          queue: bool = False, env: Optional[Mapping[str, str]] = None, think_fn=None) -> Dict[str, Any]:
    """Build today's brief; with ``queue`` it goes to Dost's outbox once a day."""
    g = gather(settings, now, env)
    text = build(g)
    by = "code"
    if phrase_it:
        text, by = phrase(settings, text, think_fn)
    queued = False
    if queue:
        queued = _queue(settings, f"brief:{g['day']}", "brief", text, g["now"])
    return {"day": g["day"], "text": text, "asks": len(g["asks"]), "written_by": by, "queued": queued}


def _queue(settings: Settings, key: str, kind: str, text: str, ts: float) -> bool:
    with dost._db(settings) as conn:
        cur = conn.execute("INSERT OR IGNORE INTO outbox(key,ts,task_id,kind,text) VALUES(?,?,?,?,?)",
                           (key, ts, None, kind, text.strip()[:4000]))
        return cur.rowcount == 1


# --- check-ins ------------------------------------------------------------------------------

def _seen_path(settings: Settings):
    return settings.state / "dost-checkin.json"


def _load_seen(settings: Settings) -> Dict[str, Any]:
    try:
        data = json.loads(_seen_path(settings).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_seen(settings: Settings, data: Dict[str, Any]) -> None:
    from .bridge import _atomic_write
    _atomic_write(_seen_path(settings), json.dumps(data, indent=1))


def checkin(settings: Settings, now: Optional[float] = None,
            env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    """Queue one message about what's new since the last check-in, outside quiet hours."""
    g = gather(settings, now, env)
    tz = owner_tz(env)
    hour = _local(g["now"], tz).hour
    quiet = is_quiet(hour, quiet_hours(env))
    news = list(g["asks"]) + [
        {"key": s["key"], "text": f"Stopped: {s['text']}"} for s in g["stopped"]] + [
        {"key": f["key"], "text": f"Office run failed: {f['text']}"} for f in g["office"]["failed"]]
    state = _load_seen(settings)
    seen = state.get("seen") or {}
    new = [n for n in news if n["key"] not in seen]
    out = {"checked_at": g["now"], "quiet": quiet, "new": [n["text"] for n in new], "queued": False}
    if quiet or not new:
        state["last_check"] = g["now"]
        _save_seen(settings, {**state, "seen": seen})
        return out
    lines = [f"{len(new)} new thing{'s' if len(new) != 1 else ''} since the last check-in."]
    lines += [f"{i}. {n['text']}" for i, n in enumerate(new[:MAX_ITEMS], 1)]
    if len(new) > MAX_ITEMS:
        lines.append(f"…and {len(new) - MAX_ITEMS} more on the Tasks page.")
    digest = hashlib.sha256("|".join(sorted(n["key"] for n in new)).encode()).hexdigest()[:16]
    out["queued"] = _queue(settings, f"checkin:{digest}", "check_in", "\n".join(lines), g["now"])
    for n in new:
        seen[n["key"]] = g["now"]
    if len(seen) > KEEP_SEEN:
        seen = dict(sorted(seen.items(), key=lambda kv: kv[1])[-KEEP_SEEN:])
    _save_seen(settings, {"seen": seen, "last_check": g["now"]})
    out["text"] = "\n".join(lines) + "\n"
    return out


def plist(python: str, every_minutes: int = 180, brief_hour: int = 9) -> str:
    """A LaunchAgent that runs the check-in on a timer and the brief each morning."""
    if not 15 <= int(every_minutes) <= 1440:
        raise dost.DostError("every must be between 15 and 1440 minutes")
    if not 0 <= int(brief_hour) <= 23:
        raise dost.DostError("brief hour must be 0 to 23")
    from xml.sax.saxutils import escape
    py = escape(python)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.office-os.dost-checkin</string>
  <key>ProgramArguments</key>
  <array><string>{py}</string><string>-m</string><string>office_os</string>
    <string>dost</string><string>tick</string><string>--brief-hour</string><string>{int(brief_hour)}</string></array>
  <key>StartInterval</key><integer>{int(every_minutes) * 60}</integer>
  <key>RunAtLoad</key><true/>
</dict>
</plist>
"""


def _follow_crew(settings: Settings, now: float) -> Dict[str, Any]:
    """Read back the crew jobs Dost handed off; with no crew installed there is nothing to follow."""
    from . import dost_crew
    if not dost_crew.links(settings, open_only=True):
        return {"checked": 0, "done": 0, "failed": 0}
    try:
        return dost_crew.follow(settings, now=now)
    except dost.DostError as exc:
        return {"checked": 0, "done": 0, "failed": 0, "error": str(exc)}


def tick(settings: Settings, now: Optional[float] = None, brief_hour: int = 9,
         env: Optional[Mapping[str, str]] = None, phrase_it: bool = False, think_fn=None) -> Dict[str, Any]:
    """What a timer runs: news from brain tasks Dost sent there, due reminders,
    scheduled tasks and watches, the weekly review once a week, then the brief
    once a day from ``brief_hour``, then check-ins.

    Brief items count as seen, so the first check-in after the brief only
    speaks of what is new since.
    """
    now = time.time() if now is None else float(now)
    tz = owner_tz(env)
    local = _local(now, tz)
    from . import dost_routines
    out: Dict[str, Any] = {"brief": None, "checkin": None, "review": None,
                           "office": dost.sync_brain(settings, now),
                           "due": dost_routines.run_due(settings, now, env), "crew": _follow_crew(settings, now)}
    quiet = is_quiet(local.hour, quiet_hours(env))
    when = review_time(env)
    if when and not quiet and local.weekday() == when[0] and local.hour >= when[1]:
        from . import dost_review
        r = dost_review.review(settings, now, queue=True)
        if r["queued"]:
            out["review"] = r
    if local.hour >= int(brief_hour) and not quiet:
        b = brief(settings, now, phrase_it=phrase_it, queue=True, env=env, think_fn=think_fn)
        if b["queued"]:
            out["brief"] = b
            g = gather(settings, now, env)
            state = _load_seen(settings)
            seen = state.get("seen") or {}
            for a in g["asks"] + g["stopped"] + g["office"]["failed"]:
                seen[a["key"]] = now
            _save_seen(settings, {"seen": seen, "last_check": now})
            return out
    out["checkin"] = checkin(settings, now, env)
    return out

