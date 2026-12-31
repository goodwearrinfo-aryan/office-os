"""Tests for office_os/agency/swarm.py."""

import pytest
from office_os.agency.swarm import Swarm


class FakeClock:
    def __init__(self, start=0.0):
        self._time = start

    def __call__(self):
        return self._time

    def advance(self, seconds):
        self._time += seconds


class FakeSleep:
    def __init__(self):
        self.slept = 0.0

    def __call__(self, seconds):
        self.slept += seconds


def make_board(jobs):
    """Return a claim function that atomically pops a job from the list."""
    board = list(jobs)

    def claim(worker, lanes):
        if board:
            return board.pop(0)
        return None

    return claim, board


def test_claim_takes_one_job_atomically():
    """Two workers claim; only one job should be returned."""
    job = {"id": "job1", "title": "test"}
    claim_fn, _ = make_board([job])

    def run(worker, job):
        pass

    workers = [{"name": "w1", "lanes": ["fast"]}, {"name": "w2", "lanes": ["hard"]}]
    s = Swarm(claim_fn, run, workers)

    # First claim gets the job.
    job1 = s.claim("w1", workers[0]["lanes"])
    assert job1 == job
    # Second claim gets nothing.
    job2 = s.claim("w2", workers[1]["lanes"])
    assert job2 is None


def test_run_executes_job():
    """run should be called with the job."""
    job = {"id": "job2", "title": "run test"}

    def claim(worker, lanes):
        return None

    run_called = {}

    def run(worker, job):
        run_called["worker"] = worker
        run_called["job"] = job

    workers = [{"name": "w1", "lanes": ["fast"]}]
    s = Swarm(claim, run, workers)
    s.run("w1", job)
    assert run_called == {"worker": "w1", "job": job}


def test_tick_skips_busy_workers():
    """A busy worker should not get a new job in tick; idle worker should."""
    job = {"id": "job3", "title": "busy skip"}
    claim_fn, _ = make_board([job])

    def run(worker, job):
        pass

    workers = [
        {"name": "busy_w", "lanes": ["fast"]},
        {"name": "idle_w", "lanes": ["fast"]},
    ]
    s = Swarm(claim_fn, run, workers)
    # Mark busy_w as busy.
    s._busy.add("busy_w")
    # Run tick; only idle_w should get the job.
    started = s.tick()
    assert started == [("idle_w", "job3")]
    # busy_w remains busy, idle_w becomes busy.
    assert "busy_w" in s._busy
    assert "idle_w" in s._busy


def test_backoff_grows_and_resets():
    """When no job is available, wait times grow 5,10,20,40,60 and reset after a job."""
    clock = FakeClock()
    sleep = FakeSleep()

    # Board starts empty, then we add a job after a few ticks.
    board = []
    def claim_fn(worker, lanes):
        if board:
            return board.pop(0)
        return None

    def run(worker, job):
        pass

    workers = [{"name": "w1", "lanes": ["fast"]}]
    s = Swarm(claim_fn, run, workers, sleep=sleep, clock=clock)

    # First tick: no job -> wait 5
    s.tick()
    assert s._wait_times["w1"] == 5
    assert sleep.slept == 5

    # Second tick: no job -> wait 10
    clock.advance(5)
    sleep.slept = 0
    s.tick()
    assert s._wait_times["w1"] == 10
    assert sleep.slept == 10

    # Third: 20
    clock.advance(10)
    sleep.slept = 0
    s.tick()
    assert s._wait_times["w1"] == 20
    assert sleep.slept == 20

    # Fourth: 40
    clock.advance(20)
    sleep.slept = 0
    s.tick()
    assert s._wait_times["w1"] == 40
    assert sleep.slept == 40

    # Fifth: 60 (max)
    clock.advance(40)
    sleep.slept = 0
    s.tick()
    assert s._wait_times["w1"] == 60
    assert sleep.slept == 60

    # Sixth: still 60
    clock.advance(60)
    sleep.slept = 0
    s.tick()
    assert s._wait_times["w1"] == 60
    assert sleep.slept == 60

    # Now add a job; next tick should claim it and reset wait time.
    board.append({"id": "job4", "title": "backoff"})
    clock.advance(60)
    sleep.slept = 0
    started = s.tick()
    assert started == [("w1", "job4")]
    assert "w1" not in s._wait_times
    assert sleep.slept == 0  # no sleep when job claimed


def test_status_lines():
    """status() returns one line per worker: busy, idle, or waiting N s."""
    clock = FakeClock()
    sleep = FakeSleep()

    def claim_fn(worker, lanes):
        return None

    def run(worker, job):
        pass

    workers = [
        {"name": "w1", "lanes": ["fast"]},
        {"name": "w2", "lanes": ["hard"]},
    ]
    s = Swarm(claim_fn, run, workers, sleep=sleep, clock=clock)

    # Initially all idle.
    lines = s.status()
    assert lines == ["w1 idle", "w2 idle"]

    # Make w1 busy.
    s._busy.add("w1")
    lines = s.status()
    assert lines == ["w1 busy", "w2 idle"]

    # Make w2 wait 10s.
    s._wait_times["w2"] = 10
    lines = s.status()
    assert lines == ["w1 busy", "w2 waiting 10s"]

    # Clear w1 busy, w2 still waiting.
    s._busy.remove("w1")
    lines = s.status()
    assert lines == ["w1 idle", "w2 waiting 10s"]
