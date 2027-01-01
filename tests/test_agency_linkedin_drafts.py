"""Tests for office_os.agency.linkedin_drafts."""
from __future__ import annotations

import pytest

from office_os.agency.linkedin_drafts import (
    MAX_CHARS,
    BANNED_WORDS,
    DRAFT_LABEL,
    drafts,
    _angle_problem_solved,
    _angle_free_workers,
    _angle_still_missing,
    _assemble,
    check,
)


def _sample_story() -> dict:
    """A valid demo story with not_yet lines."""
    return {
        "title": "Invoice Builder",
        "does": "creates invoices from emails",
        "not_yet": [
            "send invoices automatically",
            "handle attachments",
        ],
        "checked": {"count": 5, "names": ["test_create_invoice", "test_parse_email"]},
    }


def test_drafts_returns_three_from_story(office, tmp_path):
    """drafts returns up to count drafts with correct structure and varied angles."""
    story = _sample_story()
    result = drafts(story, count=3)

    assert len(result) == 3
    for draft in result:
        assert "text" in draft and "label" in draft
        assert draft["label"] == DRAFT_LABEL
        assert len(draft["text"]) <= MAX_CHARS
        # Each draft should contain the test count from the story
        assert "5 test function(s)" in draft["text"]
        # Should be first person as Aryan building Office in the open
        assert any(
            phrase in draft["text"]
            for phrase in ("I built", "Office's free workers", "This is a step forward")
        )
    # Angles should vary: check that openings are different
    openings = [d["text"].split(".")[0] for d in result]
    assert len(set(openings)) == 3


def test_drafts_refuses_story_without_not_yet(office, tmp_path):
    """drafts returns [] when story has no not_yet lines."""
    story = _sample_story()
    story["not_yet"] = []
    assert drafts(story, count=3) == []


def test_drafts_count_one(office, tmp_path):
    """drafts with count=1 returns exactly one draft."""
    story = _sample_story()
    result = drafts(story, count=1)
    assert len(result) == 1


def test_drafts_count_zero(office, tmp_path):
    """drafts with count=0 returns empty list."""
    story = _sample_story()
    assert drafts(story, count=0) == []


def test_check_too_long(office, tmp_path):
    """check flags text longer than MAX_CHARS."""
    long_text = "x" * (MAX_CHARS + 1)
    problems = check(long_text)
    assert "too long" in problems


def test_check_has_link(office, tmp_path):
    """check flags a link in the text."""
    text = "Check out https://example.com for more."
    problems = check(text)
    assert "link" in problems


def test_check_has_at(office, tmp_path):
    """check flags an @-mention in the text."""
    text = "Hello @user, thanks."
    problems = check(text)
    assert "@mention" in problems


def test_check_forbidden_words(office, tmp_path):
    """check flags banned marketing words."""
    for word in BANNED_WORDS:
        text = f"This is {word} stuff."
        problems = check(text)
        assert "banned_word" in problems


def test_check_number_not_from_story(office, tmp_path):
    """check flags a number not from the story's test count."""
    text = "We have 42 users."
    problems = check(text)
    assert "number_not_from_story" in problems


def test_check_multiple_issues(office, tmp_path):
    """check returns multiple problems when present."""
    text = "This is guaranteed and has 99 users. https://link.com @mention"
    problems = check(text)
    assert "banned_word" in problems
    assert "number_not_from_story" in problems
    assert "link" in problems
    assert "@mention" in problems
    # Length is under MAX_CHARS, so not included


def test_angle_problem_solved_structure(office, tmp_path):
    """_angle_problem_solved produces a draft with four parts."""
    story = _sample_story()
    text = _angle_problem_solved(
        story["title"],
        story["does"],
        story["not_yet"],
        story["checked"]["count"],
        0,
    )
    assert "I built this to solve a real problem I had." in text
    assert "creates invoices from emails" in text
    assert "does not send invoices automatically yet." in text
    assert "Checked with 5 test function(s) on made-up data." in text


def test_angle_free_workers_structure(office, tmp_path):
    """_angle_free_workers produces a draft with four parts."""
    story = _sample_story()
    text = _angle_free_workers(
        story["title"],
        story["does"],
        story["not_yet"],
        story["checked"]["count"],
        1,
    )
    assert "Office's free workers put this together in the open." in text
    assert "creates invoices from emails" in text
    assert "does not handle attachments yet." in text
    assert "Checked with 5 test function(s) on made-up data." in text


def test_angle_still_missing_structure(office, tmp_path):
    """_angle_still_missing produces a draft with four parts."""
    story = _sample_story()
    text = _angle_still_missing(
        story["title"],
        story["does"],
        story["not_yet"],
        story["checked"]["count"],
        0,
    )
    assert "This is a step forward, but there is more to do." in text
    assert "creates invoices from emails" in text
    assert "does not send invoices automatically yet." in text
    assert "Checked with 5 test function(s) on made-up data." in text


def test_assemble_adds_hashtags_within_limit(office, tmp_path):
    """_assemble adds hashtags when total length permits."""
    opening = "Opening."
    body = "Body."
    missing = "Missing."
    tested = "Tested."
    text = _assemble(opening, body, missing, tested)
    assert text.endswith(" #Office #OpenSource")
    assert len(text) <= MAX_CHARS


def test_assemble_omits_hashtags_when_over_limit(office, tmp_path):
    """_assemble omits hashtags when they would exceed MAX_CHARS."""
    # Create a base text that is within MAX_CHARS but adding hashtags would exceed.
    # Hashtags are " #Office #OpenSource" (18 chars). So we need text length in [1283, 1300].
    # Let's make the assembled text without hashtags be 1290.
    base_len = 1290 - len("Opening. Body. Missing. Tested.") + len("Opening.")  # not needed, we'll just craft strings
    # We'll create an opening that makes the total 1290.
    # The fixed parts: " Body. Missing. Tested." = 1+5+1+8+1+7 = 23
    # So opening should be 1290 - 23 = 1267 chars.
    opening = "x" * 1267
    body = "Body."
    missing = "Missing."
    tested = "Tested."
    text = _assemble(opening, body, missing, tested)
    # Should not have hashtags because adding them would exceed MAX_CHARS
    assert not text.endswith(" #Office #OpenSource")
    assert len(text) <= MAX_CHARS


def test_assemble_exact_boundary(office, tmp_path):
    """_assemble respects MAX_CHARS exactly at boundary."""
    # Create a text that is exactly MAX_CHARS without hashtags.
    # Fixed parts: " Body. Missing. Tested." = 23 chars.
    opening = "x" * (MAX_CHARS - 23)
    body = "Body."
    missing = "Missing."
    tested = "Tested."
    text = _assemble(opening, body, missing, tested)
    assert len(text) == MAX_CHARS
    assert not text.endswith(" #Office #OpenSource")


def test_check_at_mention_and_number(office, tmp_path):
    """check flags @mention and number not from story in same draft."""
    text = "Hello @user, we have 100 users."
    problems = check(text)
    assert "@mention" in problems
    assert "number_not_from_story" in problems
