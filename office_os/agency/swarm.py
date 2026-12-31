"""Office's swarm: idle workers pull jobs from a shared board atomically.

Swarm(claim, run, workers, sleep=time.sleep, clock=time.time) where
  claim(worker, lanes) -> job or None takes one job atomically and returns None
  if no job is available.
  run(worker, job) does the job.
  tick() gives every idle worker the chance to claim one job (still one worker per job;
  a worker that is busy is skipped) and returns the list of (worker, job id) started.
  status() gives one plain line per worker: busy with a job, idle, or waiting N s.

The wait before a claim retry grows 5, 10, 20, 40, 60 seconds (max) and resets when a job
is obtained. The clock argument lets tests control time.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional, Tuple

Job = Dict[str, Any]


class Swarm:
    """Swarm of workers that claim and run jobs from a shared board."""

    def __init__(
        self,
        claim: Callable[[str, List[str]], Optional[Job]],
        run: Callable[[str, Job], Any],
        workers: List[Dict[str, Any]],
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._claim = claim
        self._run = run
        # Preserve the order of workers as given
        self._workers = {w["name"]: w for w in workers}
        self._worker_names = [w["name"] for w in workers]
        self._sleep = sleep
        self._clock = clock
        self._busy: set[str] = set()
        self._wait_times: Dict[str, int] = {}  # worker name -> next wait in seconds

    def _next_wait(self, worker: str) -> int:
        """Return the next wait time for *worker* (5, 10, 20, 40, 60 seconds)."""
        wait = self._wait_times.get(worker, 0)
        if wait == 0:
            return 5
        if wait == 5:
            return 10
        if wait == 10:
            return 20
        if wait == 20:
            return 40
        if wait == 40:
            return 60
        return 60  # already at max

    def claim(self, worker: str, lanes: List[str]) -> Optional[Job]:
        """Take one job atomically if available, otherwise return None."""
        if worker not in self._workers:
            return None
        if worker in self._busy:
            return None
        return self._claim(worker, lanes)

    def run(self, worker: str, job: Job) -> None:
        """Execute *job* with *worker*."""
        self._run(worker, job)

    def tick(self) -> List[Tuple[str, str]]:
        """Give each idle worker a chance to claim one job; return list of (worker, job id)
        for jobs that were started. Busy workers are skipped."""
        started: List[Tuple[str, str]] = []
        for name in self._worker_names:
            if name in self._busy:
                continue  # busy, skip
            w = self._workers[name]
            job = self._claim(name, w.get("lanes", []))
            if job is None:
                # No job; back off
                wait = self._next_wait(name)
                self._wait_times[name] = wait
                self._sleep(wait)
                continue
            # Claim successful: mark worker busy and run the job
            self._busy.add(name)
            self._run(name, job)
            started.append((name, str(job["id"])))
            # Reset wait time after getting a job
            self._wait_times.pop(name, None)
        return started

    def status(self) -> List[str]:
        """Return a list of status lines, one per worker in the original order."""
        lines = []
        for name in self._worker_names:
            if name in self._busy:
                lines.append(f"{name} busy")
            else:
                wait = self._wait_times.get(name, 0)
                if wait == 0:
                    lines.append(f"{name} idle")
                else:
                    lines.append(f"{name} waiting {wait}s")
        return lines
