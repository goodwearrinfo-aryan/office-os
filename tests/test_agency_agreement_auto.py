"""Tests for office_os.agency.agreement.checklist."""

import pytest

from office_os.agency.agreement import checklist


def test_checklist_returns_list_of_strings(office):
    """checklist returns a list of strings."""
    result = checklist(office)
    assert isinstance(result, list)
    assert all(isinstance(item, str) for item in result)


def test_checklist_ends_with_not_legal_advice(office):
    """The last item is exactly 'Not legal advice'."""
    result = checklist(office)
    assert result[-1] == "Not legal advice"


def test_checklist_has_expected_items(office):
    """All required topics are present in the checklist."""
    result = checklist(office)
    expected = [
        "Scope of work",
        "Data handling",
        "Who owns the code",
        "Approvals",
        "Support hours",
        "Ending the pilot",
        "Not legal advice",
    ]
    assert result == expected


def test_checklist_accepts_any_offer_object(tmp_path):
    """checklist does not inspect the offer argument; any object works."""
    class Dummy:
        pass

    result = checklist(Dummy())
    assert result[-1] == "Not legal advice"


def test_checklist_returns_new_list_each_call(office):
    """Each call returns a new list instance."""
    first = checklist(office)
    second = checklist(office)
    assert first is not second
    assert first == second
