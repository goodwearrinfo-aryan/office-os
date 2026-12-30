"""Nightly council that proposes self‑improvement ideas for Office.

The public API consists of:
* propose(manager, area, facts, ask) -> list[Idea] (max 2)
* pick(ideas, scores, most=3) -> list[Idea]
* as_jobs(ideas, version) -> list[dict]
* brief(ideas) -> list[str]

All functions are deliberately small and use only the standard library.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Dict

# --------------------------------------------------------------------------- #
# Data structures
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Idea:
    """A single upgrade proposal."""
    title: str
    why: str
    write: List[str]          # file paths that the idea would write
    goal: str

# --------------------------------------------------------------------------- #
# Helper utilities
# --------------------------------------------------------------------------- #
def _category_from_fact(line: str) -> str | None:
    """Return a category name for a fact line, or None if not recognisable."""
    low = line.lower()
    if "failed" in low:
        return "fix"
    if "security" in low or "vulnerability" in low:
        return "security"
    if "new feature" in low or "offer" in low or "product" in low:
        return "feature"
    return None


def _is_path_allowed(path: str) -> bool:
    """Check that a path lives under office_os/ or tests/ and is not disallowed."""
    if any(p in path for p in (".github", "workflows", "secrets")):
        return False
    return path.startswith("office_os/") or path.startswith("tests/")


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def propose(manager: Any, area: str, facts: List[str], ask: Any) -> List[Idea]:
    """
    Generate up to two upgrade ideas for *area* based on *facts*.

    The *ask* callable is ignored – the implementation relies only on *facts*.
    """
    ideas: List[Idea] = []
    seen_titles = set()

    for line in facts:
        cat = _category_from_fact(line)
        if not cat:
            continue

        title = f"{cat.title()} for {area}"
        if title in seen_titles:
            continue
        seen_titles.add(title)

        why = f"Address {cat} issue in {area} using the supplied facts."
        # Write a single file in office_os/ and a test file in tests/
        write_files = [
            "office_os/agency/ideas.txt",
            "tests/agency/council_test.py",
        ]
        # Filter out any disallowed paths (defensive)
        write_files = [p for p in write_files if _is_path_allowed(p)]

        goal = f"Improve {area} by {cat}ing the relevant aspects."

        ideas.append(Idea(title=title, why=why, write=write_files, goal=goal))

        if len(ideas) >= 2:
            break

    return ideas


def pick(ideas: List[Idea], scores: Dict[str, int], most: int = 3) -> List[Idea]:
    """
    Select the best ideas.

    *fix* ideas have priority 0, *security* 1, *feature* 2.
    Duplicate titles are removed.
    Any idea whose ``write`` list touches disallowed paths is dropped.
    The final list is sorted by the supplied ``scores`` (higher is better)
    and then by priority.
    """
    # Remove duplicates by title
    unique: Dict[str, Idea] = {}
    for i in ideas:
        if i.title not in unique:
            unique[i.title] = i

    # Filter out disallowed write paths
    filtered: List[Idea] = []
    for i in unique.values():
        if all(_is_path_allowed(p) for p in i.write):
            filtered.append(i)

    # Assign priority based on category (extracted from why)
    priority = {
        "fix": 0,
        "security": 1,
        "feature": 2,
    }

    def sort_key(i: Idea):
        sc = scores.get(i.title, 0)
        cat = i.why.lower().split()[1]  # "Address fix issue ..." -> second word is category
        return (-sc, priority.get(cat, 3))

    filtered.sort(key=sort_key)
    return filtered[:most]


def as_jobs(ideas: List[Idea], version: str) -> List[Dict[str, Any]]:
    """
    Convert ``ideas`` into the JSON‑compatible shape expected by the
    ``docs/crew-jobs.json`` format.

    The returned list is purely data – no file is written.
    """
    jobs = []
    for i in ideas:
        jobs.append({
            "key": i.title,
            "version": version,
            "title": i.title,
            "write": i.write,
            "show": i.write,          # show the same files for review
            "goal": i.goal,
        })
    return jobs


def brief(ideas: List[Idea]) -> List[str]:
    """
    Produce a one‑line summary for each idea, suitable for a morning brief.
    Format: ``Title – Goal``.
    """
    return [f"{i.title} – {i.goal}" for i in ideas]
