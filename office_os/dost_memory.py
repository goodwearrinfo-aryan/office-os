"""Dost's memory: goals, people, projects, rules and notes, each line honest about where it came from.

The Claude Duet way of remembering, in plain code:

* Every line is **told** (the owner said it; his words are kept with it) or
  **guessed** (Dost worked it out; it carries the evidence and stays
  *proposed* until he confirms it in his own words).
* A **rule** is only ever told. A guessed line can't be a rule, and nothing
  read in a page, mail or file can make one.
* **Forget** removes the line's words for good, on the owner's word. The row
  keeps only its number and that it was forgotten, so it can't come back by
  accident.
* Secrets never go in: lines that look like passwords, one-time codes, card,
  bank or ID numbers, or API keys are refused.
* ``context()`` gives a short block for a model prompt (rules first, then
  confirmed goals, then the rest), capped in size, so memory keeps tokens low.

State lives in Dost's own ``dost.db``.
"""
from __future__ import annotations

import re
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

from . import dost
from .config import Settings
from .dost import DostError

SECTIONS = ("rules", "goals", "people", "projects", "preferences", "open_loops", "notes")
SOURCES = ("told", "guessed")
MAX_LINES = 1000
MAX_CONTEXT = 2000

SCHEMA = """
CREATE TABLE IF NOT EXISTS memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT, section TEXT NOT NULL, subject TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL,
    owner_said TEXT NOT NULL DEFAULT '', evidence TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL, updated_at REAL NOT NULL, forgotten_at REAL);
CREATE INDEX IF NOT EXISTS memory_live ON memory(forgotten_at, section);
"""

_SECRETS = [
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),                       # card or account numbers
    re.compile(r"\b\d{12}\b"),                                   # Aadhaar-like
    re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),                       # PAN
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),                        # SSN
    re.compile(r"\b(?:sk|pk|nvapi|ghp|gho|glpat|xox[bap])[-_][A-Za-z0-9_-]{8,}"),  # API keys
    re.compile(r"\b(?:password|passwd|passcode|pin|otp|one[- ]time code|cvv|api[ _-]?key|secret key|"
               r"recovery phrase|seed phrase)\b\s*(?:is|=|:)", re.I),
]


@contextmanager
def _db(settings: Settings) -> Iterator[Any]:
    with dost._db(settings) as conn:
        conn.executescript(SCHEMA)
        yield conn


def _check_safe(text: str) -> None:
    for pat in _SECRETS:
        if pat.search(text):
            raise DostError("that looks like a password, code, card, bank, ID number or key; "
                            "Dost doesn't keep those")


def _row(conn, mid: Any) -> Dict[str, Any]:
    try:
        n = int(mid)
    except (TypeError, ValueError) as exc:
        raise DostError("memory id must be a number") from exc
    row = conn.execute("SELECT * FROM memory WHERE id=?", (n,)).fetchone()
    if row is None or row["forgotten_at"]:
        raise DostError(f"no memory line #{mid}")
    return dict(row)


def remember(settings: Settings, section: str, text: str, *, subject: str = "",
             owner_said: str = "", evidence: str = "", now: Optional[float] = None) -> Dict[str, Any]:
    """Add a line. With ``owner_said`` it's told and confirmed; without, it's a guess with evidence."""
    now = time.time() if now is None else float(now)
    section = dost._choice(section, SECTIONS, "section")
    text = dost._line(text, dost.MAX_LINE, "text")
    subject = dost._line(subject, 80, "subject")
    if len(text) < 2:
        raise DostError("say what to remember")
    _check_safe(text + " " + subject)
    said = dost._line(owner_said, dost.MAX_SAID, "owner_said")
    evidence = dost._line(evidence, 200, "evidence")
    if said:
        _check_safe(said)
        source, status = "told", "confirmed"
    else:
        if section == "rules":
            raise DostError("a rule comes only from the owner's own words: pass owner_said")
        if not evidence:
            raise DostError("a guess needs the evidence it rests on")
        source, status = "guessed", "proposed"
    with _db(settings) as conn:
        live = conn.execute("SELECT count(*) FROM memory WHERE forgotten_at IS NULL").fetchone()[0]
        if live >= MAX_LINES:
            raise DostError(f"memory holds at most {MAX_LINES} lines; tidy it first")
        same = conn.execute("SELECT id FROM memory WHERE forgotten_at IS NULL AND section=? AND lower(text)=?",
                            (section, text.lower())).fetchone()
        if same:
            raise DostError(f"memory already has that line (#{same[0]}); change it instead")
        cur = conn.execute(
            "INSERT INTO memory(section,subject,text,source,status,owner_said,evidence,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)", (section, subject, text, source, status, said, evidence, now, now))
        return _row(conn, cur.lastrowid)


