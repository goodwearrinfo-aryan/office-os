"""Tests for office_os.agency.weekly_demo.

All data is made up. Clocks are passed in as arguments; nothing here
reads a clock, a file or a network.
"""

import datetime as _dt

import pytest

from office_os.agency.weekly_demo import (
    WEEK_DAYS,
    MAX_SCENES,
    FINISHED,
    MERGED,
    OPENED,
    _SHOWN_STATES,
    _EMPTY,
    _day,
    _text,
    _in_week,
    _sort_key,
    _finished_jobs,
    _week_prs,
    _count_state,
    _lines,
    _learned,
    week,
    _scene_name,
    _scene_what,
    _scene_show,
    _scenes,
    _closing,
    script,
)


NOW = _dt.datetime(2024, 6, 10, 12, 0, 0)


def _job(**kw):
    base = {
        "id": "job-1",
        "name": "Invoice check",
        "status": FINISHED,
        "finished_at": _dt.datetime(2024, 6, 9, 9, 0, 0),
        "what": "Checks invoices for a small shop.",
        "show": "Show the invoice screen.",
    }
    base.update(kw)
    return base


def _pr(**kw):
    base = {
        "id": "pr-1",
        "state": MERGED,
        "updated_at": _dt.datetime(2024, 6, 8, 10, 0, 0),
    }
    base.update(kw)
    return base


def test_constants():
    assert WEEK_DAYS == 7
    assert MAX_SCENES == 8
    assert FINISHED == "finished"
    assert MERGED == "merged"
    assert OPENED == "opened"
    assert _SHOWN_STATES == (MERGED, OPENED)
    assert isinstance(_EMPTY, str)


def test_day_handles_datetime_date_and_other():
    assert _day(_dt.datetime(2024, 6, 10, 5, 30)) == _dt.date(2024, 6, 10)
    assert _day(_dt.date(2024, 6, 10)) == _dt.date(2024, 6, 10)
    assert _day("2024-06-10") is None
    assert _day(None) is None


def test_text_cleans_whitespace_and_handles_none():
    assert _text({"k": "  hello\n  world  "}, "k") == "hello world"
    assert _text({"k": None}, "k") == ""
    assert _text({}, "k") == ""
    assert _text({"k": 42}, "k") == "42"


def test_in_week_boundaries():
    start = _dt.date(2024, 6, 4)
    assert _in_week({"d": _dt.date(2024, 6, 4)}, "d", start) is True
    assert _in_week({"d": _dt.date(2024, 6, 10)}, "d", start) is True
    assert _in_week({"d": _dt.date(2024, 6, 3)}, "d", start) is False
    assert _in_week({"d": _dt.date(2024, 6, 11)}, "d", start) is False
    assert _in_week({"d": "nope"}, "d", start) is False


def test_sort_key_orders_by_date_then_id():
    a = {"id": "b", "finished_at": _dt.date(2024, 6, 5)}
    b = {"id": "a", "finished_at": _dt.date(2024, 6, 5)}
    c = {"id": "z", "finished_at": _dt.date(2024, 6, 2)}
    assert sorted([a, b, c], key=_sort_key) == [c, b, a]


def test_finished_jobs_filters_and_sorts():
    jobs = [
        _job(id="old", finished_at=_dt.date(2024, 5, 1)),
        _job(id="new", finished_at=_dt.date(2024, 6, 9)),
        _job(id="mid", finished_at=_dt.date(2024, 6, 6)),
        _job(id="running", status="running", finished_at=_dt.date(2024, 6, 9)),
    ]
    kept = _finished_jobs(jobs, _dt.date(2024, 6, 4))
    assert [j["id"] for j in kept] == ["mid", "new"]


def test_week_prs_filters_states_and_week():
    prs = [
        _pr(id="m", state=MERGED, updated_at=_dt.date(2024, 6, 9)),
        _pr(id="o", state=OPENED, updated_at=_dt.date(2024, 6, 5)),
        _pr(id="x", state="closed", updated_at=_dt.date(2024, 6, 9)),
        _pr(id="old", state=MERGED, updated_at=_dt.date(2024, 5, 1)),
    ]
    kept = _week_prs(prs, _dt.date(2024, 6, 4))
    assert [p["id"] for p in kept] == ["o", "m"]


