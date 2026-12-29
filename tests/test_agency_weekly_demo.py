"""Tests for office_os/agency/weekly_demo.py.

Made-up jobs and pull requests only. No network, no sleeping, no keys.
Every clock is passed in as a plain datetime.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from office_os.agency.weekly_demo import (
    APP_NAME,
    ERROR,
    FIXED,
    MAX_SCENES,
    PROMPT,
    WEEK_DAYS,
    Job,
    Learned,
    PullRequest,
    Scene,
    Week,
    _as_time,
    _builds_in,
    _get,
    _in_window,
    _learned_lines,
    _pulls_in,
    _scene_for_build,
    _scene_for_pull,
    _scenes,
    _text,
    learned_note,
    script,
    week,
)

NOW = datetime(2024, 5, 10, 12, 0, 0)
START = NOW - timedelta(days=WEEK_DAYS)


def make_job(name, days_ago=1, **extra):
    """One made-up finished build."""
    fields = dict(
        name=name,
        finished_at=NOW - timedelta(days=days_ago),
        what_it_does="it does " + name,
        show_on_screen="the " + name + " screen",
    )
    fields.update(extra)
    return Job(**fields)


def make_pull(title, days_ago=2, state="open", **extra):
    """One made-up pull request."""
    fields = dict(title=title, state=state, opened_at=NOW - timedelta(days=days_ago))
    if state == "merged":
        fields["merged_at"] = NOW - timedelta(days=days_ago)
    fields.update(extra)
    return PullRequest(**fields)


def test_app_name_says_office(office):
    """Office is the only name a person reads."""
    assert APP_NAME == "Office"
    assert not isinstance(office, dict)


def test_week_window_is_seven_days():
    """The window is a week wide."""
    assert WEEK_DAYS == 7
    assert START == NOW - timedelta(days=7)


def test_get_reads_dataclass_and_mapping():
    """_get reads both shapes."""
    job = make_job("bill")
    assert _get(job, "name") == "bill"
    assert _get({"name": "bill"}, "name") == "bill"
    assert _get(job, "missing", "none") == "none"


def test_as_time_accepts_shapes():
    """_as_time takes datetimes, dates and ISO text."""
    assert _as_time(NOW) == NOW
    assert _as_time("2024-05-10T12:00:00") == NOW
    assert _as_time("not a time") is None
    assert _as_time(None) is None


def test_in_window_bounds():
    """_in_window is inclusive at both ends."""
    assert _in_window(START, START, NOW)
    assert _in_window(NOW, START, NOW)
    assert not _in_window(NOW - timedelta(days=8), START, NOW)
    assert not _in_window(None, START, NOW)


def test_text_is_one_plain_line():
    """_text folds whitespace."""
    assert _text("  many\n  spaces ") == "many spaces"
    assert _text(None) == ""


def test_builds_in_keeps_only_the_week():
    """Old builds are left out."""
    jobs = [make_job("new", 1), make_job("old", 30)]
    found = _builds_in(jobs, START, NOW)
    assert [job.name for job in found] == ["new"]


def test_builds_in_sorts_oldest_first():
    """Builds come in the order they finished."""
    jobs = [make_job("second", 1), make_job("first", 5)]
    found = _builds_in(jobs, START, NOW)
    assert [job.name for job in found] == ["first", "second"]


def test_pulls_in_keeps_open_and_merged():
    """Only open and merged pull requests count."""
    prs = [
        make_pull("open one", 1, "open"),
        make_pull("merged one", 2, "merged"),
        make_pull("closed one", 1, "closed"),
        make_pull("old one", 40, "open"),
    ]
    found = _pulls_in(prs, START, NOW)
    assert [pull.title for pull in found] == ["merged one", "open one"]


def test_scene_for_build_uses_only_the_data():
    """A build scene says what it does and what to show."""
    scene = _scene_for_build(make_job("bill"))
    assert scene == Scene("bill", "it does bill", "the bill screen")


def test_scene_for_build_falls_back_to_name():
    """With no words given, the name is used."""
    scene = _scene_for_build(Job(name="bill", finished_at=NOW))
    assert scene.does == "bill"
    assert scene.show == "the screen with bill"


def test_scene_for_pull_uses_only_the_data():
    """A pull scene says what it does and what to show."""
    pull = make_pull("fix", 1, "open", what_it_does="it fixes things", show_on_screen="the fix screen")
    assert _scene_for_pull(pull) == Scene("fix", "it fixes things", "the fix screen")


def test_scenes_builds_one_per_item():
    """One scene per item, in order."""
    scenes = _scenes([make_job("a"), make_pull("b", 1, "open")])
    assert [scene.title for scene in scenes] == ["a", "b"]


def test_learned_lines_one_line_each():
    """Prompts, errors and fixes each get one line."""
    job = make_job("bill", 1, prompt_improved=True, error_stopped="the bill error", failed_before=True)
    lines = _learned_lines([job])
    assert [line.kind for line in lines] == [PROMPT, ERROR, FIXED]
    assert all(line.line.count("\n") == 0 for line in lines)


def test_learned_lines_skip_plain_builds():
    """A build with nothing to report adds no line."""
    assert _learned_lines([make_job("bill", 1)]) == ()


def test_learned_lines_skip_failed_build():
    """A build that still fails is not called fixed."""
    job = make_job("bill", 1, failed_before=True, passed=False)
    assert _learned_lines([job]) == ()


def test_week_collects_builds_and_pulls():
    """week holds the last seven days."""
    data = week([make_job("bill", 1)], [make_pull("fix", 2, "merged")], NOW)
    assert isinstance(data, Week)
    assert data.start == START
    assert data.end == NOW
    assert [scene.title for scene in data.scenes] == ["bill", "fix"]


def test_week_ignores_old_items():
    """Old work is not in the week."""
    data = week([make_job("old", 30)], [make_pull("old", 30, "open")], NOW)
    assert data.scenes == ()


def test_week_caps_scenes_and_counts_extra():
    """At most eight scenes, the rest counted."""
    jobs = [make_job("job" + str(index), 1) for index in range(10)]
    data = week(jobs, [], NOW)
    assert len(data.scenes) == MAX_SCENES
    assert data.extra == 2


def test_week_carries_learned_lines():
    """The week holds what Office learned."""
    job = make_job("bill", 1, prompt_improved=True)
    data = week([job], [], NOW)
    assert [line.kind for line in data.learned] == [PROMPT]


def test_script_has_title_scenes_and_closing():
    """The script is a short Markdown demo."""
    data = week([make_job("bill", 1)], [], NOW)
    text = script(data)
    assert text.startswith("# ")
    assert "bill" in text
    assert text.strip().splitlines()[-1].strip() != ""


def test_script_says_what_to_do_and_show():
    """Each scene says what it does and what to show."""
    data = week([make_job("bill", 1)], [], NOW)
    text = script(data)
    assert "it does bill" in text
    assert "the bill screen" in text


def test_script_invents_nothing():
    """Only words from the data appear."""
    data = week([make_job("bill", 1)], [], NOW)
    text = script(data)
    assert "invoice" not in text.lower()
    assert "customer" not in text.lower()


def test_script_at_most_eight_scenes():
    """No more than eight scenes."""
    jobs = [make_job("job" + str(index), 1) for index in range(12)]
    text = script(week(jobs, [], NOW))
    assert text.count("\n## ") <= MAX_SCENES


def test_script_says_office_not_crew():
    """Every word a person reads says Office."""
    data = week([make_job("bill", 1)], [], NOW)
    text = script(data) + "\n" + learned_note(data)
    assert "crew" not in text.lower()
    assert APP_NAME in text


def test_learned_note_lists_the_three_kinds():
    """The note has one line per kind."""
    job = make_job("bill", 1, prompt_improved=True, error_stopped="the bill error", failed_before=True)
    text = learned_note(week([job], [], NOW))
    assert "prompt" in text.lower()
    assert "the bill error" in text
    assert "bill" in text


def test_learned_note_empty_week():
    """An empty week still gives a short note."""
    text = learned_note(week([], [], NOW))
    assert text.strip() != ""
    assert "crew" not in text.lower()


def test_script_can_be_saved_to_a_folder(tmp_path, office):
    """A person can keep the script in a folder."""
    assert not isinstance(office, dict)
    data = week([make_job("bill", 1)], [], NOW)
    path = Path(tmp_path) / "demo.md"
    path.write_text(script(data), encoding="utf-8")
    assert path.read_text(encoding="utf-8").startswith("# ")
