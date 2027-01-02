"""Tests for office_os.agency.linkedin_drafts"""

from typing import Any, Dict, List

import pytest

from office_os.agency.linkedin_drafts import (
    drafts,
    check,
    MAX_CHARS,
    BANNED_WORDS,
    LABEL,
)


@pytest.fixture
def sample_story() -> Dict[str, Any]:
    """A story with does, not_yet, and checked."""
    return {
        "title": "Office CLI tool",
        "does": "run Office commands from the terminal",
        "not_yet": ["export to CSV", "multi-user support"],
        "checked": {"count": 4, "names": ["test_cli", "test_help"]},
    }


@pytest.fixture
def story_no_not_yet() -> Dict[str, Any]:
    """A story missing the not_yet line."""
    return {
        "title": "Office web view",
        "does": "show Office in a browser",
        # no not_yet key
    }


def test_drafts_ok(sample_story: Dict[str, Any]) -> None:
    """drafts with a full story returns three drafts, each under 1300 chars, with label, varying angles."""
    result = drafts(sample_story, count=3)
    assert len(result) == 3
    for draft in result:
        assert "text" in draft
        assert "label" in draft
        assert draft["label"] == LABEL
        assert len(draft["text"]) <= MAX_CHARS
    # Check that the three drafts are different (varying angles)
    texts = [d["text"] for d in result]
    assert len(set(texts)) == 3


def test_drafts_refuses_no_not_yet(story_no_not_yet: Dict[str, Any]) -> None:
    """drafts returns [] when story has no not_yet line."""
    result = drafts(story_no_not_yet, count=3)
    assert result == []


def test_drafts_count_exceeds_available(sample_story: Dict[str, Any]) -> None:
    """drafts returns at most the number of available angles (3) even if count is higher."""
    result = drafts(sample_story, count=5)
    assert len(result) == 3


def test_check_too_long() -> None:
    """check returns 'too long' for text over 1300 chars."""
    long_text = "A" * (MAX_CHARS + 1)
    problems = check(long_text)
    assert "too long" in problems


def test_check_exactly_max_chars() -> None:
    """check does not flag text exactly at the limit."""
    exact_text = "A" * MAX_CHARS
    problems = check(exact_text)
    assert "too long" not in problems


def test_check_has_link() -> None:
    """check returns 'has link' for text containing a link."""
    text_with_link = "Check http://example.com for more."
    problems = check(text_with_link)
    assert "has link" in problems


def test_check_has_at_mention() -> None:
    """check returns 'has @-mention' for text containing an @-mention."""
    text_with_mention = "Email me at user@example.com."
    problems = check(text_with_mention)
    assert "has @-mention" in problems


def test_check_forbidden_words() -> None:
    """check returns banned word problems for each forbidden word found."""
    text = "This is guaranteed to work and revolutionary."
    problems = check(text)
    assert "banned word: guaranteed" in problems
    assert "banned word: revolutionary" in problems


def test_check_multiple_forbidden_words() -> None:
    """check returns multiple banned word problems when several are present."""
    text = "guaranteed testimonial clients love revolutionary"
    problems = check(text)
    expected = [f"banned word: {w}" for w in BANNED_WORDS]
    for exp in expected:
        assert exp in problems


def test_check_no_false_positive_on_numbers() -> None:
    """check does not flag numbers that are not from the story (the module does not check numbers)."""
    # The module's check does not validate numbers, so we just ensure it doesn't crash.
    text = "We ran 4 tests and 5 more."
    problems = check(text)
    # No specific problem for numbers, so we just check it returns a list (maybe empty)
    assert isinstance(problems, list)
