from __future__ import annotations


class CheckStreakError(RuntimeError):
    """Raised when streak tracking encounters an invalid state."""


class CheckStreakTracker:
    """Track morning trading check streak toward five clean days."""

    def __init__(self, history: list[dict] | None = None) -> None:
        """Initialize tracker with optional history of past checks."""
        self._streak = 0
        if history:
            for record in history:
                self.record_check(
                    record["day_index"],
                    record["passed"],
                    record["fixed_by_claude"],
                )

    def record_check(self, day_index: int, passed: bool, fixed_by_claude: bool) -> None:
        """Record a check result. Resets streak on failure or Claude fix."""
        if not passed or fixed_by_claude:
            self._streak = 0
        else:
            self._streak += 1

    def current_streak(self) -> int:
        """Return current consecutive clean days count."""
        return self._streak

    def is_done_right(self, days: int) -> bool:
        """Return True if streak has reached or exceeded given days."""
        return self._streak >= days

    def reset_streak(self) -> None:
        """Manually reset streak to zero."""
        self._streak = 0