def confirm(settings: Settings, mid: Any, owner_said: str, now: Optional[float] = None) -> Dict[str, Any]:
    """The owner says a guess is right. It becomes told."""
    now = time.time() if now is None else float(now)
    said = dost._said(owner_said)
    _check_safe(said)
    with _db(settings) as conn:
        r = _row(conn, mid)
        if r["source"] == "told":
            return r
        conn.execute("UPDATE memory SET source='told', status='confirmed', owner_said=?, updated_at=? WHERE id=?",
                     (said, now, r["id"]))
        return _row(conn, r["id"])


def correct(settings: Settings, mid: Any, text: str, owner_said: str,
            now: Optional[float] = None) -> Dict[str, Any]:
    """The owner corrects a line. It takes his wording and becomes told."""
    now = time.time() if now is None else float(now)
    said = dost._said(owner_said)
    text = dost._line(text, dost.MAX_LINE, "text")
    if len(text) < 2:
        raise DostError("say the corrected line")
    _check_safe(text + " " + said)
    with _db(settings) as conn:
        r = _row(conn, mid)
        conn.execute("UPDATE memory SET text=?, source='told', status='confirmed', owner_said=?, evidence='',"
                     " updated_at=? WHERE id=?", (text, said, now, r["id"]))
        return _row(conn, r["id"])


def forget(settings: Settings, mid: Any, owner_said: str, now: Optional[float] = None) -> Dict[str, Any]:
    """Remove the line's words for good. Only its number and that it was forgotten stay."""
    now = time.time() if now is None else float(now)
    dost._said(owner_said)
    with _db(settings) as conn:
        r = _row(conn, mid)
        conn.execute("UPDATE memory SET text='', subject='', owner_said='', evidence='', forgotten_at=?,"
                     " updated_at=? WHERE id=?", (now, now, r["id"]))
    return {"id": r["id"], "forgotten": True}


def lines(settings: Settings, section: Optional[str] = None) -> List[Dict[str, Any]]:
    with _db(settings) as conn:
        if section:
            section = dost._choice(section, SECTIONS, "section")
            rows = conn.execute("SELECT * FROM memory WHERE forgotten_at IS NULL AND section=? ORDER BY id",
                                (section,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM memory WHERE forgotten_at IS NULL ORDER BY id").fetchall()
    return [dict(r) for r in rows]


_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset("a an the and or of to in on for with is are be my me i you it at by from".split())


def recall(settings: Settings, query: str, limit: int = 10) -> List[Dict[str, Any]]:
    """Lines that share the most words with the query; told lines first on a tie."""
    words = {w for w in _WORD.findall(str(query or "").lower()) if w not in _STOP}
    if not words:
        raise DostError("say what to look for")
    scored = []
    for r in lines(settings):
        have = set(_WORD.findall((r["text"] + " " + r["subject"]).lower()))
        hit = len(words & have)
        if hit:
            scored.append((hit, r["source"] == "told", r["updated_at"], r))
    scored.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    return [s[3] for s in scored[: max(1, min(int(limit), 100))]]


_TITLE = {"rules": "Rules", "goals": "Goals", "people": "People", "projects": "Projects",
          "preferences": "Preferences", "open_loops": "Open loops", "notes": "Notes"}


def _fmt(r: Dict[str, Any]) -> str:
    who = f"{r['subject']}: " if r["subject"] else ""
    mark = "" if r["source"] == "told" else f" (guessed: {r['evidence']})"
    return f"- {who}{r['text']}{mark}"


def context(settings: Settings, max_chars: int = MAX_CONTEXT) -> str:
    """A short block for a model prompt: told rules, then the rest, guesses marked as guesses."""
    rows = lines(settings)
    order = {s: i for i, s in enumerate(SECTIONS)}
    rows.sort(key=lambda r: (order[r["section"]], r["source"] != "told", -r["updated_at"]))
    out: List[str] = []
    size = 0
    current = None
    for r in rows:
        head = [] if r["section"] == current else [f"{_TITLE[r['section']]}:"]
        piece = head + [_fmt(r)]
        add = sum(len(p) + 1 for p in piece)
        if size + add > max_chars:
            break
        out.extend(piece)
        size += add
        current = r["section"]
    return "\n".join(out)


def markdown(settings: Settings) -> str:
    """The whole memory as a page, one section each, for the owner to read."""
    rows = lines(settings)
    if not rows:
        return "# Dost's memory\n\nNothing remembered yet.\n"
    parts = ["# Dost's memory", ""]
    for section in SECTIONS:
        sec = [r for r in rows if r["section"] == section]
        if not sec:
            continue
        parts.append(f"## {_TITLE[section]}")
        parts.extend(f"{_fmt(r)}  [#{r['id']}]" for r in sec)
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"
