"""Build short demo stories from finished build jobs for the dashboard.

A story is only created when the job passed its tests (status done and output
says the tests pass). The story uses only facts from the record.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


def _tests_passed(record: Dict[str, Any]) -> bool:
    """Return True when the job status is done and output mentions tests pass."""
    if record.get("status") != "done":
        return False
    output = record.get("output", "") or ""
    return "tests pass" in output.lower()


def _first_two_sentences(text: str) -> str:
    """Return the first two sentences of text, or the whole text if fewer."""
    if not text:
        return ""
    # Split on sentence endings, keep the punctuation
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(parts[:2])


def _goal_sentences(record: Dict[str, Any]) -> List[str]:
    """Extract sentences from the goal field."""
    goal = record.get("inputs", {}).get("goal", "") or ""
    if not goal:
        return []
    return re.split(r"(?<=[.!?])\s+", goal.strip())


def _not_yet_from_goals(record: Dict[str, Any]) -> List[str]:
    """Collect goal sentences that indicate something is off, draft, or waiting."""
    sentences = _goal_sentences(record)
    keywords = [
        "switched off",
        "never does",
        "only drafts",
        "waits for the owner's yes",
        "wait for the owner's yes",
    ]
    out = []
    for s in sentences:
        low = s.lower()
        if any(k in low for k in keywords):
            out.append(s)
    return out


def _merge_message(record: Dict[str, Any]) -> Optional[str]:
    """Return merge message unless the record shows a merge."""
    pr = record.get("pr") or {}
    if pr.get("merged") is True:
        return None
    return "Not merged into Office's main version yet"


def _test_message() -> str:
    """Standard test data message."""
    return "Tested on made-up data, not on a real business yet"


def _checked_info(record: Dict[str, Any]) -> Dict[str, Any]:
    """Count test functions in partial.files and return their names as plain words."""
    partial = record.get("partial") or {}
    files = partial.get("files") or {}
    count = 0
    names: List[str] = []
    for content in files.values():
        if not isinstance(content, str):
            continue
        for match in re.finditer(r"def\s+(test_\w+)\s*\(", content):
            count += 1
            # Turn test_foo_bar into "foo bar"
            name = match.group(1)[5:].replace("_", " ")
            names.append(name)
    return {"count": count, "names": names}


def _build_markdown(title: str, does: str, not_yet: List[str], checked: Dict[str, Any]) -> str:
    """Build the markdown story."""
    lines = [f"## {title}", "", "### What it does", does or "(none)", "", "### What it does not do yet"]
    if not_yet:
        for item in not_yet:
            lines.append(f"- {item}")
    else:
        lines.append("(none)")
    lines.extend(["", "### How it was checked"])
    lines.append(f"- {checked['count']} test function(s)")
    for name in checked["names"]:
        lines.append(f"  - {name}")
    return "\n".join(lines)


def story(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Return a demo story dict for a finished build job, or None if it didn't pass."""
    if not _tests_passed(record):
        return None

    title = record.get("title", "") or "(untitled)"
    goal = record.get("inputs", {}).get("goal", "") or ""
    does = f"{title}. {_first_two_sentences(goal)}".strip()

    not_yet = _not_yet_from_goals(record)
    merge_msg = _merge_message(record)
    if merge_msg:
        not_yet.append(merge_msg)
    not_yet.append(_test_message())

    checked = _checked_info(record)

    markdown = _build_markdown(title, does, not_yet, checked)

    return {
        "title": title,
        "does": does,
        "not_yet": not_yet,
        "checked": checked,
        "markdown": markdown,
    }


def stories(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return demo stories for all passed jobs, newest first."""
    passed = [story(r) for r in records]
    passed = [s for s in passed if s is not None]
    # Newest first: assume records have a 'ts' or 'created' field; fall back to order
    def sort_key(rec: Dict[str, Any]) -> float:
        for key in ("ts", "created", "updated"):
            val = rec.get(key)
            if isinstance(val, (int, float)):
                return -val
        return 0.0

    # We need the original records to sort; zip them
    paired = [(r, s) for r, s in zip(records, [story(r) for r in records]) if s is not None]
    paired.sort(key=lambda x: sort_key(x[0]))
    return [s for _, s in paired]
