"""Dost hands longer work to Office's free crew, and follows it on the task.

Like a chief of staff who passes a job to a colleague and keeps the card up to date: Dost
queues a crew job for one of its tasks, the task waits on "Office's crew", and each tick
reads the job back. Finished work puts the task in front of the owner to look over; a
failed job stops the task with the reason.

Two kinds of job, the ones the crew runs today:
  build   a worker writes 1 to 6 files under office_os/, tests/ or docs/, runs every test
          and opens a draft PR at most
  plan    a short build plan (the crew's "upgrade" job)

The crew itself (office_os.agency, from the crew PRs) does the work with the free NIM
models. Queueing never merges, deploys, sends, pays or deletes anything. Where the crew
isn't installed, handing off says so and changes nothing.
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any, Dict, Iterator, List, Optional, Sequence

from . import dost
from .config import Settings
from .dost import DostError

KINDS = {"build": "build", "plan": "upgrade"}
WAITING_ON = "Office's crew"
MAX_OPEN = 20

SCHEMA = """
CREATE TABLE IF NOT EXISTS crew_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, job_id INTEGER NOT NULL,
    kind TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
    result TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS crew_links_task ON crew_links(task_id);
"""


class _Crew:
    """The real crew, through its own connector code (office_os.agency.crew_tools)."""

    who = SimpleNamespace(name="dost")

    def __init__(self) -> None:
        try:
            from .agency import crew_tools  # noqa: F401
        except ImportError:
            raise DostError("Office's crew isn't installed here yet: it comes with the crew PRs") from None
        self.tools = crew_tools

    def queue(self, settings: Settings, kind: str, title: str, goal: str, write: Sequence[str]) -> Dict[str, Any]:
        args = {"kind": kind, "title": title, "goal": goal}
        if kind == "build":
            args["write"] = list(write)
        try:
            return self.tools.queue(settings, args, self.who)
        except ValueError as exc:
            raise DostError(str(exc)) from None

    def get(self, settings: Settings, job_id: int) -> Optional[Dict[str, Any]]:
        try:
            return self.tools.job(settings, {"id": int(job_id)}, self.who)
        except KeyError:
            return None


@contextmanager
def _db(settings: Settings) -> Iterator[sqlite3.Connection]:
    with dost._db(settings) as conn:
        conn.executescript(SCHEMA)
        yield conn


def hand(settings: Settings, task_id: str, kind: str, goal: str, write: Sequence[str] = (),
         title: str = "", crew: Any = None, now: Optional[float] = None) -> Dict[str, Any]:
    """Queue a crew job for a task. The task waits on Office's crew until the job is back."""
    now = time.time() if now is None else float(now)
    kind = dost._choice(kind, tuple(KINDS), "kind")
    goal = dost._text(goal, 4000, "goal").strip()
    if len(goal) < 20:
        raise DostError("say in a sentence or two what the crew should do")
    write = [str(p).strip() for p in write if str(p or "").strip()]
    if kind == "build" and not 1 <= len(write) <= 6:
        raise DostError("a build job names 1 to 6 files to write")
    with _db(settings) as conn:
        task = dost._get(conn, task_id)
        if task["state"] == "done":
            raise DostError("that task is done; reopen it first")
        if conn.execute("SELECT count(*) FROM crew_links WHERE status IN ('queued','running')").fetchone()[0] \
                >= MAX_OPEN:
            raise DostError(f"{MAX_OPEN} crew jobs are already open; let some finish first")
    name = dost._line(title or task["title"], 120, "title")
    out = (crew or _Crew()).queue(settings, KINDS[kind], name, goal, write)
    if not out.get("queued"):
        raise DostError("the crew already has the same job")
    job_id = int(out["id"])
    with _db(settings) as conn:
        conn.execute("INSERT INTO crew_links(task_id,job_id,kind,title,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                     (task["id"], job_id, kind, name, now, now))
        dost._set(conn, task["id"], now, state="waiting", waiting_on=WAITING_ON,
                  waiting_for=dost._line(f"crew job #{job_id} ({'draft PR' if kind == 'build' else 'plan'})", 80),
                  needs=None, question=None, options=None, pick=None)
        dost._note(conn, task["id"], "dost", f"Handed to Office's crew as job #{job_id}: {name}", now)
        return dict(conn.execute("SELECT * FROM crew_links WHERE job_id=? AND task_id=?",
                                 (job_id, task["id"])).fetchone())


def links(settings: Settings, task_id: Optional[str] = None, open_only: bool = False) -> List[Dict[str, Any]]:
    with _db(settings) as conn:
        sql, args = "SELECT * FROM crew_links WHERE 1=1", []
        if task_id:
            sql, args = sql + " AND task_id=?", [task_id]
        if open_only:
            sql += " AND status IN ('queued','running')"
        return [dict(r) for r in conn.execute(sql + " ORDER BY id DESC LIMIT 200", args)]


def _result(job: Dict[str, Any]) -> str:
    if job.get("draft_pr"):
        return f"draft PR #{job['draft_pr']}"
    text = " ".join(str(job.get("output") or "").split())
    return dost._line(text, 200) if text else "no output"


def follow(settings: Settings, crew: Any = None, now: Optional[float] = None) -> Dict[str, Any]:
    """Read each open crew job back. Finished work goes to the owner to look over; failures stop the task."""
    now = time.time() if now is None else float(now)
    open_links = links(settings, open_only=True)
    if not open_links:
        return {"checked": 0, "done": 0, "failed": 0}
    c = crew or _Crew()
    done = failed = 0
    for link in reversed(open_links):
        job = c.get(settings, link["job_id"])
        status = (job or {}).get("status") or "missing"
        if status == link["status"]:
            continue
        with _db(settings) as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id=?", (link["task_id"],)).fetchone()
            if status == "running":
                conn.execute("UPDATE crew_links SET status='running', updated_at=? WHERE id=?", (now, link["id"]))
                if task:
                    dost._note(conn, task["id"], "crew", f"Crew job #{link['job_id']} started", now)
                continue
            if status == "done":
                res, done = _result(job), done + 1
                conn.execute("UPDATE crew_links SET status='done', result=?, updated_at=? WHERE id=?",
                             (res, now, link["id"]))
            else:
                res = dost._line(str((job or {}).get("error") or "the crew lost the job"), 120)
                failed += 1
                conn.execute("UPDATE crew_links SET status='failed', result=?, updated_at=? WHERE id=?",
                             (res, now, link["id"]))
            if task:
                dost._note(conn, task["id"], "crew", f"Crew job #{link['job_id']} {'finished' if status == 'done' else 'failed'}: {res}", now)
            still = conn.execute("SELECT count(*) FROM crew_links WHERE task_id=? AND status IN ('queued','running')",
                                 (link["task_id"],)).fetchone()[0]
        if not task or still or task["state"] != "waiting" or task["waiting_on"] != WAITING_ON:
            continue
        if status == "done":
            dost.ask(settings, task["id"], dost._line(f"The crew finished {link['title']}: {res}. Look it over?", 140),
                     needs="review", now=now)
        else:
            dost.block(settings, task["id"], dost._line(f"crew job #{link['job_id']} failed: {res}", 80), now=now)
    return {"checked": len(open_links), "done": done, "failed": failed}
