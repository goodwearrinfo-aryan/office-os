"""Dost's reminders, scheduled tasks and watches, the Claude Duet way.

* A **reminder** is one message to the owner at a time he names.
* A **scheduled task** (a routine) runs on a schedule and each run adds a Dost
  task, optionally sent on to the office brain, with the routine's own prompt.
  It can end on a date.
* A **watch** looks at set times and tells the owner once when its condition
  is met, then ends by itself. It only looks at the office: a brain task whose
  text matches reaching a status, a Dost task reaching a state, or a mini
  worker answer arriving. It never reads the web or anyone's mail.

All three are plain code, run by `run_due` (and so by `office_os dost tick`,
which a LaunchAgent runs). They only ever write Dost's own outbox and task list
and drop a file in the brain's inbox; they never send, pay or delete. Nothing
is removed: a routine or watch that's no longer wanted is ended, and stays in
the list as ended.

Schedules, read in the owner's time zone (OFFICE_DOST_TZ):

  every 30m | every 2h | every 1d      from the last run, at least 15 minutes
  daily 09:00
  weekdays 18:30                       Monday to Friday
  weekly mon 09:00
  monthly 1 09:00                      days 1 to 28
"""
from __future__ import annotations

import re
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterator, List, Mapping, Optional

from . import dost
from .config import Settings
from .dost import DostError
from .dost_brief import _local, owner_tz

SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, at_ts REAL NOT NULL,
    task_id TEXT, created_at REAL NOT NULL, sent_at REAL, ended_at REAL);
