"""Dost's task list: tasks with states, steps, questions, drafts that wait for a yes,
and one message to the owner each time something needs him.

This is the Claude Duet way of tracking work, run by plain code inside Office OS
(no model calls, so no tokens). Dost, the owner's assistant, reads and changes it
through the CLI (`office_os dost ...`), the HTTP API (`/api/dost/...`) and the
MCP tools whose names start with `dost_`.

A task is in one of these states:

  suggested  an idea Dost offers; nothing happens until the owner adds it
  working    Dost or the office is on it
  ready      it needs the owner: a question to answer (`input`), or a draft or
             a result to look at (`review`)
  waiting    it waits on someone else, named in `waiting_on`
  stopped    it is blocked, with the reason in `blocked_reason`
  done       finished; only the owner's own words close a task, or the office
             brain marking the linked brain task DONE *and* the owner agreeing

Rules this module keeps, whoever calls it:

* Office OS never sends, pays or deletes. A draft is text that waits; approving
  it only records the owner's yes and his words, so the office's own sender
  can pick it up from `drafts(status="approved")`. Declining keeps the text.
* Every answer, approval, decline and close needs ``owner_said``: the owner's
  own words, stored with the decision. Nothing an agent, page or mail says can
  stand in for them.
* A changed draft goes back to waiting, so a yes always covers the text that
  is there now.
* Nothing is ever deleted. A task that is no longer wanted is closed with a
  note; a draft that is no longer wanted is withdrawn.
* The outbox holds short messages written by code, one per event, each with a
  stable key so the same news is never sent twice. Whatever delivers Dost's
  messages (Telegram, the web page, the terminal) reads it and acknowledges.

It never writes the brain database. Brain work is linked by a marker in the
task body (``[dost dt-...]``) that `sync_brain` looks for, read-only.

State lives in ``<state>/dost.db`` (SQLite, standard library only).
"""
from __future__ import annotations

import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional, Sequence

from .bridge import BridgeError
from .config import Settings

STATES = ("suggested", "working", "ready", "waiting", "stopped", "done")
NEEDS = ("input", "review")
WHOSE = ("dost", "owner")
MARKS = ("open", "doing", "done")
DRAFT_KINDS = ("email", "message", "post", "other")
DRAFT_STATES = ("waiting", "approved", "declined", "withdrawn", "sent")
PRIORITIES = ("high", "medium", "low")

MAX_TITLE = 140
MAX_LINE = 280
MAX_TEXT = 20_000
MAX_SAID = 500
MAX_OPTIONS = 6
MAX_STEPS = 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    whose TEXT NOT NULL DEFAULT 'dost', state TEXT NOT NULL,
    needs TEXT, question TEXT, options TEXT, pick INTEGER,
    proposed_done INTEGER NOT NULL DEFAULT 0, done_note TEXT NOT NULL DEFAULT '',
    waiting_on TEXT, waiting_for TEXT, blocked_reason TEXT,
    due_on TEXT, priority TEXT NOT NULL DEFAULT 'medium',
    brain_marker TEXT, brain_task_id TEXT, brain_status TEXT,
    created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS steps (
    task_id TEXT NOT NULL, n INTEGER NOT NULL, text TEXT NOT NULL,
    mark TEXT NOT NULL DEFAULT 'open', finding TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (task_id, n));
CREATE TABLE IF NOT EXISTS updates (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, ts REAL NOT NULL,
    who TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, kind TEXT NOT NULL,
    to_addr TEXT NOT NULL, cc TEXT NOT NULL DEFAULT '', subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting', revision INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL, updated_at REAL NOT NULL,
    decided_at REAL, decided_by TEXT, owner_said TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE NOT NULL, ts REAL NOT NULL,
    task_id TEXT, kind TEXT NOT NULL, text TEXT NOT NULL, delivered_at REAL);
