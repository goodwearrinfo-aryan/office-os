from __future__ import annotations
from collections import defaultdict


class Flaky:
    """Track test results and identify flaky tests per commit."""

    def __init__(self) -> None:
        self.record: list[dict] = []

    def add(self, test: str, commit: str, passed: bool) -> Flaky:
        """Record a test result for a commit."""
        self.record.append({"test": test, "commit": commit, "passed": passed})
        return self

    def flaky(self) -> list[tuple[str, int, int]]:
        """
        Return tests that both passed and failed on the same commit.

        Each entry is (test, total_runs, fail_count) for that commit.
        Sorted by fail_count descending (worst first).
        """
        groups: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: {"pass": 0, "fail": 0})
        for row in self.record:
            key = (row["test"], row["commit"])
            if row["passed"]:
                groups[key]["pass"] += 1
            else:
                groups[key]["fail"] += 1

        result: list[tuple[str, int, int]] = []
        for (test, _commit), counts in groups.items():
            if counts["pass"] > 0 and counts["fail"] > 0:
                total = counts["pass"] + counts["fail"]
                result.append((test, total, counts["fail"]))

        result.sort(key=lambda x: x[2], reverse=True)
        return result
