"""Tests for office_os.agency.repo_fix."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

from office_os.agency.repo_fix import (
    safe_path,
    _extract_files_from_tail,
    _read_file_safely,
    propose,
    patch,
    keep,
    latest,
)


def test_safe_path_allows_safe_file(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    safe_file = root / "utils.py"
    safe_file.write_text("def add(a, b): return a + b")
    assert safe_path(safe_file, safe_file.read_text(), root) is True


def test_safe_path_blocks_unsafe_words_in_path(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    unsafe = root / "order_manager.py"
    unsafe.write_text("def place(): pass")
    assert safe_path(unsafe, unsafe.read_text(), root) is False


def test_safe_path_blocks_unsafe_words_in_text(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    safe_name = root / "config.py"
    safe_name.write_text("api_key = 'secret'")
    assert safe_path(safe_name, safe_name.read_text(), root) is False


def test_safe_path_blocks_outside_root(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("print('hi')")
    assert safe_path(outside, outside.read_text(), root) is False


def test_extract_files_from_tail_finds_test_files(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    test_file = root / "test_math.py"
    test_file.write_text("def test_add(): assert 1+1==2")
    tail = "FAILED test_math.py::test_add - AssertionError"
    found = _extract_files_from_tail(tail, root, max_files=3)
    assert len(found) == 1
    assert found[0].name == "test_math.py"


def test_read_file_safely_limits_chars(tmp_path: Path) -> None:
    big = tmp_path / "big.txt"
    big.write_text("x" * 10000)
    assert len(_read_file_safely(big, limit=100)) == 100


def test_propose_returns_none_when_no_safe_files(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    tail = "FAILED test_order.py::test_place - AssertionError"

    def ask(prompt: str) -> str:
        return "=== FILE: order.py ===\ndef place(): pass\n=== END FILE ==="

    result = propose(root, tail, ask, most_files=3)
    assert result is None


def test_propose_returns_none_when_too_many_files(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    tail = "FAILED test_a.py - AssertionError\nFAILED test_b.py - AssertionError\nFAILED test_c.py - AssertionError\nFAILED test_d.py - AssertionError"

    def ask(prompt: str) -> str:
        return (
            "=== FILE: a.py ===\nprint('a')\n=== END FILE ===\n"
            "=== FILE: b.py ===\nprint('b')\n=== END FILE ===\n"
            "=== FILE: c.py ===\nprint('c')\n=== END FILE ===\n"
            "=== FILE: d.py ===\nprint('d')\n=== END FILE ===\n"
        )

    result = propose(root, tail, ask, most_files=3)
    assert result is None


def test_propose_returns_fix_for_safe_file(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    test_file = root / "test_math.py"
    test_file.write_text("def test_add(): assert 1+1==3")
    tail = "FAILED test_math.py::test_add - AssertionError"

    def ask(prompt: str) -> str:
        return "=== FILE: test_math.py ===\ndef test_add(): assert 1+1==2\n=== END FILE ==="

    result = propose(root, tail, ask, most_files=3)
    assert result is not None
    assert "files" in result
    assert "test_math.py" in result["files"]
    assert "1+1==2" in result["files"]["test_math.py"]


def test_patch_builds_unified_diff(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    target = root / "math.py"
    target.write_text("def add(a, b):\n    return a - b\n")
    files = {"math.py": "def add(a, b):\n    return a + b\n"}
    diff = patch(root, files)
    assert "--- a/math.py" in diff
    assert "+++ b/math.py" in diff
    assert "-    return a - b" in diff
    assert "+    return a + b" in diff


def test_keep_writes_json_and_returns_record(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    files = {"utils.py": "def add(a, b): return a + b"}
    record = keep(state_dir, "alpha-system", "2024-01-01", files, "fix failing tests", True)
    assert record["repo"] == "alpha-system"
    assert record["day"] == "2024-01-01"
    assert record["why"] == "fix failing tests"
    assert record["ok"] is True
    assert "patch" in record
    # file exists
    fix_dir = state_dir / "repo-fix"
    assert (fix_dir / "alpha-system-2024-01-01.json").is_file()


def test_latest_filters_by_day_and_ok(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    # day 1, ok
    keep(state_dir, "repo1", "2024-01-01", {"a.py": "1"}, "why1", True)
    # day 1, not ok
    keep(state_dir, "repo2", "2024-01-01", {"b.py": "2"}, "why2", False)
    # day 2, ok
    keep(state_dir, "repo3", "2024-01-02", {"c.py": "3"}, "why3", True)

    day1 = latest(state_dir, "2024-01-01")
    assert len(day1) == 1
    assert day1[0]["repo"] == "repo1"

    day2 = latest(state_dir, "2024-01-02")
    assert len(day2) == 1
    assert day2[0]["repo"] == "repo3"


def test_basic_keep_integration(tmp_path: Path) -> None:
    """Full flow: propose safe fix, run_tests passes, keep creates JSON with patch."""
    root = tmp_path / "repo"
    root.mkdir()
    test_file = root / "test_math.py"
    test_file.write_text("def test_add(): assert 1+1==3")
    tail = "FAILED test_math.py::test_add - AssertionError"

    def ask(prompt: str) -> str:
        return "=== FILE: test_math.py ===\ndef test_add(): assert 1+1==2\n=== END FILE ==="

    def run_tests(repo_root: Path) -> Tuple[bool, str]:
        # simulate tests passing after fix
        return True, "passed"

    # propose
    proposal = propose(root, tail, ask, most_files=3)
    assert proposal is not None
    # apply to a fresh copy (simulated by run_tests)
    ok, new_tail = run_tests(root)
    assert ok is True
    # keep
    state_dir = tmp_path / "state"
    record = keep(state_dir, "trading-tools", "2024-01-01", proposal["files"], proposal["why"], ok)
    assert record["ok"] is True
    assert "patch" in record
    # latest
    fixes = latest(state_dir, "2024-01-01")
    assert len(fixes) == 1
    assert fixes[0]["repo"] == "trading-tools"


def test_drop_unsafe_file_in_propose(tmp_path: Path) -> None:
    """Propose returns None when the only file is unsafe (contains 'order')."""
    root = tmp_path / "repo"
    root.mkdir()
    tail = "FAILED test_order.py::test_place - AssertionError"

    def ask(prompt: str) -> str:
        return "=== FILE: order.py ===\ndef place_order(): pass\n=== END FILE ==="

    result = propose(root, tail, ask, most_files=3)
    assert result is None


def test_most_files_limit_exceeded(tmp_path: Path) -> None:
    """Propose returns None when more than most_files safe files are returned."""
    root = tmp_path / "repo"
    root.mkdir()
    tail = "FAILED test_a.py - AssertionError\nFAILED test_b.py - AssertionError\nFAILED test_c.py - AssertionError\nFAILED test_d.py - AssertionError"

    def ask(prompt: str) -> str:
        return (
            "=== FILE: a.py ===\nprint('a')\n=== END FILE ===\n"
            "=== FILE: b.py ===\nprint('b')\n=== END FILE ===\n"
            "=== FILE: c.py ===\nprint('c')\n=== END FILE ===\n"
            "=== FILE: d.py ===\nprint('d')\n=== END FILE ===\n"
        )

    result = propose(root, tail, ask, most_files=3)
    assert result is None


def test_fail_still_fails_no_keep(tmp_path: Path) -> None:
    """Propose returns a fix but run_tests still fails; keep not called, latest empty."""
    root = tmp_path / "repo"
    root.mkdir()
    test_file = root / "test_math.py"
    test_file.write_text("def test_add(): assert 1+1==3")
    tail = "FAILED test_math.py::test_add - AssertionError"

    def ask(prompt: str) -> str:
        return "=== FILE: test_math.py ===\ndef test_add(): assert 1+1==2\n=== END FILE ==="

    def run_tests(repo_root: Path) -> Tuple[bool, str]:
        return False, "still failing"

    proposal = propose(root, tail, ask, most_files=3)
    assert proposal is not None
    ok, _ = run_tests(root)
    assert ok is False
    # keep should not be called in real flow; we just verify latest is empty
    state_dir = tmp_path / "state"
    fixes = latest(state_dir, "2024-01-01")
    assert fixes == []


def test_latest_filter_multiple_days(tmp_path: Path) -> None:
    """Keeps fixes for day 1 and day 2; latest(day=1) returns only day 1."""
    state_dir = tmp_path / "state"
    keep(state_dir, "repo1", "2024-01-01", {"a.py": "1"}, "why1", True)
    keep(state_dir, "repo2", "2024-01-01", {"b.py": "2"}, "why2", True)
    keep(state_dir, "repo3", "2024-01-02", {"c.py": "3"}, "why3", True)

    day1 = latest(state_dir, "2024-01-01")
    assert len(day1) == 2
    repos = {r["repo"] for r in day1}
    assert repos == {"repo1", "repo2"}

    day2 = latest(state_dir, "2024-01-02")
    assert len(day2) == 1
    assert day2[0]["repo"] == "repo3"
