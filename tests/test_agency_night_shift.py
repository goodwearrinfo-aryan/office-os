import pytest

from office_os.agency.night_shift import is_night_shift, NightShift


def test_night_shift_true(office, tmp_path):
    """Time 01:00 falls within 22:00-06:00 night shift."""
    assert is_night_shift("01:00", "22:00", "06:00") is True


def test_night_shift_false(office, tmp_path):
    """Time 10:00 falls outside 22:00-06:00 night shift."""
    assert is_night_shift("10:00", "22:00", "06:00") is False


def test_night_shift_midnight(office, tmp_path):
    """Time 00:30 falls within midnight-crossing shift 23:00-01:00."""
    assert is_night_shift("00:30", "23:00", "01:00") is True


def test_night_shift_edge_start(office, tmp_path):
    """Exact start time 22:00 is included in shift 22:00-06:00."""
    assert is_night_shift("22:00", "22:00", "06:00") is True


def test_night_shift_edge_end(office, tmp_path):
    """Exact end time 06:00 is included in shift 22:00-06:00."""
    assert is_night_shift("06:00", "22:00", "06:00") is True


def test_night_shift_heavy_true(office, tmp_path):
    """NightShift with is_heavy=True returns True for heavy(job)."""
    policy = NightShift("22:00", "06:00", is_heavy=True)
    assert policy.heavy(object()) is True


def test_night_shift_heavy_false(office, tmp_path):
    """NightShift with is_heavy=False returns False for heavy(job)."""
    policy = NightShift("22:00", "06:00", is_heavy=False)
    assert policy.heavy(object()) is False
