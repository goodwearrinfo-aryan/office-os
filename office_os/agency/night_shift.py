from __future__ import annotations


class NightShiftError(RuntimeError):
    """Raised when a night shift operation fails."""


def _parse_time(time_str: str) -> int:
    """Convert HH:MM to minutes since midnight."""
    try:
        hours, minutes = map(int, time_str.split(":"))
        if not (0 <= hours < 24 and 0 <= minutes < 60):
            raise ValueError
        return hours * 60 + minutes
    except Exception as exc:
        raise NightShiftError(f"invalid time format: {time_str}") from exc


def is_night_shift(time: str, shift_start: str, shift_end: str) -> bool:
    """Return True if time falls within the night shift window (inclusive)."""
    t = _parse_time(time)
    start = _parse_time(shift_start)
    end = _parse_time(shift_end)

    if start <= end:
        return start <= t <= end
    return t >= start or t <= end


class NightShift:
    """Night shift policy with heavy job flag."""

    def __init__(self, shift_start: str, shift_end: str, is_heavy: bool = False) -> None:
        self.shift_start = shift_start
        self.shift_end = shift_end
        self.is_heavy = is_heavy

    def heavy(self, job: object) -> bool:
        """Return True if job is considered heavy for this shift."""
        return self.is_heavy
