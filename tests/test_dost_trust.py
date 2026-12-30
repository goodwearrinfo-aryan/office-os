import io

import pytest

from office_os import api, auth, dost, dost_api, dost_chat, dost_trust


def test_every_kind_starts_at_draft(office):
    d = dost_trust.describe(office, "Email replies")
    assert d == {"kind": "email replies", "level": "draft", "set_by_you": False, "owner_said": "",
                 "means": "I do the work; anything in your name waits as a draft",
                 "still_waits_for_you": list(dost_trust.STILL_WAITS)}


def test_levels_need_his_words(office):
    with pytest.raises(dost.DostError):
        dost_trust.set_level(office, "calendar", "do", "")
    with pytest.raises(dost.DostError):
        dost_trust.set_level(office, "calendar", "always", "sure")
    with pytest.raises(dost.DostError):
        dost_trust.set_level(office, "x", "do", "sure")
    d = dost_trust.set_level(office, "Calendar", "do", "just handle my calendar")
    assert d["level"] == "do" and d["owner_said"] == "just handle my calendar"
    assert dost_trust.set_level(office, "calendar", "draft", "draft it again")["level"] == "draft"
    assert [r["kind"] for r in dost_trust.levels(office)] == ["calendar"]


def test_a_kept_kind_only_suggests(office):
    dost_trust.set_level(office, "store work", "keep", "i'll handle the store")
    t = dost_trust.start(office, "store work", "Reprice the swimwear")
    assert t["state"] == "suggested" and t["updates"][-1]["text"] == "Kind: store work (keep)"
    u = dost_trust.start(office, "research", "Compare NIM models")
    assert u["state"] == "working"


def test_chat_sets_levels_only_on_clear_words(office):
    r = dost_chat.say(office, "just do research from now on")
    assert r["reply"] == ("Got it: research is now do (I just do the work). "
                          "Messages in your name still wait for your yes.")
    assert dost_chat.say(office, "I'll keep calendar")["reply"].startswith("Got it: calendar is now keep")
    assert dost_chat.say(office, "handoff email replies: draft")["reply"].startswith("Got it: email replies is now draft")
    dost_chat.say(office, "keep it short", think_fn=lambda *a, **k: {"text": "Sure.", "model": "nemo"})
    assert {r["kind"] for r in dost_trust.levels(office)} == {"research", "calendar", "email replies"}


def test_surfaces(office):
    bot = auth.Principal("dost-bot", frozenset({auth.READ, auth.SUBMIT}), "http")
    owner = auth.Principal("dost-owner", frozenset({auth.READ, auth.SUBMIT, auth.APPROVE}), "http")
    assert api.route(office, "POST", "/api/dost/handoff", {},
                     {"kind": "calendar", "level": "do", "owner_said": "do it"}, bot)[0] == 403
    assert api.route(office, "POST", "/api/dost/handoff", {},
                     {"kind": "calendar", "level": "keep", "owner_said": "mine"}, owner)[1]["level"] == "keep"
    assert api.route(office, "GET", "/api/dost/handoff", {"kind": "calendar"}, None)[1]["level"] == "keep"
    assert api.route(office, "POST", "/api/dost/tasks/start", {}, {"kind": "calendar", "title": "Move standup"},
                     bot)[1]["state"] == "suggested"
    out = io.StringIO()
    assert dost_api.cli(office, ["handoff"], out) == 0 and "calendar" in out.getvalue()
    out = io.StringIO()
    assert dost_api.cli(office, ["handoff", "research", "do", "--said", "go"], out) == 0
    assert out.getvalue() == "research: do (I just do the work).\n"


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
