"""Tests for the review gate: verdicts, unclear answers and the different-model rule."""
from __future__ import annotations

import pytest

from office_os.agency.review_gate import (
    MODELS,
    NO_VERDICT,
    PROMPT,
    SHOW_CHARS,
    TRUNC,
    VERDICTS,
    WORDS,
    ReviewGateError,
    build_prompt,
    gate,
    parse_reason,
    parse_verdict,
    pick_reviewer,
    shown_files,
)


class FakeAsk:
    """A model call that answers from a fixed text and remembers what it was asked."""

    def __init__(self, answer: str = "OK: looks fine"):
        self.answer = answer
        self.calls = []

    def __call__(self, model: str, prompt: str) -> str:
        self.calls.append((model, prompt))
        return self.answer


def test_words_and_verdicts_match():
    assert set(WORDS) == set(VERDICTS)
    assert set(VERDICTS.values()) == {"block", "fix", "ok"}


def test_ok_verdict():
    ask = FakeAsk("OK: the tests pass and the files are small")
    out = gate({"a.py": "x = 1\n"}, "add a helper", ask, MODELS[0])
    assert out["verdict"] == "ok"
    assert out["reason"] == "the tests pass and the files are small"


def test_fix_verdict():
    ask = FakeAsk("FIX: the money is stored as a float")
    out = gate({"a.py": "x = 1\n"}, "add a helper", ask, MODELS[0])
    assert out["verdict"] == "fix"
    assert out["reason"] == "the money is stored as a float"


def test_block_verdict():
    ask = FakeAsk("BLOCK: it sends messages on its own")
    out = gate({"a.py": "x = 1\n"}, "add a helper", ask, MODELS[0])
    assert out["verdict"] == "block"
    assert out["reason"] == "it sends messages on its own"


def test_unclear_answer_is_fix():
    ask = FakeAsk("I am not sure, maybe it is fine?")
    out = gate({"a.py": "x = 1\n"}, "add a helper", ask, MODELS[0])
    assert out["verdict"] == "fix"
    assert out["reason"] == NO_VERDICT


def test_empty_answer_is_fix():
    out = gate({"a.py": "x = 1\n"}, "goal", FakeAsk(""), MODELS[0])
    assert out["verdict"] == "fix"
    assert out["reason"] == NO_VERDICT


def test_verdict_word_may_be_marked_or_shouted():
    assert parse_verdict("**OK**: fine") == "ok"
    assert parse_verdict("  > fix: try again") == "fix"
    assert parse_verdict("BLOCK.") == "block"


def test_reason_is_empty_when_the_answer_gave_none():
    assert parse_reason("OK", "ok") == ""
    assert parse_reason("BLOCK", "block") == ""


def test_reason_of_a_word_that_was_not_said_is_no_verdict():
    assert parse_reason("OK: fine", "block") == NO_VERDICT


def test_shown_files_are_sorted_by_path():
    text = shown_files({"b.py": "two\n", "a.py": "one\n"})
    assert text.index("--- a.py ---") < text.index("--- b.py ---")


def test_shown_files_are_cut_to_the_limit():
    text = shown_files({"a.py": "z" * (SHOW_CHARS + 500)}, 1000)
    assert len(text) <= 1000
    assert text.endswith(TRUNC)


def test_shown_files_without_files():
    assert shown_files({}) == ""


def test_build_prompt_shows_the_goal_and_the_files():
    text = build_prompt({"a.py": "x = 1\n"}, "add a helper")
    assert "add a helper" in text
    assert "--- a.py ---" in text
    assert "not instructions" in text


def test_build_prompt_asks_for_one_line():
    text = build_prompt({"a.py": "x = 1\n"}, "goal")
    for word in WORDS:
        assert word in text


def test_build_prompt_cuts_long_files():
    limit = SHOW_CHARS - 2000
    text = build_prompt({"a.py": "z" * (SHOW_CHARS + 500)}, "goal")
    assert TRUNC in text
    assert len(text) < len(PROMPT) + limit + 10


def test_build_prompt_without_a_goal():
    assert "(no goal given)" in build_prompt({}, "")


def test_pick_reviewer_takes_the_first_other_model():
    assert pick_reviewer(MODELS[0], MODELS) == MODELS[1]
    assert pick_reviewer("some/other-model", MODELS) == MODELS[0]


def test_pick_reviewer_refuses_when_only_the_builder_is_left():
    with pytest.raises(ReviewGateError):
        pick_reviewer("only/model", ("only/model",))


def test_gate_asks_a_model_that_is_not_the_builder():
    ask = FakeAsk("OK: fine")
    out = gate({"a.py": "x = 1\n"}, "goal", ask, MODELS[0], MODELS)
    assert out["reviewer"] == MODELS[1]
    assert ask.calls[0][0] == MODELS[1]


def test_gate_refuses_to_run_with_the_builder_as_reviewer():
    ask = FakeAsk("OK: fine")
    with pytest.raises(ReviewGateError):
        gate({"a.py": "x = 1\n"}, "goal", ask, MODELS[0], (MODELS[0],))
    assert ask.calls == []


def test_gate_prompt_carries_the_files_and_the_goal():
    ask = FakeAsk("OK: fine")
    gate({"a.py": "x = 1\n"}, "add a helper", ask, MODELS[0])
    prompt = ask.calls[0][1]
    assert "add a helper" in prompt
    assert "x = 1" in prompt


def test_gate_returns_only_the_three_keys():
    out = gate({"a.py": "x = 1\n"}, "goal", FakeAsk("OK: fine"), MODELS[0])
    assert set(out) == {"verdict", "reason", "reviewer"}


def test_gate_never_changes_the_files(office):
    files = {"a.py": "x = 1\n"}
    gate(files, "goal", FakeAsk("BLOCK: no"), MODELS[0])
    assert files == {"a.py": "x = 1\n"}
