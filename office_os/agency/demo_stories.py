"""Demo stories for Office agency.

Provides `story(job)` and `stories(jobs)` as described.
"""

from __future__ import annotations

import pathlib
from typing import Any, Dict, List, Optional


def _sentences(text: str) -> List[str]:
    """Split *text* into sentences, keeping the trailing period."""
    parts = [p.strip() + "." for p in text.split(".") if p.strip()]
    return parts


def story(job: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Return a dict with ``title``, ``does``, ``not_yet``, ``checked`` and ``markdown``.
    Return ``None`` if the job is not finished or its output does not indicate
    that tests passed.
    """
    if job.get("status") != "done":
        return None

    output = job.get("output", "")
    if "tests passed" not in output.lower():
        return None

    title = job["title"]
    goal = job["inputs"].get("goal", "")

    goal_sents = _sentences(goal)[:2]
    does = f"{title} " + " ".join(goal_sents)

    # collect not_yet sentences from the goal that mention being switched off,
    # never doing something, only drafting, or waiting for the owner's yes.
    keywords = {
        "turned off",
        "off",
        "draft",
        "wait",
        "yes",
        "only",
        "never",
        "drafts",
        "waiting",
    }
    not_yet_sentences: List[str] = []
    for sent in _sentences(goal):
        lowered = sent.lower()
        if any(keyword in lowered for keyword in keywords):
            not_yet_sentences.append(sent)

    # checked: count test functions in the files listed in partial.files
    checked_count = 0
    checked_names: set[str] = set()
    files = job.get("partial", {}).get("files", [])
    for f in files:
        try:
            p = pathlib.Path(f)
            content = p.read_text(encoding="utf-8")
            for line in content.splitlines():
                stripped = line.strip()
                if stripped.startswith("def test_"):
                    checked_count += 1
                    # extract the full test function name including "test_" prefix
                    name = stripped[len("def "):].split("(")[0].strip()
                    checked_names.add(name)
        except OSError:
            continue

    checked: Dict[str, Any] = {"count": checked_count, "names": list(checked_names)}

    # markdown construction
    md = f"## {title}\n\n"
    md += "What it does\n\n" + does + "\n\n"
    md += "What it does not do yet\n\n" + "\n".join(not_yet_sentences) + "\n\n"
    md += "How it was checked\n\n"
    md += f"Checked {checked_count} functions.\n"
    if checked_names:
        md += "Names: " + ", ".join(checked_names)

    return {
        "title": title,
        "does": does,
        "not_yet": not_yet_sentences,
        "checked": checked,
        "markdown": md,
        "id": job.get("id"),
    }


def stories(jobs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run `story` on each job, keep only the passed ones, newest first."""
    passed = [story(job) for job in jobs if story(job) is not None]
    passed.sort(key=lambda x: x["id"], reverse=True)
    return passed
