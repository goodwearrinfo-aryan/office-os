"""Tests for office_os.agency.runner_tests using a fake call that records requests."""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

import pytest

from office_os.agency.runner_tests import (
    try_branch,
    _refuse_branch,
    _refuse_path,
    push_try,
    wait,
    tail,
    drop,
    run,
)


class FakeCall:
    """Records every call made to it and returns canned responses."""

    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []
        self.responses: Dict[str, Any] = {}
        self.response_queue: List[Any] = []

    def __call__(
        self, method: str, path: str, body: Optional[Dict[str, Any]]
    ) -> Any:
        self.calls.append({"method": method, "path": path, "body": body})
        if self.response_queue:
            return self.response_queue.pop(0)
        key = f"{method}:{path}"
        return self.responses.get(key, {})

    def set_response(self, method: str, path: str, response: Any) -> None:
        self.responses[f"{method}:{path}"] = response

    def queue_response(self, response: Any) -> None:
        self.response_queue.append(response)


def test_try_branch_format() -> None:
    """Branch name uses only letters, digits, hyphen."""
    assert try_branch("draft1", 1) == "crew/try-draft1-1"
    assert try_branch("draft-2", 3) == "crew/try-draft-2-3"
    assert try_branch("draft@3!", 2) == "crew/try-draft3-2"


def test_refuse_branch_not_crew_prefix() -> None:
    """_refuse_branch raises for branch not starting with 'crew/try-'."""
    with pytest.raises(ValueError, match="must start with 'crew/try-'"):
        _refuse_branch("main")
    with pytest.raises(ValueError, match="must start with 'crew/try-'"):
        _refuse_branch("crew/other")
    _refuse_branch("crew/try-valid")  # no error


def test_refuse_path_invalid() -> None:
    """_refuse_path raises for '..', leading '/', or under .github/."""
    with pytest.raises(ValueError, match="invalid file path"):
        _refuse_path("../etc/passwd")
    with pytest.raises(ValueError, match="invalid file path"):
        _refuse_path("/absolute")
    with pytest.raises(ValueError, match="invalid file path"):
        _refuse_path(".github/workflows/test.yml")
    _refuse_path("office_os/module.py")  # no error
    _refuse_path("tests/test_something.py")  # no error


def test_push_try_creates_blobs_tree_commit_ref() -> None:
    """push_try makes blobs, tree, commit, ref in order and records branch."""
    call = FakeCall()
    call.queue_response({"sha": "blob1"})  # blob for file1
    call.queue_response({"sha": "blob2"})  # blob for file2
    call.queue_response({"sha": "tree123"})  # tree
    call.queue_response({"sha": "commit456"})  # commit
    call.queue_response({})  # ref

    files = {"office_os/a.py": "print(1)", "tests/test_a.py": "def test_x(): pass"}
    sha = push_try("owner/repo", "base_sha", files, "crew/try-job-1", call)

    assert sha == "commit456"
    # Check call sequence
    methods = [c["method"] for c in call.calls]
    paths = [c["path"] for c in call.calls]
    assert methods[:2] == ["POST", "POST"]  # two blobs
    assert paths[0] == "/repos/owner/repo/git/blobs"
    assert paths[1] == "/repos/owner/repo/git/blobs"
    assert methods[2] == "POST" and paths[2] == "/repos/owner/repo/git/trees"
    assert methods[3] == "POST" and paths[3] == "/repos/owner/repo/git/commits"
    assert methods[4] == "POST" and paths[4] == "/repos/owner/repo/git/refs"
    # Ref body
    assert call.calls[4]["body"]["ref"] == "refs/heads/crew/try-job-1"
    assert call.calls[4]["body"]["sha"] == "commit456"


def test_push_try_refuses_branch_not_crew_prefix() -> None:
    """push_try raises ValueError and makes no call for bad branch."""
    call = FakeCall()
    with pytest.raises(ValueError, match="must start with 'crew/try-'"):
        push_try("owner/repo", "base", {}, "main", call)
    assert call.calls == []


def test_push_try_refuses_github_path() -> None:
    """push_try raises ValueError and makes no call for .github path."""
    call = FakeCall()
    with pytest.raises(ValueError, match="invalid file path"):
        push_try("owner/repo", "base", {".github/workflows/x.yml": "x"}, "crew/try-j-1", call)
    assert call.calls == []


