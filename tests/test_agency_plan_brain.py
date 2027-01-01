from __future__ import annotations

import json
import pytest
from office_os.agency.plan_brain import (
    set_rule,
    rule,
    suggest,
    decide,
    plan_of,
    page,
    _is_always_free,
    _always_free_reason,
)


def test_set_rule_and_rule(office):
    """Saving a rule truncates at 500 chars and rule() returns it."""
    long_text = "x" * 600
    set_rule(office, long_text)
    assert rule(office) == "x" * 500
    set_rule(office, "short")
    assert rule(office) == "short"


def test_suggest_always_free_kill_switch(office):
    """Kill switch is always free even if model says paid."""
    features = [
        {"key": "kill-switch", "title": "Kill switch", "what": "Stops everything"},
        {"key": "reports", "title": "Daily reports", "what": "Summaries"},
    ]

    def model_says_paid(prompt: str) -> str:
        return json.dumps([
            {"key": "kill-switch", "plan": "paid", "why": "It is powerful", "risk": "Loss of control"},
            {"key": "reports", "plan": "free", "why": "Low cost", "risk": "None"},
        ])

    out = suggest(office, features, model_says_paid)
    # kill-switch must be free with fixed reason
    ks = next(item for item in out if item["key"] == "kill-switch")
    assert ks["plan"] == "free"
    assert ks["why"] == _always_free_reason(features[0])
    # reports follows model
    rp = next(item for item in out if item["key"] == "reports")
    assert rp["plan"] == "free"
    assert rp["why"] == "Low cost"


def test_suggest_broken_answer(office):
    """Non-JSON or exception from ask -> all non-always-free become 'ask'."""
    features = [
        {"key": "demo", "title": "Demo mode", "what": "Try Office"},
        {"key": "billing", "title": "Billing", "what": "Invoices"},
    ]

    def bad_model(prompt: str) -> str:
        return "not json"

    out = suggest(office, features, bad_model)
    demo = next(item for item in out if item["key"] == "demo")
    bill = next(item for item in out if item["key"] == "billing")
    assert demo["plan"] == "free"  # always free
    assert bill["plan"] == "ask"
    assert bill["why"] == "Not sure, please choose"

    # exception from ask
    def raising_model(prompt: str) -> str:
        raise RuntimeError("model down")

    out2 = suggest(office, features, raising_model)
    bill2 = next(item for item in out2 if item["key"] == "billing")
    assert bill2["plan"] == "ask"


def test_decide_permission_error(office):
    """Only by='owner' is accepted."""
    with pytest.raises(PermissionError):
        decide(office, "billing", "paid", by="assistant")
    with pytest.raises(PermissionError):
        decide(office, "billing", "free", by="model")


def test_decide_saves_and_wins_over_suggestion(office):
    """Owner's decision is saved and overrides later suggestions."""
    features = [{"key": "billing", "title": "Billing", "what": "Invoices"}]

    # First, no decision -> suggest returns ask (no rule, no model)
    def any_model(prompt: str) -> str:
        return json.dumps([{"key": "billing", "plan": "paid", "why": "Model likes paid", "risk": "Revenue loss"}])

    out1 = suggest(office, features, any_model)
    assert out1[0]["plan"] == "paid"

    # Owner decides free
    decide(office, "billing", "free", by="owner")

    # New suggestion must return owner's choice
    out2 = suggest(office, features, any_model)
    assert out2[0]["plan"] == "free"
    assert out2[0]["why"] == "Owner decided"

    # plan_of reflects owner's decision
    assert plan_of(office, "billing") == "free"


def test_plan_of(office):
    """plan_of returns free, paid, or undecided based on owner decisions and always-free."""
    features = [
        {"key": "kill-switch", "title": "Kill switch", "what": "Stops everything"},
        {"key": "billing", "title": "Billing", "what": "Invoices"},
        {"key": "reports", "title": "Reports", "what": "Summaries"},
    ]

    # Always free
    assert plan_of(office, "kill-switch") == "free"

    # Undecided initially
    assert plan_of(office, "billing") == "undecided"
    assert plan_of(office, "reports") == "undecided"

    # Owner decides paid for billing
    decide(office, "billing", "paid", by="owner")
    assert plan_of(office, "billing") == "paid"

    # Owner decides free for reports
    decide(office, "reports", "free", by="owner")
    assert plan_of(office, "reports") == "free"


def test_page(office):
    """page returns markdown with three sections and empty-state lines."""
    # No decisions yet
    md = page(office)
    assert "## Free" in md
    assert "## Paid" in md
    assert "## Waiting for you" in md
    # Each section has an empty-state line
    assert "_No features yet._" in md

    # Add an always-free and an owner decision
    decide(office, "billing", "paid", by="owner")
    md2 = page(office)
    assert "billing" in md2
    assert "Paid" in md2
    # Free section should list always-free features (kill-switch, demo, etc.)
    # We can't know exact list, but ensure structure
    assert "## Free" in md2
    assert "## Paid" in md2
    assert "## Waiting for you" in md2


def test_always_free_keywords(office):
    """Features with safety, undo, kill switch, approval, export, delete, demo are always free."""
    always = [
        {"key": "safety-check", "title": "Safety check", "what": ""},
        {"key": "undo-button", "title": "Undo button", "what": ""},
        {"key": "kill-switch", "title": "Kill switch", "what": ""},
        {"key": "approvals", "title": "Approvals for one person", "what": ""},
        {"key": "export-data", "title": "Export your data", "what": ""},
        {"key": "delete-data", "title": "Delete your data", "what": ""},
        {"key": "demo-mode", "title": "Demo mode", "what": ""},
    ]
    for f in always:
        assert _is_always_free(f) is True, f"{f['key']} should be always free"

    not_always = [
        {"key": "billing", "title": "Billing", "what": ""},
        {"key": "reports", "title": "Reports", "what": ""},
    ]
    for f in not_always:
        assert _is_always_free(f) is False, f"{f['key']} should not be always free"


def test_suggest_respects_saved_rule(office):
    """Owner's rule is included in the prompt to the model."""
    set_rule(office, "Only free for solo users")
    features = [{"key": "billing", "title": "Billing", "what": "Invoices"}]

    captured = {}

    def capture_model(prompt: str) -> str:
        captured["prompt"] = prompt
        return json.dumps([{"key": "billing", "plan": "paid", "why": "Model", "risk": "Risk"}])

    suggest(office, features, capture_model)
    assert "Only free for solo users" in captured["prompt"]
    assert "Billing" in captured["prompt"]
