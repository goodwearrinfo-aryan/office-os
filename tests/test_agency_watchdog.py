"""Tests for the watchdog: a fake clock, fake requeue and bench callables, no sleeping."""
from __future__ import annotations

from office_os.agency.watchdog import (
    BENCH_AFTER,
    HOUR,
    STALE_AFTER,
    Watchdog,
    _nothing,
    _nobody,
)


class FakeClock:
    """A clock the test moves by hand."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = float(now)

    def __call__(self) -> float:
        return self.now

    def move(self, seconds: float) -> float:
        self.now += seconds
        return self.now


class Notes:
    """Records what the watchdog asked for, instead of doing it."""

    def __init__(self) -> None:
        self.requeued = []
        self.benched = []

    def requeue(self, job_id, why):
        self.requeued.append((job_id, why))

    def bench(self, worker, why):
        self.benched.append((worker, why))


def make(stale_after: float = STALE_AFTER, clock: FakeClock = None):
    """A watchdog on a fake clock with note-taking callables."""
    clock = clock or FakeClock()
    notes = Notes()
    dog = Watchdog(clock=clock, stale_after=stale_after,
                   requeue=notes.requeue, bench=notes.bench)
    return dog, clock, notes


def test_default_callables_are_noops():
    """The default requeue and bench do nothing and raise nothing."""
    _nothing(7, "why")
    _nobody("worker", "why")


def test_alive_worker_is_left_alone():
    """A worker tapping its shoulder gets no action at all."""
    dog, clock, notes = make()
    dog.beat("nemotron #1", job_id=7)
    clock.move(60)
    assert dog.check() == []
    assert notes.requeued == [] and notes.benched == []
    assert dog.workers() == ["nemotron #1"]
    assert dog.silent_for("nemotron #1") == 60


def test_silent_worker_is_restarted_and_its_job_requeued():
    """Past stale_after the worker is restarted and its job goes back with its partial work."""
    dog, clock, notes = make(stale_after=300)
    dog.beat("glm #2", job_id=42)
    clock.move(301)
    out = dog.check()
    assert out == [{"worker": "glm #2", "job_id": 42, "silent_for": 301, "action": "restart"}]
    assert notes.requeued == [(42, "glm #2 went silent for 301s")]
    assert notes.benched == []


def test_a_stall_is_only_handled_once():
    """Checking again before a new beat does not requeue the same job twice."""
    dog, clock, notes = make(stale_after=100)
    dog.beat("qwen #1", job_id=3)
    clock.move(150)
    assert len(dog.check()) == 1
    clock.move(150)
    assert dog.check() == []
    assert len(notes.requeued) == 1


def test_a_new_beat_starts_the_watch_again():
    """A worker that taps again is alive and watchable from scratch."""
    dog, clock, notes = make(stale_after=100)
    dog.beat("qwen #1", job_id=3)
    clock.move(150)
    assert dog.check()[0]["action"] == "restart"
    dog.beat("qwen #1", job_id=9)
    assert dog.check() == []
    clock.move(101)
    out = dog.check()
    assert out[0]["job_id"] == 9 and out[0]["action"] == "restart"
    assert notes.requeued[-1][0] == 9


def test_repeated_stalls_bench_the_worker():
    """BENCH_AFTER stalls in one hour send the worker to the bench, not to the queue again."""
    dog, clock, notes = make(stale_after=100)
    actions = []
    for i in range(BENCH_AFTER):
        dog.beat("deepseek #1", job_id=100 + i)
        clock.move(101)
        actions.append(dog.check()[0]["action"])
    assert actions == ["restart"] * (BENCH_AFTER - 1) + ["bench"]
    assert [j for j, _ in notes.requeued] == [100 + i for i in range(BENCH_AFTER)]
    assert notes.benched == [("deepseek #1",
                              f"deepseek #1 stalled {BENCH_AFTER} times in the last hour")]


def test_stalls_outside_the_hour_do_not_bench():
    """Stalls more than an hour apart are counted on their own, so nobody is benched."""
    dog, clock, notes = make(stale_after=100)
    actions = []
    for _ in range(BENCH_AFTER):
        dog.beat("nemotron #2", job_id=1)
        clock.move(101)
        actions.append(dog.check()[0]["action"])
        clock.move(HOUR)
    assert actions == ["restart"] * BENCH_AFTER
    assert notes.benched == []


def test_worker_without_a_job_is_only_restarted():
    """A worker with no job in hand is restarted, and nothing is requeued."""
    dog, clock, notes = make(stale_after=50)
    dog.beat("idle #1")
    clock.move(51)
    out = dog.check()
    assert out == [{"worker": "idle #1", "job_id": None, "silent_for": 51, "action": "restart"}]
    assert notes.requeued == []


def test_forget_drops_a_worker():
    """A worker that has left the crew is no longer watched or counted."""
    dog, clock, notes = make(stale_after=100)
    dog.beat("glm #1", job_id=5)
    dog.beat("glm #2", job_id=6)
    dog.forget("glm #1")
    clock.move(200)
    out = dog.check()
    assert [row["worker"] for row in out] == ["glm #2"]
    assert dog.workers() == ["glm #2"]
    assert dog.summary() == "0 workers alive, 1 restarted in the last hour"


def test_summary_counts_alive_and_restarted():
    """One plain line for the dashboard."""
    dog, clock, notes = make(stale_after=300)
    for i in range(6):
        dog.beat(f"w #{i}", job_id=i)
    assert dog.summary() == "6 workers alive, 0 restarted in the last hour"
    clock.move(301)
    dog.check()
    dog.beat("w #0", job_id=0)
    assert dog.summary() == "1 workers alive, 6 restarted in the last hour"


def test_summary_mentions_the_benched():
    """A benched worker is named in the line too."""
    dog, clock, notes = make(stale_after=100)
    for _ in range(BENCH_AFTER):
        dog.beat("glm #3", job_id=8)
        clock.move(101)
        dog.check()
    assert dog.summary() == "0 workers alive, 2 restarted in the last hour, 1 benched"


def test_old_restarts_fall_out_of_the_summary():
    """Restarts older than an hour are no longer counted."""
    dog, clock, notes = make(stale_after=100)
    dog.beat("qwen #2", job_id=11)
    clock.move(101)
    dog.check()
    assert dog.summary() == "0 workers alive, 1 restarted in the last hour"
    clock.move(HOUR + 1)
    assert dog.summary() == "0 workers alive, 0 restarted in the last hour"


def test_default_watchdog_runs_without_callables():
    """A watchdog built with no callables still checks and summarizes."""
    clock = FakeClock()
    dog = Watchdog(clock=clock, stale_after=100)
    dog.beat("nemotron #1", job_id=1)
    clock.move(150)
    out = dog.check()
    assert out[0]["action"] == "restart"
    assert dog.summary() == "0 workers alive, 1 restarted in the last hour"