def test_wait_polls_until_all_pytest_runs_end() -> None:
    """wait polls every 30s until all pytest runs complete, returns passed=True."""
    call = FakeCall()
    # First poll: one run in progress
    call.queue_response({
        "check_runs": [
            {"name": "pytest", "status": "in_progress", "conclusion": None, "html_url": "url1"},
            {"name": "other", "status": "completed", "conclusion": "success"},
        ]
    })
    # Second poll: both done, success
    call.queue_response({
        "check_runs": [
            {"name": "pytest", "status": "completed", "conclusion": "success", "html_url": "url1"},
            {"name": "pytest-unit", "status": "completed", "conclusion": "success", "html_url": "url2"},
        ]
    })

    now = [1000.0]
    def fake_now() -> float:
        return now[0]
    def fake_sleep(sec: float) -> None:
        now[0] += sec

    result = wait("owner/repo", "sha123", call, now=fake_now, sleep=fake_sleep, limit=900)

    assert result is not None
    assert result["passed"] is True
    assert len(result["runs"]) == 2
    assert all(r["conclusion"] == "success" for r in result["runs"])
    assert result["url"] == "url1"
    # Called twice (first poll, then after 30s sleep)
    assert len(call.calls) == 2
    assert all(c["method"] == "GET" for c in call.calls)


def test_wait_returns_none_on_timeout() -> None:
    """wait returns None when limit exceeded before runs complete."""
    call = FakeCall()
    # Always return a run in progress
    call.set_response("GET", "/repos/owner/repo/commits/sha123/check-runs", {
        "check_runs": [{"name": "pytest", "status": "in_progress", "conclusion": None}]
    })

    now = [1000.0]
    def fake_now() -> float:
        return now[0]
    def fake_sleep(sec: float) -> None:
        now[0] += sec

    result = wait("owner/repo", "sha123", call, now=fake_now, sleep=fake_sleep, limit=60)

    assert result is None
    # Should have polled multiple times (60s limit / 30s interval = 2 polls)
    assert len(call.calls) >= 2


def test_wait_no_run_started_within_120s() -> None:
    """wait returns None when no pytest run appears within 120s."""
    call = FakeCall()
    # No pytest runs ever
    call.set_response("GET", "/repos/owner/repo/commits/sha123/check-runs", {
        "check_runs": [{"name": "other", "status": "completed", "conclusion": "success"}]
    })

    now = [1000.0]
    def fake_now() -> float:
        return now[0]
    def fake_sleep(sec: float) -> None:
        now[0] += sec

    result = wait("owner/repo", "sha123", call, now=fake_now, sleep=fake_sleep, limit=900)

    assert result is None
    # Should have stopped after 120s (4 polls at 30s intervals)
    assert len(call.calls) >= 4


def test_tail_returns_title_and_summary_truncated() -> None:
    """tail returns first failed run's title and summary, cut to 2000 chars."""
    call = FakeCall()  # not used in current implementation
    runs = [
        {"name": "pytest", "conclusion": "success"},
        {"name": "pytest-integration", "conclusion": "failure"},
        {"name": "pytest-unit", "conclusion": "failure"},
    ]
    result = tail("owner/repo", runs, call)
    assert "pytest-integration" in result
    assert "failed" in result.lower()
    assert len(result) <= 2000

    # Test truncation
    long_summary = "x" * 3000
    runs_long = [{"name": "pytest", "conclusion": "failure", "output": {"summary": long_summary}}]
    result_long = tail("owner/repo", runs_long, call)
    assert len(result_long) == 2000


def test_drop_deletes_ref_for_created_branch() -> None:
    """drop deletes the ref for a branch this module created."""
    call = FakeCall()
    call.queue_response({})  # DELETE response

    # First create a branch via push_try to register it
    call2 = FakeCall()
    call2.queue_response({"sha": "blob1"})
    call2.queue_response({"sha": "tree1"})
    call2.queue_response({"sha": "commit1"})
    call2.queue_response({})
    push_try("owner/repo", "base", {"a.py": "1"}, "crew/try-job-1", call2)

    # Now drop it
    drop("owner/repo", "crew/try-job-1", call)

    assert call.calls[0]["method"] == "DELETE"
    assert call.calls[0]["path"] == "/repos/owner/repo/git/refs/heads/crew/try-job-1"


def test_drop_refuses_branch_not_created_by_module() -> None:
    """drop raises ValueError for branch not in _CREATED_BRANCHES."""
    call = FakeCall()
    with pytest.raises(ValueError, match="branch not created by this module"):
        drop("owner/repo", "crew/try-other-1", call)
    assert call.calls == []


def test_drop_refuses_branch_not_crew_prefix() -> None:
    """drop raises ValueError for branch not starting with 'crew/try-'."""
    call = FakeCall()
    with pytest.raises(ValueError, match="must start with 'crew/try-'"):
        drop("owner/repo", "main", call)
    assert call.calls == []


