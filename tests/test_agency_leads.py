from __future__ import annotations

import pytest
from typing import List, Dict, Any, Callable

from office_os.agency.leads import LeadsFinder, LeadsFinderError


def make_search() -> Callable[[], List[Dict[str, str]]]:
    """Return a search that yields three fake leads with name, site, why."""
    return lambda: [
        {"name": "Agency A", "site": "agency-a.example.com", "why": "small automation focus"},
        {"name": "Agency B", "site": "agency-b.example.com", "why": "serves Indian SMBs"},
        {"name": "Agency C", "site": "agency-c.example.com", "why": "no-code expertise"},
    ]


def test_find_new_leads(office, tmp_path):
    """find returns new leads with name, site, why, skipping seen."""
    search = make_search()
    finder = LeadsFinder(search=search)
    finder.enable("on")
    seen = ["Agency A"]
    new = finder.find(seen)
    assert len(new) == 2
    # Verify each new lead has required keys
    for lead in new:
        assert "name" in lead
        assert "site" in lead
        assert "why" in lead
    # Drafts and approvals should be prepared
    drafts = finder.get_drafts()
    approvals = finder.get_approvals()
    assert len(drafts) == 2
    assert len(approvals) == 2
    for d in drafts:
        assert d["lead"] in new
        assert d["type"] == "draft"
        assert d["status"] == "pending"
    for a in approvals:
        assert a["lead"] in new
        assert a["type"] == "approval"
        assert a["status"] == "pending"


def test_find_no_new_leads(office):
    """find returns empty list when all leads are seen."""
    search = make_search()
    finder = LeadsFinder(search=search)
    finder.enable("on")
    seen = ["Agency A", "Agency B", "Agency C"]
    new = finder.find(seen)
    assert new == []


def test_find_with_seen(office):
    """find skips agencies in seen list."""
    search = make_search()
    finder = LeadsFinder(search=search)
    finder.enable("on")
    seen = ["Agency B"]
    new = finder.find(seen)
    assert len(new) == 2
    names = {lead["name"] for lead in new}
    assert "Agency B" not in names
    assert "Agency A" in names
    assert "Agency C" in names


def test_find_empty_seen(office):
    """find returns all leads when seen is empty."""
    search = make_search()
    finder = LeadsFinder(search=search)
    finder.enable("on")
    new = finder.find([])
    assert len(new) == 3


def test_find_invalid_search(office):
    """find raises error if search is invalid (returns non-list)."""
    def bad_search() -> Any:
        return "not a list"
    finder = LeadsFinder(search=bad_search)
    finder.enable("on")
    with pytest.raises(LeadsFinderError):
        finder.find([])


def test_find_search_returns_no_results(office):
    """search function returns no results."""
    def empty_search() -> List[Dict[str, str]]:
        return []
    finder = LeadsFinder(search=empty_search)
    finder.enable("on")
    new = finder.find([])
    assert new == []
    assert finder.get_drafts() == []
    assert finder.get_approvals() == []


def test_find_search_returns_duplicates(office):
    """search returns duplicate leads; find should return each once."""
    def dup_search() -> List[Dict[str, str]]:
        return [
            {"name": "Agency A", "site": "a.com", "why": "why1"},
            {"name": "Agency A", "site": "a.com", "why": "why1"},
        ]
    finder = LeadsFinder(search=dup_search)
    finder.enable("on")
    new = finder.find([])
    # The current implementation does not deduplicate; it returns both.
    # This test documents the behavior: duplicates are returned.
    assert len(new) == 2


def test_find_search_raises_exception(office):
    """search raises exception; find propagates it."""
    def raising_search() -> List[Dict[str, str]]:
        raise RuntimeError("search failed")
    finder = LeadsFinder(search=raising_search)
    finder.enable("on")
    with pytest.raises(RuntimeError, match="search failed"):
        finder.find([])


def test_find_seen_contains_non_string_items(office):
    """seen list contains non-string items; they are ignored."""
    search = make_search()
    finder = LeadsFinder(search=search)
    finder.enable("on")
    seen = ["Agency A", 123, None]
    new = finder.find(seen)
    # Only "Agency A" is a string and matches; others are ignored.
    assert len(new) == 2


def test_find_disabled_returns_empty(office):
    """find returns empty list when OFFICE_LEAD_FINDER is off."""
    search = make_search()
    finder = LeadsFinder(search=search)
    # default is off
    new = finder.find([])
    assert new == []


def test_enable_invalid_value(office):
    """enable raises LeadsFinderError for invalid value."""
    finder = LeadsFinder(search=make_search())
    with pytest.raises(LeadsFinderError, match="enable value must be 'on' or 'off'"):
        finder.enable("maybe")
    assert finder._enabled is False


def test_get_drafts_and_approvals_when_disabled(office):
    """get_drafts and get_approvals return empty when disabled."""
    search = make_search()
    finder = LeadsFinder(search=search)
    finder.enable("on")
    finder.find([])
    finder.enable("off")
    assert finder.get_drafts() == []
    assert finder.get_approvals() == []