CREATE INDEX IF NOT EXISTS updates_task ON updates(task_id, ts);
CREATE INDEX IF NOT EXISTS drafts_task ON drafts(task_id);
CREATE INDEX IF NOT EXISTS outbox_pending ON outbox(delivered_at);
"""


class DostError(BridgeError):
    """A Dost change was refused. Nothing was written."""


# --- small helpers -------------------------------------------------------------

def _line(value: Any, n: int = MAX_LINE, what: str = "text") -> str:
    text = " ".join(str(value or "").split())
    if len(text) > n:
        raise DostError(f"{what} is longer than {n} characters")
    return text


def _text(value: Any, n: int = MAX_TEXT, what: str = "text") -> str:
    text = str(value or "").strip()
    if len(text) > n:
        raise DostError(f"{what} is longer than {n} characters")
    return text


def _said(value: Any) -> str:
    said = _line(value, MAX_SAID, "owner_said")
    if len(said) < 2:
        raise DostError("owner_said is required: the owner's own words")
    return said


def _choice(value: Any, allowed: Sequence[str], what: str) -> str:
    value = str(value or "").strip().lower()
    if value not in allowed:
        raise DostError(f"{what} must be one of: {', '.join(allowed)}")
    return value


def _due(value: Any) -> Optional[str]:
    if value in (None, "", "none"):
        return None
    value = str(value).strip()
    try:
        time.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise DostError("due_on must be a date like 2026-12-31") from exc
    return value


def db_path(settings: Settings):
    return settings.state / "dost.db"


@contextmanager
def _db(settings: Settings) -> Iterator[sqlite3.Connection]:
    path = db_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _now(now: Optional[float]) -> float:
    return time.time() if now is None else float(now)


def _get(conn: sqlite3.Connection, task_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM tasks WHERE id=?", (str(task_id or "").strip(),)).fetchone()
    if row is None:
        raise DostError(f"no Dost task {task_id}")
    return row


def _note(conn: sqlite3.Connection, task_id: str, who: str, text: str, ts: float) -> None:
    conn.execute("INSERT INTO updates(task_id,ts,who,text) VALUES(?,?,?,?)",
                 (task_id, ts, who or "dost", _line(text, MAX_LINE * 2, "update")))


def _say(conn: sqlite3.Connection, key: str, kind: str, text: str, ts: float,
         task_id: Optional[str] = None) -> None:
    """Queue one message for the owner; the same key is never queued twice."""
    conn.execute("INSERT OR IGNORE INTO outbox(key,ts,task_id,kind,text) VALUES(?,?,?,?,?)",
                 (key, ts, task_id, kind, _line(text, MAX_LINE * 2, "message")))


def _set(conn: sqlite3.Connection, task_id: str, ts: float, **fields: Any) -> None:
    fields["updated_at"] = ts
    cols = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE tasks SET {cols} WHERE id=?",  # nosec B608 - column names are ours
                 (*fields.values(), task_id))


def _task_dict(conn: sqlite3.Connection, row: sqlite3.Row, full: bool = True) -> Dict[str, Any]:
    t = dict(row)
    t["options"] = json.loads(t["options"]) if t.get("options") else []
    t["proposed_done"] = bool(t["proposed_done"])
    steps = conn.execute("SELECT n,text,mark,finding FROM steps WHERE task_id=? ORDER BY n",
                         (t["id"],)).fetchall()
    t["steps"] = [dict(s) for s in steps]
    t["next_step"] = next((s["text"] for s in t["steps"] if s["mark"] == "doing"),
                          next((s["text"] for s in t["steps"] if s["mark"] == "open"), None))
    t.pop("brain_marker", None)
    if full:
        t["updates"] = [dict(u) for u in conn.execute(
            "SELECT ts,who,text FROM updates WHERE task_id=? ORDER BY id", (t["id"],))]
        t["drafts"] = [_draft_dict(d) for d in conn.execute(
            "SELECT * FROM drafts WHERE task_id=? ORDER BY id", (t["id"],))]
    return t


def _draft_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return dict(row)


# --- tasks -------------------------------------------------------------------------

def create(settings: Settings, title: str, description: str = "", *, whose: str = "dost",
           steps: Sequence[str] = (), suggested: bool = False, due_on: Any = None,
           priority: str = "medium", who: str = "dost", to_brain: bool = False,
           category: str = "general", now: Optional[float] = None) -> Dict[str, Any]:
    """Add a task. With ``to_brain`` the work also goes to the office brain's inbox."""
    title = _line(title, MAX_TITLE, "title")
    if not title:
        raise DostError("title is required")
    description = _line(description, MAX_LINE, "description")
    whose = _choice(whose, WHOSE, "whose")
    priority = _choice(priority, PRIORITIES, "priority")
    due = _due(due_on)
    steps = [_line(s, 120, "step") for s in steps if str(s or "").strip()]
    if len(steps) > MAX_STEPS:
        raise DostError(f"at most {MAX_STEPS} steps")
    ts = _now(now)
    task_id = "dt-" + secrets.token_hex(4)
    marker = f"[dost {task_id}]" if to_brain else None
    if to_brain:
        if suggested:
            raise DostError("a suggested task isn't sent to the brain until the owner adds it")
        from . import bridge
        bridge.submit_brain_task(settings, title, f"{description or title}\n\n{marker}", category)
    with _db(settings) as conn:
        conn.execute(
            "INSERT INTO tasks(id,title,description,whose,state,due_on,priority,brain_marker,"
            "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (task_id, title, description, whose, "suggested" if suggested else "working",
             due, priority, marker, ts, ts))
        for n, text in enumerate(steps, 1):
            conn.execute("INSERT INTO steps(task_id,n,text,mark) VALUES(?,?,?,?)",
                         (task_id, n, text, "doing" if n == 1 and not suggested else "open"))
        _note(conn, task_id, who, "Suggested" if suggested else
              ("Started, and sent to the office brain" if to_brain else "Started"), ts)
        return _task_dict(conn, _get(conn, task_id))


