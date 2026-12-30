"""Health checks for the crew's workers: heartbeats, stale workers, repeated stalls."""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

HOUR = 3600.0
STALLS_BEFORE_BENCH = 3


class Watchdog:
    """Tracks worker heartbeats and flags workers that have gone silent."""

    def __init__(self, clock: Callable[[], float] = time.time, stale_after: float = 300,
                 requeue: Optional[Callable[[Any, str], None]] = None,
                 bench: Optional[Callable[[str, str], None]] = None):
        self.clock = clock
        self.stale_after = stale_after
        self.requeue = requeue or (lambda job_id, why: None)
        self.bench = bench or (lambda worker, why: None)
        self._beats: Dict[str, Dict[str, Any]] = {}
        self._stalls: Dict[str, List[float]] = {}
        self._restarted: List[float] = []

    def beat(self, worker: str, job_id: Any = None) -> None:
        """Record a heartbeat from a worker."""
        self._beats[worker] = {"at": self.clock(), "job_id": job_id, "stalled": False}

    def check(self) -> List[Dict[str, Any]]:
        """Flag every worker silent longer than stale_after. Restart once or twice, bench on the third stall."""
        now = self.clock()
        out = []
        for worker, rec in list(self._beats.items()):
            silent = now - rec["at"]
            if silent <= self.stale_after or rec.get("stalled"):
                continue
            rec["stalled"] = True
            stalls = [t for t in self._stalls.get(worker, []) if now - t < HOUR]
            stalls.append(now)
            self._stalls[worker] = stalls
            why = f"silent for {silent:.0f}s"
            if len(stalls) >= STALLS_BEFORE_BENCH:
                self.bench(worker, why)
                action = "bench"
            else:
                self.requeue(rec["job_id"], why)
                self._restarted.append(now)
                action = "restart"
            out.append({"worker": worker, "job_id": rec["job_id"],
                        "silent_for": silent, "action": action})
        return out

    def summary(self) -> str:
        """One plain line for the dashboard."""
        now = self.clock()
        alive = sum(1 for rec in self._beats.values() if now - rec["at"] <= self.stale_after)
        restarted = sum(1 for t in self._restarted if now - t < HOUR)
        return f"{alive} workers alive, {restarted} restarted in the last hour"
