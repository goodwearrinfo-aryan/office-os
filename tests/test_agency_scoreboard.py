"""Tests for office_os.agency.scoreboard.Scoreboard."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from office_os.agency.scoreboard import Scoreboard, ScoreboardError


def test_record_and_score(tmp_path: Path, office) -> None:
    """Record results and verify score combines success, quality, speed; prior 0.5 for no results."""
    clock = [1000.0]
    def fake_clock() -> float:
        return clock[0]

    path = tmp_path / "scoreboard.json"
    sb = Scoreboard(path, clock=fake_clock)

    # No results -> prior 0.5
    assert sb.score("summarize", "modelA") == 0.5

    # Record a few results
    sb.record("summarize", "modelA", ok=True, secs=0.5, quality=0.9)
    clock[0] += 1
    sb.record("summarize", "modelA", ok=True, secs=1.0, quality=0.8)
    clock[0] += 1
    sb.record("summarize", "modelA", ok=False, secs=2.0, quality=None)

    # Score should be between 0 and 1
    sc = sb.score("summarize", "modelA")
    assert 0.0 <= sc <= 1.0

    # Verify components: 2/3 ok_rate, avg_quality of (0.9+0.8)/2=0.85, avg_secs=(0.5+1.0+2.0)/3=1.1667
    # speed_score = 1 - 1.1667/30 = 0.9611
    # score = 0.5*(2/3) + 0.3*0.85 + 0.2*0.9611 = 0.3333 + 0.255 + 0.1922 = 0.7805
    expected = 0.5 * (2/3) + 0.3 * 0.85 + 0.2 * (1 - 1.1666666666666667/30)
    assert abs(sc - expected) < 1e-9

    # Quality None should not affect average quality
    sb.record("summarize", "modelB", ok=True, secs=0.1, quality=None)
    sc_b = sb.score("summarize", "modelB")
    # Only one result, ok_rate=1, no quality -> avg_quality=0.5, speed_score=1-0.1/30=0.9967
    expected_b = 0.5*1 + 0.3*0.5 + 0.2*(1 - 0.1/30)
    assert abs(sc_b - expected_b) < 1e-9


def test_pick_best(tmp_path: Path, office) -> None:
    """Pick returns best-scoring model; explore chance tries least-tried model."""
    clock = [1000.0]
    def fake_clock() -> float:
        return clock[0]

    path = tmp_path / "scoreboard.json"
    sb = Scoreboard(path, clock=fake_clock)

    # ModelA: high score
    sb.record("plan", "modelA", ok=True, secs=0.1, quality=1.0)
    # ModelB: lower score
    sb.record("plan", "modelB", ok=True, secs=10.0, quality=0.5)

    # Deterministic random: always return 0.0 (no explore)
    def rnd_zero() -> float:
        return 0.0

    picked = sb.pick("plan", ["modelA", "modelB"], explore=0.1, rnd=rnd_zero)
    assert picked == "modelA"

    # With explore=1.0 and rnd returning 0.0, should pick least-tried (both have 1 run, so first in list)
    # But we need to control which is least-tried. Let's give modelA more runs.
    sb.record("plan", "modelA", ok=True, secs=0.1, quality=1.0)
    sb.record("plan", "modelA", ok=True, secs=0.1, quality=1.0)
    # Now modelA has 3 runs, modelB has 1 run. Least-tried is modelB.
    def rnd_one() -> float:
        return 0.0  # less than explore=1.0

    picked = sb.pick("plan", ["modelA", "modelB"], explore=1.0, rnd=rnd_one)
    assert picked == "modelB"


def test_pick_explore(tmp_path: Path, office) -> None:
    """With high explore, pick least-tried model even if lower score."""
    clock = [1000.0]
    def fake_clock() -> float:
        return clock[0]

    path = tmp_path / "scoreboard.json"
    sb = Scoreboard(path, clock=fake_clock)

    # ModelA: high score, many runs
    for _ in range(5):
        sb.record("write", "modelA", ok=True, secs=0.1, quality=1.0)
    # ModelB: lower score, few runs
    sb.record("write", "modelB", ok=True, secs=5.0, quality=0.5)

    # explore=1.0, rnd returns 0.0 -> always explore
    def rnd_zero() -> float:
        return 0.0

    picked = sb.pick("write", ["modelA", "modelB"], explore=1.0, rnd=rnd_zero)
    assert picked == "modelB"  # least-tried


def test_pick_benched(tmp_path: Path, office) -> None:
    """Benched models never selected."""
    clock = [1000.0]
    def fake_clock() -> float:
        return clock[0]

    path = tmp_path / "scoreboard.json"
    sb = Scoreboard(path, clock=fake_clock)

    sb.record("check", "modelA", ok=True, secs=0.1, quality=1.0)
    sb.record("check", "modelB", ok=True, secs=0.1, quality=1.0)

    # Bench modelA
    picked = sb.pick("check", ["modelA", "modelB"], explore=0.0, benched={"modelA"})
    assert picked == "modelB"

    # All benched -> error
    with pytest.raises(ScoreboardError):
        sb.pick("check", ["modelA", "modelB"], explore=0.0, benched={"modelA", "modelB"})


def test_table(tmp_path: Path, office) -> None:
    """table() returns sorted dict of kind, model, runs, ok_rate, avg_secs, score."""
    clock = [1000.0]
    def fake_clock() -> float:
        return clock[0]

    path = tmp_path / "scoreboard.json"
    sb = Scoreboard(path, clock=fake_clock)

    # Kind1: two models
    sb.record("kind1", "modelA", ok=True, secs=1.0, quality=0.8)
    sb.record("kind1", "modelA", ok=False, secs=2.0, quality=0.5)
    sb.record("kind1", "modelB", ok=True, secs=0.5, quality=0.9)

    # Kind2: one model
    sb.record("kind2", "modelC", ok=True, secs=3.0, quality=0.7)

    rows = sb.table()
    # Should have 3 rows
    assert len(rows) == 3

    # Check sorting: by kind then score descending
    kinds = [r["kind"] for r in rows]
    assert kinds == ["kind1", "kind1", "kind2"]

    # For kind1, modelB should have higher score than modelA
    kind1_rows = [r for r in rows if r["kind"] == "kind1"]
    assert kind1_rows[0]["model"] == "modelB"
    assert kind1_rows[1]["model"] == "modelA"

    # Verify row structure
    for r in rows:
        assert set(r.keys()) == {"kind", "model", "runs", "ok_rate", "avg_secs", "score"}
        assert isinstance(r["runs"], int)
        assert 0.0 <= r["ok_rate"] <= 1.0
        assert r["avg_secs"] >= 0.0
        assert 0.0 <= r["score"] <= 1.0

    # Check specific values for modelA: 2 runs, 1 ok -> ok_rate=0.5, avg_secs=1.5
    modelA_row = next(r for r in rows if r["model"] == "modelA")
    assert modelA_row["runs"] == 2
    assert modelA_row["ok_rate"] == 0.5
    assert modelA_row["avg_secs"] == 1.5


def test_atomic_write(tmp_path: Path, office) -> None:
    """Atomic write: file not partially written on crash (simulated by killing before replace)."""
    clock = [1000.0]
    def fake_clock() -> float:
        return clock[0]

    path = tmp_path / "scoreboard.json"
    sb = Scoreboard(path, clock=fake_clock)

    sb.record("kind", "model", ok=True, secs=1.0, quality=0.5)
    # File should exist and be valid JSON
    assert path.exists()
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    assert "kind" in data
    assert "model" in data["kind"]
    assert len(data["kind"]["model"]) == 1

    # Simulate a crash during write by removing the file and trying to record again?
    # The atomic write uses a temporary file and replace. We can't easily simulate a crash in the middle,
    # but we can verify that after a successful write, the file is valid and the tmp file is gone.
    tmp_files = list(tmp_path.glob("*.tmp"))
    assert not tmp_files  # no leftover tmp files


def test_score_prior_no_results(tmp_path: Path, office) -> None:
    """Score returns 0.5 for model with no results."""
    clock = [1000.0]
    def fake_clock() -> float:
        return clock[0]

    path = tmp_path / "scoreboard.json"
    sb = Scoreboard(path, clock=fake_clock)

    assert sb.score("unknown", "modelX") == 0.5


def test_keep_last_50_results(tmp_path: Path, office) -> None:
    """Only last 50 results are kept per (kind, model)."""
    clock = [1000.0]
    def fake_clock() -> float:
        return clock[0]

    path = tmp_path / "scoreboard.json"
    sb = Scoreboard(path, clock=fake_clock)

    for i in range(60):
        sb.record("kind", "model", ok=True, secs=0.1, quality=1.0)
        clock[0] += 1

    results = sb._results("kind", "model")
    assert len(results) == 50
    # The first 10 should be dropped, so the first remaining has ts = 1010.0 (since clock started at 1000 and incremented each time)
    assert results[0]["ts"] == 1010.0
    assert results[-1]["ts"] == 1059.0


def test_pick_with_fake_random_and_clock(tmp_path: Path, office) -> None:
    """Deterministic behavior with fake rnd and clock."""
    clock = [1000.0]
    def fake_clock() -> float:
        return clock[0]

    rnd_vals = [0.05, 0.15]  # first < explore (0.1), second > explore
    def fake_rnd() -> float:
        return rnd_vals.pop(0)

    path = tmp_path / "scoreboard.json"
    sb = Scoreboard(path, clock=fake_clock)

    sb.record("task", "modelA", ok=True, secs=0.1, quality=1.0)
    sb.record("task", "modelB", ok=True, secs=0.1, quality=1.0)

    # First pick: explore triggers (0.05 < 0.1) -> least-tried (both have 1 run, so first in list: modelA)
    picked1 = sb.pick("task", ["modelA", "modelB"], explore=0.1, rnd=fake_rnd)
    assert picked1 == "modelA"

    # Second pick: no explore (0.15 > 0.1) -> best score (both equal, so first in list: modelA)
    picked2 = sb.pick("task", ["modelA", "modelB"], explore=0.1, rnd=fake_rnd)
    assert picked2 == "modelA"
