"""Tests for office_os.agency.rollback."""

from __future__ import annotations

import pytest

from office_os.agency.rollback import healthy, _unhealthy_reason, advise, brief


def test_healthy_deploy(office, tmp_path):
    """Newest version healthy -> no rollback."""
    history = [
        {"commit": "a", "deployed_at": 1, "tests_passed": True, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "b", "deployed_at": 2, "tests_passed": True, "errors_last_hour": 3, "jobs_failed_last_hour": 5},
    ]
    advice = advise(history)
    assert advice == {"roll_back": False}


def test_unhealthy_tests(office, tmp_path):
    """Newest version has tests_passed=False -> roll back to previous healthy."""
    history = [
        {"commit": "a", "deployed_at": 1, "tests_passed": True, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "b", "deployed_at": 2, "tests_passed": False, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
    ]
    advice = advise(history)
    assert advice == {"roll_back": True, "to": "a", "why": "tests failed"}


def test_unhealthy_errors(office, tmp_path):
    """Newest version exceeds error limit -> roll back to previous healthy."""
    history = [
        {"commit": "a", "deployed_at": 1, "tests_passed": True, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "b", "deployed_at": 2, "tests_passed": True, "errors_last_hour": 6, "jobs_failed_last_hour": 0},
    ]
    advice = advise(history)
    assert advice == {"roll_back": True, "to": "a", "why": "too many errors"}


def test_unhealthy_failed_jobs(office, tmp_path):
    """Newest version exceeds failed jobs limit -> roll back to previous healthy."""
    history = [
        {"commit": "a", "deployed_at": 1, "tests_passed": True, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "b", "deployed_at": 2, "tests_passed": True, "errors_last_hour": 0, "jobs_failed_last_hour": 11},
    ]
    advice = advise(history)
    assert advice == {"roll_back": True, "to": "a", "why": "too many failed jobs"}


def test_no_healthy_version(office, tmp_path):
    """No healthy version in history -> roll_back False with reason."""
    history = [
        {"commit": "a", "deployed_at": 1, "tests_passed": False, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "b", "deployed_at": 2, "tests_passed": True, "errors_last_hour": 6, "jobs_failed_last_hour": 0},
    ]
    advice = advise(history)
    assert advice == {"roll_back": False, "why": "no earlier healthy version"}


def test_brief(office, tmp_path):
    """brief returns a one-line string for each advice shape."""
    # healthy
    assert brief({"roll_back": False}) == "newest version healthy; no rollback needed"
    # no history
    assert brief({"roll_back": False, "why": "no history"}) == "no deployment history"
    # no earlier healthy version
    assert brief({"roll_back": False, "why": "no earlier healthy version"}) == (
        "newest version unhealthy; no earlier healthy version to roll back to"
    )
    # rollback
    assert brief({"roll_back": True, "to": "abc123", "why": "tests failed"}) == (
        "rollback to abc123 (tests failed)"
    )


def test_healthy_uses_default_limits(office, tmp_path):
    """healthy uses default limits (5, 10) when not provided."""
    v = {"tests_passed": True, "errors_last_hour": 5, "jobs_failed_last_hour": 10}
    assert healthy(v) is True
    v2 = {"tests_passed": True, "errors_last_hour": 6, "jobs_failed_last_hour": 10}
    assert healthy(v2) is False
    v3 = {"tests_passed": True, "errors_last_hour": 5, "jobs_failed_last_hour": 11}
    assert healthy(v3) is False


def test_empty_history(office, tmp_path):
    """Empty history returns roll_back False with why no history."""
    advice = advise([])
    assert advice == {"roll_back": False, "why": "no history"}


def test_multiple_unhealthy_reasons(office, tmp_path):
    """Newest version has multiple unhealthy reasons -> why includes all."""
    history = [
        {"commit": "a", "deployed_at": 1, "tests_passed": True, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "b", "deployed_at": 2, "tests_passed": False, "errors_last_hour": 6, "jobs_failed_last_hour": 11},
    ]
    advice = advise(history)
    assert advice["roll_back"] is True
    assert advice["to"] == "a"
    assert "tests failed" in advice["why"]
    assert "too many errors" in advice["why"]
    assert "too many failed jobs" in advice["why"]


def test_newest_healthy_others_unhealthy(office, tmp_path):
    """Newest healthy, older unhealthy -> no rollback."""
    history = [
        {"commit": "a", "deployed_at": 1, "tests_passed": False, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "b", "deployed_at": 2, "tests_passed": True, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
    ]
    advice = advise(history)
    assert advice == {"roll_back": False}


def test_oldest_healthy_others_unhealthy(office, tmp_path):
    """Oldest healthy, newer unhealthy -> roll back to oldest."""
    history = [
        {"commit": "a", "deployed_at": 1, "tests_passed": True, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "b", "deployed_at": 2, "tests_passed": False, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "c", "deployed_at": 3, "tests_passed": True, "errors_last_hour": 6, "jobs_failed_last_hour": 0},
    ]
    advice = advise(history)
    assert advice == {"roll_back": True, "to": "a", "why": "too many errors"}


def test_multiple_healthy_versions_newest_unhealthy(office, tmp_path):
    """Multiple healthy versions, newest unhealthy -> roll back to newest healthy (the one just before)."""
    history = [
        {"commit": "a", "deployed_at": 1, "tests_passed": True, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "b", "deployed_at": 2, "tests_passed": True, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
        {"commit": "c", "deployed_at": 3, "tests_passed": False, "errors_last_hour": 0, "jobs_failed_last_hour": 0},
    ]
    advice = advise(history)
    assert advice == {"roll_back": True, "to": "b", "why": "tests failed"}
