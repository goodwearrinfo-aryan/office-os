from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from office_os import config  # noqa: E402

# Same tables the office brain (brain/db.py) and Duet (brain/duet_core.py) create.
BRAIN_SCHEMA = """
CREATE TABLE tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL, body TEXT NOT NULL, category TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'QUEUED', assigned_to TEXT,
    created_at REAL NOT NULL, updated_at REAL NOT NULL, result TEXT,
    division TEXT, lead TEXT, parent_id TEXT,
    priority INTEGER NOT NULL DEFAULT 5, attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,
    agent TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, agent TEXT NOT NULL,
    ts REAL NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL);
CREATE TABLE locks (name TEXT PRIMARY KEY, owner TEXT NOT NULL, taken_at REAL NOT NULL);
"""
DUET_SCHEMA = """
CREATE TABLE approvals (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
    summary TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', requested_by TEXT NOT NULL DEFAULT '',
    task_id TEXT, status TEXT NOT NULL DEFAULT 'PENDING', created_at REAL NOT NULL,
    decided_at REAL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE owner_prefs (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at REAL NOT NULL);
"""


def make_brain_db(path: Path, duet: bool = True, now: float | None = None) -> Path:
    now = time.time() if now is None else now
    conn = sqlite3.connect(path)
    conn.executescript(BRAIN_SCHEMA + (DUET_SCHEMA if duet else ""))
    tasks = [
        ("t-queued", "Audit screener", "QUEUED", None, now - 120),
        ("t-running", "Fix sweeper", "IN_PROGRESS", "fixer", now - 600),
        ("t-stuck", "Old planner job", "IN_PROGRESS", "planner", now - 9 * 3600),
        ("t-done", "Write report", "DONE", "librarian", now - 3600),
        ("t-failed", "Model down", "FAILED", "brain", now - 1800),
        ("t-failed-old", "Ancient failure", "FAILED", "brain", now - 3 * 86400),
    ]
    for tid, title, status, who, ts in tasks:
        conn.execute(
            "INSERT INTO tasks(task_id,title,body,category,status,assigned_to,created_at,updated_at,result)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (tid, title, title + " body", "general", status, who, ts, ts,
             "boom" if status == "FAILED" else None))
    for ts, agent, kind in ((now - 60, "brain", "tick"), (now - 300, "auditor", "audit"),
                            (now - 4000, "sweeper", "sweep")):
        conn.execute("INSERT INTO events(ts,agent,kind,payload) VALUES(?,?,?,?)",
                     (ts, agent, kind, json.dumps({"n": 1})))
    conn.execute("INSERT INTO locks(name,owner,taken_at) VALUES('compact','sweeper',?)", (now - 30,))
    if duet:
        conn.execute("INSERT INTO approvals(kind,summary,requested_by,created_at) VALUES"
                     "('order','Paper order on market X','trader',?)", (now - 100,))
        conn.execute("INSERT INTO approvals(kind,summary,requested_by,status,created_at) VALUES"
                     "('policy','Old one','fixer','DECLINED',?)", (now - 900,))
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def office(tmp_path):
    """A fake home with an office tree, a brain db, reports and a mini worker root."""
    home = tmp_path / "home"
    (home / "office" / "brain").mkdir(parents=True)
    (home / "office" / "reports").mkdir()
    (home / "ai-office" / "data").mkdir(parents=True)
    make_brain_db(home / "office" / "brain" / "brain.db")
    (home / "office" / "reports" / "brief-2026-12-15.md").write_text("# Brief 15\n")
    (home / "office" / "reports" / "brief-2026-12-16.md").write_text("# Brief 16\nAll quiet.\n")
    settings = config.load({"HOME": str(home)})
    return settings
