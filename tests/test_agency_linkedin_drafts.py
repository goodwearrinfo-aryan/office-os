"""Tests for LinkedIn draft writing. Drafts only; nothing is posted or sent."""
from __future__ import annotations

import pytest

from office_os.agency.linkedin_drafts import (
    LABEL,
    MAX_CHARS,
    _first_not_yet,
    check,
    drafts,
)


@pytest.fixture
def demo_story():
    """A made-up demo story with every field filled."""
    return {
        "title": "Bill reminder writer",
        "does": "Writes a reminder for an unpaid bill.",
        "not_yet": ["It waits for the owner's yes before anything happens."],
        "checked": {"count": 4, "names": ["reminder text", "empty bill"]},
    }


def test_drafts_basic(demo_story):
    made = drafts(demo_story, 3)
    assert len(made) == 3
    for draft in made:
        assert draft["label"] == LABEL
        assert LABEL in draft["text"]
        assert len(draft["text"]) < MAX_CHARS
        assert "Office" in draft["text"]
        assert "crew" not in draft["text"]


def test_drafts_count(demo_story):
    assert len(drafts(demo_story, 5)) == 3


def test_drafts_not_yet():
    story = {"title": "t", "does": "d", "not_yet": [], "checked": {"count": 1}}
    assert drafts(story, 3) == []


def test_drafts_angles_differ(demo_story):
    texts = [d["text"] for d in drafts(demo_story, 3)]
    assert len(set(texts)) == 3


def test_check_length():
    assert check("x" * (MAX_CHARS + 1)) == ["too long"]


def test_check_exactly_max_is_fine():
    assert check("x" * MAX_CHARS) == []


def test_check_link():
    assert check("see https://example.com") == ["a link"]


def test_check_at():
    assert check("ask @aryan about it") == ["an @-mention"]


def test_check_number(demo_story):
    assert check("it handled 12 bills") == ["a number not from the story"]


def test_check_number_from_story_is_fine(demo_story):
    assert check("I checked it with 4 test functions.", demo_story) == []


def test_check_forbidden_words():
    text = "This is guaranteed, a testimonial, clients love it, revolutionary."
    assert check(text) == ["guaranteed", "testimonial", "clients love", "revolutionary"]


def test_check_clean_text_is_fine(demo_story):
    text = ("Built in the open. " + _first_not_yet(demo_story)
            + " #buildinpublic #office")
    assert check(text, demo_story) == []


def test_check_too_many_hashtags():
    assert check("#a #b #c three tags") == ["too many hashtags"]


def test_check_two_hashtags_are_fine():
    assert check("#a #b two tags") == []
