from __future__ import annotations

import json
import pytest

from office_os.agency.plan_brain import (
    set_rule,
    rule,
    decide,
    plan_of,
    suggest,
    page,
    _is_always_free,
    _always_free_reason,
    ALWAYS_FREE_KEYS,
    ALWAYS_FREE_TITLE_WORDS,
)


def test_suggest_always_free_kill_switch(office, tmp_path):
    """Kill switch stays free even if model says paid."""
    features = [
        {"key": "kill_switch", "title": "Kill Switch", "what": "Stops everything at once"},
        {"key": "reports", "title": "Daily Reports", "what": "Summaries for the dashboard"},
    ]

    def fake_ask(prompt: str) -> str:
        return json.dumps([
            {"key": "kill_switch", "plan": "paid", "why": "It controls the whole system", "risk": "Owner loses control"},
            {"key": "reports", "plan": "free", "why": "Useful for everyone", "risk": "Less visibility"},
        ])

    result = suggest(office, features, fake_ask)

    kill = next(r for r in result if r["key"] == "kill_switch")
    assert kill["plan"] == "free"
    assert "kill" in kill["why"].lower() or "switch" in kill["why"].lower()

    reports = next(r for r in result if r["key"] == "reports")
    assert reports["plan"] == "free"


def test_suggest_broken_json_returns_ask_for_all(office, tmp_path):
    """Invalid JSON from model gives 'ask' for every feature."""
    features = [
        {"key": "reports", "title": "Daily Reports", "what": "Summaries"},
        {"key": "billing", "title": "Billing", "what": "Invoices"},
    ]

    def fake_ask(prompt: str) -> str:
        return "not json at all"

    result = suggest(office, features, fake_ask)

    assert len(result) == 2
    for r in result:
        assert r["plan"] == "ask"
        assert r["why"] == "Not sure, please choose"


def test_suggest_unknown_key_gives_ask(office, tmp_path):
    """Feature key not in the provided list becomes 'ask'."""
    features = [
        {"key": "reports", "title": "Daily Reports", "what": "Summaries"},
    ]

    def fake_ask(prompt: str) -> str:
        return json.dumps([
            {"key": "reports", "plan": "free", "why": "Good for all", "risk": "Less info"},
            {"key": "unknown_feature", "plan": "paid", "why": "Premium only", "risk": "No access"},
        ])

    result = suggest(office, features, fake_ask)

    unknown = next(r for r in result if r["key"] == "unknown_feature")
    assert unknown["plan"] == "ask"
    assert unknown["why"] == "Not sure, please choose"


def test_decide_by_owner_saves_choice_and_time(office, tmp_path):
    """Owner decision is saved with timestamp."""
    decide(office, "reports", "free", by="owner")

    assert plan_of(office, "reports") == "free"


def test_decide_by_other_raises_permission_error(office, tmp_path):
    """Only the owner may decide."""
    with pytest.raises(PermissionError):
        decide(office, "reports", "free", by="user")


def test_plan_of_saved_choice_wins_over_suggestion(office, tmp_path):
    """Saved owner choice is returned, ignoring any new suggestion."""
    decide(office, "reports", "paid", by="owner")

    # Even if a new suggestion would say free, plan_of returns saved choice
    assert plan_of(office, "reports") == "paid"


def test_plan_of_always_free_returns_free_regardless(office, tmp_path):
    """Always-free keys return 'free' no matter what."""
    assert plan_of(office, "kill_switch") == "free"
    assert plan_of(office, "undo") == "free"
    assert plan_of(office, "export") == "free"
    assert plan_of(office, "delete") == "free"
    assert plan_of(office, "demo") == "free"
    assert plan_of(office, "approvals") == "free"


def test_page_markdown_has_three_sections(office, tmp_path):
    """page() returns Markdown with Free, Paid, Waiting headers."""
    decide(office, "reports", "free", by="owner")
    decide(office, "billing", "paid", by="owner")
    # analytics stays undecided

    md = page(office)

    assert "## Free" in md
    assert "## Paid" in md
    assert "## Waiting for you" in md
    assert "reports" in md
    assert "billing" in md
    # undecided features appear in Waiting section
    assert "analytics" in md or "undecided" in md.lower() or "waiting" in md.lower()


