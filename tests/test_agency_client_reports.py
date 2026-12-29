"""Tests for office_os/agency/client_reports.py."""

import pytest
from office_os.agency.client_reports import (
    _plain_word,
    weekly,
    case_study,
    brand,
)


def test_plain_word():
    assert _plain_word(1) == "job"
    assert _plain_word(0) == "jobs"
    assert _plain_word(5) == "jobs"


def test_weekly_all_done(office):
    jobs = [("done", 5), ("done", 3)]
    result = weekly("ClientA", jobs)
    assert result == "8 jobs done"


def test_weekly_mixed(office):
    jobs = [("done", 2), ("doing", 4), ("waiting", 1)]
    result = weekly("ClientA", jobs)
    assert result == "2 jobs done 4 jobs doing 1 job waiting"


def test_weekly_none(office):
    jobs = []
    result = weekly("ClientA", jobs)
    assert result == "No jobs this week"


def test_case_study_no_done(office):
    jobs = [("doing", 5), ("waiting", 3)]
    result = case_study("ClientA", jobs)
    assert result == "No finished jobs this week"


def test_case_study_with_done(office):
    jobs = [("done", 7), ("doing", 2)]
    result = case_study("ClientA", jobs)
    assert result == "Before: 7 jobs pending. After: 0 jobs done."


def test_brand_simple(office):
    text = "Sample report"
    name = "ClientA"
    colour = "#ff0000"
    result = brand(text, name, colour)
    # The exact whitespace is not critical; just check fragments.
    assert "<h2 style='color: #ff0000;'>ClientA:</h2>" in result
    assert "Sample report" in result


def test_brand_with_spaces(office):
    text = "  spaced  text  "
    name = "Client B"
    colour = "blue"
    result = brand(text, name, colour)
    assert "<h2 style='color: blue;'>Client B:</h2>" in result
    assert "  spaced  text  " in result
