"""Tests for office_os.agency.prompt_limit."""

import pytest

from office_os.agency.prompt_limit import fit, PromptPart


@pytest.fixture
def office():
    """Office settings fixture (placeholder)."""
    pass


def test_goal_always_stays():
    """The goal part must never be dropped or trimmed."""
    parts = [
        PromptPart(name="goal", priority=10, text="Calculate tax"),
        PromptPart(name="rules", priority=1, text="Always pay"),
        PromptPart(name="extra", priority=5, text="details"),
    ]
    result = fit(parts, 5)
    assert "Calculate tax" in result


def test_rules_always_stays():
    """The rules part must never be dropped or trimmed."""
    parts = [
        PromptPart(name="goal", priority=10, text="Calculate tax"),
        PromptPart(name="rules", priority=1, text="Always pay"),
        PromptPart(name="extra", priority=5, text="details"),
    ]
    result = fit(parts, 5)
    assert "Always pay" in result


def test_drops_lowest_priority_first():
    """Lowest priority parts are dropped before higher ones."""
    parts = [
        PromptPart(name="goal", priority=10, text="G"),
        PromptPart(name="rules", priority=1, text="R"),
        PromptPart(name="low", priority=1, text="low"),
        PromptPart(name="high", priority=10, text="hi"),
    ]
    result = fit(parts, 4)
    assert "hi" in result
    assert "Cut: low" in result


def test_trims_when_necessary():
    """When parts remain but the prompt is still over, the kept part is trimmed."""
    parts = [
        PromptPart(name="goal", priority=10, text="G"),
        PromptPart(name="rules", priority=1, text="R"),
        PromptPart(name="a", priority=2, text="aaaa"),
        PromptPart(name="b", priority=3, text="bbbb"),
    ]
    result = fit(parts, 6)
    assert "aaaa" in result
    assert "Cut: b" in result


def test_entire_prompt_within_limit():
    """When the whole prompt fits, nothing is cut."""
    parts = [
        PromptPart(name="goal", priority=10, text="Calculate tax"),
        PromptPart(name="rules", priority=1, text="Always pay"),
        PromptPart(name="extra", priority=5, text="details"),
    ]
    result = fit(parts, 100)
    assert "Calculate tax" in result
    assert "Always pay" in result
    assert "Cut: none" in result


def test_report_lists_cut_parts():
    """The report names what was cut."""
    parts = [
        PromptPart(name="goal", priority=10, text="G"),
        PromptPart(name="rules", priority=1, text="R"),
        PromptPart(name="low", priority=1, text="low"),
    ]
    result = fit(parts, 4)
    assert "Cut: low" in result
