"""LinkedIn post drafts and draft quality checks for Office.

Rules: plain text under 1300 chars, first person as Aryan building Office in the open,
no emoji, no links, no @-mentions, at most two hashtags, no banned words, only the
record's test count as a number. Drafts are labelled 'DRAFT: not posted'. Refuse story
with no not_yet line. check() finds problems: too long, banned words, links, @-mentions.
"""
from __future__ import annotations

from typing import Any, Dict, List

MAX_CHARS = 1300
BANNED_WORDS = ("guaranteed", "testimonial", "clients love", "revolutionary")
LABEL = "DRAFT: not posted"


def drafts(story: Dict[str, Any], count: int = 3) -> List[Dict[str, str]]:
    """Return up to *count* post drafts from *story*.

    Each draft is a dict with keys ``text`` and ``label``. The label is always
    ``LABEL``. Return ``[]`` when the story has no ``not_yet`` line.
    """
    not_yet = story.get("not_yet")
    if not not_yet:
        return []

    does = story.get("does", "")
    checked = story.get("checked", {})
    test_count = checked.get("count", 0)

    # Three distinct angles, each a full draft with four components.
    draft_texts: List[str] = []

    # Angle 1: the problem it solves
    draft_texts.append(
        f"I'm building Office in the open to solve a real problem: {does}. "
        f"It does not yet {not_yet[0].lower()}. "
        f"Tested with {test_count} test functions."
    )

    # Angle 2: how Office's free workers built it
    draft_texts.append(
        f"Office is built by free workers in the open, no agency needed. "
        f"It {does.lower()}. "
        f"It does not yet {not_yet[0].lower()}. "
        f"Tested with {test_count} test functions."
    )

    # Angle 3: what is still missing
    missing = not_yet[1] if len(not_yet) > 1 else not_yet[0]
    draft_texts.append(
        f"We're not there yet: {missing.lower()}. "
        f"So far it {does.lower()}. "
        f"It also does not yet {not_yet[0].lower()}. "
        f"Tested with {test_count} test functions."
    )

    # Trim each draft to the character limit and attach the label.
    result: List[Dict[str, str]] = []
    for i in range(min(count, len(draft_texts))):
        text = draft_texts[i]
        if len(text) > MAX_CHARS:
            text = text[:MAX_CHARS].rsplit(" ", 1)[0]
        result.append({"text": text, "label": LABEL})
    return result


def check(text: str) -> List[str]:
    """Return a list of problem strings found in *text*.

    Problems detected (in this order): too long, a link, an @-mention,
    banned words.
    """
    problems: List[str] = []

    if len(text) > MAX_CHARS:
        problems.append("too long")

    lowered = text.lower()
    if "http" in lowered:
        problems.append("has link")

    if "@" in text:
        problems.append("has @-mention")

    for word in BANNED_WORDS:
        if word in lowered:
            problems.append(f"banned word: {word}")

    return problems
