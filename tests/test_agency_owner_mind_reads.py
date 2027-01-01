"""Tests for owner_mind reading decisions via decisions.py."""
from __future__ import annotations

import pytest

from office_os.agency.owner_mind import read_decisions, get_decision_by_id
from office_os.agency.decisions import record


def test_reads_two_decisions_from_file(office) -> None:
    """Writing two decisions via decisions.py makes them visible to read_decisions."""
    record(office, kind="hire", choice="yes", reason="good fit", job="engineer")
    record(office, kind="spend", choice="no", reason="budget", job="marketing")

    decisions = read_decisions(office)
    assert len(decisions) == 2
    # Each decision should have the keys from decisions.py entries
    for d in decisions:
        assert "id" in d
        assert "kind" in d
        assert "choice" in d
        assert "job" in d


def test_missing_file_returns_empty(office) -> None:
    """When decisions.jsonl does not exist, read_decisions returns an empty list."""
    decisions = read_decisions(office)
    assert decisions == []


def test_get_decision_by_id_returns_matching(office) -> None:
    """get_decision_by_id finds the decision with the given id."""
    rec1 = record(office, kind="hire", choice="yes", reason="good fit", job="engineer")
    rec2 = record(office, kind="spend", choice="no", reason="budget", job="marketing")

    found = get_decision_by_id(office, str(rec1["id"]))
    assert found is not None
    assert found["id"] == rec1["id"]
    assert found["kind"] == "hire"

    not_found = get_decision_by_id(office, "999")
    assert not_found is None
