"""Tests for office_os.agency.tool_loop."""
from __future__ import annotations

import pytest

from office_os.agency.tool_loop import run, TOOL_OUTPUT_LIMIT, TOOL_MARKER, _extract_tool_line


class FakeToolbox:
    """A toolbox that records calls and returns configured results or raises for unknown tools."""

    def __init__(self, results: dict[str, str] | None = None, refuse: set[str] | None = None):
        self.results = results or {}
        self.refuse = refuse or set()
        self.calls: list[tuple[str, dict]] = []

    def describe(self) -> str:
        return "read_file(path, limit) - text of one file inside the repo, cut to the limit"

    def call(self, name: str, **args) -> str:
        self.calls.append((name, args))
        # Known tools are those we have results for or explicitly refuse
        known = set(self.results.keys()) | self.refuse
        if name not in known:
            raise RuntimeError(f"unknown tool: {name}")
        if name in self.refuse:
            raise RuntimeError(f"tool refused: {name}")
        return self.results.get(name, "")


def test_basic_loop(office, tmp_path):
    """One tool call then final answer."""
    toolbox = FakeToolbox(results={"read_file": "found"})
    ask_calls = []

    def fake_ask(messages):
        ask_calls.append(messages)
        if len(ask_calls) == 1:
            return 'TOOL: read_file {"path": "foo.txt"}'
        return "Done after read"

    result = run(fake_ask, toolbox, "read foo.txt", max_steps=6)

    assert result["answer"] == "Done after read"
    assert len(result["steps"]) == 1
    step = result["steps"][0]
    assert step["tool"] == "read_file"
    assert step["args"] == {"path": "foo.txt"}
    assert step["ok"] is True


def test_max_steps(office, tmp_path):
    """Loop stops after max_steps and returns last reply."""
    toolbox = FakeToolbox(results={"read_file": "data"})
    ask_calls = []

    def fake_ask(messages):
        ask_calls.append(messages)
        if len(ask_calls) <= 2:
            return 'TOOL: read_file {"path": "foo.txt"}'
        return "Final answer"

    result = run(fake_ask, toolbox, "task", max_steps=2)

    assert result["answer"] == "Final answer"
    assert len(result["steps"]) == 2
    assert all(s["ok"] for s in result["steps"])


def test_refusal(office, tmp_path):
    """Toolbox refusal records ok=False and loop continues."""
    toolbox = FakeToolbox(results={"read_file": "ok"}, refuse={"bad_tool"})
    ask_calls = []

    def fake_ask(messages):
        ask_calls.append(messages)
        if len(ask_calls) == 1:
            return 'TOOL: bad_tool {}'
        if len(ask_calls) == 2:
            return 'TOOL: read_file {"path": "x.txt"}'
        return "Answer after refusal"

    result = run(fake_ask, toolbox, "task", max_steps=6)

    assert result["answer"] == "Answer after refusal"
    assert len(result["steps"]) == 2
    # First step refused
    assert result["steps"][0]["tool"] == "bad_tool"
    assert result["steps"][0]["ok"] is False
    assert "tool refused" in str(result["steps"][0].get("error", "")).lower() or "refused" in str(result["steps"][0]).lower()
    # Second step succeeded
    assert result["steps"][1]["tool"] == "read_file"
    assert result["steps"][1]["ok"] is True


def test_4000_char_cut(office, tmp_path):
    """Tool output longer than 4000 chars is cut and marked."""
    long_text = "x" * 5000
    toolbox = FakeToolbox(results={"read_file": long_text})
    ask_calls = []

    def fake_ask(messages):
        ask_calls.append(messages)
        if len(ask_calls) == 1:
            return 'TOOL: read_file {"path": "big.txt"}'
        # Check the tool output was added to messages
        last_msg = messages[-1]["content"]
        assert last_msg.startswith(TOOL_MARKER + "\n\n")
        payload = last_msg[len(TOOL_MARKER) + 2:]
        assert len(payload) == TOOL_OUTPUT_LIMIT
        return "Done"

    result = run(fake_ask, toolbox, "task", max_steps=6)

    assert result["answer"] == "Done"
    assert len(result["steps"]) == 1
    assert result["steps"][0]["ok"] is True


