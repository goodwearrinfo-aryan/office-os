"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import pytest

app_guard = pytest.importorskip("office_os.app_guard")

NOW = 1_000_000.0
PERSON = {"person": "owner@example.com", "role": "approver", "office": "acme", "via": "session", "signed_in_at": NOW - 3600}
CARD = {"ref": "check:7", "office": "acme", "asked_by": "worker:Nemotron #1", "warning": ""}


def why(person=None, card=None, **kw):
    return app_guard.why_not(dict(PERSON, **(person or {})), dict(CARD, **(card or {})), now=NOW, **kw)


def test_an_approver_may_decide():
    assert why() == "" and why({"role": "admin"}) == ""


@pytest.mark.parametrize("role", ["viewer", "operator", "", None, "owner "])
def test_other_roles_may_not(role):
    assert why({"role": role}) == "Only an approver of this office can allow or decline this."


@pytest.mark.parametrize("via", ["token", "mcp", "worker", "stdio", "", None])
def test_only_a_signed_in_person_counts(via):
    assert why({"via": via}) == "A yes has to come from a person who is signed in to the app."


def test_another_office_never_counts():
    assert why({"office": "globex"}) == "This belongs to another office."
    assert why({"office": None}) == "This belongs to another office."
    assert why(card={"office": None}) == "This belongs to another office."


def test_nobody_approves_their_own_ask():
    assert why(card={"asked_by": "Owner@Example.com"}) == "You asked for this, so someone else has to allow it."
    assert why(card={"asked_by": "Owner@Example.com"}, only_approver=True) == ""   # a one-person office still works


def test_a_big_step_needs_a_fresh_sign_in():
    card = {"warning": "Goes to someone outside"}
    assert why({"signed_in_at": NOW - 13 * 3600}, card) == "Sign in again first, because this one can't be taken back."
    assert why({"signed_in_at": NOW - 11 * 3600}, card) == ""
    assert why({"signed_in_at": NOW - 13 * 3600}) == ""


def test_the_record_names_who_and_where():
    r = app_guard.record(PERSON, CARD, "allow", device="phone", revision=3, now=NOW)
    assert r == {"at": NOW, "who": "owner@example.com", "office": "acme", "ref": "check:7", "decision": "allow",
                 "device": "phone", "revision": 3, "via": "session"}
    with pytest.raises(ValueError):
        app_guard.record(PERSON, CARD, "maybe", device="phone", revision=3, now=NOW)
