"""Tests for office_os.agency.repo_fix."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from office_os.agency.repo_fix import (
    UNSAFE_WORDS,
    safe_path,
    _extract_files_from_tail,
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


def test_safe_path_blocks_outside_root(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "evil.py"
    outside.write_text("print('hi')")
    assert safe_path(outside, outside.read_text(), root) is False


def test_safe_path_blocks_unsafe_words_in_path(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    bad = root / "order_utils.py"
    bad.write_text("pass")
    assert safe_path(bad, bad.read_text(), root) is False


def test_safe_path_blocks_unsafe_words_in_text(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    f = root / "safe.py"
    f.write_text("api_key = 'secret'")
    assert safe_path(f, f.read_text(), root) is False


def test_extract_files_from_tail_finds_files(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    mod = root / "mod.py"
    mod.write_text("def foo():\n    raise AssertionError('fail')\n")
    tail = 'File "mod.py", line 2, in foo\n    raise AssertionError'
    files = _extract_files_from_tail(tail, root, max_files=3)
    assert mod in files
    assert "raise AssertionError" in files[mod]


def test_propose_returns_fix_for_safe_file(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    mod = root / "calc.py"
    mod.write_text("def add(a, b):\n    return a - b\n")
    tail = 'File "calc.py", line 2, in add\n    return a - b\nAssertionError: expected 3, got -1'

    def fake_ask(prompt: str) -> str:
        return (
            "=== FILE: calc.py ===\n"
            "def add(a, b):\n    return a + b\n"
            "=== END FILE ==="
        )

    result = propose(root, tail, fake_ask, most_files=3)
    assert result is not None
    assert "calc.py" in result["files"]
    assert "return a + b" in result["files"]["calc.py"]


def test_propose_drops_unsafe_file(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    mod = root / "order.py"
    mod.write_text("def place():\n    pass\n")
    tail = 'File "order.py", line 1, in place\n    pass'

    def fake_ask(prompt: str) -> str:
        return (
            "=== FILE: order.py ===\n"
            "def place():\n    print('order placed')\n"
            "=== END FILE ==="
        )

    result = propose(root, tail, fake_ask, most_files=3)
    assert result is None


def test_propose_respects_most_files_limit(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    for i in range(5):
        (root / f"mod{i}.py").write_text(f"def f{i}():\n    return {i}\n")
    tail = "\n".join(f'File "mod{i}.py", line 1' for i in range(5))

    def fake_ask(prompt: str) -> str:
        blocks = []
        for i in range(5):
            blocks.append(
                f"=== FILE: mod{i}.py ===\n"
                f"def f{i}():\n    return {i + 10}\n"
                "=== END FILE ==="
            )
        return "\n".join(blocks)

    result = propose(root, tail, fake_ask, most_files=3)
    assert result is not None
    assert len(result["files"]) == 3


def test_patch_builds_unified_diff(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    f = root / "a.py"
    f.write_text("x = 1\n")
    files = {"a.py": "x = 2\n"}
    diff = patch(root, files)
    assert "--- a/a.py" in diff
    assert "+++ b/a.py" in diff
    assert "-x = 1" in diff
    assert "+x = 2" in diff


def test_keep_writes_json_and_returns_record(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    files = {"utils.py": "def add(a, b):\n    return a + b\n"}
    record = keep(state_dir, "myrepo", "2024-01-01", files, "fix add", True)
    assert record["repo"] == "myrepo"
    assert record["day"] == "2024-01-01"
    assert record["why"] == "fix add"
    assert record["ok"] is True
    assert "patch" in record
    # file exists
    fix_file = state_dir / "repo-fix" / "myrepo-2024-01-01.json"
    assert fix_file.is_file()
    data = json.loads(fix_file.read_text())
    assert data == record


def test_latest_lists_only_ok_fixes(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    fix_dir = state_dir / "repo-fix"
    fix_dir.mkdir(parents=True)
    # one ok, one not ok
    ok_rec = {"repo": "r1", "day": "2024-01-01", "why": "w", "ok": True, "patch": ""}
    bad_rec = {"repo": "r2", "day": "2024-01-01", "why": "w", "ok": False, "patch": ""}
    (fix_dir / "r1-2024-01-01.json").write_text(json.dumps(ok_rec))
    (fix_dir / "r2-2024-01-01.json").write_text(json.dumps(bad_rec))
    res = latest(state_dir, "2024-01-01")
    assert len(res) == 1
    assert res[0]["repo"] == "r1"


def test_propose_returns_none_when_no_safe_files(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    mod = root / "config.py"
    mod.write_text("API_KEY = 'x'\n")
    tail = 'File "config.py", line 1'

    def fake_ask(prompt: str) -> str:
        return (
            "=== FILE: config.py ===\n"
            "API_KEY = 'y'\n"
            "=== END FILE ==="
        )

    result = propose(root, tail, fake_ask, most_files=3)
    assert result is None


def test_keep_not_called_when_propose_returns_none(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    mod = root / "secret.py"
    mod.write_text("TOKEN = 'x'\n")
    tail = 'File "secret.py", line 1'

    def fake_ask(prompt: str) -> str:
        return (
            "=== FILE: secret.py ===\n"
            "TOKEN = 'y'\n"
            "=== END FILE ==="
        )

    result = propose(root, tail, fake_ask, most_files=3)
    assert result is None
    # keep would not be called in real flow; we just ensure propose returns None


def test_propose_handles_missing_file_in_tail(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    tail = 'File "missing.py", line 1'

    def fake_ask(prompt: str) -> str:
        return (
            "=== FILE: missing.py ===\n"
            "print('hi')\n"
            "=== END FILE ==="
        )

    result = propose(root, tail, fake_ask, most_files=3)
    assert result is None  # file not found, so no safe files


def test_safe_path_blocks_live_settings(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    f = root / "settings.py"
    f.write_text("DEBUG = True\n")
    assert safe_path(f, f.read_text(), root) is False


def test_safe_path_blocks_dockerfile(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    f = root / "Dockerfile"
    f.write_text("FROM python\n")
    assert safe_path(f, f.read_text(), root) is False


def test_patch_handles_new_file(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    files = {"new.py": "print('new')\n"}
    diff = patch(root, files)
    assert "--- a/new.py" in diff
    assert "+++ b/new.py" in diff
    assert "+print('new')" in diff


def test_latest_returns_empty_when_dir_missing(tmp_path: Path) -> None:
    state_dir = tmp_path / "state"
    res = latest(state_dir, "2024-01-01")
    assert res == []


def test_propose_why_is_present(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    mod = root / "math.py"
    mod.write_text("def add(a, b):\n    return a - b\n")
    tail = 'File "math.py", line 2'

    def fake_ask(prompt: str) -> str:
        return (
            "=== FILE: math.py ===\n"
            "def add(a, b):\n    return a + b\n"
            "=== END FILE ==="
        )

    result = propose(root, tail, fake_ask, most_files=3)
    assert result is not None
    assert "why" in result
    assert isinstance(result["why"], str)
    assert len(result["why"]) > 0
