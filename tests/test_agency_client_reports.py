"""Tests for office_os.agency.client_reports.

Made-up clients only. No network, no sleeping, no keys.
Settings come from the pytest fixture `office` (an Office Settings object).
"""

import pytest

from office_os.agency.client_reports import (
    DEFAULT_COLOUR,
    DONE,
    DOING,
    STATUSES,
    WAITING,
    _case_lines,
    _colour_or_default,
    _count_line,
    _jobs,
    _money_line,
    _with_status,
    brand,
    case_study,
    weekly,
)


def _job(title, status, before=None, after=None, paise_before=None, paise_after=None):
    """Build one made-up job dict."""
    job = {"title": title, "status": status}
    if before is not None:
        job["before"] = before
    if after is not None:
        job["after"] = after
    if paise_before is not None:
        job["paise_before"] = paise_before
    if paise_after is not None:
        job["paise_after"] = paise_after
    return job


@pytest.fixture
def settings(office):
    """The Office Settings object for these tests."""
    return office


@pytest.fixture
def jobs():
    """A few made-up jobs for a made-up client."""
    return [
        _job("Shop board", DONE, before="Old board", after="New board"),
        _job("Shop shelf", DOING),
        _job("Shop light", WAITING),
    ]


def test_statuses_are_plain_words():
    """The three statuses are the words a person reads."""
    assert STATUSES == (DONE, DOING, WAITING)
    assert (DONE, DOING, WAITING) == ("done", "doing", "waiting")


def test_jobs_skips_what_is_not_a_mapping():
    """Odd entries are skipped, not guessed at."""
    kept = list(_jobs([_job("a", DONE), None, 7, "text"]))
    assert kept == [{"title": "a", "status": DONE}]


def test_jobs_handles_no_jobs():
    """No jobs gives nothing, without raising."""
    assert list(_jobs(None)) == []
    assert list(_jobs([])) == []


def test_with_status_picks_only_that_status(jobs):
    """Only jobs with the exact status come back."""
    assert [j["title"] for j in _with_status(jobs, DONE)] == ["Shop board"]
    assert [j["title"] for j in _with_status(jobs, DOING)] == ["Shop shelf"]
    assert [j["title"] for j in _with_status(jobs, WAITING)] == ["Shop light"]


def test_with_status_is_exact(jobs):
    """A near-miss status is not counted."""
    jobs.append(_job("Shop sign", "Done"))
    assert len(_with_status(jobs, DONE)) == 1


def test_count_line_reads_as_words():
    """One count line is plain words."""
    assert _count_line(DONE, 3) == "3 done"
    assert _count_line(WAITING, 0) == "0 waiting"


def test_weekly_counts_each_status(jobs):
    """The week line gives done, doing and waiting counts."""
    line = weekly("Mehta Traders", jobs)
    assert line == "Office week for Mehta Traders: 1 done, 1 doing, 1 waiting."


def test_weekly_with_no_jobs(settings, tmp_path):
    """An empty week still reads clearly."""
    out_dir = tmp_path / "reports"
    out_dir.mkdir()
    line = weekly("Kiran Stores", [])
    assert line == "Office week for Kiran Stores: 0 done, 0 doing, 0 waiting."
    assert "Office" in line


def test_weekly_ignores_other_statuses():
    """Jobs in other states are left out of the count."""
    jobs = [_job("a", DONE), _job("b", "cancelled")]
    assert weekly("Rao Shop", jobs) == "Office week for Rao Shop: 1 done, 0 doing, 0 waiting."


def test_case_lines_needs_both_halves():
    """A half note gives only the half that exists."""
    assert _case_lines(_job("a", DONE, before="Old")) == ["Before: Old"]
    assert _case_lines(_job("a", DONE, after="New")) == ["After: New"]
    assert _case_lines(_job("a", DONE)) == []


def test_money_line_needs_two_ints():
    """Paise are shown only when both amounts are ints."""
    job = _job("a", DONE, paise_before=1000, paise_after=800)
    assert _money_line(job) == "Cost before: 1000 paise. Cost after: 800 paise."
    assert _money_line(_job("a", DONE, paise_before=1000)) is None
    assert _money_line(_job("a", DONE, paise_before="1000", paise_after=800)) is None


def test_case_study_uses_finished_jobs_only(jobs):
    """Only the finished job appears in the case study."""
    text = case_study("Mehta Traders", jobs)
    assert "Before: Old board" in text
    assert "After: New board" in text
    assert "Shop shelf" not in text
    assert "Shop light" not in text


def test_case_study_asks_the_owner_to_check(jobs):
    """The note is for the owner to check, so it says so."""
    assert case_study("Mehta Traders", jobs).endswith("Please check.")


def test_case_study_with_no_finished_jobs(jobs):
    """Nothing finished means nothing is invented."""
    text = case_study("Kiran Stores", [_job("a", DOING), _job("b", WAITING)])
    assert text == "Office case study for Kiran Stores: no finished jobs yet, nothing to show."


def test_case_study_with_blank_finished_job():
    """A finished job with no notes says so, and adds nothing."""
    text = case_study("Rao Shop", [_job("a", DONE)])
    assert text == "Office case study for Rao Shop: finished jobs have no before or after notes yet."


def test_case_study_includes_paise_when_present():
    """Money is shown as paise, exactly as given."""
    jobs = [_job("a", DONE, before="Old", after="New", paise_before=25000, paise_after=19000)]
    text = case_study("Mehta Traders", jobs)
    assert "Cost before: 25000 paise." in text
    assert "Cost after: 19000 paise." in text


def test_colour_or_default():
    """A missing colour falls back to the plain default."""
    assert DEFAULT_COLOUR == "#333333"
    assert _colour_or_default("#ff0000") == "#ff0000"
    assert _colour_or_default("  ") == DEFAULT_COLOUR
    assert _colour_or_default(None) == DEFAULT_COLOUR


def test_brand_wraps_text_with_name_and_colour():
    """The HTML carries the client's name and colour."""
    html = brand("Week is going well.", "Mehta Traders", "#0066cc")
    assert "Mehta Traders" in html
    assert "#0066cc" in html
    assert "Week is going well." in html
    assert html.startswith("<div")
    assert html.endswith("</div>")


def test_brand_escapes_text():
    """Text is escaped, so nothing is injected."""
    html = brand("<script>x</script>", "Rao & Sons", "#111111")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "Rao &amp; Sons" in html


def test_brand_without_colour_uses_default():
    """No colour still gives usable HTML."""
    html = brand("Hello", "Kiran Stores")
    assert DEFAULT_COLOUR in html
    assert "Kiran Stores" in html


def test_brand_and_weekly_say_office(settings, tmp_path, jobs):
    """Every text a person reads says Office."""
    report_dir = tmp_path / "client"
    report_dir.mkdir()
    line = weekly("Mehta Traders", jobs)
    html = brand(line, "Mehta Traders", "#0066cc")
    assert "Office" in line
    assert "Office" in html
    assert "crew" not in line.lower()
    assert "crew" not in html.lower()
    assert (report_dir / "week.txt").exists() is False
