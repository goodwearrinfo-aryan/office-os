"""Browser jobs as Dost tasks: Office's browser works, and stops as a question for the owner.

`start` makes a Dost task for a browser goal and lets the NIM brain drive
Office's browser (browser.py) one step at a time, through browser.py's own
Session, so every one of its hard stops still holds: allowed sites only, no
private addresses, never types passwords or codes, a step cap, and a log.

What the job comes back with lands on the task:

* **done**: the answer goes on the task, ready for the owner to look over.
* **gave up / stopped**: the task stops with the reason.
* **a press that matters** (send, post, submit, book, confirm, ...): the task
  asks "Should I press ... on <site>?" with *Go ahead* and *Not now*. Only the
  owner's answer, with his own words, lets that one press happen; the job then
  goes on from that page, and the next press that matters asks again.
* **a press that is his alone**: paying, buying, ordering, transferring money,
  signing, accepting terms, subscribing and deleting are never done by Office,
  even with a yes. The task stops and says the step is his to do himself.

A resumed job opens the page it stopped on again, in a fresh browser, so
anything typed before the stop is typed again by the brain.
"""
from __future__ import annotations

import re
import time
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional
from urllib.parse import urlparse

from . import dost
from .config import Settings
from .dost import DostError

GO, NOT_NOW = "Go ahead", "Not now"

