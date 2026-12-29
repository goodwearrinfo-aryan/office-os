"""Tests for Office client reports. Made-up data only; no network, no keys."""

import pytest

from office_os.agency.client_reports import (
    _rupees,
    _split,
    _titles,
    brand,
    case_study,
    weekly,
)


@pytest.fixture
def office():
    """An Office Settings object stand-in; tests only need it to exist."""

    class OfficeSettings:
        pass

    return OfficeSettings()


JOBS = [
    {"title": "New signboard", "status": "done",
     "before": "faded board", "after": "fresh board", "amount_paise": 125000},
    {"title": "Menu cards", "status": "doing", "amount_paise": 50000},
    {"title": "Website fixes", "status": "waiting"},
    {"title": "Mystery job", "status": "somewhere"},
]


def test_split_sorts_by_status(office):
    done, doing, waiting = _split(JOBS)
    assert [j["title"] for j in done] == ["New signboard"]
    assert [j["title"] for j in doing] == ["Menu cards"]
    assert [j["title"] for j in waiting] == ["Website fixes", "Mystery job"]


def test_split_empty(office):
    assert _split([]) == ([], [], [])


def test_titles_joins_and_handles_empty(office):
    assert _titles(JOBS[:2]) == "New signboard, Menu cards"
    assert _titles([]) == "nothing"
    assert _titles([{"status": "done"}]) == "Untitled"


def test_rupees_formats_paise(office):
    assert _rupees(125000) == "Rs 1,250.00"
    assert _rupees(5) == "Rs 0.05"
    assert _rupees(-250) == "-Rs 2.50"
    assert _rupees(0) == "Rs 0.00"


def test_weekly_plain_words(office):
    text = weekly("Sharma Sweets", JOBS)
    assert "Sharma Sweets" in text
    assert "Office" in text
    assert "Finished: New signboard." in text
    assert "In progress: Menu cards." in text
    assert "Waiting: Website fixes, Mystery job." in text


def test_weekly_empty_jobs(office):
    text = weekly("Sharma Sweets", [])
    assert "Finished: nothing." in text
    assert "In progress: nothing." in text
    assert "Waiting: nothing." in text


def test_case_study_uses_finished_only(office):
    text = case_study("Sharma Sweets", JOBS)
    assert "New signboard" in text
    assert "faded board" in text
    assert "fresh board" in text
    assert "Rs 1,250.00" in text
    assert "Menu cards" not in text
    assert "Website fixes" not in text


def test_case_study_nothing_finished(office):
    text = case_study("Sharma Sweets", [JOBS[1], JOBS[2]])
    assert "Nothing finished yet" in text


def test_case_study_missing_fields_invent_nothing(office):
    text = case_study("Sharma Sweets", [{"title": "Job", "status": "done"}])
    assert "not recorded" in text
    assert "Rs 0.00" in text


def test_case_study_writer_called_once(office):
    seen = []
    text = case_study("Sharma Sweets", JOBS, writer=seen.append)
    assert seen == [text]


def test_brand_wraps_in_html(office):
    page = brand("Weekly update", "Sharma Sweets", "#123456")
    assert page.startswith("<!DOCTYPE html>")
    assert "Sharma Sweets" in page
    assert "#123456" in page
    assert "Weekly update" in page
    assert "Office" in page


def test_brand_escapes_html(office):
    page = brand("<b>hi</b>", "A<B & Co", "#fff")
    assert "<b>hi</b>" not in page
    assert "&lt;b&gt;hi&lt;/b&gt;" in page
    assert "A&lt;B &amp; Co" in page
