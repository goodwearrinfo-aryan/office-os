"""Tests for office_os/agency/agreement.py."""

import pytest

from office_os.agency.agreement import checklist


def test_checklist_includes_not_legal_advice(office):
    """The checklist must always end with the exact phrase "Not legal advice"."""
    items = checklist(office)
    assert items[-1] == "Not legal advice"


def test_checklist_items_are_short_and_plain(office):
    """All checklist items except the last one must be short, plain strings covering required topics."""
    items = checklist(office)
    # The last item is the legal disclaimer; the rest must be the six topics.
    expected_topics = {
        "Scope of work",
        "Data handling",
        "Who owns the code",
        "Approvals",
        "Support hours",
        "Ending the pilot",
    }
    # All items except the last must match the expected topics (order does not matter)
    actual_topics = set(items[:-1])
    assert actual_topics == expected_topics
    # Ensure each item is a short string (no newlines, no extra punctuation)
    for item in items[:-1]:
        assert isinstance(item, str)
        assert len(item) < 50
        assert not item.endswith(":") and not item.endswith("-")  # plain strings


def test_checklist_returns_new_list_each_call(office):
    """The function must return a new list; modifying the result does not affect other calls."""
    items1 = checklist(office)
    items2 = checklist(office)
    assert items1 is not items2  # different list objects
    # Verify content is identical
    assert items1 == items2
    # Ensure the list is mutable without side effects on subsequent calls
    items1.append("Extra item")
    assert len(items2) == 7  # original length unchanged
    assert len(items1) == 8  # after mutation
