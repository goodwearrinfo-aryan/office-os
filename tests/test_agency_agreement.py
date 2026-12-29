"""Tests for office_os/agency/agreement.py."""

import pytest
from office_os.agency.agreement import checklist


def test_checklist_includes_not_legal_advice(office):
    """The checklist must always end with the line 'Not legal advice'."""
    items = checklist(office)
    assert items[-1] == "Not legal advice"


def test_checklist_items_order(office):
    """Checklist items must appear in the required order."""
    expected = [
        "Scope of work",
        "Data handling",
        "Ownership of code",
        "Approvals",
        "Support hours",
        "Ending the pilot",
        "Not legal advice",
    ]
    assert checklist(office) == expected


def test_checklist_is_list(office):
    """The function must return a list."""
    assert isinstance(checklist(office), list)
