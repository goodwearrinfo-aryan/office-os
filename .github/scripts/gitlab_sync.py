#!/usr/bin/env python3
"""Keep a GitLab copy of this repository in step with GitHub.

Run by .github/workflows/gitlab-sync.yml. It only ever moves a branch or tag
forward, and it never deletes anything, so work done on either side is never
thrown away:

* a branch that is ahead on GitHub is pushed to GitLab;
* a branch that is ahead on GitLab (someone committed there) is pushed back to
  GitHub, so the two stay one history;
* a branch that is new on GitHub is created on GitLab;
* a branch that exists only on GitLab is left alone and listed, because it may
  be one that was merged and deleted on GitHub;
* a branch that has moved on both sides is left alone on both and the run
  fails, so someone can merge it by hand;
* tags are copied to GitLab when GitLab lacks them; a tag that points at
  different commits on the two sides fails the run.

Settings come from the environment:
  GITLAB_URL    https address of the GitLab project, for example
                https://gitlab.com/you/office.git (an Actions variable)
  GITLAB_TOKEN  GitLab project access token with write_repository (a secret)
  SYNC_BACK     "1" (default) to push GitLab-only commits back to GitHub,
                "0" for a strict one-way copy
  ORIGIN        git remote for GitHub, default "origin"

With GITLAB_URL or GITLAB_TOKEN unset it prints a notice and exits 0, so the
workflow stays green until the owner has set GitLab up.

Standard library only; needs git on PATH.
"""
from __future__ import annotations

import base64
import os
import subprocess
import sys
from urllib.parse import urlsplit

GH = "refs/sync/github"
GL = "refs/sync/gitlab"


class Git:
    def __init__(self, cwd: str, extra: list[str] | None = None):
        self.cwd = cwd
        self.extra = extra or []

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *self.extra, *args], cwd=self.cwd, text=True,
            capture_output=True, check=check,
        )

    def out(self, *args: str) -> str:
        return self.run(*args).stdout.strip()

    def refs(self, prefix: str) -> dict[str, str]:
        text = self.out("for-each-ref", "--format=%(refname) %(objectname)", prefix)
        found = {}
        for line in text.splitlines():
            name, sha = line.split()
            found[name[len(prefix):].lstrip("/")] = sha
        return found

    def is_ancestor(self, older: str, newer: str) -> bool:
        return self.run("merge-base", "--is-ancestor", older, newer, check=False).returncode == 0


def auth_args(url: str, token: str) -> list[str]:
    """An auth header scoped to the GitLab host, so the token never sits in a URL."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.netloc:
        raise SystemExit(f"GITLAB_URL must be an https address, got {url!r}")
    basic = base64.b64encode(f"oauth2:{token}".encode()).decode()
    return ["-c", f"http.https://{parts.netloc}/.extraheader=Authorization: Basic {basic}"]


def plan(gh: dict[str, str], gl: dict[str, str], ancestor, sync_back: bool):
    """Decide what to do per branch. Returns (to_gitlab, to_github, notes, conflicts)."""
    to_gitlab, to_github, notes, conflicts = {}, {}, [], []
    for name in sorted(set(gh) | set(gl)):
        a, b = gh.get(name), gl.get(name)
        if a == b:
            continue
        if b is None:
            to_gitlab[name] = a
        elif a is None:
            notes.append(f"branch {name} is only on GitLab; left alone")
        elif ancestor(b, a):
            to_gitlab[name] = a
        elif ancestor(a, b):
            if sync_back:
                to_github[name] = b
            else:
                conflicts.append(f"branch {name} is ahead on GitLab and SYNC_BACK=0")
        else:
            conflicts.append(f"branch {name} has different new commits on GitHub and GitLab")
    return to_gitlab, to_github, notes, conflicts


def plan_tags(gh: dict[str, str], gl: dict[str, str]):
    to_gitlab, notes, conflicts = {}, [], []
    for name in sorted(set(gh) | set(gl)):
        a, b = gh.get(name), gl.get(name)
        if a == b:
            continue
        if b is None:
            to_gitlab[name] = a
        elif a is None:
            notes.append(f"tag {name} is only on GitLab; left alone")
        else:
            conflicts.append(f"tag {name} points at different commits on GitHub and GitLab")
    return to_gitlab, notes, conflicts


def push(git: Git, remote: str, kind: str, items: dict[str, str]) -> list[str]:
    """Push one ref at a time so one refusal doesn't stop the rest. Never forces."""
    failures = []
    for name, sha in items.items():
        result = git.run("push", "--no-verify", remote, f"{sha}:refs/{kind}/{name}", check=False)
        if result.returncode == 0:
            print(f"  {kind[:-1]} {name} -> {sha[:10]}")
        else:
            reason = (result.stderr.strip().splitlines() or ["no reason given"])[-1]
            if ".github/workflows" in result.stderr or "workflow" in result.stderr:
                reason += " (GitHub won't let the Actions token change workflow files; push this branch from GitHub yourself)"
            failures.append(f"{kind[:-1]} {name}: {reason}")
    return failures


def sync(cwd: str, gitlab_url: str, token: str, sync_back: bool = True, origin: str = "origin") -> int:
    git = Git(cwd)
    remotes = git.out("remote").split()
    if "gitlab" in remotes:
        git.run("remote", "set-url", "gitlab", gitlab_url)
    else:
        git.run("remote", "add", "gitlab", gitlab_url)
    gl_git = Git(cwd, auth_args(gitlab_url, token) if token else [])

    git.run("fetch", "--no-tags", "--prune", origin,
            f"+refs/heads/*:{GH}/heads/*", f"+refs/tags/*:{GH}/tags/*")
    gl_git.run("fetch", "--no-tags", "--prune", "gitlab",
               f"+refs/heads/*:{GL}/heads/*", f"+refs/tags/*:{GL}/tags/*")

    to_gitlab, to_github, notes, conflicts = plan(
        git.refs(f"{GH}/heads"), git.refs(f"{GL}/heads"), git.is_ancestor, sync_back)
    tags, tag_notes, tag_conflicts = plan_tags(git.refs(f"{GH}/tags"), git.refs(f"{GL}/tags"))

    failures = []
    if to_gitlab or tags:
        print("To GitLab:")
        failures += push(gl_git, "gitlab", "heads", to_gitlab)
        failures += push(gl_git, "gitlab", "tags", tags)
    if to_github:
        print("Back to GitHub (committed on GitLab):")
        failures += push(git, origin, "heads", to_github)
    if not (to_gitlab or tags or to_github):
        print("Already in step.")
    for line in notes + tag_notes:
        print(f"note: {line}")
    problems = conflicts + tag_conflicts + failures
    for line in problems:
        print(f"::error::{line}")
    return 1 if problems else 0


def main() -> int:
    url = os.environ.get("GITLAB_URL", "").strip()
    token = os.environ.get("GITLAB_TOKEN", "").strip()
    if not url or not token:
        print("::notice::GitLab sync is not set up yet (needs the GITLAB_URL variable "
              "and the GITLAB_TOKEN secret); nothing to do.")
        return 0
    return sync(os.getcwd(), url, token,
                sync_back=os.environ.get("SYNC_BACK", "1") != "0",
                origin=os.environ.get("ORIGIN", "origin"))


if __name__ == "__main__":
    sys.exit(main())
