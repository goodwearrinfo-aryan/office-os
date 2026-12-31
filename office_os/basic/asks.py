"""Basic Office approvals: an agent asks, waits, and a person says yes or no."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid

FILE = "asks.jsonl"
MAX_QUESTION = 200
LOOK_SECONDS = 0.5

_lock = threading.Lock()


def _path(folder):
    """Return the asks file path for a folder."""
    return os.path.join(str(folder), FILE)


def _clean(text):
    """Hide key-like text and put everything on one line, cut to 200 characters."""
    from . import events
    return " ".join(events.SECRET.sub("[hidden]", str(text)).split())[:MAX_QUESTION]


def _append(folder, record):
    """Add one line; start a fresh line first if the last one was cut off."""
    path = _path(folder)
    os.makedirs(str(folder), exist_ok=True)
    with open(path, "ab+") as f:
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")
        f.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))


def _read(folder):
    """Return (questions, answers) by id; the first answer counts, broken lines are skipped."""
    questions, answers = {}, {}
    try:
        with open(_path(folder), encoding="utf-8", errors="replace") as f:
            raw = f.read().split("\n")
    except OSError:
        return questions, answers
    for line in raw:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        id_ = item["id"]
        if isinstance(item.get("yes"), bool):
            if id_ in questions:
                answers.setdefault(id_, item["yes"])
        elif isinstance(item.get("question"), str):
            questions.setdefault(id_, item)
    return questions, answers


def ask(folder, agent, question, group="Your agents", now=None):
    """Write down an agent's question, show it on the board and return its id."""
    from . import events
    text, name = _clean(question), _clean(agent)
    if not text:
        raise ValueError("The question must not be empty")
    if not name:
        raise ValueError("Agent name must not be empty")
    at = time.time() if now is None else float(now)
    id_ = uuid.uuid4().hex[:12]
    with _lock:
        _append(folder, {"id": id_, "agent": name, "question": text, "group": _clean(group) or "Your agents", "at": at})
    events.add(folder, name, "waiting", question=text, group=group, now=at)
    return id_


def waiting(folder):
    """List the unanswered questions, oldest first."""
    questions, answers = _read(folder)
    left = [q for id_, q in questions.items() if id_ not in answers]
    keys = ("id", "agent", "question", "at")
    return sorted(({k: q.get(k, 0 if k == "at" else "") for k in keys} for q in left), key=_when)


def _when(item):
    """Return a question's time as a number, for sorting."""
    return item["at"] if isinstance(item["at"], (int, float)) else 0


def answered(folder, id):
    """Return True for a yes, False for a no, None while nobody has answered."""
    return _read(folder)[1].get(id)


def answer(folder, id, yes, now=None):
    """Write down a person's yes or no, once, and show it on the board."""
    from . import events
    if not isinstance(yes, bool):
        raise ValueError("The answer must be True or False")
    at = time.time() if now is None else float(now)
    with _lock:
        questions, answers = _read(folder)
        if id not in questions:
            raise KeyError(id)
        if id in answers:
            raise ValueError("This question was answered before")
        _append(folder, {"id": id, "yes": yes, "at": at})
    q = questions[id]
    events.add(folder, q.get("agent") or "Agent", "working", line="You said yes" if yes else "You said no",
               group=q.get("group") or "Your agents", now=at)


def wait(folder, id, timeout=None, sleep=time.sleep, clock=time.monotonic):
    """Look every half second and return the answer, or None when the time is up."""
    start = clock()
    while True:
        got = answered(folder, id)
        if got is not None:
            return got
        if timeout is not None and clock() - start >= timeout:
            return None
        sleep(LOOK_SECONDS)
