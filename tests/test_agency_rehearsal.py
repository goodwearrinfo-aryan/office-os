from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List

import pytest

from office_os.agency.rehearsal import (
    RehearsalError,
    StepResult,
    REAL_CHANNELS,
    guard,
    rehearse,
)


def test_guard_refuses_real_channel(office, tmp_path: Path) -> None:
    """Guard should raise RehearsalError if any step has a real channel in its settings."""
    workdir = tmp_path / "rehearsal"
    workdir.mkdir()

    def step_with_real_channel(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {}

    # Attach a settings dict with a real channel
    step_with_real_channel.settings = {"channel": "shopify"}  # type: ignore[attr-defined]

    ctx = {"workdir": workdir, "steps": [step_with_real_channel]}

    with pytest.raises(RehearsalError) as exc:
        guard(ctx)
    assert "real channel 'shopify'" in str(exc.value)


def test_rehearse_records_errors_and_continues(office, tmp_path: Path) -> None:
    """A step that raises should be recorded with error truncated to 160 chars, and rehearsal continues."""
    workdir = tmp_path / "rehearsal"
    workdir.mkdir()

    def good_step(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"good": True}

    def bad_step(ctx: Dict[str, Any]) -> Dict[str, Any]:
        raise ValueError("x" * 200)  # long error message

    steps = [good_step, bad_step, good_step]
    now = time.time()

    result = rehearse(steps, workdir, now)

    assert result["ok"] is False
    assert len(result["steps"]) == 3
    # First step ok
    assert result["steps"][0]["ok"] is True
    assert result["steps"][0]["error"] is None
    # Second step failed, error truncated to 160 chars
    assert result["steps"][1]["ok"] is False
    assert result["steps"][1]["error"] == "x" * 160
    # Third step ok
    assert result["steps"][2]["ok"] is True
    assert result["steps"][2]["error"] is None


def test_rehearse_brief_formats(office, tmp_path: Path) -> None:
    """Brief string should be 'Dress rehearsal: X of Y steps passed.'"""
    workdir = tmp_path / "rehearsal"
    workdir.mkdir()

    def step1(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {}

    def step2(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {}

    def step3(ctx: Dict[str, Any]) -> Dict[str, Any]:
        raise RuntimeError("boom")

    steps = [step1, step2, step3]
    now = time.time()

    result = rehearse(steps, workdir, now)

    assert result["brief"] == "Dress rehearsal: 2 of 3 steps passed."


def test_rehearse_uses_tmpdir(office, tmp_path: Path) -> None:
    """Guard should refuse if workdir is not a fresh temporary folder (non-empty or missing)."""
    # Case 1: workdir does not exist
    missing = tmp_path / "missing"
    ctx = {"workdir": missing, "steps": []}
    with pytest.raises(RehearsalError) as exc:
        guard(ctx)
    assert "does not exist" in str(exc.value)

    # Case 2: workdir exists but not empty
    not_empty = tmp_path / "not_empty"
    not_empty.mkdir()
    (not_empty / "file.txt").write_text("data")
    ctx = {"workdir": not_empty, "steps": []}
    with pytest.raises(RehearsalError) as exc:
        guard(ctx)
    assert "not empty" in str(exc.value)

    # Case 3: workdir is a fresh empty directory -> guard passes
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    ctx = {"workdir": fresh, "steps": []}
    guard(ctx)  # should not raise
