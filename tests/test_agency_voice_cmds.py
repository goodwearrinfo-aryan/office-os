"""Tests for office_os.agency.voice_cmds. Every outside call is injected."""
from __future__ import annotations

import pytest

from office_os.agency import voice_cmds as vc


def _recorder(box):
    """Return a callable that records what it was asked to do."""
    def call(*args):
        box.append(args)
    return call


def test_normalize_strips_punctuation_and_case():
    assert vc._normalize("  Ship It! ") == "ship it"
    assert vc._normalize("") == ""
    assert vc._normalize(None) == ""


def test_normalize_joins_apostrophe_words():
    assert vc._normalize("what's running") == "whats running"
    assert vc._normalize("kya chal raha hai?") == "kya chal raha hai"


def test_risky_extracts_action_and_target():
    assert vc._risky("ship the app") == ("ship", "app")
    assert vc._risky("merge it") == ("merge", None)
    assert vc._risky("delete the old report") == ("delete", "report")
    assert vc._risky("spend 500 on ads") == ("spend", "ads")


def test_risky_unknown_action_returns_none():
    assert vc._risky("hello there") == (None, None)
    assert vc._risky("") == (None, None)


def test_risky_ignores_hinglish_filler():
    assert vc._risky("ship kar do") == ("ship", None)


def test_filler_regex_matches_words():
    assert vc._FILLER.fullmatch("the")
    assert vc._FILLER.fullmatch("please")
    assert not vc._FILLER.fullmatch("report")


def test_stop_phrase_calls_freeze():
    calls = []
    out = vc.parse("stop everything", freeze=_recorder(calls))
    assert calls == [()]
    assert out == {"action": "stop", "target": None}


def test_stop_hinglish_phrase_calls_freeze():
    calls = []
    out = vc.parse("sab band karo", freeze=_recorder(calls))
    assert calls == [()]
    assert out["action"] == "stop"


def test_stop_without_freeze_does_not_crash():
    assert vc.parse("stop everything") == {"action": "stop", "target": None}


def test_status_phrase_reads_only():
    out = vc.parse("what's running", status=lambda: ["build-1", "deploy-2"])
    assert out["action"] == "status"
    assert out["target"] is None
    assert out["running"] == ["build-1", "deploy-2"]


def test_status_hinglish_phrase():
    out = vc.parse("kya chal raha hai", status=lambda: ["job-9"])
    assert out["action"] == "status"
    assert out["running"] == ["job-9"]


def test_status_without_status_callable_reads_nothing():
    out = vc.parse("whats running")
    assert out["action"] == "status"
    assert out["running"] == []


def test_status_does_not_ask_or_freeze():
    asked, calls = [], []
    vc.parse("what is running", ask=_recorder(asked), freeze=_recorder(calls),
             status=lambda: [])
    assert asked == []
    assert calls == []


def test_fix_build_phrase_is_safe():
    asked = []
    out = vc.parse("fix the build", ask=_recorder(asked))
    assert out == {"action": "fix", "target": "build"}
    assert asked == []


def test_fix_build_hinglish_phrase():
    assert vc.parse("build fix karo") == {"action": "fix", "target": "build"}


def test_fix_build_helper():
    assert vc._fix_build() == {"action": "fix", "target": "build"}


def test_risky_goes_through_ask():
    asked = []
    out = vc.parse("ship the app", ask=_recorder(asked))
    assert asked == [("ship", "app")]
    assert out == {"action": "ship", "target": "app", "pending": True,
                   "needs_target": False}


def test_risky_merge_it_asks_back_for_target():
    asked = []
    out = vc.parse("merge it", ask=_recorder(asked))
    assert asked == [("merge", None)]
    assert out["pending"] is True
    assert out["needs_target"] is True


def test_go_live_phrase_is_a_request():
    asked = []
    out = vc.parse("go live", ask=_recorder(asked))
    assert asked == [("deploy", None)]
    assert out["action"] == "deploy"
    assert out["pending"] is True


def test_go_live_hinglish_phrase_is_a_request():
    asked = []
    out = vc.parse("live karo", ask=_recorder(asked))
    assert asked == [("deploy", None)]


def test_risky_never_runs_without_ask():
    out = vc.parse("delete the old report")
    assert out == {"action": "delete", "target": "report", "pending": True,
                   "needs_target": False}


def test_risky_result_without_ask_stays_pending():
    out = vc._risky_result("spend", "ads", None)
    assert out["pending"] is True
    assert out["target"] == "ads"


def test_risky_result_with_ask_records_request():
    asked = []
    out = vc._risky_result("publish", "site-1", _recorder(asked))
    assert asked == [("publish", "site-1")]
    assert out["pending"] is True


def test_unknown_phrase_returns_none():
    assert vc.parse("hello there") is None
    assert vc.parse("") is None
    assert vc.parse(None) is None


def test_stop_helper_and_status_helper():
    assert vc._stop() == {"action": "stop", "target": None}
    assert vc._status(None) == {"action": "status", "target": None, "running": []}


def test_phrase_sets_are_not_empty():
    assert vc.STOP_PHRASES and vc.STATUS_PHRASES
    assert vc.FIX_BUILD_PHRASES and vc.GO_LIVE_PHRASES
    assert "merge" in vc.RISKY_ACTIONS


def test_settings_fixture_unused_but_available(office):
    assert office is not None
