"""Office merges code its own workers built, and nothing else.

A pull request is merged only when every one of these holds, checked at the
moment of the merge:

- the switch is on: OFFICE_AUTO_MERGE=on, and no stop file in the state folder
  (`stop()` writes it; the dashboard's button calls it). Off by default;
- the PR is in office-os, from a branch in office-os itself (not a fork),
  named crew/..., into the build base branch, and Office's own job store
  says a build job opened it at exactly the PR's current head commit, so
  nobody added commits on top;
- it adds or changes files without deleting any, touches none of the files
  that make up the merge rule, the reviewers, the builder or the deploy, and
  changes no existing test (new test files are fine);
- every GitHub check on that head commit finished green, pytest among them;
- Office's reviewers gave PASS on that same head commit. A missing, stale,
  waiting or unclear verdict means no merge.

GitHub is told the head commit with the merge, so it refuses if the branch
moved. At most one PR is merged per round. Every decision, merged or not, is
written to automerge-log.jsonl in the private state folder with the checks
and the verdict it rested on. Nothing here goes live, deletes a branch,
spends money or touches another repo.

It needs OFFICE_BUILD_TOKEN, a GitHub token that can write office-os's
contents and pull requests; without it nothing is merged.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .store import agency_root

REPO = "goodwearrinfo-aryan/office-os"
API = "https://api.github.com"
BRANCH_PREFIX = "crew/"
MAX_PER_ROUND = 1
GREEN = ("success", "skipped", "neutral")
# The merge rule, the reviewers, the builder, the workers' brain and loop, and the deploy:
# a PR that touches any of them always goes to the owner.
PROTECTED = (
    "office_os/agency/automerge.py", "office_os/agency/orchestra.py", "office_os/agency/builder.py",
    "office_os/agency/crew.py", "office_os/agency/brain.py", "office_os/agency/space.py",
    "office_os/agency/checks.py", "office_os/agency/smart.py", "office_os/agency/autonomy.py",
    "office_os/agency/autonomy_rules.json", "office_os/agency/killswitch.py", "office_os/agency/practice.py", "office_os/agency/company.py", "office_os/agency/repo_check.py", "office_os/auth.py", "docs/crew-jobs.json", "pyproject.toml",
    "tests/test_agency_automerge.py", "tests/conftest.py",
)
PROTECTED_DIRS = (".github/", "deploy/", "docs/skills/")

Call = Callable[[str, str, Optional[Dict[str, Any]]], Any]  # method, url, body -> parsed JSON


def _root(settings) -> Path:
    return Path(agency_root(settings))


def stop_file(settings) -> Path:
    return _root(settings) / "automerge-off"


def stop(settings) -> None:
    """The off switch: no PR is merged until `resume` (or the file is removed)."""
    p = stop_file(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(time.time()))


def resume(settings) -> None:
    p = stop_file(settings)
    if p.exists():
        p.unlink()


def enabled(settings, env: Dict[str, str]) -> bool:
    return str(env.get("OFFICE_AUTO_MERGE") or "").strip().lower() == "on" and not stop_file(settings).exists()


def log(settings, row: Dict[str, Any]) -> Dict[str, Any]:
    row = dict(row, at=time.time())
    p = _root(settings) / "automerge-log.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
    return row


def history(settings, limit: int = 50) -> List[Dict[str, Any]]:
    p = _root(settings) / "automerge-log.jsonl"
    if not p.exists():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines()[-limit:]:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def built_by_office(settings, number: int) -> Optional[Dict[str, Any]]:
    """The build job that opened this PR, from Office's own job store."""
    from . import orchestra
    for j in orchestra._jobs(settings).all():
        pr = j.get("pr") or {}
        if j.get("kind") == "build" and j.get("status") == "done" and int(pr.get("number") or 0) == int(number):
            return j
    return None


def file_problems(files: List[Dict[str, Any]]) -> List[str]:
    out = []
    if not files:
        out.append("the PR changes no files")
    for f in files:
        name, status = str(f.get("filename", "")), str(f.get("status", ""))
        prev = str(f.get("previous_filename") or "")
        if status == "removed":
            out.append(f"it deletes {name}")
        if status == "renamed":
            out.append(f"it renames {prev} to {name}")
        for n in (name, prev):
            if n and (n in PROTECTED or n.startswith(PROTECTED_DIRS)):
                out.append(f"it touches {n}, which only the owner may change")
        if name.startswith("tests/") and status not in ("added",):
            out.append(f"it changes the existing test {name}")
    return sorted(set(out))


def check_problems(runs: List[Dict[str, Any]]) -> List[str]:
    if not runs:
        return ["no checks ran on this commit"]
    out = []
    for r in runs:
        if r.get("status") != "completed":
            out.append(f"{r.get('name')} hasn't finished")
        elif r.get("conclusion") not in GREEN:
            out.append(f"{r.get('name')} ended {r.get('conclusion')}")
    if not any("pytest" in str(r.get("name", "")).lower() and r.get("conclusion") == "success" for r in runs):
        out.append("no pytest check passed")
    return out


