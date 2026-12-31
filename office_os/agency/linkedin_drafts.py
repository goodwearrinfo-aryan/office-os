"""LinkedIn draft generation for Office demo stories.

Drafts only; nothing is posted, sent, published or paid for.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

LABEL = "DRAFT: not posted"
MAX_CHARS = 1300

_FORBIDDEN = ("guaranteed", "testimonial", "clients love", "revolutionary")
_URL_RE = re.compile(r"https?://\S+")
_AT_RE = re.compile(r"@\w+")
_NUMBER_RE = re.compile(r"\b\d+\b")
_HASHTAG_RE = re.compile(r"#\w+")


def _first_not_yet(story: Dict[str, Any]) -> str:
    """Return the first not_yet line, or empty string."""
    not_yet = story.get("not_yet") or []
    return not_yet[0] if not_yet else ""


def _opening_lines(story: Dict[str, Any]) -> List[str]:
    """Three varied opening lines, each mentioning Office."""
    title = story.get("title", "this build")
    return [
        f"I built this in Office to solve a problem: {title}.",
        "Office's free workers and I built this in the open.",
        f"This Office build is still missing a piece, and I will say so.",
    ]


def _tested_line(story: Dict[str, Any]) -> str:
    """Line describing how it was tested, using the story's test count."""
    count = story.get("checked", {}).get("count", 0)
    return f"I checked it with {count} test functions on made-up data."


def _make_draft(story: Dict[str, Any], opening: str) -> str:
    """Assemble a single draft from the story and an opening line."""
    does = story.get("does", "")
    not_yet = _first_not_yet(story)
    tested = _tested_line(story)
    parts = [
        opening,
        "",
        does,
        "",
        not_yet,
        "",
        tested,
        "",
        LABEL,
    ]
    return "\n".join(parts)


def drafts(story: Dict[str, Any], count: int = 3) -> List[Dict[str, str]]:
    """Return up to `count` draft dicts (max 3), each with text and label.

    Refuses (returns []) if the story has no not_yet line.
    """
    if not story.get("not_yet"):
        return []

    openings = _opening_lines(story)
    n = min(max(count, 0), 3)
    result: List[Dict[str, str]] = []
    for i in range(n):
        text = _make_draft(story, openings[i])
        # Safety: truncate if somehow over limit (should not happen with normal stories)
        if len(text) > MAX_CHARS:
            text = text[:MAX_CHARS]
        result.append({"text": text, "label": LABEL})
    return result


def check(text: str, story: Optional[Dict[str, Any]] = None) -> List[str]:
    """Return a list of problems found in a hand-edited draft text.

    Checks: too long, a link, an @-mention, a number not from the story,
    forbidden marketing words, too many hashtags.
    """
    problems: List[str] = []

    if len(text) > MAX_CHARS:
        problems.append("too long")

    if _URL_RE.search(text):
        problems.append("a link")

    if _AT_RE.search(text):
        problems.append("an @-mention")

    # Numbers: only the story's test count is allowed
    allowed_number = None
    if story is not None:
        allowed_number = story.get("checked", {}).get("count")
    for match in _NUMBER_RE.finditer(text):
        num = int(match.group())
        if allowed_number is None or num != allowed_number:
            problems.append("a number not from the story")
            break  # one problem entry is enough

    # Forbidden words (case-insensitive)
    lower = text.lower()
    for word in _FORBIDDEN:
        if word in lower:
            problems.append(word)

    # Hashtags: at most two
    hashtags = _HASHTAG_RE.findall(text)
    if len(hashtags) > 2:
        problems.append("too many hashtags")

    return problems
