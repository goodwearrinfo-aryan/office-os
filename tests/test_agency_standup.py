"""Made-up standup tests for Office. No network, no keys, no real clock."""
from datetime import date

from office_os.agency.standup import (
    DONE,
    DOING,
    NONE,
    STUCK,
    WEEK_LIMIT,
    _entry,
    _line,
    _open_items,
    _titles,
    note,
    week,
)

DAY = date(2024, 5, 10)
YESTERDAY = date(2024, 5, 9)


def _jobs():
    """A few made-up jobs for Office tests."""
    return [
        {"title": "Invoice check", "status": DONE, "day": YESTERDAY},
        {"title": "Site visit", "status": DOING, "day": DAY},
        {"title": "Vendor reply", "status": STUCK, "day": DAY},
        {"title": "Old task", "status": DONE, "day": date(2024, 5, 1)},
    ]


def test_note_lists_done_doing_stuck(office):
    """note gives the three short lines in order."""
    assert office is not None
    assert note("Asha", _jobs(), DAY) == [
        "done yesterday: Invoice check",
        "doing today: Site visit",
        "stuck on: Vendor reply",
    ]


def test_note_empty_jobs(office):
    """note says none on every line when there are no jobs."""
    assert office is not None
    assert note("Asha", [], DAY) == [
        "done yesterday: none",
        "doing today: none",
        "stuck on: none",
    ]


def test_note_ignores_other_days(office):
    """Jobs from other days stay out of the standup note."""
    assert office is not None
    jobs = [
        {"title": "Late done", "status": DONE, "day": date(2024, 5, 8)},
        {"title": "Tomorrow doing", "status": DOING, "day": date(2024, 5, 11)},
    ]
    assert note("Asha", jobs, DAY) == [
        "done yesterday: none",
        "doing today: none",
        "stuck on: none",
    ]


def test_note_keeps_order_and_joins(office):
    """Several jobs on one line keep their order, joined with commas."""
    assert office is not None
    jobs = [
        {"title": "First", "status": DOING, "day": DAY},
        {"title": "Second", "status": DOING, "day": DAY},
    ]
    assert note("Asha", jobs, DAY)[1] == "doing today: First, Second"


def test_note_words_are_plain(office):
    """The note uses the none word from the module."""
    assert office is not None
    assert NONE == "none"
    assert note("Asha", [], DAY)[0].endswith(NONE)


def test_titles_helper(office):
    """_titles picks only matching status and day."""
    assert office is not None
    assert _titles(_jobs(), STUCK, DAY) == ["Vendor reply"]
    assert _titles(_jobs(), DONE, DAY) == []


def test_line_helper(office):
    """_line labels a list, or falls back to none."""
    assert office is not None
    assert _line("stuck on", ["Vendor reply"]) == "stuck on: Vendor reply"
    assert _line("stuck on", []) == "stuck on: none"


def test_week_excludes_done_and_caps_at_seven(office):
    """week drops done items and never returns more than 7."""
    assert office is not None
    jobs = [{"title": "Done one", "status": DONE, "day": DAY}]
    plan = [{"title": "Done one", "day": DAY}] + [
        {"title": "Item %d" % i, "day": DAY} for i in range(9)
    ]
    result = week("Asha", jobs, plan)
    assert len(result) == WEEK_LIMIT
    assert [r["title"] for r in result] == ["Item %d" % i for i in range(7)]
    assert all(r["manager"] == "Asha" for r in result)


def test_week_empty_plan(office):
    """week of an empty plan is empty."""
    assert office is not None
    assert week("Asha", [], []) == []


def test_week_keeps_day_and_manager(office):
    """Each weekly entry carries manager, title and day."""
    assert office is not None
    plan = [{"title": "Stock count", "day": DAY}]
    assert week("Asha", [], plan) == [
        {"manager": "Asha", "title": "Stock count", "day": DAY}
    ]


def test_open_items_and_entry_helpers(office):
    """_open_items filters done titles; _entry shapes one row."""
    assert office is not None
    jobs = [{"title": "Done one", "status": DONE, "day": DAY}]
    plan = [{"title": "Done one", "day": DAY}, {"title": "Open one", "day": DAY}]
    assert [p["title"] for p in _open_items(jobs, plan)] == ["Open one"]
    assert _entry("Asha", plan[1]) == {
        "manager": "Asha",
        "title": "Open one",
        "day": DAY,
    }


def test_note_and_week_do_not_change_inputs(office, tmp_path):
    """Both helpers leave the caller's jobs and plan untouched."""
    assert office is not None
    jobs = _jobs()
    plan = [{"title": "Site visit", "day": DAY}]
    before_jobs = list(jobs)
    before_plan = list(plan)
    note("Asha", jobs, DAY)
    week("Asha", jobs, plan)
    assert jobs == before_jobs
    assert plan == before_plan