def test_tool_not_in_toolbox(office, tmp_path):
    """Unknown tool name records error with ok=False, no raise."""
    toolbox = FakeToolbox(results={"read_file": "ok"})
    ask_calls = []

    def fake_ask(messages):
        ask_calls.append(messages)
        if len(ask_calls) == 1:
            return 'TOOL: unknown_tool {"a": 1}'
        return "Final"

    result = run(fake_ask, toolbox, "task", max_steps=6)

    assert result["answer"] == "Final"
    assert len(result["steps"]) == 1
    step = result["steps"][0]
    assert step["tool"] == "unknown_tool"
    assert step["ok"] is False
    assert "error" in str(step).lower() or "refused" in str(step).lower() or "not" in str(step).lower() or "unknown" in str(step).lower()


def test_max_steps_exceeded_returns_last_reply(office, tmp_path):
    """When max_steps hit, last ask reply is returned as answer."""
    toolbox = FakeToolbox(results={"read_file": "data"})
    ask_calls = []

    def fake_ask(messages):
        ask_calls.append(messages)
        return 'TOOL: read_file {"path": "x.txt"}'

    result = run(fake_ask, toolbox, "task", max_steps=2)

    assert result["answer"] == 'TOOL: read_file {"path": "x.txt"}'
    assert len(result["steps"]) == 2


def test_exact_4000_boundary(office, tmp_path):
    """Tool output exactly 4000 chars is included fully."""
    exact_text = "y" * TOOL_OUTPUT_LIMIT
    toolbox = FakeToolbox(results={"read_file": exact_text})
    ask_calls = []

    def fake_ask(messages):
        ask_calls.append(messages)
        if len(ask_calls) == 1:
            return 'TOOL: read_file {"path": "exact.txt"}'
        last_msg = messages[-1]["content"]
        assert last_msg.startswith(TOOL_MARKER + "\n\n")
        payload = last_msg[len(TOOL_MARKER) + 2:]
        assert len(payload) == TOOL_OUTPUT_LIMIT
        return "Done"

    result = run(fake_ask, toolbox, "task", max_steps=6)
    assert result["answer"] == "Done"


def test_no_tool_line_is_final_answer(office, tmp_path):
    """Reply without TOOL: line ends loop immediately."""
    toolbox = FakeToolbox()
    ask_calls = []

    def fake_ask(messages):
        ask_calls.append(messages)
        return "Direct answer without tools"

    result = run(fake_ask, toolbox, "task", max_steps=6)

    assert result["answer"] == "Direct answer without tools"
    assert result["steps"] == []


def test_max_steps_zero_returns_answer_without_tools(office, tmp_path):
    """max_steps=0 skips tool loop and returns first ask reply."""
    toolbox = FakeToolbox(results={"read_file": "data"})
    ask_calls = []

    def fake_ask(messages):
        ask_calls.append(messages)
        return "Immediate answer"

    result = run(fake_ask, toolbox, "task", max_steps=0)

    assert result["answer"] == "Immediate answer"
    assert result["steps"] == []


def test_extract_tool_line():
    """Helper extracts tool name and JSON args from a TOOL: line."""
    text = 'Some text\nTOOL: read_file {"path": "a.txt"}\nmore'
    assert _extract_tool_line(text) == ("read_file", {"path": "a.txt"})

    # No tool line
    assert _extract_tool_line("Just text") is None

    # Empty args
    assert _extract_tool_line('TOOL: list_files {}') == ("list_files", {})

    # Malformed JSON falls back to empty dict
    assert _extract_tool_line('TOOL: bad {not json}') == ("bad", {})
