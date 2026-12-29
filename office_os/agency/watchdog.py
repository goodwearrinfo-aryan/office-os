"""Office's watchdog: the crew's workers tap its shoulder while they work, and this is the
one that notices when a tap stops coming.

A worker calls `beat(worker, job_id)` before every slow step. `check()` looks at everyone and
returns what should happen to the quiet ones: a worker silent longer than `stale_after` gets
action 'restart', and its job goes back in the queue with its partial work through the injected
`requeue(job_id, why)` callable. A worker that stalls BENCH_AFTER times inside one hour also
gets action 'bench', through the injected `bench(worker, why)`.

The watchdog only watches and asks. It never deletes a job, never cancels one, never sends
anything and never pays for anything; putting a job back in the queue is the crew's own job.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

STALE_AFTER = 300  # seconds a worker may be quiet before it counts as stalled
BENCH_AFTER = 3  # stalls in one hour that send a worker to the bench
HOUR = 3600.0  # the window the stalls and restarts are counted in


def _nothing(job_id: Any, why: str) -> None:
    """The default requeue: say nothing, do nothing."""
    return None


def _nobody(worker: str, why: str) -> None:
    """The default bench: say nothing, do nothing."""
    return None


class Watchdog:
    """Watches the crew's heartbeats and says what to do about the ones gone quiet."""

    def __init__(self, clock: Callable[[], float] = time.time,
                 stale_after: float = STALE_AFTER,
                 requeue: Optional[Callable[[Any, str], None]] = None,
                 bench: Optional[Callable[[str, str], None]] = None) -> None:
        self.clock = clock
        self.stale_after = float(stale_after)
        self._requeue = requeue or _nothing
        self._bench = bench or _nobody
        self._beats: Dict[str, float] = {}
        self._jobs: Dict[str, Optional[Any]] = {}
        self._handled: set = set()
        self._stalls: Dict[str, List[float]] = {}
        self._restarts: List[float] = []
        self._benched: List[float] = []

    def beat(self, worker: str, job_id: Optional[Any] = None) -> None:
        """Note that a worker is alive, holding `job_id`, and watch it from scratch again."""
        self._beats[worker] = float(self.clock())
        self._jobs[worker] = job_id
        self._handled.discard(worker)

    def forget(self, worker: str) -> None:
        """Drop a worker that has left the crew, so it is no longer watched."""
        self._beats.pop(worker, None)
        self._jobs.pop(worker, None)
        self._stalls.pop(worker, None)
        self._handled.discard(worker)

    def workers(self) -> List[str]:
        """The workers being watched, by name."""
        return sorted(self._beats)

    def silent_for(self, worker: str, now: Optional[float] = None) -> int:
        """How many seconds this worker has been quiet."""
        now = self.clock() if now is None else now
        return int(now - self._beats.get(worker, now))

    def check(self) -> List[Dict[str, Any]]:
        """Look at every worker; act on the ones silent past `stale_after`."""
        now = self.clock()
        out: List[Dict[str, Any]] = []
        for worker in sorted(self._beats):
            if worker in self._handled:
                continue
            quiet = now - self._beats[worker]
            if quiet <= self.stale_after:
                continue
            self._handled.add(worker)
            out.append(self._stall(worker, quiet))
        return out

    def summary(self) -> str:
        """One plain line for the dashboard."""
        now = self.clock()
        self._restarts = [t for t in self._restarts if now - t <= HOUR]
        self._benched = [t for t in self._benched if now - t <= HOUR]
        alive = sum(1 for w in self._beats if now - self._beats[w] <= self.stale_after)
        line = f"{alive} workers alive, {len(self._restarts)} restarted in the last hour"
        if self._benched:
            line += f", {len(self._benched)} benched"
        return line

    def _stall(self, worker: str, quiet: float) -> Dict[str, Any]:
        """One worker went quiet: give its job back, and bench it if it does this often."""
        job_id = self._jobs.get(worker)
        why = f"{worker} went silent for {int(quiet)}s"
        if job_id is not None:
            self._requeue(job_id, why)
        now = self.clock()
        stalls = [t for t in self._stalls.get(worker, []) if now - t <= HOUR]
        stalls.append(now)
        action = "restart"
        if len(stalls) >= BENCH_AFTER:
            action = "bench"
            self._stalls[worker] = []
            self._benched.append(now)
            self._bench(worker, f"{worker} stalled {len(stalls)} times in the last hour")
        else:
            self._stalls[worker] = stalls
            self._restarts.append(now)
        return {"worker": worker, "job_id": job_id, "silent_for": int(quiet), "action": action}
