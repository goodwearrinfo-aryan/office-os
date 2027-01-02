"""Tests for office_os/agency/approvals_batch.py"""

from office_os.agency.approvals_batch import (
    rows,
    warning,
    approve_many,
)


def test_plain_sentences() -> None:
    """Check that simple actions map to the correct kind."""
    checks = [
        {
            "id": 1,
            "source": "whatsapp",
            "action": "post_update",
            "args": {},
            "summary": "Post a LinkedIn update about our new product",
            "risk": "high",
        },
        {
            "id": 2,
            "source": "pipeline",
            "action": "pay_invoice",
            "args": {},
            "summary": "pay the vendor invoice",
            "risk": "high",
        },
        {
            "id": 3,
            "source": "email",
            "action": "send_email",
            "args": {},
            "summary": "send the monthly report",
            "risk": "low",
        },
    ]
    out = rows(checks)
    assert out[0]["kind"] == "public_post"
    assert out[1]["kind"] == "money"
    assert out[2]["kind"] == "message"


def test_kinds_from_actions() -> None:
    """Verify kind mapping for all specified action/summary words."""
    checks = [
        {"id": 1, "source": "a", "action": "post", "args": {}, "summary": "publish article", "risk": "low"},
        {"id": 2, "source": "b", "action": "delete_user", "args": {}, "summary": "remove account", "risk": "high"},
        {"id": 3, "source": "c", "action": "pay_bill", "args": {}, "summary": "spend money on refund", "risk": "medium"},
        {"id": 4, "source": "d", "action": "merge_into_main", "args": {}, "summary": "merge to main branch", "risk": "high"},
        {"id": 5, "source": "e", "action": "send_message", "args": {}, "summary": "email the team", "risk": "low"},
        {"id": 6, "source": "f", "action": "archive", "args": {}, "summary": "store old data", "risk": "low"},
    ]
    out = rows(checks)
    assert out[0]["kind"] == "public_post"
    assert out[1]["kind"] == "delete"
    assert out[2]["kind"] == "money"
    assert out[3]["kind"] == "merge_main"
    assert out[4]["kind"] == "message"
    assert out[5]["kind"] == "other"


def test_warning_line() -> None:
    """Count risky kinds for the given ids and return a summary line."""
    checks = [
        {"id": 1, "source": "a", "action": "post_update", "args": {}, "summary": "Post a LinkedIn update", "risk": "high"},
        {"id": 2, "source": "b", "action": "merge_into_main", "args": {}, "summary": "merge to main", "risk": "medium"},
        {"id": 3, "source": "c", "action": "send_email", "args": {}, "summary": "email report", "risk": "low"},
        {"id": 4, "source": "d", "action": "pay_invoice", "args": {}, "summary": "pay vendor", "risk": "high"},
    ]
    out = rows(checks)
    # ids 1,2,4 are risky; 3 is not risky (message)
    w = warning(out, [1, 2, 3, 4])
    # Order of kinds in warning is insertion order (public_post, merge_main, money)
    assert w == "1 public post, 1 merge to main, 1 money"
    # No risky kinds
    assert warning(out, [3]) == ""
    # Empty ids
    assert warning(out, []) == ""


def test_select_all() -> None:
    """Approve all ids when by='owner' and no source blocking."""
    checks = [
        {"id": 1, "source": "pipeline", "action": "post_update", "args": {}, "summary": "Post a LinkedIn update", "risk": "high"},
        {"id": 2, "source": "email", "action": "send_report", "args": {}, "summary": "email the report", "risk": "medium"},
    ]
    out = rows(checks)
    result = approve_many([1, 2], out, lambda n, a, o, b: None, "owner", "owner")
    assert result["approved"] == [1, 2]
    assert result["skipped"] == []


def test_non_owner_refused() -> None:
    """Non-owner 'by' returns everything skipped."""
    checks = [
        {"id": 1, "source": "whatsapp", "action": "post_update", "args": {}, "summary": "Post a LinkedIn update", "risk": "high"},
    ]
    out = rows(checks)
    result = approve_many([1], out, lambda n, a, o, b: None, "owner", "admin")
    assert result["approved"] == []
    assert result["skipped"] == [1]


def test_unknown_ids_skipped() -> None:
    """Ids not present in rows are skipped."""
    checks = [
        {"id": 1, "source": "whatsapp", "action": "post_update", "args": {}, "summary": "Post a LinkedIn update", "risk": "high"},
    ]
    out = rows(checks)
    result = approve_many([1, 99], out, lambda n, a, o, b: None, "owner", "owner")
    assert result["approved"] == [1]
    assert result["skipped"] == [99]


def test_decide_called_once_per_approved() -> None:
    """Verify decide(n, True, owner_said, by) is called exactly once for each approved id."""
    called: list[tuple] = []

    def decide_stub(n: int, approved: bool, owner_said: str, by: str) -> None:
        called.append((n, approved, owner_said, by))

    checks = [
        {"id": 1, "source": "pipeline", "action": "post_update", "args": {}, "summary": "Post a LinkedIn update", "risk": "high"},
        {"id": 2, "source": "email", "action": "send_report", "args": {}, "summary": "email the report", "risk": "medium"},
    ]
    out = rows(checks)
    result = approve_many([1, 2], out, decide_stub, "owner said yes", "owner")
    assert result["approved"] == [1, 2]
    assert result["skipped"] == []
    assert len(called) == 2
    # Check each call was with the right id and arguments
    called_ids = [c[0] for c in called]
    assert 1 in called_ids
    assert 2 in called_ids
    for call in called:
        assert call[1] is True
        assert call[2] == "owner said yes"
        assert call[3] == "owner"


def test_source_blocking() -> None:
    """A check whose source equals 'by' is skipped."""
    checks = [
        {"id": 1, "source": "owner", "action": "post_update", "args": {}, "summary": "Post a LinkedIn update", "risk": "high"},
    ]
    out = rows(checks)
    result = approve_many([1], out, lambda n, a, o, b: None, "owner", "owner")
    assert result["approved"] == []
    assert result["skipped"] == [1]
