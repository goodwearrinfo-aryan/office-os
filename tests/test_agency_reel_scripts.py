"""Tests for Office agency reel scripts."""
import pytest

from office_os.agency.reel_scripts import (
    MAX_WORDS,
    MEDICAL_TERMS,
    FALSE_CLAIM_TERMS,
    BRAND_NAMES,
    REQUIRED_KEYS,
    _script_text,
    _word_count,
    check,
    _build_prompt,
    scripts,
)


def _valid_script():
    return {
        "hook": "Tired of slow invoices?",
        "shots": ["Desk close-up", "Owner typing", "Happy customer"],
        "on_screen_text": "Save time today",
        "caption": "A simple way to keep your books tidy.",
        "hashtags": ["#Office", "#SmallBusiness"],
    }


def _trend():
    return {"hook": "Quick tip", "format": "talking head", "why_it_works": "fast"}


def _product():
    return {"name": "LedgerMate", "category": "accounting", "selling_points": ["fast", "simple"]}


def test_office_fixture_is_settings_object(office):
    assert office is not None


def test_word_count_counts_words():
    assert _word_count("one two three") == 3


def test_script_text_joins_parts():
    text = _script_text(_valid_script())
    assert "Tired of slow invoices?" in text
    assert "Desk close-up" in text
    assert "#Office" in text


def test_check_allows_valid_script():
    assert check(_valid_script()) == []


def test_check_refuses_missing_keys():
    reasons = check({"hook": "hi"})
    assert any("missing key" in r for r in reasons)


def test_check_refuses_medical_claim():
    s = _valid_script()
    s["caption"] = "This cures your back pain."
    assert any("medical claim" in r for r in check(s))


def test_check_refuses_false_claim():
    s = _valid_script()
    s["caption"] = "Guaranteed results, no side effects."
    reasons = check(s)
    assert any("false claim" in r for r in reasons)


def test_check_refuses_other_brand():
    s = _valid_script()
    s["caption"] = "Better than Nike for your feet."
    assert any("other brand" in r for r in check(s))


def test_check_refuses_over_limit():
    s = _valid_script()
    s["caption"] = "word " * (MAX_WORDS + 5)
    assert any("over 120 words" in r for r in check(s))


def test_check_refuses_non_dict():
    assert check("nope") == ["script must be a dict"]


def test_build_prompt_mentions_product_and_n():
    prompt = _build_prompt([_trend()], _product(), 2)
    assert "LedgerMate" in prompt
    assert "accounting" in prompt
    assert "2" in prompt
    assert "Quick tip" in prompt


def test_scripts_returns_checked_scripts():
    def fake_ask(prompt):
        return [_valid_script(), _valid_script(), _valid_script()]

    out = scripts([_trend()], _product(), fake_ask, n=3)
    assert len(out) == 3


def test_scripts_rejects_bad_model_output():
    def bad_ask(prompt):
        s = _valid_script()
        s["caption"] = "This cures everything."
        return [s, _valid_script(), _valid_script()]

    with pytest.raises(ValueError):
        scripts([_trend()], _product(), bad_ask, n=3)


def test_scripts_rejects_too_few_scripts():
    def few_ask(prompt):
        return [_valid_script()]

    with pytest.raises(ValueError):
        scripts([_trend()], _product(), few_ask, n=3)


def test_scripts_requires_callable_ask():
    with pytest.raises(TypeError):
        scripts([_trend()], _product(), "not-callable", n=2)


def test_scripts_requires_positive_n():
    with pytest.raises(ValueError):
        scripts([_trend()], _product(), lambda p: [], n=0)


def test_constants_are_lists_or_tuples():
    assert isinstance(MEDICAL_TERMS, tuple)
    assert isinstance(FALSE_CLAIM_TERMS, tuple)
    assert isinstance(BRAND_NAMES, tuple)
    assert REQUIRED_KEYS == ("hook", "shots", "on_screen_text", "caption", "hashtags")
