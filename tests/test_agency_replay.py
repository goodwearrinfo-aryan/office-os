"""Tests for office_os.agency.replay – turn job+log into ordered steps and plain text."""

import pytest

from office_os.agency.replay import steps, text, _fmt_ts, _has_error, _truncate_error


def test_steps_basic(office, tmp_path):
    """Basic step extraction: model calls, test runs, and hand-offs."""
    job = {"id": "j1", "kind": "build", "goal": "upgrade the piece", "piece": "engine"}
    log_rows = [
        {"kind": "model", "model": "GLM Flash", "worker": "engineer1", "status": "ok", "note": "wrote plan", "ts": 100.0},
        {"kind": "model", "model": "GLM Flash", "worker": "engineer1", "status": "ok", "note": "wrote plan", "ts": 120.0},
        {"kind": "model", "model": "Nemotron", "worker": "engineer2", "status": "error", "note": "timeout", "ts": 140.0},
        {"kind": "test", "name": "test_engine", "status": "passed"},
        {"kind": "test", "name": "test_chassis", "status": "failed"},
        {"kind": "test", "name": "test_brakes", "status": "passed"},
    ]
    result = steps(job, log_rows)
    # 3 model calls + 1 test run + 1 hand-off (engineer1 -> engineer2)
    assert len(result) == 5
    assert result[0] == {"at": "00:01:40", "who": "engineer1", "what": "model call", "detail": "wrote plan"}
    assert result[1] == {"at": "00:02:00", "who": "engineer1", "what": "model call", "detail": "wrote plan"}
    assert result[2] == {"at": "00:02:20", "who": "engineer2", "what": "model call", "detail": "timeout"}
    assert result[3] == {"at": "", "who": "", "what": "hand-off", "detail": "hand-off to engineer2"}
    assert result[4] == {"at": "", "who": "", "what": "test run", "detail": "passed=2, failed=1, first_fail=test_chassis"}
    assert text(result) == (
        "at=00:01:40 who=engineer1 what=model call detail=wrote plan\n"
        "at=00:02:00 who=engineer1 what=model call detail=wrote plan\n"
        "at=00:02:20 who=engineer2 what=model call detail=timeout <-- FIRST ERROR\n"
        "at= who= what=hand-off detail=hand-off to engineer2\n"
        "at= who= what=test run detail=passed=2, failed=1, first_fail=test_chassis"
    )


def test_steps_with_errors(office, tmp_path):
    """Error details truncated to last line, 160 char limit, keys/tokens redacted."""
    job = {"id": "j2", "kind": "build"}
    note = (
        "some prefix\n"
        "nvapi-abc123 secret key here\n"
        "this is the actual error message that should survive truncation"
    )
    log_rows = [
        {"kind": "model", "model": "GLM Flash", "worker": "eng", "status": "error", "note": note, "ts": 50.0},
    ]
    result = steps(job, log_rows)
    assert len(result) == 1
    detail = result[0]["detail"]
    # last line only, keys stripped, truncated to 160 chars
    assert "nvapi-" not in detail
    assert "github_pat_" not in detail
    # the last line is "this is the actual error message that should survive truncation"
    # which is 77 chars, well under 160, so it should appear fully
    assert "this is the actual error message that should survive truncation" in detail
    # also verify text() marks it as first error
    txt = text(result)
    assert "<-- FIRST ERROR" in txt


def test_steps_empty_log(office, tmp_path):
    """Empty log_rows returns empty list."""
    job = {"id": "j3", "kind": "build"}
    result = steps(job, [])
    assert result == []


def test_text_marks_first_failure(office, tmp_path):
    """text() highlights the first step that went wrong."""
    job = {"id": "j4", "kind": "build"}
    log_rows = [
        {"kind": "model", "model": "GLM Flash", "worker": "eng", "status": "ok", "note": "ok", "ts": 10.0},
        {"kind": "model", "model": "Nemotron", "worker": "eng2", "status": "error", "note": "failed", "ts": 20.0},
        {"kind": "model", "model": "GLM Flash", "worker": "eng", "status": "ok", "note": "ok", "ts": 30.0},
    ]
    result = steps(job, log_rows)
    txt = text(result)
    # the second step (index 1) is the first with error
    lines = txt.splitlines()
    assert "<-- FIRST ERROR" in lines[1]


def test_truncate_error_160_chars(office, tmp_path):
    """Truncation to exactly 160 chars from the right side."""
    job = {"id": "j5", "kind": "build"}
    # build a note whose last line is > 160 chars
    long_line = "x" * 200
    note = f"ignore this\n{long_line}"
    result = _truncate_error(note)
    assert len(result) == 160
    assert result == "x" * 160


def test_truncate_error_removes_keys(office, tmp_path):
    """Keys/tokens like nvapi-, ghp_, github_pat_ are stripped from the last line."""
    job = {"id": "j6", "kind": "build"}
    note = (
        "prefix\n"
        "nvapi-very-long-token-that-should-be-stripped\n"
        "real error message"
    )
    result = _truncate_error(note)
    assert "nvapi-" not in result
    assert "real error message" in result


def test_has_error(office, tmp_path):
    """_has_error returns True for error/failed/timeout details."""
    assert _has_error("ok") is False
    assert _has_error("error in module") is True
    assert _has_error("failed to connect") is True
    assert _has_error("timeout after 30s") is True
    assert _has_error("") is False


def test_fmt_ts(office, tmp_path):
    """Timestamp formatting into HH:MM:SS."""
    assert _fmt_ts(0.0) == "00:00:00"
    assert _fmt_ts(3661.0) == "01:01:01"
    assert _fmt_ts(7325.0) == "02:02:05"
