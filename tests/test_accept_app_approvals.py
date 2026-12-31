"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import json

import pytest

app_approvals = pytest.importorskip("office_os.app_approvals")

CHECKS = [
    {"id": 7, "source": "whatsapp", "action": "whatsapp.send", "summary": "Reply to a customer", "risk": "medium",
     "status": "pending", "created_at": 200.0, "args": {"to": "+00 000", "text": "Your parcel left today."}},
    {"id": 6, "source": "accounting", "action": "books.post", "summary": "Record 12 entries", "risk": "low",
     "status": "approved", "created_at": 100.0, "args": {}},
]
DRAFTS = [{"id": 1, "task_id": "dt-1", "task_title": "Invoice INV-104", "kind": "email",
           "to_addr": "sample@example.com", "cc": "books@example.com", "subject": "Reminder", "body": "A gentle reminder.", "revision": 3, "status": "waiting", "created_at": 300.0}]
QUESTIONS = [{"id": "dt-9", "title": "Pick a courier", "question": "Which courier?", "options": ["A", "B"],
              "state": "ready", "created_at": 50.0}]


def cards():
    return app_approvals.cards(CHECKS, DRAFTS, QUESTIONS)


def test_everything_that_waits_is_in_one_list_newest_first():
    assert [c["ref"] for c in cards()] == ["draft:1", "check:7", "question:dt-9"]
    first = cards()[0]
    assert first == {"ref": "draft:1", "kind": "message", "title": "Invoice INV-104", "from": "Dost",
                     "to": "sample@example.com, cc books@example.com", "text": "A gentle reminder.", "revision": 3,
                     "warning": "Goes to someone outside", "can_edit": True, "options": []}
    assert cards()[1]["warning"] == "Goes to someone outside" and cards()[1]["text"] == "Your parcel left today."
    assert cards()[1]["revision"] == app_approvals.fingerprint(CHECKS[0])
    assert cards()[2]["kind"] == "question" and cards()[2]["options"] == ["A", "B"]


@pytest.mark.parametrize("action,outside", [("whatsapp.send", True), ("reminder.send", True), ("whatsapp.template", True),
                                            ("call.back", True), ("crm.sync", True), ("ledger.post", False),
                                            ("close.lock", False), ("something.new", True)])
def test_a_step_that_leaves_office_says_so(action, outside):
    (card,) = app_approvals.cards([dict(CHECKS[0], action=action)], [], [])
    assert card["warning"] == ("Goes to someone outside" if outside else "")   # an unknown step warns too


def test_fingerprint_changes_when_the_words_change():
    other = json.loads(json.dumps(CHECKS[0]))
    other["args"]["text"] = "Something else"
    assert app_approvals.fingerprint(other) != app_approvals.fingerprint(CHECKS[0])
    assert app_approvals.fingerprint(dict(CHECKS[0], status="approved")) == app_approvals.fingerprint(CHECKS[0])


def test_a_yes_counts_only_for_what_was_shown():
    card = cards()[0]
    assert app_approvals.problem(card, "allow", revision=3) == ""
    assert app_approvals.problem(card, "allow", revision=2) == "This changed after you opened it. Read it again."
    assert app_approvals.problem(None, "allow", revision=3) == "This no longer waits for you."
    assert app_approvals.problem(card, "maybe", revision=3) == "Choose Allow or Decline."
    assert app_approvals.problem(cards()[2], "allow", revision=None) == "Pick one of the answers."
    assert app_approvals.problem(cards()[2], "B", revision=None) == ""


def test_ten_seconds_to_undo():
    assert app_approvals.HOLD == 10
    assert app_approvals.may_undo(decided_at=100.0, now=109.9) is True
    assert app_approvals.may_undo(decided_at=100.0, now=110.0) is False
    assert app_approvals.ready_to_run(decided_at=100.0, now=109.9) is False
    assert app_approvals.ready_to_run(decided_at=100.0, now=110.0) is True