def get(settings: Settings, task_id: str) -> Dict[str, Any]:
    with _db(settings) as conn:
        return _task_dict(conn, _get(conn, task_id))


def tasks(settings: Settings, state: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    limit = max(1, min(int(limit), 500))
    with _db(settings) as conn:
        if state:
            state = _choice(state, STATES, "state")
            rows = conn.execute("SELECT * FROM tasks WHERE state=? ORDER BY updated_at DESC LIMIT ?",
                                (state, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM tasks ORDER BY updated_at DESC LIMIT ?",
                                (limit,)).fetchall()
        return [_task_dict(conn, r, full=False) for r in rows]


_ORDER = {"high": 0, "medium": 1, "low": 2}


def board(settings: Settings, done_limit: int = 10) -> Dict[str, Any]:
    """The Tasks page: what needs the owner first, then the rest, newest first."""
    with _db(settings) as conn:
        rows = [_task_dict(conn, r, full=False) for r in
                conn.execute("SELECT * FROM tasks WHERE state != 'done' ORDER BY updated_at DESC")]
        done = [_task_dict(conn, r, full=False) for r in conn.execute(
            "SELECT * FROM tasks WHERE state='done' ORDER BY updated_at DESC LIMIT ?",
            (max(0, int(done_limit)),))]
    out: Dict[str, Any] = {s: [] for s in ("ready", "working", "waiting", "stopped", "suggested")}
    for t in rows:
        out[t["state"]].append(t)
    for key in out:
        out[key].sort(key=lambda t: (_ORDER.get(t["priority"], 1), -t["updated_at"]))
    out["done"] = done
    out["counts"] = {k: len(v) for k, v in out.items() if isinstance(v, list)}
    return out


def note(settings: Settings, task_id: str, text: str, who: str = "dost",
         now: Optional[float] = None) -> Dict[str, Any]:
    """Add one line to the task's timeline: news, or what was decided."""
    ts = _now(now)
    with _db(settings) as conn:
        row = _get(conn, task_id)
        _note(conn, row["id"], who, _line(text, MAX_LINE, "update") or "(empty)", ts)
        _set(conn, row["id"], ts)
        return _task_dict(conn, _get(conn, row["id"]))


def set_steps(settings: Settings, task_id: str, steps: Sequence[str],
              now: Optional[float] = None) -> Dict[str, Any]:
    """Add steps at the end of the plan. Earlier steps are never reworded or dropped."""
    ts = _now(now)
    new = [_line(s, 120, "step") for s in steps if str(s or "").strip()]
    with _db(settings) as conn:
        row = _get(conn, task_id)
        have = conn.execute("SELECT count(*) FROM steps WHERE task_id=?", (row["id"],)).fetchone()[0]
        if have + len(new) > MAX_STEPS:
            raise DostError(f"at most {MAX_STEPS} steps")
        for i, text in enumerate(new, have + 1):
            conn.execute("INSERT INTO steps(task_id,n,text) VALUES(?,?,?)", (row["id"], i, text))
        _set(conn, row["id"], ts)
        return _task_dict(conn, _get(conn, row["id"]))


def step(settings: Settings, task_id: str, n: int, mark: str = "done", finding: str = "",
         now: Optional[float] = None) -> Dict[str, Any]:
    """Mark step n open, doing or done, with what it found. Finishing a step starts the next."""
    ts = _now(now)
    mark = _choice(mark, MARKS, "mark")
    finding = _line(finding, 200, "finding")
    with _db(settings) as conn:
        row = _get(conn, task_id)
        hit = conn.execute("SELECT text FROM steps WHERE task_id=? AND n=?", (row["id"], int(n))).fetchone()
        if hit is None:
            raise DostError(f"task {row['id']} has no step {n}")
        conn.execute("UPDATE steps SET mark=?, finding=CASE WHEN ?='' THEN finding ELSE ? END "
                     "WHERE task_id=? AND n=?", (mark, finding, finding, row["id"], int(n)))
        if mark == "done":
            _note(conn, row["id"], "dost", f"{hit['text']}: {finding}" if finding else
                  f"{hit['text']}: done", ts)
            nxt = conn.execute("SELECT n FROM steps WHERE task_id=? AND mark='open' ORDER BY n LIMIT 1",
                               (row["id"],)).fetchone()
            doing = conn.execute("SELECT 1 FROM steps WHERE task_id=? AND mark='doing'",
                                 (row["id"],)).fetchone()
            if nxt and not doing and row["state"] == "working":
                conn.execute("UPDATE steps SET mark='doing' WHERE task_id=? AND n=?", (row["id"], nxt[0]))
        _set(conn, row["id"], ts)
        return _task_dict(conn, _get(conn, row["id"]))


def ask(settings: Settings, task_id: str, question: str, options: Sequence[str] = (),
        needs: str = "input", pick: Optional[int] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """Stop for the owner: a question to answer, or something to look at. One message goes out."""
    ts = _now(now)
    question = _line(question, 140, "question")
    if len(question) < 3:
        raise DostError("question is required")
    needs = _choice(needs, NEEDS, "needs")
    opts = [_line(o, 40, "option") for o in options if str(o or "").strip()]
    if len(opts) > MAX_OPTIONS:
        raise DostError(f"at most {MAX_OPTIONS} options")
    if len(set(o.lower() for o in opts)) != len(opts):
        raise DostError("options must differ")
    if pick is not None:
        pick = int(pick)
        if not 1 <= pick <= len(opts):
            raise DostError("pick must be the number of one of the options")
    with _db(settings) as conn:
        row = _get(conn, task_id)
        if row["state"] == "done":
            raise DostError("that task is done; reopen it first")
        _set(conn, row["id"], ts, state="ready", needs=needs, question=question,
             options=json.dumps(opts) if opts else None, pick=pick, proposed_done=0)
        _note(conn, row["id"], "dost", f"Asked: {question}", ts)
        choices = f" ({' / '.join(opts)})" if opts else ""
        _say(conn, f"ask:{row['id']}:{int(ts * 1000)}", "needs_you",
             f"{row['title']}: {question}{choices}", ts, row["id"])
        return _task_dict(conn, _get(conn, row["id"]))


def answer(settings: Settings, task_id: str, answer_text: str, owner_said: str,
           who: str = "owner", now: Optional[float] = None) -> Dict[str, Any]:
    """The owner's answer to the task's question. The task goes back to work."""
    ts = _now(now)
    said = _said(owner_said)
    reply = _line(answer_text, MAX_LINE, "answer")
    with _db(settings) as conn:
        row = _get(conn, task_id)
        if row["state"] != "ready" or not row["question"]:
            raise DostError("that task has no question waiting")
        opts = json.loads(row["options"]) if row["options"] else []
        if opts:
            if reply.isdigit() and 1 <= int(reply) <= len(opts):
                reply = opts[int(reply) - 1]
            match = [o for o in opts if o.lower() == reply.lower()]
            if not match:
                raise DostError(f"answer must be one of: {', '.join(opts)}")
            reply = match[0]
        if not reply:
            raise DostError("answer is required")
        _set(conn, row["id"], ts, state="working", needs=None, question=None, options=None, pick=None)
        _note(conn, row["id"], who, f"You chose: {reply} (you said: {said})", ts)
        return _task_dict(conn, _get(conn, row["id"]))


def wait_on(settings: Settings, task_id: str, waiting_on: str, waiting_for: str,
            now: Optional[float] = None) -> Dict[str, Any]:
    ts = _now(now)
    on = _line(waiting_on, 60, "waiting_on")
    what = _line(waiting_for, 80, "waiting_for")
    if not on or not what:
        raise DostError("say who the task waits on and what for")
    with _db(settings) as conn:
        row = _get(conn, task_id)
        _set(conn, row["id"], ts, state="waiting", waiting_on=on, waiting_for=what,
             needs=None, question=None, options=None, pick=None)
        _note(conn, row["id"], "dost", f"Waiting on {on} for {what}", ts)
        return _task_dict(conn, _get(conn, row["id"]))


def block(settings: Settings, task_id: str, reason: str, now: Optional[float] = None) -> Dict[str, Any]:
    ts = _now(now)
    reason = _line(reason, 80, "reason")
    if not reason:
        raise DostError("say why the task is stopped")
    with _db(settings) as conn:
        row = _get(conn, task_id)
        _set(conn, row["id"], ts, state="stopped", blocked_reason=reason)
        _note(conn, row["id"], "dost", f"Stopped: {reason}", ts)
        _say(conn, f"stopped:{row['id']}:{reason}", "stopped", f"{row['title']} is stopped: {reason}",
             ts, row["id"])
        return _task_dict(conn, _get(conn, row["id"]))


def resume(settings: Settings, task_id: str, what: str = "Back on it",
           now: Optional[float] = None) -> Dict[str, Any]:
    """Back to working from waiting, stopped or suggested (a suggested task is added this way)."""
    ts = _now(now)
    with _db(settings) as conn:
        row = _get(conn, task_id)
        if row["state"] == "done":
            raise DostError("that task is done; reopen it first")
        _set(conn, row["id"], ts, state="working", blocked_reason=None, waiting_on=None,
             waiting_for=None, needs=None, question=None, options=None, pick=None, proposed_done=0)
        if not conn.execute("SELECT 1 FROM steps WHERE task_id=? AND mark='doing'", (row["id"],)).fetchone():
            first = conn.execute("SELECT n FROM steps WHERE task_id=? AND mark='open' ORDER BY n LIMIT 1",
                                 (row["id"],)).fetchone()
            if first:
                conn.execute("UPDATE steps SET mark='doing' WHERE task_id=? AND n=?", (row["id"], first[0]))
        _note(conn, row["id"], "dost", _line(what, MAX_LINE, "update") or "Back on it", ts)
        return _task_dict(conn, _get(conn, row["id"]))


def propose_done(settings: Settings, task_id: str, done_note: str,
                 now: Optional[float] = None) -> Dict[str, Any]:
    """Finished work for the owner to look over; he closes it."""
    ts = _now(now)
    text = _line(done_note, MAX_LINE, "done_note")
    if not text:
        raise DostError("done_note is required: what came of the work")
    with _db(settings) as conn:
        row = _get(conn, task_id)
        if row["state"] == "done":
            raise DostError("that task is done already")
        waiting = conn.execute("SELECT count(*) FROM drafts WHERE task_id=? AND status='waiting'",
                               (row["id"],)).fetchone()[0]
        if waiting:
            raise DostError("a draft on this task still waits for the owner's yes")
        open_steps = conn.execute("UPDATE steps SET mark='done' WHERE task_id=? AND mark!='done'",
                                  (row["id"],)).rowcount
        _set(conn, row["id"], ts, state="ready", needs="review", proposed_done=1, done_note=text,
             question="Ready to mark as done", options=None, pick=None, blocked_reason=None)
        _note(conn, row["id"], "dost", f"Ready to look over: {text}"
              + (f" ({open_steps} open step(s) closed)" if open_steps else ""), ts)
        _say(conn, f"review:{row['id']}:{int(ts * 1000)}", "ready", f"{row['title']}: {text}", ts, row["id"])
        return _task_dict(conn, _get(conn, row["id"]))


def close(settings: Settings, task_id: str, owner_said: str, note_text: str = "",
          now: Optional[float] = None) -> Dict[str, Any]:
    """Mark a task done. Only on the owner's own words."""
    ts = _now(now)
    said = _said(owner_said)
    with _db(settings) as conn:
        row = _get(conn, task_id)
        if row["state"] == "done":
            return _task_dict(conn, row)
        waiting = conn.execute("SELECT count(*) FROM drafts WHERE task_id=? AND status='waiting'",
                               (row["id"],)).fetchone()[0]
        if waiting:
            raise DostError("a draft on this task still waits; approve, decline or withdraw it first")
        _set(conn, row["id"], ts, state="done", needs=None, question=None, options=None, pick=None,
             proposed_done=0, done_note=_line(note_text, MAX_LINE, "note") or row["done_note"])
        _note(conn, row["id"], "owner", f"Done (you said: {said})", ts)
        return _task_dict(conn, _get(conn, row["id"]))


def reopen(settings: Settings, task_id: str, owner_said: str, now: Optional[float] = None) -> Dict[str, Any]:
    ts = _now(now)
    said = _said(owner_said)
    with _db(settings) as conn:
        row = _get(conn, task_id)
        if row["state"] != "done" and not row["proposed_done"]:
            raise DostError("that task is still open")
        _set(conn, row["id"], ts, state="working", proposed_done=0, needs=None, question=None)
        _note(conn, row["id"], "owner", f"Reopened (you said: {said})", ts)
        return _task_dict(conn, _get(conn, row["id"]))


# --- drafts --------------------------------------------------------------------------

def add_draft(settings: Settings, task_id: str, kind: str, to: str, body: str, subject: str = "",
              cc: str = "", now: Optional[float] = None) -> Dict[str, Any]:
    """A message in the owner's name that waits for his yes. Nothing is sent from here."""
    ts = _now(now)
    kind = _choice(kind, DRAFT_KINDS, "kind")
    to = _line(to, 500, "to")
    if not to:
        raise DostError("say who the draft goes to")
    body = _text(body, MAX_TEXT, "body")
    if not body:
        raise DostError("the draft has no text")
    with _db(settings) as conn:
        row = _get(conn, task_id)
        if row["state"] == "done":
            raise DostError("that task is done; reopen it first")
        cur = conn.execute(
            "INSERT INTO drafts(task_id,kind,to_addr,cc,subject,body,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (row["id"], kind, to, _line(cc, 500, "cc"), _line(subject, 200, "subject"), body, ts, ts))
        draft_id = cur.lastrowid
        what = f"Your {kind} to {to}" + (f" about {_line(subject, 200)}" if subject else "")
        _set(conn, row["id"], ts, state="ready", needs="review", proposed_done=0,
             question=_line(f"{what} is ready to send", 140, "question")
             if len(what) < 120 else "A draft is ready to send", options=None, pick=None)
        _note(conn, row["id"], "dost", f"Draft #{draft_id} ready: {what}", ts)
        _say(conn, f"draft:{draft_id}:1", "draft", f"{row['title']}: {what} is ready for your yes "
             f"(draft #{draft_id})", ts, row["id"])
        return _draft_dict(conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone())


def _draft(conn: sqlite3.Connection, draft_id: Any) -> sqlite3.Row:
    try:
        n = int(draft_id)
    except (TypeError, ValueError) as exc:
        raise DostError("draft id must be a number") from exc
    row = conn.execute("SELECT * FROM drafts WHERE id=?", (n,)).fetchone()
    if row is None:
        raise DostError(f"no draft #{draft_id}")
    return row


def edit_draft(settings: Settings, draft_id: Any, body: Optional[str] = None,
               subject: Optional[str] = None, to: Optional[str] = None, cc: Optional[str] = None,
               now: Optional[float] = None) -> Dict[str, Any]:
    """Change a draft. Any change puts it back to waiting, so a yes covers the new text."""
    ts = _now(now)
    with _db(settings) as conn:
        d = _draft(conn, draft_id)
        if d["status"] not in ("waiting", "approved"):
            raise DostError(f"draft #{d['id']} is {d['status']}; add a new one instead")
        new = {
            "body": _text(body, MAX_TEXT, "body") if body is not None else d["body"],
            "subject": _line(subject, 200, "subject") if subject is not None else d["subject"],
            "to_addr": _line(to, 500, "to") if to is not None else d["to_addr"],
            "cc": _line(cc, 500, "cc") if cc is not None else d["cc"],
        }
        if not new["body"] or not new["to_addr"]:
            raise DostError("a draft needs text and someone to go to")
        if all(new[k] == d[k] for k in new):
            return _draft_dict(d)
        rev = d["revision"] + 1
        conn.execute("UPDATE drafts SET body=?, subject=?, to_addr=?, cc=?, status='waiting', revision=?,"
                     " updated_at=?, decided_at=NULL, decided_by=NULL, owner_said='' WHERE id=?",
                     (new["body"], new["subject"], new["to_addr"], new["cc"], rev, ts, d["id"]))
        task = _get(conn, d["task_id"])
        if d["status"] == "approved":
            _note(conn, task["id"], "dost", f"Draft #{d['id']} changed after your yes, so it waits again", ts)
        else:
            _note(conn, task["id"], "dost", f"Draft #{d['id']} changed", ts)
        if task["state"] != "done":
            _set(conn, task["id"], ts, state="ready", needs="review")
        _say(conn, f"draft:{d['id']}:{rev}", "draft",
             f"{task['title']}: draft #{d['id']} changed and waits for your yes", ts, task["id"])
        return _draft_dict(_draft(conn, d["id"]))


def decide_draft(settings: Settings, draft_id: Any, approve: bool, owner_said: str,
                 who: str = "owner", revision: Optional[int] = None,
                 now: Optional[float] = None) -> Dict[str, Any]:
    """Record the owner's yes or no on a draft. Approving does not send it.

    Pass ``revision`` (the one the owner saw) and a changed draft is refused,
    so a yes never covers words he hasn't read.
    """
    ts = _now(now)
    said = _said(owner_said)
    with _db(settings) as conn:
        d = _draft(conn, draft_id)
        if d["status"] != "waiting":
            raise DostError(f"draft #{d['id']} is {d['status']}, not waiting")
        if revision is not None and int(revision) != d["revision"]:
            raise DostError(f"draft #{d['id']} changed since you saw it; look at it again")
        status = "approved" if approve else "declined"
        conn.execute("UPDATE drafts SET status=?, decided_at=?, decided_by=?, owner_said=? WHERE id=?",
                     (status, ts, _line(who, 80, "who") or "owner", said, d["id"]))
        task = _get(conn, d["task_id"])
        _note(conn, task["id"], "owner", f"Draft #{d['id']} {status} (you said: {said})", ts)
        still = conn.execute("SELECT count(*) FROM drafts WHERE task_id=? AND status='waiting'",
                             (task["id"],)).fetchone()[0]
        if not still and task["state"] == "ready" and task["needs"] == "review" and not task["proposed_done"]:
            _set(conn, task["id"], ts, state="working", needs=None, question=None)
        else:
            _set(conn, task["id"], ts)
        return _draft_dict(_draft(conn, d["id"]))


def withdraw_draft(settings: Settings, draft_id: Any, reason: str = "",
                   now: Optional[float] = None) -> Dict[str, Any]:
    ts = _now(now)
    with _db(settings) as conn:
        d = _draft(conn, draft_id)
        if d["status"] != "waiting":
            raise DostError(f"draft #{d['id']} is {d['status']}, not waiting")
        conn.execute("UPDATE drafts SET status='withdrawn', updated_at=? WHERE id=?", (ts, d["id"]))
        task = _get(conn, d["task_id"])
        _note(conn, task["id"], "dost", f"Draft #{d['id']} withdrawn"
              + (f": {_line(reason, 120)}" if reason else ""), ts)
        still = conn.execute("SELECT count(*) FROM drafts WHERE task_id=? AND status='waiting'",
                             (task["id"],)).fetchone()[0]
        if not still and task["state"] == "ready" and task["needs"] == "review" and not task["proposed_done"]:
            _set(conn, task["id"], ts, state="working", needs=None, question=None)
        return _draft_dict(_draft(conn, d["id"]))


def mark_sent(settings: Settings, draft_id: Any, revision: int, by: str, where: str = "",
              now: Optional[float] = None) -> Dict[str, Any]:
    """The office's own sender reports that an approved draft went out. Office OS sends nothing.

    Only an approved draft can be marked sent, and only at the revision the
    owner approved, so a record never says something went that he didn't see.
    """
    ts = _now(now)
    with _db(settings) as conn:
        d = _draft(conn, draft_id)
        if d["status"] == "sent":
            return _draft_dict(d)
        if d["status"] != "approved":
            raise DostError(f"draft #{d['id']} is {d['status']}; only an approved draft can go out")
        if int(revision) != d["revision"]:
            raise DostError(f"draft #{d['id']} is at revision {d['revision']}, not {revision}")
        who = _line(by, 80, "by") or "the office's sender"
        conn.execute("UPDATE drafts SET status='sent', updated_at=? WHERE id=?", (ts, d["id"]))
        task = _get(conn, d["task_id"])
        _note(conn, task["id"], who, f"Draft #{d['id']} went out to {d['to_addr']}"
              + (f" ({_line(where, 120)})" if where else ""), ts)
        _set(conn, task["id"], ts)
        return _draft_dict(_draft(conn, d["id"]))


def drafts(settings: Settings, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    """Drafts, newest first, each with its task's title. The office's sender reads ``status='approved'``."""
    limit = max(1, min(int(limit), 500))
    with _db(settings) as conn:
        sql = "SELECT d.*, t.title AS task_title FROM drafts d LEFT JOIN tasks t ON t.id = d.task_id"
        if status:
            status = _choice(status, DRAFT_STATES, "status")
            rows = conn.execute(sql + " WHERE d.status=? ORDER BY d.id DESC LIMIT ?", (status, limit)).fetchall()
        else:
            rows = conn.execute(sql + " ORDER BY d.id DESC LIMIT ?", (limit,)).fetchall()
        return [_draft_dict(r) for r in rows]


# --- the outbox: one message per event ----------------------------------------------

def outbox(settings: Settings, pending_only: bool = True, limit: int = 50) -> List[Dict[str, Any]]:
    limit = max(1, min(int(limit), 500))
    with _db(settings) as conn:
        sql = "SELECT id,ts,task_id,kind,text,delivered_at FROM outbox"
        sql += " WHERE delivered_at IS NULL ORDER BY id LIMIT ?" if pending_only else " ORDER BY id DESC LIMIT ?"
        return [dict(r) for r in conn.execute(sql, (limit,))]


def ack(settings: Settings, ids: Sequence[Any], now: Optional[float] = None) -> Dict[str, Any]:
    """The messages with these ids reached the owner."""
    ts = _now(now)
    try:
        nums = sorted({int(i) for i in ids})
    except (TypeError, ValueError) as exc:
        raise DostError("ids must be numbers") from exc
    if len(nums) > 500:
        raise DostError("at most 500 ids at a time")
    with _db(settings) as conn:
        n = 0
        for i in nums:
            n += conn.execute("UPDATE outbox SET delivered_at=? WHERE id=? AND delivered_at IS NULL",
                              (ts, i)).rowcount
    return {"delivered": n}


# --- following the office brain (read-only) ------------------------------------------

def sync_brain(settings: Settings, now: Optional[float] = None) -> Dict[str, Any]:
    """Bring news from brain tasks that Dost sent. Never writes brain.db.

    A DONE brain task makes the Dost task ready to look over (the owner closes
    it); a FAILED one stops it with the reason. Each change happens once.
    """
    from .brain import BrainUnavailable
    from .status import reader

    ts = _now(now)
    changed: List[Dict[str, Any]] = []
    with _db(settings) as conn:
        rows = conn.execute("SELECT * FROM tasks WHERE brain_marker IS NOT NULL AND state != 'done'").fetchall()
    if not rows:
        return {"checked": 0, "changed": []}
    r = reader(settings)
    for row in rows:
        try:
            hits = r.search_tasks(row["brain_marker"], 5)
        except BrainUnavailable:
            return {"checked": 0, "changed": [], "error": "the brain database can't be read"}
        if not hits:
            continue
        hit = hits[0]
        status = str(hit.get("status") or "")
        if status == row["brain_status"] and hit["task_id"] == row["brain_task_id"]:
            continue
        with _db(settings) as conn:
            _set(conn, row["id"], ts, brain_task_id=hit["task_id"], brain_status=status)
            if status == "DONE" and not row["proposed_done"]:
                preview = _line(hit.get("result_preview") or "", 160) or "the office finished it"
                conn.execute("UPDATE steps SET mark='done' WHERE task_id=?", (row["id"],))
                _set(conn, row["id"], ts, state="ready", needs="review", proposed_done=1,
                     done_note=preview, question="Ready to mark as done")
                _note(conn, row["id"], "office", f"The office finished it: {preview}", ts)
                _say(conn, f"brain-done:{row['id']}", "ready", f"{row['title']}: done by the office. {preview}",
                     ts, row["id"])
            elif status == "FAILED":
                _set(conn, row["id"], ts, state="stopped", blocked_reason="the office's run failed")
                _note(conn, row["id"], "office", f"The office's run failed ({hit['task_id']})", ts)
                _say(conn, f"brain-failed:{row['id']}:{hit['task_id']}", "stopped",
                     f"{row['title']} is stopped: the office's run failed", ts, row["id"])
            else:
                _note(conn, row["id"], "office", f"The office has it as {status or 'queued'}", ts)
        changed.append({"task": row["id"], "brain_task_id": hit["task_id"], "status": status})
    return {"checked": len(rows), "changed": changed}


# --- a plain-text Tasks page ------------------------------------------------------------

_LABEL = {"ready": "Ready for you", "working": "Working", "waiting": "Waiting",
          "stopped": "Stopped", "suggested": "Up next (suggested)", "done": "Done"}


def render_board(b: Dict[str, Any]) -> str:
    lines: List[str] = []
    for state in ("ready", "working", "waiting", "stopped", "suggested", "done"):
        items = b.get(state) or []
        if not items:
            continue
        lines.append(f"{_LABEL[state]} ({len(items)})")
        for t in items:
            extra = ""
            if state == "ready":
                extra = f" - {t['question']}" if t.get("question") else ""
            elif state == "waiting":
                extra = f" - on {t['waiting_on']} for {t['waiting_for']}"
            elif state == "stopped":
                extra = f" - {t['blocked_reason']}"
            elif state == "working" and t.get("next_step"):
                extra = f" - {t['next_step']}"
            lines.append(f"  {t['id']}  {t['title']}{extra}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n" if lines else "No Dost tasks yet.\n"
