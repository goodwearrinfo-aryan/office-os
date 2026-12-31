"""Tests for office_os.agency.build_lessons."""
from __future__ import annotations

import time
from datetime import datetime, timedelta

import pytest

from office_os.agency.build_lessons import (
    _ASSERTION,
    _IMPORT_MISSING,
    _MISSING_FILE,
    _NO_ANSWER,
    _SETTINGS_DICT,
    _SYNTAX_ERROR,
    _TIMEOUT,
    _classify_cause,
    _job_ts,
    causes,
    checklist,
    first_try_rate,
)


def test_classify_import_missing() -> None:
    assert _classify_cause("ImportError: cannot import name 'foo'", "") == "a test imports a name the module lacks"
    assert _classify_cause("", "NameError: name 'bar' is not defined") == "a test imports a name the module lacks"
    assert _IMPORT_MISSING.search("ModuleNotFoundError: No module named 'xyz'")


def test_classify_settings_dict() -> None:
    assert _classify_cause("TypeError: expected Settings, got dict", "") == "a test passes a dict where Settings is needed"
    assert _classify_cause("", "got dict where Settings expected") == "a test passes a dict where Settings is needed"
    assert _SETTINGS_DICT.search("expected Settings but got dict")


def test_classify_syntax_error() -> None:
    assert _classify_cause("SyntaxError: invalid syntax", "") == "a syntax error"
    assert _classify_cause("", "IndentationError: unexpected indent") == "a syntax error"
    assert _SYNTAX_ERROR.search("invalid syntax")


def test_classify_missing_file() -> None:
    assert _classify_cause("FileNotFoundError: No such file or directory", "") == "a missing file"
    assert _classify_cause("", "missing file: data.csv") == "a missing file"
    assert _MISSING_FILE.search("cannot open")


def test_classify_no_answer() -> None:
    assert _classify_cause("RuntimeError: model gave no usable answer", "") == "a model gave no usable answer"
    assert _classify_cause("", "empty response from model") == "a model gave no usable answer"
    assert _NO_ANSWER.search("no answer")


def test_classify_timeout() -> None:
    assert _classify_cause("TIMED_OUT", "") == "a time-out"
    assert _classify_cause("", "timeout after 120s") == "a time-out"
    assert _TIMEOUT.search("took too long")


def test_classify_assertion() -> None:
    assert _classify_cause("AssertionError: assert 1 == 2", "") == "an assertion that failed"
    assert _classify_cause("", "assertion failed: expected True") == "an assertion that failed"
    assert _ASSERTION.search("assert.*failed")


def test_classify_other() -> None:
    assert _classify_cause("ValueError: something else", "") == "other"


def test_causes_groups_and_sorts() -> None:
    now = time.time()
    jobs = [
        {"kind": "build", "error": "ImportError: cannot import name 'foo'", "partial": {"tail": ""}, "retried": 1, "ts": now},
        {"kind": "build", "error": "ImportError: cannot import name 'bar'", "partial": {"tail": ""}, "retried": 1, "ts": now},
        {"kind": "build", "error": "SyntaxError: invalid syntax", "partial": {"tail": ""}, "retried": 1, "ts": now},
        {"kind": "build", "error": "AssertionError", "partial": {"tail": ""}, "retried": 1, "ts": now},
        {"kind": "watch", "error": "ImportError", "partial": {"tail": ""}, "retried": 1, "ts": now},  # not build
        {"kind": "build", "error": "", "partial": {"tail": ""}, "retried": 0, "ts": now},  # not retried
        {"kind": "build", "error": "Timeout", "partial": {"tail": ""}, "retried": 1, "ts": now},
    ]
    result = causes(jobs)
    assert result == [
        ("a test imports a name the module lacks", 2),
        ("a syntax error", 1),
        ("an assertion that failed", 1),
        ("a time-out", 1),
    ]


def test_checklist_limit_and_mapping() -> None:
    cause_list = [
        ("a test imports a name the module lacks", 10),
        ("a syntax error", 5),
        ("a missing file", 3),
        ("a model gave no usable answer", 2),
        ("a time-out", 1),
        ("an assertion that failed", 1),
        ("other", 1),
    ]
    lines = checklist(cause_list, top=5)
    assert len(lines) == 5
    assert lines[0] == "Check every name the test imports is defined in the module"
    assert lines[1] == "Run the linter and fix syntax errors before committing"
    assert lines[2] == "Ensure all referenced files exist and paths are correct"
    assert lines[3] == "Increase the token cap or simplify the prompt for the model"
    assert lines[4] == "Reduce the work per call or raise the timeout limit"


def test_job_ts_prefers_ts_key() -> None:
    job = {"ts": 123.0, "created_at": 456.0}
    assert _job_ts(job) == 123.0


def test_job_ts_falls_back() -> None:
    job = {"created_at": 456.0}
    assert _job_ts(job) == 456.0
    job = {"started_at": 789.0}
    assert _job_ts(job) == 789.0
    job = {"finished_at": 999.0}
    assert _job_ts(job) == 999.0
    job = {}
    assert _job_ts(job) == 0.0


def test_first_try_rate_per_day() -> None:
    # Fixed timestamps for three days
    day0 = datetime(2024, 1, 1, 12, 0, 0).timestamp()
    day1 = datetime(2024, 1, 2, 12, 0, 0).timestamp()
    day2 = datetime(2024, 1, 3, 12, 0, 0).timestamp()

    jobs = [
        # Day 0: 2 jobs, 1 passed on first try
        {"kind": "build", "ts": day0, "retried": 0, "error": ""},
        {"kind": "build", "ts": day0, "retried": 1, "error": "Timeout"},
        # Day 1: 3 jobs, 2 passed on first try
        {"kind": "build", "ts": day1, "retried": 0, "error": ""},
        {"kind": "build", "ts": day1, "retried": 0, "error": ""},
        {"kind": "build", "ts": day1, "retried": 1, "error": "AssertionError"},
        # Day 2: 1 job, 0 passed on first try
        {"kind": "build", "ts": day2, "retried": 1, "error": "SyntaxError"},
        # Non-build job should be ignored
        {"kind": "watch", "ts": day0, "retried": 0, "error": ""},
    ]

    rates = first_try_rate(jobs, days=3)
    assert rates == {
        "2024-01-01": 0.5,
        "2024-01-02": 2 / 3,
        "2024-01-03": 0.0,
    }


def test_first_try_rate_respects_days_window() -> None:
    now = time.time()
    old = now - 10 * 86400  # 10 days ago
    recent = now - 2 * 86400  # 2 days ago

    jobs = [
        {"kind": "build", "ts": old, "retried": 0, "error": ""},
        {"kind": "build", "ts": recent, "retried": 1, "error": "Timeout"},
    ]

    # With days=7, only the recent job should count
    rates = first_try_rate(jobs, days=7)
    assert rates == {datetime.fromtimestamp(recent).strftime("%Y-%m-%d"): 0.0}

    # With days=15, both count
    rates = first_try_rate(jobs, days=15)
    assert len(rates) == 2


def test_first_try_rate_empty_input() -> None:
    assert first_try_rate([]) == {}
    assert first_try_rate([{"kind": "watch", "ts": time.time(), "retried": 0, "error": ""}]) == {}
