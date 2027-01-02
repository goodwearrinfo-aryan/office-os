from __future__ import annotations

from typing import Any


class BuildHealthError(RuntimeError):
    """Raised when build health data is malformed."""


class BuildHealthReport:
    """Compute health metrics from a dict of build results."""

    def __init__(self, data: dict[str, list[dict[str, Any]]]) -> None:
        self._data = data

    def compute_pass_rate(self) -> float:
        """Return overall pass rate across all jobs (0.0 to 1.0)."""
        total = 0
        passed = 0
        for builds in self._data.values():
            for build in builds:
                total += 1
                if build.get("status") == "pass":
                    passed += 1
        if total == 0:
            return 0.0
        return passed / total

    def compute_flaky_jobs(self, threshold: float) -> list[str]:
        """Return job names whose fail rate exceeds threshold."""
        flaky = []
        for job, builds in self._data.items():
            if not builds:
                continue
            fails = sum(1 for b in builds if b.get("status") == "fail")
            fail_rate = fails / len(builds)
            if fail_rate > threshold:
                flaky.append(job)
        return flaky

    @staticmethod
    def compute_trend_arrow(prev_rate: float, curr_rate: float) -> str:
        """Return trend arrow: 'up', 'down', or 'stable'."""
        if curr_rate > prev_rate:
            return "up"
        if curr_rate < prev_rate:
            return "down"
        return "stable"

    def generate_report(self) -> dict[str, Any]:
        """Return a draft health report with summary fields."""
        pass_rate = self.compute_pass_rate()
        flaky_jobs = self.compute_flaky_jobs(0.1)
        trend_arrow = "stable"
        total_jobs = len(self._data)
        return {
            "pass_rate": pass_rate,
            "flaky_jobs": flaky_jobs,
            "trend_arrow": trend_arrow,
            "total_jobs": total_jobs,
        }
