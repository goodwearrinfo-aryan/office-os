import pytest

from office_os.agency.check_streak import CheckStreakTracker, CheckStreakError


def test_new_tracker_zero_streak() -> None:
    tracker = CheckStreakTracker()
    assert tracker.current_streak() == 0


def test_streak_increments() -> None:
    tracker = CheckStreakTracker()
    tracker.record_check(0, True, False)
    assert tracker.current_streak() == 1


def test_streak_resets_on_claude_fix() -> None:
    tracker = CheckStreakTracker()
    tracker.record_check(0, False, True)
    assert tracker.current_streak() == 0


def test_streak_resets_on_failed_check() -> None:
    tracker = CheckStreakTracker()
    tracker.record_check(0, False, False)
    tracker.record_check(1, True, False)
    assert tracker.current_streak() == 1


def test_done_right_five_streak() -> None:
    tracker = CheckStreakTracker()
    for _ in range(5):
        tracker.record_check(0, True, False)
    assert tracker.is_done_right(5) is True


def test_done_right_four_streak() -> None:
    tracker = CheckStreakTracker()
    for _ in range(3):
        tracker.record_check(0, True, False)
    assert tracker.is_done_right(5) is False
