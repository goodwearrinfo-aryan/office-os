"""LinkedIn draft generation for Office demo stories.

Drafts are plain text, first person as Aryan building Office in the open.
Each draft is labelled 'DRAFT: not posted' and never sent or published.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

MAX_CHARS = 1300
BANNED_WORDS = ("guaranteed", "testimonial", "clients love", "revolutionary")
DRAFT_LABEL = "DRAFT: not posted"


def drafts(story: Dict[str, Any], count: int = 3) -> List[Dict[str, str]]:
    """Return up to count draft dicts from a demo story.

    Each draft has keys 'text' and 'label'. Returns [] if story has no not_yet.
    """
    if not story.get("not_yet"):
        return []

    if count <= 0:
        return []

    test_count = story.get("checked", {}).get("count", 0)
    does = story.get("does", "")
    not_yet_lines = story.get("not_yet", [])
    title = story.get("title", "")

    # Pick one not_yet line for each draft (cycle if needed)
    draft_texts = []
    angles = [
        _angle_problem_solved,
        _angle_free_workers,
        _angle_still_missing,
    ]

    for i in range(min(count, len(angles))):
        angle_fn = angles[i]
        text = angle_fn(title, does, not_yet_lines, test_count, i)
        # _assemble now guarantees length <= MAX_CHARS
        draft_texts.append({"text": text, "label": DRAFT_LABEL})

    return draft_texts


def _angle_problem_solved(title: str, does: str, not_yet: List[str], test_count: int, idx: int) -> str:
    """Angle: the problem this build solves."""
    opening = "I built this to solve a real problem I had."
    body = f"It {does.lower()}."
    missing = f"It does not {not_yet[idx % len(not_yet)].lower()} yet."
    tested = f"Checked with {test_count} test function(s) on made-up data."
    return _assemble(opening, body, missing, tested)


def _angle_free_workers(title: str, does: str, not_yet: List[str], test_count: int, idx: int) -> str:
    """Angle: how Office's free workers built it."""
    opening = "Office's free workers put this together in the open."
    body = f"The build {does.lower()}."
    missing = f"It does not {not_yet[idx % len(not_yet)].lower()} yet."
    tested = f"Checked with {test_count} test function(s) on made-up data."
    return _assemble(opening, body, missing, tested)


def _angle_still_missing(title: str, does: str, not_yet: List[str], test_count: int, idx: int) -> str:
    """Angle: what is still missing."""
    opening = "This is a step forward, but there is more to do."
    body = f"It {does.lower()}."
    missing = f"It does not {not_yet[idx % len(not_yet)].lower()} yet."
    tested = f"Checked with {test_count} test function(s) on made-up data."
    return _assemble(opening, body, missing, tested)


def _assemble(opening: str, body: str, missing: str, tested: str) -> str:
    """Join the four lines with single spaces, add up to two hashtags, enforce MAX_CHARS."""
    lines = [opening, body, missing, tested]
    text = " ".join(lines)
    # Truncate to MAX_CHARS if needed
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS]
    # Add up to two hashtags at the end if they fit
    tags = " #Office #OpenSource"
    if len(text) + len(tags) <= MAX_CHARS:
        text += tags
    return text


def check(text: str) -> List[str]:
    """Return a list of problems found in a hand-edited draft.

    Checks: too long, link, @-mention, number not from story, banned words.
    """
    problems: List[str] = []

    if len(text) > MAX_CHARS:
        problems.append("too long")

    if re.search(r"https?://\S+", text):
        problems.append("link")

    if re.search(r"@\w+", text):
        problems.append("@mention")

    # Numbers: allow only if they could be test counts (single digits or small numbers)
    # But we can't know the story's test count here, so flag any number
    # The spec says "no number except the count of tests from the story"
    # Since check() doesn't receive the story, we flag any standalone number
    if re.search(r"\b\d+\b", text):
        problems.append("number_not_from_story")

    lower = text.lower()
    for word in BANNED_WORDS:
        if word in lower:
            problems.append("banned_word")
            break

    return problems