CREATE TABLE IF NOT EXISTS routines (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, name TEXT NOT NULL,
    schedule TEXT NOT NULL, prompt TEXT NOT NULL DEFAULT '', to_brain INTEGER NOT NULL DEFAULT 0,
    category TEXT NOT NULL DEFAULT 'general', watch_kind TEXT, watch_target TEXT, watch_until TEXT,
    ends_on TEXT, state TEXT NOT NULL DEFAULT 'active', next_run REAL NOT NULL,
    last_run REAL, runs INTEGER NOT NULL DEFAULT 0, last_result TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS routines_due ON routines(state, next_run);
CREATE INDEX IF NOT EXISTS reminders_due ON reminders(sent_at, at_ts);
"""

ROUTINE_STATES = ("active", "paused", "ended")
WATCH_KINDS = ("brain_task", "dost_task", "mini_result")
BRAIN_STATUSES = ("DONE", "FAILED", "IN_PROGRESS", "QUEUED")
MAX_ACTIVE = 50
MIN_EVERY = 15 * 60
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@contextmanager
def _db(settings: Settings) -> Iterator[Any]:
    with dost._db(settings) as conn:
        conn.executescript(SCHEMA)
        yield conn


# --- time ----------------------------------------------------------------------------------

def _hhmm(text: str):
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", text)
    if not m:
        raise DostError("times look like 09:00 (24-hour clock)")
    return int(m.group(1)), int(m.group(2))


def parse_schedule(spec: str) -> Dict[str, Any]:
    """Check a schedule and return its parts. Raises DostError with how to write it."""
    words = " ".join(str(spec or "").lower().split()).split(" ")
    if words[0] == "every" and len(words) == 2:
        m = re.fullmatch(r"(\d+)([mhd])", words[1])
        if not m:
            raise DostError("write it as every 30m, every 2h or every 1d")
        secs = int(m.group(1)) * {"m": 60, "h": 3600, "d": 86400}[m.group(2)]
        if secs < MIN_EVERY:
            raise DostError("a schedule runs at most every 15 minutes")
        return {"kind": "every", "seconds": secs}
    if words[0] in ("daily", "weekdays") and len(words) == 2:
        return {"kind": words[0], "at": _hhmm(words[1])}
    if words[0] == "weekly" and len(words) == 3 and words[1][:3] in _DAYS:
        return {"kind": "weekly", "day": _DAYS.index(words[1][:3]), "at": _hhmm(words[2])}
    if words[0] == "monthly" and len(words) == 3 and words[1].isdigit():
        d = int(words[1])
        if not 1 <= d <= 28:
            raise DostError("a monthly schedule runs on day 1 to 28")
        return {"kind": "monthly", "day": d, "at": _hhmm(words[2])}
    raise DostError("schedules look like: every 2h, daily 09:00, weekdays 18:30, "
                    "weekly mon 09:00, monthly 1 09:00")


def _at(day: date, hm, tz) -> float:
    dt = datetime(day.year, day.month, day.day, hm[0], hm[1], tzinfo=tz)
    return dt.timestamp()


def next_run(spec: str, after: float, tz=None) -> float:
    """The first time the schedule fires strictly after ``after``."""
    p = parse_schedule(spec)
    if p["kind"] == "every":
        return after + p["seconds"]
    start = _local(after, tz).date()
    for i in range(0, 62):
        day = start + timedelta(days=i)
        if p["kind"] == "weekdays" and day.weekday() > 4:
            continue
        if p["kind"] == "weekly" and day.weekday() != p["day"]:
            continue
        if p["kind"] == "monthly" and day.day != p["day"]:
            continue
        ts = _at(day, p["at"], tz)
        if ts > after:
            return ts
    raise DostError("couldn't work out the next run")  # pragma: no cover


def parse_when(text: str, now: float, tz=None) -> float:
    """``in 30m`` / ``2h`` / ``1d``, ``09:00`` (next one), or ``2026-12-26 09:00``."""
    raw = " ".join(str(text or "").lower().split())
    raw = raw[3:] if raw.startswith("in ") else raw
    m = re.fullmatch(r"(\d+)\s*([mhd])", raw)
    if m:
        return now + int(m.group(1)) * {"m": 60, "h": 3600, "d": 86400}[m.group(2)]
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[ t](\d{1,2}:\d{2})", raw)
    if m:
        try:
            day = datetime.strptime(m.group(1), "%Y-%m-%d").date()
        except ValueError as exc:
            raise DostError("that date doesn't exist") from exc
        return _at(day, _hhmm(m.group(2)), tz)
    if re.fullmatch(r"\d{1,2}:\d{2}", raw):
        return next_run(f"daily {raw}", now, tz)
    raise DostError("say when as in 30m, 2h, 1d, 09:00 or 2026-12-26 09:00")


def _when_text(ts: float, tz) -> str:
    return _local(ts, tz).strftime("%a %d %b %H:%M")


# --- reminders -------------------------------------------------------------------------------

def remind(settings: Settings, text: str, when: str, task_id: Optional[str] = None,
           now: Optional[float] = None, env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    now = time.time() if now is None else float(now)
    tz = owner_tz(env)
    text = dost._line(text, dost.MAX_LINE, "reminder")
    if not text:
        raise DostError("say what to remind about")
    at = parse_when(when, now, tz)
    if at <= now:
        raise DostError("that time has passed")
    if at > now + 366 * 86400:
        raise DostError("a reminder can be at most a year ahead")
    with _db(settings) as conn:
        if task_id:
            dost._get(conn, task_id)
        cur = conn.execute("INSERT INTO reminders(text,at_ts,task_id,created_at) VALUES(?,?,?,?)",
                           (text, at, task_id, now))
        row = conn.execute("SELECT * FROM reminders WHERE id=?", (cur.lastrowid,)).fetchone()
    out = dict(row)
    out["when"] = _when_text(at, tz)
    return out


def end_reminder(settings: Settings, reminder_id: Any, now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else float(now)
    with _db(settings) as conn:
        row = conn.execute("SELECT * FROM reminders WHERE id=?", (int(reminder_id),)).fetchone()
        if row is None:
            raise DostError(f"no reminder #{reminder_id}")
        if row["sent_at"] or row["ended_at"]:
            raise DostError(f"reminder #{reminder_id} has already gone or ended")
        conn.execute("UPDATE reminders SET ended_at=? WHERE id=?", (now, row["id"]))
        return dict(conn.execute("SELECT * FROM reminders WHERE id=?", (row["id"],)).fetchone())


# --- routines and watches ----------------------------------------------------------------------

def _count_active(conn) -> int:
    return conn.execute("SELECT count(*) FROM routines WHERE state='active'").fetchone()[0]


def _ends(value: Any) -> Optional[str]:
    return dost._due(value)


def add_routine(settings: Settings, name: str, schedule: str, prompt: str, *, to_brain: bool = False,
                category: str = "general", ends_on: Any = None, now: Optional[float] = None,
                env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    """A scheduled task: each run adds a Dost task titled by ``name`` with ``prompt``."""
    now = time.time() if now is None else float(now)
    tz = owner_tz(env)
    name = dost._line(name, 80, "name")
    prompt = dost._line(prompt, dost.MAX_LINE, "prompt")
    if not name or not prompt:
        raise DostError("a scheduled task needs a name and what to do each time")
    parse_schedule(schedule)
    with _db(settings) as conn:
        if _count_active(conn) >= MAX_ACTIVE:
            raise DostError(f"at most {MAX_ACTIVE} active scheduled tasks and watches")
        cur = conn.execute(
            "INSERT INTO routines(kind,name,schedule,prompt,to_brain,category,ends_on,next_run,created_at,"
            "updated_at) VALUES('routine',?,?,?,?,?,?,?,?,?)",
            (name, " ".join(schedule.lower().split()), prompt, int(bool(to_brain)),
             (category or "general").strip().lower(), _ends(ends_on), next_run(schedule, now, tz), now, now))
        return _routine(conn, cur.lastrowid, tz)


def add_watch(settings: Settings, name: str, kind: str, target: str, until: Optional[str] = None,
              schedule: str = "every 30m", ends_on: Any = None, now: Optional[float] = None,
              env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    """Look at set times; tell the owner once when the condition is met, then end."""
    now = time.time() if now is None else float(now)
    tz = owner_tz(env)
    name = dost._line(name, 80, "name")
    if not name:
        raise DostError("a watch needs a name")
    kind = dost._choice(kind, WATCH_KINDS, "kind")
    target = dost._line(target, 200, "target")
    if len(target) < 2:
        raise DostError("say what to watch")
    if kind == "brain_task":
        until = str(until or "DONE").strip().upper()
        if until not in BRAIN_STATUSES:
            raise DostError(f"until must be one of: {', '.join(BRAIN_STATUSES)}")
    elif kind == "dost_task":
        until = dost._choice(until or "done", dost.STATES, "until")
    else:
        until = "answered"
    parse_schedule(schedule)
    with _db(settings) as conn:
        if kind == "dost_task":
            dost._get(conn, target)
        if _count_active(conn) >= MAX_ACTIVE:
            raise DostError(f"at most {MAX_ACTIVE} active scheduled tasks and watches")
        cur = conn.execute(
            "INSERT INTO routines(kind,name,schedule,watch_kind,watch_target,watch_until,ends_on,next_run,"
            "created_at,updated_at) VALUES('watch',?,?,?,?,?,?,?,?,?)",
            (name, " ".join(schedule.lower().split()), kind, target, until, _ends(ends_on),
             next_run(schedule, now, tz), now, now))
        return _routine(conn, cur.lastrowid, tz)


def _routine(conn, rid: Any, tz=None) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM routines WHERE id=?", (int(rid),)).fetchone()
    if row is None:
        raise DostError(f"no scheduled task or watch #{rid}")
    out = dict(row)
    out["to_brain"] = bool(out["to_brain"])
    out["next"] = _when_text(out["next_run"], tz) if out["state"] == "active" else None
    return out


def set_routine_state(settings: Settings, rid: Any, state: str, now: Optional[float] = None,
                      env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    """Pause, resume or end. Ended is for good, and the row stays."""
    now = time.time() if now is None else float(now)
    tz = owner_tz(env)
    state = {"pause": "paused", "resume": "active", "end": "ended"}.get(state, state)
    state = dost._choice(state, ROUTINE_STATES, "state")
    with _db(settings) as conn:
        r = _routine(conn, rid, tz)
        if r["state"] == "ended":
            raise DostError(f"#{r['id']} has ended; add a new one instead")
        if state == "active":
            if r["state"] != "active" and _count_active(conn) >= MAX_ACTIVE:
                raise DostError(f"at most {MAX_ACTIVE} active scheduled tasks and watches")
            conn.execute("UPDATE routines SET state=?, updated_at=?, next_run=? WHERE id=?",
                         (state, now, next_run(r["schedule"], now, tz), r["id"]))
        else:
            conn.execute("UPDATE routines SET state=?, updated_at=? WHERE id=?", (state, now, r["id"]))
        return _routine(conn, r["id"], tz)


def routines(settings: Settings, include_ended: bool = False,
             env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    tz = owner_tz(env)
    with _db(settings) as conn:
        ids = conn.execute("SELECT id, state FROM routines ORDER BY state, next_run").fetchall()
        rows = [_routine(conn, r[0], tz) for r in ids if include_ended or r[1] != "ended"]
        rem = [dict(r) for r in conn.execute(
            "SELECT * FROM reminders WHERE sent_at IS NULL AND ended_at IS NULL ORDER BY at_ts")]
    for r in rem:
        r["when"] = _when_text(r["at_ts"], tz)
    return {"scheduled": [r for r in rows if r["kind"] == "routine"],
            "watches": [r for r in rows if r["kind"] == "watch"], "reminders": rem}


# --- running what's due ---------------------------------------------------------------------------

def _watch_met(settings: Settings, r: Dict[str, Any]) -> Optional[str]:
    """None while the condition isn't met; otherwise a short line on what happened."""
    kind, target, until = r["watch_kind"], r["watch_target"], r["watch_until"]
    if kind == "dost_task":
        t = dost.get(settings, target)
        return f"{t['title']} is now {until}" if t["state"] == until else None
    if kind == "brain_task":
        from .brain import BrainUnavailable
        from .status import reader
        try:
            hits = reader(settings).search_tasks(target, 20)
        except BrainUnavailable:
            return None
        hit = next((h for h in hits if h.get("status") == until), None)
        return f"office task {hit['task_id']} ({dost._line(hit.get('title'), 80)}) is {until}" if hit else None
    if kind == "mini_result":
        from . import bridge
        try:
            res = bridge.mini_result(settings, target)
        except Exception:
            return None
        if res and res.get("state") not in (None, "waiting", "unknown", "unreadable"):
            return f"the mini worker answered {target}"
        return None
    return None  # pragma: no cover


def run_due(settings: Settings, now: Optional[float] = None,
            env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    """Send due reminders, run due scheduled tasks and look at due watches. Safe to run often.

    Each item's next run is set before it acts, so a crash never runs it twice.
    A run that was missed (the Mac was asleep) runs once, not once per missed slot.
    """
    now = time.time() if now is None else float(now)
    tz = owner_tz(env)
    today = _local(now, tz).date().isoformat()
    out: Dict[str, List[Any]] = {"reminders": [], "ran": [], "watches_met": [], "ended": []}
    with _db(settings) as conn:
        due_rem = conn.execute("SELECT * FROM reminders WHERE sent_at IS NULL AND ended_at IS NULL "
                               "AND at_ts<=? ORDER BY at_ts", (now,)).fetchall()
        for rem in due_rem:
            conn.execute("UPDATE reminders SET sent_at=? WHERE id=?", (now, rem["id"]))
            dost._say(conn, f"reminder:{rem['id']}", "reminder", f"Reminder: {rem['text']}", now, rem["task_id"])
            out["reminders"].append(rem["id"])
        due = [dict(r) for r in conn.execute(
            "SELECT * FROM routines WHERE state='active' AND next_run<=? ORDER BY next_run", (now,))]
        for r in due:
            if r["ends_on"] and today > r["ends_on"]:
                conn.execute("UPDATE routines SET state='ended', updated_at=?, last_result=? WHERE id=?",
                             (now, f"ended on {r['ends_on']}", r["id"]))
                out["ended"].append(r["id"])
                continue
            conn.execute("UPDATE routines SET next_run=?, updated_at=? WHERE id=?",
                         (next_run(r["schedule"], now, tz), now, r["id"]))
    for r in due:
        if r["id"] in out["ended"]:
            continue
        if r["kind"] == "routine":
            try:
                t = dost.create(settings, r["name"], r["prompt"], to_brain=bool(r["to_brain"]),
                                category=r["category"], who=f"routine #{r['id']}", now=now)
                result, ok = f"added {t['id']}", True
            except Exception as exc:   # a failing run is reported, and the next one still runs
                result, ok = f"failed: {dost._line(str(exc), 120)}", False
            with _db(settings) as conn:
                conn.execute("UPDATE routines SET last_run=?, runs=runs+1, last_result=? WHERE id=?",
                             (now, result, r["id"]))
                if not ok:
                    dost._say(conn, f"routine-failed:{r['id']}:{int(now)}", "stopped",
                              f"Scheduled task {r['name']} {result}", now)
            out["ran"].append({"id": r["id"], "result": result})
        else:
            met = _watch_met(settings, r)
            with _db(settings) as conn:
                conn.execute("UPDATE routines SET last_run=?, runs=runs+1, last_result=? WHERE id=?",
                             (now, met or "not yet", r["id"]))
                if met:
                    conn.execute("UPDATE routines SET state='ended', updated_at=? WHERE id=?", (now, r["id"]))
                    dost._say(conn, f"watch:{r['id']}", "watch", f"{r['name']}: {met}", now)
            if met:
                out["watches_met"].append({"id": r["id"], "what": met})
    return out
