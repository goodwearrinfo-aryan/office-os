"""Tests for owner_mind module."""
import pytest
from pathlib import Path

from office_os.agency.owner_mind import (
    _decisions_store,
    _guide_path,
    _read_guide,
    _shared_words,
    closest,
    brief,
    suggest,
    public_safe,
)


def test_closest_returns_k_closest_decisions_same_kind(office, tmp_path):
    store = _decisions_store(office)
    # add three decisions: two same kind, one different
    d1 = store.add({"kind": "upgrade", "title": "upgrade invoice", "choice": "use new lib"})
    d2 = store.add({"kind": "upgrade", "title": "upgrade billing", "choice": "refactor"})
    d3 = store.add({"kind": "watch", "title": "watch payments", "choice": "ignore"})

    res = closest(office, "upgrade invoice", "upgrade", k=2)
    assert len(res) == 2
    # same kind first, then shared words
    assert res[0]["id"] == d1["id"]
    assert res[1]["id"] == d2["id"]


def test_closest_returns_k_closest_decisions_shared_words(office, tmp_path):
    store = _decisions_store(office)
    d1 = store.add({"kind": "upgrade", "title": "upgrade invoice", "choice": "use new lib"})
    d2 = store.add({"kind": "upgrade", "title": "upgrade billing", "choice": "refactor"})
    d3 = store.add({"kind": "watch", "title": "watch payments", "choice": "ignore"})

    # job title shares one word with d2 ("upgrade") and two with d1 ("upgrade", "invoice")
    res = closest(office, "upgrade invoice", "upgrade", k=3)
    assert len(res) == 3
    assert res[0]["id"] == d1["id"]
    assert res[1]["id"] == d2["id"]
    assert res[2]["id"] == d3["id"]


def test_brief_uses_guide_when_present(office, tmp_path):
    # write a guide file
    guide_path = _guide_path(office)
    guide_path.parent.mkdir(parents=True, exist_ok=True)
    guide_path.write_text("Think like an owner.\n", encoding="utf-8")

    store = _decisions_store(office)
    d1 = store.add({"kind": "upgrade", "title": "upgrade invoice", "choice": "use new lib"})

    text = brief(office, "upgrade invoice", "upgrade")
    assert "Think like an owner." in text
    assert "Past decisions:" in text
    assert str(d1["id"]) in text
    assert "upgrade invoice" in text
    assert "use new lib" in text
    assert "Rule: say which past choice you followed" in text


def test_brief_skips_guide_when_absent(office, tmp_path):
    # ensure guide file does not exist
    guide_path = _guide_path(office)
    if guide_path.exists():
        guide_path.unlink()

    store = _decisions_store(office)
    d1 = store.add({"kind": "upgrade", "title": "upgrade invoice", "choice": "use new lib"})

    text = brief(office, "upgrade invoice", "upgrade")
    assert "Think like an owner." not in text
    assert "Past decisions:" in text
    assert str(d1["id"]) in text
    assert "Rule: say which past choice you followed" in text


def test_suggest_returns_no_approval(office, tmp_path):
    store = _decisions_store(office)
    d1 = store.add({"kind": "upgrade", "title": "upgrade invoice", "choice": "use new lib"})

    res = suggest(office, "upgrade invoice", "upgrade")
    assert res["approval"] is False
    assert res["followed"] == d1["id"]
    assert res["suggestion"] == "use new lib"


def test_suggest_asks_aryan_when_no_close_match(office, tmp_path):
    store = _decisions_store(office)
    # add a decision of different kind
    store.add({"kind": "watch", "title": "watch payments", "choice": "ignore"})

    res = suggest(office, "upgrade invoice", "upgrade")
    assert res["approval"] is False
    assert res["followed"] is None
    assert res["suggestion"] == "Ask Aryan"


def test_public_safe_removes_reasons_and_choices():
    text = "Line 1\nReason: secret\nLine 2\nChoice: option A\nLine 3"
    safe = public_safe(text)
    assert "Reason: secret" not in safe
    assert "Choice: option A" not in safe
    assert "Line 1" in safe
    assert "Line 2" in safe
    assert "Line 3" in safe


def test_public_safe_removes_private_entries():
    text = "Public line\n[private] hidden\nAnother public"
    safe = public_safe(text)
    assert "[private] hidden" not in safe
    assert "Public line" in safe
    assert "Another public" in safe


def test_shared_words_counts_case_insensitive():
    assert _shared_words("Upgrade Invoice", "upgrade invoice") == 2
    assert _shared_words("Upgrade", "invoice") == 0
    assert _shared_words("", "anything") == 0
    assert _shared_words("a b c", "b c d") == 2


def test_closest_handles_k_zero(office, tmp_path):
    store = _decisions_store(office)
    store.add({"kind": "upgrade", "title": "upgrade invoice", "choice": "use new lib"})
    res = closest(office, "upgrade invoice", "upgrade", k=0)
    assert res == []


def test_closest_handles_k_greater_than_decisions(office, tmp_path):
    store = _decisions_store(office)
    store.add({"kind": "upgrade", "title": "upgrade invoice", "choice": "use new lib"})
    res = closest(office, "upgrade invoice", "upgrade", k=5)
    assert len(res) == 1


def test_closest_handles_empty_decisions(office, tmp_path):
    res = closest(office, "upgrade invoice", "upgrade", k=3)
    assert res == []


def test_closest_handles_kind_not_present(office, tmp_path):
    store = _decisions_store(office)
    store.add({"kind": "watch", "title": "watch payments", "choice": "ignore"})
    res = closest(office, "upgrade invoice", "upgrade", k=3)
    assert len(res) == 1
    assert res[0]["kind"] == "watch"


def test_read_guide_unreadable(office, tmp_path):
    # point to a non-existent file
    path = Path("/non/existent/guide.md")
    assert _read_guide(path) == ""


def test_public_safe_non_string_input():
    assert public_safe(123) == "123"
    assert public_safe(None) == "None"
    assert public_safe(["a", "b"]) == "['a', 'b']"
