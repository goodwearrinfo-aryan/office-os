"""Tests for office_os/agency/scope_writer.py — no network, no keys."""

from __future__ import annotations

import pytest

from office_os.agency.scope_writer import ScopeWriter, PLACEHOLDER, _parse_items, _parse_reply


class _FakeModel:
    """Callable that pretends to be a model and records prompts."""

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.reply


_REPLY = (
    "in_scope:\n"
    "- Add items\n"
    "- Search items\n"
    "out_of_scope:\n"
    "- Payments\n"
    "steps:\n"
    "1. Draft schema\n"
    "2. Build screens\n"
    "client_provides:\n"
    "- Item list\n"
)


@pytest.fixture
def writer(office, tmp_path) -> ScopeWriter:
    """Build a ScopeWriter with the injected office settings and a fake model."""
    return ScopeWriter(office, _FakeModel(_REPLY))


def test_scope_returns_four_sections_and_price(writer: ScopeWriter) -> None:
    """scope returns the four item lists plus the [PRICE] placeholder."""
    result = writer.scope("Build an inventory system", "Keep it lightweight")
    assert result["in_scope"] == ["Add items", "Search items"]
    assert result["out_of_scope"] == ["Payments"]
    assert result["steps"] == ["Draft schema", "Build screens"]
    assert result["client_provides"] == ["Item list"]
    assert result["price"] == PLACEHOLDER


def test_scope_prompt_contains_request_and_ask(writer: ScopeWriter) -> None:
    """The prompt sent to the model contains the request and ask arguments."""
    model = writer.model
    assert isinstance(model, _FakeModel)
    writer.scope("Build a dashboard", "Use React")
    assert len(model.prompts) == 1
    prompt = model.prompts[0]
    assert "Build a dashboard" in prompt
    assert "Use React" in prompt


def test_draft_includes_all_sections_and_placeholder(writer: ScopeWriter) -> None:
    """draft renders a string with sections and the [PRICE] placeholder."""
    result = writer.draft("Design a website", "Mobile first")
    assert "In scope:" in result
    assert "- Add items" in result
    assert "Out of scope:" in result
    assert "- Payments" in result
    assert "Steps:" in result
    assert "1. Draft schema" in result
    assert "2. Build screens" in result
    assert "Client provides:" in result
    assert "- Item list" in result
    assert f"Price: {PLACEHOLDER}" in result


def test_draft_handles_empty_sections(office, tmp_path) -> None:
    """draft works even when all sections come back empty."""
    writer = ScopeWriter(office, _FakeModel("in_scope:\nskip\n"))
    result = writer.draft("Just check", "nothing")
    assert "In scope:" in result
    assert "Out of scope:" in result
    assert "Steps:" in result
    assert "Client provides:" in result
    assert f"Price: {PLACEHOLDER}" in result


def test_parse_items_strips_bullets_and_numbers() -> None:
    """_parse_items removes bullets, numbers, blanks and skip lines."""
    lines = ["- Alpha", "1. Beta", "", "skip", "Gamma"]
    assert _parse_items(lines) == ["Alpha", "Beta", "Gamma"]


def test_parse_reply_splits_sections() -> None:
    """_parse_reply routes lines to the right section."""
    parts = _parse_reply(_REPLY)
    assert parts["in_scope"] == ["- Add items", "- Search items"]
    assert parts["out_of_scope"] == ["- Payments"]
    assert parts["steps"] == ["1. Draft schema", "2. Build screens"]
    assert parts["client_provides"] == ["- Item list"]


def test_parse_reply_unknown_section_ignored() -> None:
    """Lines before any section header are dropped."""
    parts = _parse_reply("hello\nin_scope:\n- One\n")
    assert parts["in_scope"] == ["- One"]
    assert parts["steps"] == []
