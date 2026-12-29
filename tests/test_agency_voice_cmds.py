"""Tests for office_os.agency.voice_cmds."""
import pytest

from office_os.agency.voice_cmds import _RISKY, _PHRASES, _normalize, _target_for, parse


def test_normalize_lowercases_and_strips_punctuation():
    assert _normalize("  Ship IT! ") == "ship it"
    assert _normalize("kya chal raha hai?") == "kya chal raha hai"
    assert _normalize("What's   running") == "what's running"


def test_target_for_fix_needs_build(office):
    assert _target_for("fix", "fix the build") == "build"
    assert _target_for("fix", "fix it") == ""


def test_target_for_other_actions_is_empty(office):
    assert _target_for("ship", "ship it") == ""


def test_ship_asks_and_does_not_run(office):
    calls = []
    out = parse("ship it", ask=lambda a, t: calls.append((a, t)))
    assert out is None
    assert calls == [("ship", "")]


def test_merge_asks(office):
    calls = []
    out = parse("merge it", ask=lambda a, t: calls.append((a, t)))
    assert out is None
    assert calls == [("merge", "")]


def test_go_live_asks(office):
    calls = []
    out = parse("go live", ask=lambda a, t: calls.append((a, t)))
    assert out is None
    assert calls == [("live", "")]


def test_delete_asks(office):
    calls = []
    out = parse("delete the draft", ask=lambda a, t: calls.append((a, t)))
    assert out is None
    assert calls == [("delete", "")]


def test_spend_asks(office):
    calls = []
    out = parse("spend on ads", ask=lambda a, t: calls.append((a, t)))
    assert out is None
    assert calls == [("spend", "")]


def test_fix_build_is_safe(office):
    assert parse("fix the build") == {"action": "fix", "target": "build"}


def test_fix_unclear_target_is_reported(office):
    assert parse("fix it") == {"action": "fix", "target": ""}


def test_stop_everything_calls_freeze(office):
    calls = []
    out = parse("stop everything", freeze=lambda: calls.append("freeze"))
    assert calls == ["freeze"]
    assert out == {"action": "freeze", "target": "all"}


def test_stop_everything_hinglish(office):
    calls = []
    out = parse("band karo", freeze=lambda: calls.append("freeze"))
    assert calls == ["freeze"]
    assert out["action"] == "freeze"


def test_what_running_reads_only(office):
    out = parse("what's running", status=lambda: ["build-1", "deploy-2"])
    assert out == {"action": "status", "target": "running", "items": ["build-1", "deploy-2"]}


def test_what_running_hinglish(office):
    out = parse("kya chal raha hai", status=lambda: ["job-9"])
    assert out["action"] == "status"
    assert out["items"] == ["job-9"]


def test_status_never_asks(office):
    calls = []
    parse("what's running", ask=lambda a, t: calls.append((a, t)),
          status=lambda: ["job-9"])
    assert calls == []


def test_risky_without_ask_returns_none(office):
    assert parse("ship it") is None
    assert parse("merge it") is None
    assert parse("go live") is None
    assert parse("delete the draft") is None
    assert parse("spend on ads") is None


def test_risky_actions_are_all_in_set():
    assert {"ship", "merge", "delete", "spend", "live"} <= _RISKY


def test_risky_never_executes_directly(office):
    calls = []
    out = parse("go live", ask=lambda a, t: calls.append((a, t)),
                freeze=lambda: calls.append(("freeze", "")),
                status=lambda: calls.append(("status", "")))
    assert out is None
    assert calls == [("live", "")]


def test_freeze_without_injected_freeze_returns_none(office):
    assert parse("stop everything") is None


def test_status_without_injected_status_returns_empty_items(office):
    assert parse("what's running") == {"action": "status", "target": "running", "items": []}


def test_unknown_phrase_returns_none(office):
    assert parse("hello there") is None
    assert parse("") is None


def test_phrases_cover_required_phrases():
    text = " ".join(p for p, _, _ in _PHRASES)
    for word in ("stop everything", "what", "ship", "merge", "fix", "live", "spend", "delete"):
        assert word in text
