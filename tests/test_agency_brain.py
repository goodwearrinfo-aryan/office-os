import json

import pytest

from office_os.agency.brain import Brain, BrainError, BudgetExceeded, parse_json


def env(**kw):
    return dict({"NVIDIA_API_KEY": "nvapi-test", "OFFICE_NIM_DAILY_CALLS": "2"}, **kw)


def test_calls_capped_and_logged(office):
    sent = []

    def transport(url, headers, body):
        sent.append((url, headers, body))
        return {"choices": [{"message": {"content": '{"ok": true}'}}],
                "usage": {"total_tokens": 12, "prompt_tokens": 9, "completion_tokens": 3}}
    b = Brain(office, env=env(), transport=transport)
    assert b.chat_json([{"role": "user", "content": "x"}], tier="fast") == {"ok": True}
    b.chat([{"role": "user", "content": "y"}], tier="hard")
    assert sent[0][2]["model"] != sent[1][2]["model"]
    assert sent[0][2]["response_format"] == {"type": "json_object"}
    assert b.usage_today() == {"calls": 2, "tokens": 24, "cap": 2}
    with pytest.raises(BudgetExceeded):
        b.chat([{"role": "user", "content": "z"}])
    assert "nvapi-test" not in b.log.read_text()  # the key is never logged


def test_fast_falls_back_to_hard_on_bad_json(office):
    answers = iter(["not json", '{"a": 1}'])
    tiers = []

    def transport(url, headers, body):
        tiers.append(body["model"])
        return {"choices": [{"message": {"content": next(answers)}}]}
    b = Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="5"), transport=transport)
    assert b.chat_json([{"role": "user", "content": "x"}]) == {"a": 1}
    assert tiers == [b.models["fast"], b.models["hard"]]


def test_no_key_no_call(office):
    with pytest.raises(BrainError, match="NVIDIA_API_KEY"):
        Brain(office, env={}).chat([{"role": "user", "content": "x"}])


def test_parse_json_fences():
    assert parse_json('```json\n{"x": 1}\n```') == {"x": 1}
    assert parse_json("nope") is None
