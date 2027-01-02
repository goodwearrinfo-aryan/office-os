"""Run a draft's tests on GitHub's own runner for this public repo.

Every GitHub call goes through an injected call(method, path, body).
No HTTP code of our own. No keys, tokens, or secrets.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional, Set

_CREATED_BRANCHES: Set[str] = set()


def try_branch(job_id: str, n: int) -> str:
    """Return a branch name like 'crew/try-<job_id>-<n>' with only letters, digits, hyphen."""
    safe = "".join(ch if ch.isalnum() or ch == "-" else "" for ch in job_id)
    return f"crew/try-{safe}-{n}"


def _refuse_branch(branch: str) -> None:
    """Raise ValueError if branch doesn't start with 'crew/try-'."""
    if not branch.startswith("crew/try-"):
        raise ValueError("branch must start with 'crew/try-'")


def _refuse_path(path: str) -> None:
    """Raise ValueError if path has '..', leading '/', or is under .github/."""
    if path.startswith("/") or ".." in path or path.startswith(".github/"):
        raise ValueError("invalid file path")


def push_try(
    repo: str,
    base_sha: str,
    files: Dict[str, str],
    branch: str,
    call: Callable[[str, str, Optional[Dict[str, Any]]], Any],
) -> str:
    """Create blobs, a tree on base_sha, a commit, and the ref refs/heads/<branch>.
    Returns the commit SHA.
    """
    _refuse_branch(branch)
    for path in files:
        _refuse_path(path)

    # Create blobs
    blob_shas: Dict[str, str] = {}
    for path, content in files.items():
        resp = call("POST", f"/repos/{repo}/git/blobs", {"content": content, "encoding": "utf-8"})
        blob_shas[path] = resp["sha"]

    # Create tree
    tree_items = [{"path": p, "mode": "100644", "type": "blob", "sha": blob_shas[p]} for p in files]
    tree_resp = call("POST", f"/repos/{repo}/git/trees", {"base_tree": base_sha, "tree": tree_items})
    tree_sha = tree_resp["sha"]

    # Create commit
    commit_resp = call(
        "POST",
        f"/repos/{repo}/git/commits",
        {"message": "Office: test run for a draft", "tree": tree_sha, "parents": [base_sha]},
    )
    commit_sha = commit_resp["sha"]

    # Create ref
    call("POST", f"/repos/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit_sha})

    _CREATED_BRANCHES.add(branch)
    return commit_sha


def wait(
    repo: str,
    sha: str,
    call: Callable[[str, str, Optional[Dict[str, Any]]], Any],
    now: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
    limit: int = 900,
) -> Optional[Dict[str, Any]]:
    """Poll check-runs every 30s until every run named like 'pytest' has ended.
    Returns {passed: bool|None, runs: [{name, conclusion}], url} or None on timeout/no run.
    """
    start = now()
    deadline = start + limit
    first_run_seen = False
    first_run_deadline = start + 120

    while now() < deadline:
        resp = call("GET", f"/repos/{repo}/commits/{sha}/check-runs", None)
        runs = resp.get("check_runs", [])

        pytest_runs = [r for r in runs if "pytest" in r.get("name", "").lower()]
        if pytest_runs:
            first_run_seen = True
            all_done = all(r.get("status") == "completed" for r in pytest_runs)
            if all_done:
                passed = all(r.get("conclusion") == "success" for r in pytest_runs)
                return {
                    "passed": passed,
                    "runs": [{"name": r["name"], "conclusion": r.get("conclusion")} for r in pytest_runs],
                    "url": pytest_runs[0].get("html_url", ""),
                }
        elif not first_run_seen and now() > first_run_deadline:
            return None

        sleep(30)

    return None


def tail(
    repo: str,
    runs: List[Dict[str, Any]],
    call: Callable[[str, str, Optional[Dict[str, Any]]], Any],
) -> str:
    """Return the first failed run's output title and summary, cut to 2000 chars.
    Logs are not reachable without a token scope.
    """
    for run in runs:
        if run.get("conclusion") == "failure":
            output = run.get("output") or {}
            title = output.get("title") or run.get("name", "pytest")
            summary = output.get("summary") or "Test run failed; logs not accessible without token."
            text = f"{title}: {summary}"
            return text[:2000]
    return ""


def drop(
    repo: str,
    branch: str,
    call: Callable[[str, str, Optional[Dict[str, Any]]], Any],
) -> None:
    """Delete the ref, only for a branch this module made (starts with 'crew/try-')."""
    _refuse_branch(branch)
    if branch not in _CREATED_BRANCHES:
        raise ValueError("branch not created by this module")
    call("DELETE", f"/repos/{repo}/git/refs/heads/{branch}", None)
    _CREATED_BRANCHES.discard(branch)


def run(
    repo: str,
    base_sha: str,
    files: Dict[str, str],
    job_id: str,
    n: int,
    call: Callable[[str, str, Optional[Dict[str, Any]]], Any],
    now: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
    limit: int = 900,
) -> Optional[Dict[str, Any]]:
    """Join push_try, wait, tail, drop. Always calls drop in finally."""
    branch = try_branch(job_id, n)
    commit_sha = push_try(repo, base_sha, files, branch, call)
    try:
        result = wait(repo, commit_sha, call, now=now, sleep=sleep, limit=limit)
        if result is not None and result["passed"] is False:
            result["tail"] = tail(repo, result["runs"], call)
        return result
    finally:
        drop(repo, branch, call)