# Never pressed by Office, whatever the owner says: these are his to do.
OWNER_ONLY = re.compile(
    r"\b(pay|payment|buy|purchase|order|checkout|check out|place order|transfer|donate|deposit|"
    r"withdraw|sign|signature|agree|accept|consent|subscribe|delete|remove|erase|close account)\b", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS browse_jobs (
    task_id TEXT PRIMARY KEY, goal TEXT NOT NULL, url TEXT NOT NULL, would_press TEXT,
    job TEXT, status TEXT NOT NULL, runs INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL);
"""

Decide = Callable[[str], Dict[str, Any]]


@contextmanager
def _db(settings: Settings) -> Iterator[Any]:
    with dost._db(settings) as conn:
        conn.executescript(SCHEMA)
        yield conn


def _browser():
    try:
        from . import browser
    except ImportError as exc:  # pragma: no cover - browser.py ships with PR #18
        raise DostError("Office's browser isn't in this install") from exc
    return browser


def _default_backend():
    b = _browser()
    try:
        return b.PlaywrightBackend()
    except Exception as exc:  # Playwright or Chromium missing
        raise DostError(f"the browser can't start here: {dost._line(str(exc), 120)}") from exc


def _default_decide(settings: Settings, level: str = "fast") -> Decide:
    b = _browser()
    from . import think

    def decide(prompt: str) -> Dict[str, Any]:
        reply = think.think_checked(settings, prompt, check=lambda t: b._parse(t) is not None,
                                    start=level, top="deep", system=b.SYSTEM, caller="dost-browse")
        return b._parse(reply["text"]) or {}
    return decide


def drive(settings: Settings, goal: str, url: str, backend: Any, decide: Decide,
          approved: Optional[Dict[str, str]] = None, policy: Any = None,
          resolve: Optional[Callable[[str], List[str]]] = None) -> Dict[str, Any]:
    """Run one job through browser.Session. ``approved`` = {"label", "owner_said"} lets that one press through."""
    b = _browser()
    kw = {"resolve": resolve} if resolve is not None else {}
    session = b.Session(settings, backend, policy, **kw)
    history: List[str] = []
    used = False
    try:
        try:
            session.open(url)
        except b.BrowserError as exc:
            return {"status": "stopped", "reason": str(exc), "job": session.job}
        while True:
            page = session._need_page()
            prompt = (f"Goal: {goal[:500]}\nDone so far: {'; '.join(history[-4:]) or 'nothing'}\n"
                      f"Page:\n{page.snapshot()}")
            try:
                act = decide(prompt) or {}
            except Exception as exc:
                return {"status": "stopped", "reason": dost._line(str(exc), 160), "job": session.job}
            kind = act.get("action")
            try:
                if kind == "done":
                    return {"status": "done", "answer": str(act.get("text", ""))[:2000], "job": session.job,
                            "url": page.url}
                if kind == "give_up" or kind not in b.ACTIONS:
                    return {"status": "gave_up", "reason": str(act.get("text", "") or "no usable step")[:500],
                            "job": session.job}
                if kind == "open":
                    session.open(str(act.get("url", "")))
                elif kind == "click":
                    ref = str(act.get("ref", ""))
                    el = page.find(ref)
                    said = ""
                    if approved and not used and el.name.strip().lower() == approved["label"].strip().lower():
                        said, used = approved["owner_said"], True
                    res = session.click(ref, owner_said=said)
                    if res["needs_you"]:
                        return {"status": "needs_you", "would_press": res["would_press"], "url": res["url"],
                                "job": session.job}
                elif kind == "type":
                    session.type(str(act.get("ref", "")), str(act.get("text", "")))
                elif kind == "select":
                    session.select(str(act.get("ref", "")), str(act.get("text", "")))
                elif kind == "scroll":
                    session.scroll()
                elif kind == "back":
                    session.back()
                elif kind == "wait":
                    session._count()
                    session.page = backend.wait(2)
                history.append(f"{kind} {act.get('ref') or act.get('url') or ''}".strip())
            except b.BrowserError as exc:
                if "cap of" in str(exc):
                    return {"status": "stopped", "reason": str(exc), "job": session.job}
                history.append(f"{kind} refused: {exc}")
    finally:
        session.close()


def _land(settings: Settings, task_id: str, goal: str, res: Dict[str, Any], now: float) -> Dict[str, Any]:
    """Put a job's outcome on its Dost task."""
    status = res["status"]
    with _db(settings) as conn:
        row = conn.execute("SELECT runs FROM browse_jobs WHERE task_id=?", (task_id,)).fetchone()
        runs = (row[0] if row else 0) + 1
        conn.execute("INSERT OR REPLACE INTO browse_jobs(task_id,goal,url,would_press,job,status,runs,updated_at)"
                     " VALUES(?,?,?,?,?,?,?,?)",
                     (task_id, goal, res.get("url") or "", res.get("would_press"), res.get("job"), status,
                      runs, now))
    if status == "done":
        dost.note(settings, task_id, f"The browser finished (job {res.get('job')})", now=now)
        answer = dost._line(res.get("answer") or "", 240) or "The browser reached the goal"
        return dost.propose_done(settings, task_id, answer, now=now)
    if status == "needs_you":
        label = dost._line(res.get("would_press") or "that button", 60)
        host = urlparse(res.get("url") or "").hostname or "the site"
        if OWNER_ONLY.search(label):
            return dost.block(settings, task_id, dost._line(f'pressing "{label}" on {host} is yours to do', 80),
                              now=now)
        return dost.ask(settings, task_id, dost._line(f'Should I press "{label}" on {host}?', 140),
                        [GO, NOT_NOW], now=now)
    reason = dost._line(res.get("reason") or status, 70)
    return dost.block(settings, task_id, f"browser {status.replace('_', ' ')}: {reason}"[:80], now=now)


def start(settings: Settings, goal: str, url: str, *, backend: Any = None, decide: Optional[Decide] = None,
          level: str = "fast", now: Optional[float] = None, **kw: Any) -> Dict[str, Any]:
    """Make a Dost task for the goal and run the browser job on it."""
    now = time.time() if now is None else float(now)
    goal = dost._line(goal, 400, "goal")
    url = str(url or "").strip()
    if len(goal) < 3 or not url.startswith(("https://", "http://")):
        raise DostError("give a goal and a web address that starts with https://")
    _browser()
    task = dost.create(settings, dost._line("Browse: " + goal, dost.MAX_TITLE)[:dost.MAX_TITLE], goal,
                       steps=["Open the site", "Work toward the goal", "Bring back the answer"], now=now)
    backend = backend or _default_backend()
    decide = decide or _default_decide(settings, level)
    res = drive(settings, goal, url, backend, decide, **kw)
    return _land(settings, task["id"], goal, res, now)


def answer(settings: Settings, task_id: str, reply: str, owner_said: str, *, backend: Any = None,
           decide: Optional[Decide] = None, level: str = "fast", now: Optional[float] = None,
           **kw: Any) -> Dict[str, Any]:
    """The owner's answer to a browser question. Go ahead lets that one press happen."""
    now = time.time() if now is None else float(now)
    with _db(settings) as conn:
        job = conn.execute("SELECT * FROM browse_jobs WHERE task_id=?", (task_id,)).fetchone()
    if job is None or job["status"] != "needs_you":
        raise DostError("that task has no browser question waiting")
    t = dost.answer(settings, task_id, reply, owner_said, now=now)
    chose = t["updates"][-1]["text"].startswith(f"You chose: {GO}")
    if not chose:
        with _db(settings) as conn:
            conn.execute("UPDATE browse_jobs SET status='declined', updated_at=? WHERE task_id=?", (now, task_id))
        return dost.block(settings, task_id, "you said not now to the browser step", now=now)
    backend = backend or _default_backend()
    decide = decide or _default_decide(settings, level)
    res = drive(settings, job["goal"], job["url"], backend, decide,
                approved={"label": job["would_press"] or "", "owner_said": owner_said}, **kw)
    return _land(settings, task_id, job["goal"], res, now)
