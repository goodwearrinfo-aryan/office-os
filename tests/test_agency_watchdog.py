"""Tests for the agency watchdog: heartbeats, stale workers, repeated stalls, summary."""
from __future__ import annotations

import pytest

from office_os.agency.watchdog import HOUR, STALLS_BEFORE_BENCH, Watchdog


class FakeClock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def test_alive_worker_not_flagged(office):
    clock = FakeClock()
    w = Watchdog(clock=clock, stale_after=100)
    w.beat("nemotron", 1)
    assert w.check() == []
    assert w.summary() == "1 workers alive, 0 restarted in the last hour"


def test_stale_worker_restarted(office):
    clock = FakeClock()
    requeued = []
    w = Watchdog(clock=clock, stale_after=100, requeue=lambda job_id, why: requeued.append((job_id, why)))
    w.beat("nemotron", 7)
    clock.advance(101)
    out = w.check()
    assert len(out) == 1
    assert out[0]["worker"] == "nemotron"
    assert out[0]["job_id"] == 7
    assert out[0]["action"] == "restart"
    assert out[0]["silent_for"] == pytest.approx(101)
    assert requeued and requeued[0][0] == 7


def test_repeated_stalls_bench_worker(office):
    clock = FakeClock()
    benched = []
    restarted = []
    w = Watchdog(clock=clock, stale_after=100,
                 requeue=lambda job_id, why: restarted.append(job_id),
                 bench=lambda worker, why: benched.append(worker))
    for _ in range(STALLS_BEFORE_BENCH):
        w.beat("glm", 3)
        clock.advance(101)
        out = w.check()
    assert out[0]["action"] == "bench"
    assert benched == ["glm"]
    assert restarted == [3, 3]


def test_summary_counts_alive_and_restarted(office):
    clock = FakeClock()
    w = Watchdog(clock=clock, stale_after=100, requeue=lambda job_id, why: None)
    w.beat("nemotron", 1)
    w.beat("glm", 2)
    assert w.summary() == "2 workers alive, 0 restarted in the last hour"
    clock.advance(101)
    w.check()
    assert w.summary() == "0 workers alive, 2 restarted in the last hour"


def test_restart_counts_only_last_hour(office):
    clock = FakeClock()
    w = Watchdog(clock=clock, stale_after=100, requeue=lambda job_id, why: None)
    w.beat("nemotron", 1)
    clock.advance(101)
    w.check()
    assert "1 restarted" in w.summary()
    clock.advance(HOUR + 1)
    assert "0 restarted" in w.summary()