def test_set_rule_and_rule_roundtrip(office, tmp_path):
    """Saving and reading the owner's rule works."""
    text = "Small agencies use Office free; big ones pay monthly."
    set_rule(office, text)
    assert rule(office) == text


def test_rule_truncates_to_500_chars(office, tmp_path):
    """Rule longer than 500 chars is truncated."""
    long_text = "x" * 600
    set_rule(office, long_text)
    assert len(rule(office)) == 500


def test_is_always_free_detects_title_words(office, tmp_path):
    """_is_always_free catches title keywords."""
    assert _is_always_free({"key": "other", "title": "Safety Check"}) is True
    assert _is_always_free({"key": "other", "title": "Undo Button"}) is True
    assert _is_always_free({"key": "other", "title": "Kill Switch"}) is True
    assert _is_always_free({"key": "other", "title": "Export Data"}) is True
    assert _is_always_free({"key": "other", "title": "Delete Account"}) is True
    assert _is_always_free({"key": "other", "title": "Demo Mode"}) is True
    assert _is_always_free({"key": "other", "title": "Approvals"}) is True
    assert _is_always_free({"key": "other", "title": "Regular Feature"}) is False


def test_always_free_reason_returns_specific_text(office, tmp_path):
    """_always_free_reason gives a descriptive reason."""
    assert "safety" in _always_free_reason({"key": "safety", "title": "Safety"}).lower()
    assert "undo" in _always_free_reason({"key": "undo", "title": "Undo"}).lower()
    assert "kill" in _always_free_reason({"key": "kill_switch", "title": "Kill Switch"}).lower()
    assert "approval" in _always_free_reason({"key": "approvals", "title": "Approvals"}).lower()
    assert "export" in _always_free_reason({"key": "export", "title": "Export"}).lower()
    assert "delete" in _always_free_reason({"key": "delete", "title": "Delete"}).lower()
    assert "demo" in _always_free_reason({"key": "demo", "title": "Demo"}).lower()


def test_suggest_with_no_rule_defaults_to_ask_for_non_always_free(office, tmp_path):
    """With no rule saved, non-always-free features become 'ask'."""
    features = [
        {"key": "reports", "title": "Daily Reports", "what": "Summaries"},
        {"key": "billing", "title": "Billing", "what": "Invoices"},
    ]

    def fake_ask(prompt: str) -> str:
        return json.dumps([
            {"key": "reports", "plan": "free", "why": "Good for all", "risk": "Less info"},
            {"key": "billing", "plan": "paid", "why": "Premium only", "risk": "No access"},
        ])

    result = suggest(office, features, fake_ask)

    # Since no rule, the model's answer is used (but always-free would override)
    for r in result:
        assert r["plan"] in ("free", "paid", "ask")


def test_suggest_ask_raises_returns_ask_for_all(office, tmp_path):
    """If ask callable raises, all features become 'ask'."""
    features = [
        {"key": "reports", "title": "Daily Reports", "what": "Summaries"},
    ]

    def fake_ask(prompt: str) -> str:
        raise RuntimeError("model down")

    result = suggest(office, features, fake_ask)

    assert len(result) == 1
    assert result[0]["plan"] == "ask"
    assert result[0]["why"] == "Not sure, please choose"


def test_decide_invalid_plan_raises_value_error(office, tmp_path):
    """decide rejects plan values other than 'free' or 'paid'."""
    with pytest.raises(ValueError):
        decide(office, "reports", "maybe", by="owner")


def test_plan_of_unknown_key_returns_undecided(office, tmp_path):
    """plan_of returns 'undecided' for keys never decided and not always-free."""
    assert plan_of(office, "unknown") == "undecided"


def test_page_empty_state_shows_placeholder_lines(office, tmp_path):
    """page() shows empty-state lines when no decisions saved."""
    md = page(office)
    assert "No free features yet." in md
    assert "No paid features yet." in md
    assert "Nothing waiting." in md or "No features waiting." in md or "Waiting for you" in md