def test_count_state():
    prs = [_pr(state=MERGED), _pr(state=MERGED), _pr(state=OPENED)]
    assert _count_state(prs, MERGED) == 2
    assert _count_state(prs, OPENED) == 1
    assert _count_state(prs, "closed") == 0


def test_lines_dedupes_and_caps():
    items = [{"k": "same"} for _ in range(10)] + [{"k": "other"}]
    out = _lines(items, "k")
    assert out == ["same", "other"]
    many = [{"k": "line %d" % i} for i in range(20)]
    assert len(_lines(many, "k")) == MAX_SCENES


def test_learned_prompts_errors_and_fixed():
    finished = [
        _job(id="j1", prompt_id="p1", prompt_note="Ask for the total first."),
        _job(id="j2", name="Payroll", error_before="timeout", error_after="ok"),
        _job(id="j3", name="Stock", error_before="bad key"),
    ]
    learned = _learned(finished)
    assert learned["prompts"] == ["Prompt p1 now says: Ask for the total first."]
    assert learned["fixed"] == ["Payroll passed after failing with: timeout"]
    assert learned["errors"] == ["Stopped repeating: bad key"]


def test_week_collects_and_raises_on_bad_now():
    jobs = [_job(id="a"), _job(id="b", status="running")]
    prs = [_pr(id="p")]
    data = week(jobs, prs, NOW)
    assert data["start"] == _dt.date(2024, 6, 4)
    assert data["end"] == _dt.date(2024, 6, 10)
    assert data["days"] == WEEK_DAYS
    assert [j["id"] for j in data["finished"]] == ["a"]
    assert [p["id"] for p in data["prs"]] == ["p"]
    assert "learned" in data
    with pytest.raises(ValueError):
        week(jobs, prs, "not a date")


def test_scene_fallbacks():
    bare = {"id": "job-9"}
    assert _scene_name(bare) == "job-9"
    assert _scene_name({}) == "a build"
    assert _scene_what(bare) == "job-9 is ready in Office."
    assert _scene_show(bare) == "Show the Office screen for job-9."
    assert _scene_what(_job(what="Does a thing.")) == "Does a thing."
    assert _scene_show(_job(show="Show the thing.")) == "Show the thing."


def test_scenes_capped_at_max():
    finished = [_job(id="j%d" % i, name="Job %d" % i) for i in range(12)]
    scenes = _scenes(finished)
    assert len(scenes) == MAX_SCENES
    assert scenes[0]["name"] == "Job 0"


def test_closing_counts_and_quiet_week():
    data = {
        "finished": [_job(), _job(id="j2")],
        "prs": [_pr(state=MERGED), _pr(state=OPENED), _pr(state=OPENED)],
    }
    text = _closing(data)
    assert "2 builds finished" in text
    assert "1 pull requests merged" in text
    assert "2 pull requests opened" in text
    quiet = {"finished": [], "prs": []}
    assert _closing(quiet) == "Office had a quiet week. Nothing to show yet."


def test_script_has_title_scenes_and_closing():
    data = week([_job(id="a", name="Invoice check")], [_pr()], NOW)
    text = script(data)
    assert text.startswith("# Office demo, week of 2024-06-04")
    assert "## Scene 1 - Invoice check" in text
    assert "- What it does: Checks invoices for a small shop." in text
    assert "- Show: Show the invoice screen." in text
    assert "1 builds finished" in text
    assert "1 pull requests merged" in text


def test_script_empty_week():
    data = week([], [], NOW)
    text = script(data)
    assert "No finished builds this week." in text
    assert "quiet week" in text


def test_script_scene_cap():
    jobs = [_job(id="j%d" % i, name="Job %d" % i) for i in range(10)]
    data = week(jobs, [], NOW)
    text = script(data)
    assert "## Scene 8 - Job 7" in text
    assert "## Scene 9" not in text