def verdict_for(settings, number: int, head: str) -> Dict[str, Any]:
    from . import orchestra
    for v in orchestra.verdicts(settings):
        if v.get("repo") == REPO and int(v.get("pr") or 0) == int(number):
            if v.get("head") != head:
                return {"verdict": "stale", "why": ["the reviewers saw an older commit"]}
            return v
    return {"verdict": "missing", "why": ["no reviewer has looked at it"]}


def decide(settings, pr: Dict[str, Any], files: List[Dict[str, Any]], runs: List[Dict[str, Any]],
           base: str) -> Dict[str, Any]:
    """Whether one PR may be merged, and every reason it may not."""
    number, head = int(pr.get("number") or 0), str((pr.get("head") or {}).get("sha") or "")
    why: List[str] = []
    head_repo = ((pr.get("head") or {}).get("repo") or {}).get("full_name")
    if (pr.get("base") or {}).get("repo", {}).get("full_name", REPO) != REPO or head_repo != REPO:
        why.append("it isn't a branch of office-os itself")
    if not str((pr.get("head") or {}).get("ref") or "").startswith(BRANCH_PREFIX):
        why.append("its branch isn't one Office's workers make")
    if (pr.get("base") or {}).get("ref") != base:
        why.append(f"it doesn't go into {base}")
    if pr.get("state") != "open" or pr.get("merged"):
        why.append("it isn't open")
    job = built_by_office(settings, number)
    if job is None:
        why.append("Office's own records don't show a worker building it")
    elif str((job.get("pr") or {}).get("commit") or "") != head:
        why.append("commits were added after Office's worker opened it")
    why += file_problems(files)
    why += check_problems(runs)
    v = verdict_for(settings, number, head)
    if v.get("verdict") != "PASS":
        why.append(f"the reviewers' verdict is {v.get('verdict')}")
    return {"pr": number, "head": head, "merge": not why, "why": why, "verdict": v.get("verdict"),
            "reviewed": v.get("parts_reviewed", ""), "checks": [f"{r.get('name')}: {r.get('conclusion')}" for r in runs]}


def _caller(token: str) -> Call:
    from .builder import http
    return lambda method, url, body=None: http(method, url, token, body)


def run(settings, env: Dict[str, str], call: Optional[Call] = None,
        read: Optional[Call] = None) -> List[Dict[str, Any]]:
    """One round: look at Office's open PRs and merge at most one that meets every rule.

    Check runs are read without the token (office-os is public, and GitHub doesn't let
    fine-grained tokens use the Checks API); a refused or failed read counts as no checks,
    so nothing merges."""
    if not enabled(settings, env):
        return []
    token = "".join(str(env.get("OFFICE_BUILD_TOKEN") or "").split())
    if not token and call is None:
        return [log(settings, {"pr": None, "merge": False, "why": ["OFFICE_BUILD_TOKEN isn't set"]})]
    read = read or call or _caller("")
    call = call or _caller(token)
    base = env.get("OFFICE_BUILD_BASE") or "claude/crew-builds"
    out, merged = [], 0
    for pr in call("GET", f"{API}/repos/{REPO}/pulls?state=open&per_page=50", None) or []:
        if not str((pr.get("head") or {}).get("ref") or "").startswith(BRANCH_PREFIX):
            continue  # hand-built PRs are never looked at
        n = int(pr["number"])
        pr = call("GET", f"{API}/repos/{REPO}/pulls/{n}", None) or pr
        head = str((pr.get("head") or {}).get("sha") or "")
        files = call("GET", f"{API}/repos/{REPO}/pulls/{n}/files?per_page=100", None) or []
        try:
            runs = (read("GET", f"{API}/repos/{REPO}/commits/{head}/check-runs?per_page=100", None) or {}).get(
                "check_runs") or []
        except Exception:  # refused or unreachable: treated as no checks, so no merge
            runs = []
        d = decide(settings, pr, files, runs, base)
        if d["merge"] and merged < MAX_PER_ROUND:
            try:
                if pr.get("draft"):
                    call("POST", f"{API}/graphql", {
                        "query": "mutation($id:ID!){markPullRequestReadyForReview(input:{pullRequestId:$id})"
                                 "{pullRequest{number}}}", "variables": {"id": pr.get("node_id")}})
                res = call("PUT", f"{API}/repos/{REPO}/pulls/{n}/merge",
                           {"sha": head, "merge_method": "squash",
                            "commit_title": f"{pr.get('title', '')} (#{n}), merged by Office"[:200]}) or {}
                d["merged"] = bool(res.get("merged"))
                d["merge_commit"] = res.get("sha", "")
                merged += 1 if d["merged"] else 0
            except Exception as exc:  # GitHub refused (the branch moved, a rule): leave it for the owner
                d["merged"], d["error"] = False, type(exc).__name__ + ": " + str(exc)[:200]
        elif d["merge"]:
            d["why"] = ["waits for the next round (one merge per round)"]
            d["merge"] = False
        out.append(log(settings, d))
    return out
