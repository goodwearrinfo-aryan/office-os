"""Tests for office_os.agency.skillcheck (fixed clocks, fake switch)."""

import copy
import json

from office_os.agency import skillcheck
from office_os.agency.skillcheck import (
    BRIEF_LINES,
    DAY,
    KEEP_RATE,
    MIN_USES_MONTH,
    MONTH,
    OFF_MIN_USES,
    OFF_RATE,
    WEEK,
    WINDOW,
    _line,
    _recent,
    due,
    grade,
    weekly,
)

NOW = 40 * MONTH  # fixed epoch seconds, no wall clock, no sleep


def uses(count, won, start=None, step=60):
    """Build ``count`` result dicts, newest last, inside the last month."""
    if start is None:
        start = NOW - step * count
    return [{"at": start + step * i, "won": won} for i in range(count)]


class FakeSwitch:
    """Records every switch call; never touches real state."""

    def __init__(self):
        self.calls = []

    def __call__(self, skill_id, on=True):
        self.calls.append((skill_id, on))

    def off(self):
        return [name for name, on in self.calls if on is False]


def test_constants_are_plain_numbers():
    assert DAY == 24 * 3600
    assert WEEK == 7 * DAY
    assert MONTH == 30 * DAY
    assert WINDOW == 10
    assert KEEP_RATE == 0.6
    assert OFF_RATE == 0.3
    assert OFF_MIN_USES == 5
    assert MIN_USES_MONTH == 3
    assert BRIEF_LINES == 8


def test_recent_keeps_last_ten_and_month(office):
    old = uses(4, True, start=NOW - 40 * DAY)
    fresh = uses(12, True, start=NOW - 12 * 60)
    recent, month = _recent(old + fresh, NOW)
    assert len(recent) == WINDOW
    assert len(month) == WINDOW
    assert recent == fresh[-WINDOW:]


def test_recent_empty(office):
    assert _recent([], NOW) == ([], [])


def test_grade_empty_is_watch(office):
    report = grade("read Meesho orders", [], NOW)
    assert report["skill_id"] == "read Meesho orders"
    assert report["uses"] == 0
    assert report["wins"] == 0
    assert report["win_rate"] == 0.0
    assert report["verdict"] == "watch"


def test_grade_keep(office):
    report = grade("read Meesho orders", uses(5, True), NOW)
    assert report["uses"] == 5
    assert report["wins"] == 5
    assert report["win_rate"] == 1.0
    assert report["verdict"] == "keep"


def test_grade_watch_on_low_win_rate(office):
    results = uses(2, True) + uses(3, False)
    report = grade("read Meesho orders", results, NOW)
    assert report["uses"] == 5
    assert report["wins"] == 2
    assert report["win_rate"] == 0.4
    assert report["win_rate"] < KEEP_RATE
    assert report["verdict"] == "watch"


def test_grade_switch_off(office):
    results = uses(1, True) + uses(5, False)
    report = grade("read Meesho orders", results, NOW)
    assert report["uses"] == 6
    assert report["wins"] == 1
    assert report["win_rate"] < OFF_RATE
    assert report["verdict"] == "switch off"


def test_grade_switch_off_needs_five_uses(office):
    report = grade("read Meesho orders", uses(4, False), NOW)
    assert report["uses"] == 4
    assert report["win_rate"] == 0.0
    assert report["verdict"] == "watch"


def test_grade_counts_only_last_ten_uses(office):
    results = uses(5, False, start=NOW - 10 * 60 * 12) + uses(7, True)
    report = grade("read Meesho orders", results, NOW)
    assert report["uses"] == WINDOW
    assert report["wins"] == 7
    assert report["win_rate"] == 0.7
    assert report["verdict"] == "keep"


def test_grade_watch_when_too_few_uses_this_month(office):
    results = uses(5, True, start=NOW - 40 * DAY)
    report = grade("read Meesho orders", results, NOW)
    assert report["uses"] == 5
    assert report["win_rate"] == 1.0
    assert report["verdict"] == "watch"


def test_grade_defaults_now_to_newest_use(office):
    results = uses(5, True)
    assert grade("s", results) == grade("s", results, NOW)


def test_due_exactly_a_week(office):
    assert due(NOW - WEEK, NOW) is True


def test_due_before_a_week(office):
    assert due(NOW - WEEK + 1, NOW) is False


def test_due_long_ago(office):
    assert due(NOW - 90 * DAY, NOW) is True


def test_line_is_plain(office):
    report = grade("read Meesho orders", uses(6, False), NOW)
    line = _line("read Meesho orders", report)
    assert line.startswith('Skill "read Meesho orders": won 0 of 6')
    assert line.endswith("- switch off.")


def test_weekly_switches_off_and_keeps(office):
    skills = ["good", "bad", "meh"]
    results_by_id = {
        "good": uses(6, True),
        "bad": uses(6, False),
        "meh": uses(3, False),
    }
    before = copy.deepcopy(results_by_id)
    switch = FakeSwitch()
    out = weekly(skills, results_by_id, NOW, switch)
    assert out["switched_off"] == ["bad"]
    assert out["watch"] == ["meh"]
    assert out["kept"] == ["good"]
    assert switch.off() == ["bad"]
    assert switch.calls == [("bad", False)]
    assert results_by_id == before


def test_weekly_brief_is_at_most_eight_lines(office):
    skills = ["s%d" % i for i in range(12)]
    results_by_id = {name: uses(6, True) for name in skills}
    out = weekly(skills, results_by_id, NOW, FakeSwitch())
    assert len(out["brief"]) == BRIEF_LINES
    assert all(isinstance(line, str) for line in out["brief"])
    assert out["brief"][0].startswith('Skill "s0": won 6 of 6')


def test_weekly_missing_skill_is_watch(office):
    out = weekly(["ghost"], {}, NOW, FakeSwitch())
    assert out["watch"] == ["ghost"]
    assert out["kept"] == []
    assert out["switched_off"] == []
    assert out["brief"] == ['Skill "ghost": won 0 of 0 recent uses (0%) - watch.']


def test_weekly_reads_saved_results_from_disk(office, tmp_path):
    """Results live in a plain json file under tmp_path; nothing is deleted."""
    path = tmp_path / "results.json"
    saved = {"bad": uses(6, False), "good": uses(6, True)}
    path.write_text(json.dumps(saved))
    results_by_id = json.loads(path.read_text())
    switch = FakeSwitch()
    out = weekly(sorted(results_by_id), results_by_id, NOW, switch)
    assert out["switched_off"] == ["bad"]
    assert out["kept"] == ["good"]
    assert json.loads(path.read_text()) == saved