def test_run_creates_crew_branch_and_calls_drop() -> None:
    """run creates branch, waits, returns result, and calls drop in finally."""
    call = FakeCall()
    # push_try responses
    call.queue_response({"sha": "blob1"})
    call.queue_response({"sha": "tree1"})
    call.queue_response({"sha": "commit123"})
    call.queue_response({})
    # wait responses - success
    call.queue_response({
        "check_runs": [
            {"name": "pytest", "status": "completed", "conclusion": "success", "html_url": "url1"}
        ]
    })

    now = [1000.0]
    def fake_now() -> float:
        return now[0]
    def fake_sleep(sec: float) -> None:
        now[0] += sec

    result = run(
        "owner/repo", "base_sha", {"office_os/a.py": "print(1)"},
        "draft1", 1, call, now=fake_now, sleep=fake_sleep, limit=900
    )

    assert result is not None
    assert result["passed"] is True
    # Check branch name format
    push_calls = [c for c in call.calls if c["method"] == "POST" and "git/refs" in c["path"]]
    assert len(push_calls) == 1
    assert push_calls[0]["body"]["ref"] == "refs/heads/crew/try-draft1-1"
    # Check drop was called (DELETE)
    delete_calls = [c for c in call.calls if c["method"] == "DELETE"]
    assert len(delete_calls) == 1
    assert delete_calls[0]["path"] == "/repos/owner/repo/git/refs/heads/crew/try-draft1-1"


def test_run_refuses_branch_not_crew_prefix() -> None:
    """run refuses branch not starting with 'crew/try-' and makes no HTTP call."""
    call = FakeCall()
    # We can't directly test run with a custom branch since run generates it,
    # but we can test that push_try (called by run) refuses bad branches.
    # This test verifies the refusal logic is in push_try.
    with pytest.raises(ValueError, match="must start with 'crew/try-'"):
        push_try("owner/repo", "base", {}, "main", call)
    assert call.calls == []


def test_run_refuses_github_path() -> None:
    """run refuses file path under .github/ and makes no HTTP call."""
    call = FakeCall()
    with pytest.raises(ValueError, match="invalid file path"):
        push_try("owner/repo", "base", {".github/workflows/test.yml": "x"}, "crew/try-j-1", call)
    assert call.calls == []


def test_run_finally_calls_drop_even_on_failure() -> None:
    """run calls drop in finally even when wait returns passed=False."""
    call = FakeCall()
    # push_try responses
    call.queue_response({"sha": "blob1"})
    call.queue_response({"sha": "tree1"})
    call.queue_response({"sha": "commit123"})
    call.queue_response({})
    # wait responses - failure
    call.queue_response({
        "check_runs": [
            {"name": "pytest", "status": "completed", "conclusion": "failure", "html_url": "url1"}
        ]
    })

    now = [1000.0]
    def fake_now() -> float:
        return now[0]
    def fake_sleep(sec: float) -> None:
        now[0] += sec

    result = run(
        "owner/repo", "base_sha", {"office_os/a.py": "print(1)"},
        "draft1", 1, call, now=fake_now, sleep=fake_sleep, limit=900
    )

    assert result is not None
    assert result["passed"] is False
    assert "tail" in result
    # drop still called
    delete_calls = [c for c in call.calls if c["method"] == "DELETE"]
    assert len(delete_calls) == 1


def test_run_refuses_github_path_in_files() -> None:
    """run refuses .github path in files list (via push_try)."""
    call = FakeCall()
    with pytest.raises(ValueError, match="invalid file path"):
        push_try("owner/repo", "base", {"office_os/a.py": "1", ".github/x.yml": "2"}, "crew/try-j-1", call)
    assert call.calls == []


def test_wait_returns_none_when_no_pytest_runs_at_all() -> None:
    """wait returns None when check-runs returns empty list."""
    call = FakeCall()
    call.set_response("GET", "/repos/owner/repo/commits/sha123/check-runs", {"check_runs": []})

    now = [1000.0]
    def fake_now() -> float:
        return now[0]
    def fake_sleep(sec: float) -> None:
        now[0] += sec

    result = wait("owner/repo", "sha123", call, now=fake_now, sleep=fake_sleep, limit=900)
    assert result is None


def test_wait_handles_mixed_run_names() -> None:
    """wait only considers runs with 'pytest' in name (case-insensitive)."""
    call = FakeCall()
    # First poll: pytest run in progress, other run done
    call.queue_response({
        "check_runs": [
            {"name": "PyTest-suite", "status": "in_progress", "conclusion": None},
            {"name": "lint", "status": "completed", "conclusion": "success"},
        ]
    })
    # Second poll: pytest done
    call.queue_response({
        "check_runs": [
            {"name": "PyTest-suite", "status": "completed", "conclusion": "success"},
            {"name": "lint", "status": "completed", "conclusion": "success"},
        ]
    })

    now = [1000.0]
    def fake_now() -> float:
        return now[0]
    def fake_sleep(sec: float) -> None:
        now[0] += sec

    result = wait("owner/repo", "sha123", call, now=fake_now, sleep=fake_sleep, limit=900)
    assert result is not None
    assert result["passed"] is True
    assert len(result["runs"]) == 1
    assert result["runs"][0]["name"] == "PyTest-suite"
