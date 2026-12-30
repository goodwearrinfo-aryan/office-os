"""Turn finished build jobs into plain demo stories for Office.

A story is written only for a job that passed its own tests, and it repeats
what the record says and nothing more: no speed, money, time saved or user
counts, and no customers, reviews, quotes, logos, figures or results.
Marketing drafts only: nothing here is posted, sent, published or paid for.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

NOT_MERGED = "Not merged into Office's main version yet"
NOT_REAL = "Tested on made-up data, not on a real business yet"
CAUTION_WORDS = ("switched off", "never", "only drafts", "waits for", "owner's yes")
PASS_MARKS = ("tests pass", "all tests pass", "tests passed", "all tests passed")


def _text(value: Any) -> str:
    """Any field as a string, empty when missing."""
    return value if isinstance(value, str) else ""


def _sentences(text: str) -> List[str]:
    """Split text into sentences on full stops, question and exclamation marks."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _passed(job: Dict[str, Any]) -> bool:
    """True when the job's own output says its tests pass."""
    out = _text(job.get("output")).lower()
    return any(mark in out for mark in PASS_MARKS)


def _merged(job: Dict[str, Any]) -> bool:
    """True when the record shows the pull request was merged."""
    pr = job.get("pr") or {}
    if not isinstance(pr, dict):
        return False
    return bool(pr.get("merged")) or pr.get("status") == "merged"


def _caution_sentences(goal: str) -> List[str]:
    """Goal sentences that say it is switched off, never acts, only drafts, or waits."""
    return [s for s in _sentences(goal) if any(w in s.lower() for w in CAUTION_WORDS)]


def _file_texts(job: Dict[str, Any]) -> List[str]:
    """The contents of the job's partial files, whatever shape they come in."""
    files = (job.get("partial") or {}).get("files") or {}
    if isinstance(files, dict):
        return [_text(v) for v in files.values()]
    return [_text(f.get("content", "")) for f in files if isinstance(f, dict)]


def _test_names(job: Dict[str, Any]) -> List[str]:
    """Plain-word names of every test function in the job's partial files."""
    names: List[str] = []
    for text in _file_texts(job):
        for match in re.findall(r"def (test_\w+)", text):
            names.append(match[len("test_"):].replace("_", " "))
    return names


def _does(job: Dict[str, Any]) -> str:
    """The job's own title and the first two sentences of its goal, nothing added."""
    goal = _sentences(_text((job.get("inputs") or {}).get("goal")))
    parts = [_text(job.get("title")).strip()] + goal[:2]
    return ". ".join(p for p in parts if p)


def _markdown(title: str, does: str, not_yet: List[str], checked: Dict[str, Any]) -> str:
    """The story as markdown: title, then what it does, does not do, and checks."""
    names = ", ".join(checked["names"]) or "none named"
    lines = [f"## {title}", "", "What it does", "", does, "",
             "What it does not do yet", ""]
    lines += [f"- {s}" for s in not_yet]
    lines += ["", "How it was checked", "",
              f"{checked['count']} test function(s): {names}."]
    return "\n".join(lines) + "\n"


def story(job: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One demo story from a finished job, or None when it did not pass."""
    if job.get("status") != "done" or not _passed(job):
        return None
    title = _text(job.get("title")).strip()
    does = _does(job)
    not_yet = _caution_sentences(_text((job.get("inputs") or {}).get("goal")))
    if not _merged(job):
        not_yet.append(NOT_MERGED)
    not_yet.append(NOT_REAL)
    names = _test_names(job)
    checked = {"count": len(names), "names": names}
    return {"title": title, "does": does, "not_yet": not_yet, "checked": checked,
            "markdown": _markdown(title, does, not_yet, checked)}


def stories(jobs) -> List[Dict[str, Any]]:
    """Stories for the jobs that passed their tests, newest first."""
    made = [(j.get("ts") or 0, story(j)) for j in jobs]
    made = [(ts, s) for ts, s in made if s is not None]
    made.sort(key=lambda pair: pair[0], reverse=True)
    return [s for _, s in made]
