"""Trust in stages: for each kind of task, the owner says how much Dost takes on.

Three levels, the Claude Duet way, set only by the owner's own words:

  keep   he keeps this kind himself. Dost only suggests: a new task of this
         kind waits as *suggested* until he adds it.
  draft  the default for every kind. Dost does the work and anything that
         speaks for him waits as a draft for his yes.
  do     Dost just does the work and doesn't stop to check in along the way.

Even at ``do``, a message in his name still waits for his yes, and paying,
signing, accepting terms and deleting stay his: Office OS never sends, pays or
deletes, and the browser never presses those. A level is a record of what he
said, never a permission to skip one of those.

Kinds are a few words of his own, like "calendar", "email replies" or
"research". State lives in Dost's ``dost.db``.
"""
from __future__ import annotations

import re
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

from . import dost
from .config import Settings
from .dost import DostError

LEVELS = ("keep", "draft", "do")
DEFAULT = "draft"
STILL_WAITS = ("a message in your name waits for your yes",
               "paying, signing, accepting terms and deleting stay yours")

SCHEMA = """
CREATE TABLE IF NOT EXISTS handoff (
    kind TEXT PRIMARY KEY, level TEXT NOT NULL, owner_said TEXT NOT NULL, updated_at REAL NOT NULL);
"""


@contextmanager
def _db(settings: Settings) -> Iterator[Any]:
    with dost._db(settings) as conn:
        conn.executescript(SCHEMA)
        yield conn


def _kind(kind: Any) -> str:
    k = " ".join(re.sub(r"[^a-z0-9 &/-]", " ", str(kind or "").lower()).split())
    if not 2 <= len(k) <= 40:
        raise DostError("name the kind of task in a few words, like email replies or calendar")
    return k


def set_level(settings: Settings, kind: str, level: str, owner_said: str,
              now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else float(now)
    k = _kind(kind)
    level = dost._choice(level, LEVELS, "level")
    said = dost._said(owner_said)
    with _db(settings) as conn:
        conn.execute("INSERT INTO handoff(kind,level,owner_said,updated_at) VALUES(?,?,?,?) "
                     "ON CONFLICT(kind) DO UPDATE SET level=excluded.level, owner_said=excluded.owner_said, "
                     "updated_at=excluded.updated_at", (k, level, said, now))
    return describe(settings, k)


def level(settings: Settings, kind: str) -> str:
    k = _kind(kind)
    with _db(settings) as conn:
        row = conn.execute("SELECT level FROM handoff WHERE kind=?", (k,)).fetchone()
    return row["level"] if row else DEFAULT


def describe(settings: Settings, kind: str) -> Dict[str, Any]:
    k = _kind(kind)
    with _db(settings) as conn:
        row = conn.execute("SELECT * FROM handoff WHERE kind=?", (k,)).fetchone()
    lvl = row["level"] if row else DEFAULT
    words = {"keep": "you keep it; I only suggest",
             "draft": "I do the work; anything in your name waits as a draft",
             "do": "I just do the work"}[lvl]
    return {"kind": k, "level": lvl, "set_by_you": bool(row), "owner_said": row["owner_said"] if row else "",
            "means": words, "still_waits_for_you": list(STILL_WAITS)}


def levels(settings: Settings) -> List[Dict[str, Any]]:
    with _db(settings) as conn:
        rows = conn.execute("SELECT * FROM handoff ORDER BY kind").fetchall()
    return [dict(r) for r in rows]


def start(settings: Settings, kind: str, title: str, description: str = "", **kw: Any) -> Dict[str, Any]:
    """Add a Dost task of this kind: suggested when he keeps the kind, otherwise started."""
    lvl = level(settings, kind)
    t = dost.create(settings, title, description, suggested=(lvl == "keep"), **kw)
    dost.note(settings, t["id"], f"Kind: {_kind(kind)} ({lvl})")
    return dost.get(settings, t["id"])
