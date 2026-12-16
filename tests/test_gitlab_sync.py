"""Tests for .github/scripts/gitlab_sync.py, against throwaway local repos."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "gitlab_sync.py"
spec = importlib.util.spec_from_file_location("gitlab_sync", SCRIPT)
gs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gs)


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, text=True,
                          capture_output=True).stdout.strip()


def commit(cwd, msg):
    Path(cwd, "f.txt").write_text(msg)
    git(cwd, "add", "f.txt")
    git(cwd, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg)
    return git(cwd, "rev-parse", "HEAD")


def head(bare, ref):
    r = subprocess.run(["git", "rev-parse", "--verify", "-q", ref], cwd=bare,
                       text=True, capture_output=True)
    return r.stdout.strip() or None


@pytest.fixture
def world(tmp_path):
    github = tmp_path / "github.git"
    gitlab = tmp_path / "gitlab.git"
    for bare in (github, gitlab):
        git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    work = tmp_path / "work"
    git(tmp_path, "clone", "-q", str(github), str(work))
    git(work, "checkout", "-q", "-b", "main")
    commit(work, "one")
    git(work, "push", "-q", "origin", "main")
    runner = tmp_path / "runner"   # what the Actions checkout looks like
    git(tmp_path, "clone", "-q", str(github), str(runner))
    return {"github": github, "gitlab": gitlab, "work": work, "runner": runner, "tmp": tmp_path}


def run_sync(w, **kw):
    return gs.sync(str(w["runner"]), str(w["gitlab"]), "", **kw)


def test_copies_new_branches_and_tags(world):
    git(world["work"], "checkout", "-q", "-b", "feature")
    sha = commit(world["work"], "two")
    git(world["work"], "tag", "v1")
    git(world["work"], "push", "-q", "origin", "feature", "v1")
    assert run_sync(world) == 0
    assert head(world["gitlab"], "refs/heads/feature") == sha
    assert head(world["gitlab"], "refs/heads/main") == head(world["github"], "refs/heads/main")
    assert head(world["gitlab"], "refs/tags/v1") == sha
    assert run_sync(world) == 0   # second run has nothing to do


def test_fast_forwards_gitlab(world):
    assert run_sync(world) == 0
    sha = commit(world["work"], "two")
    git(world["work"], "push", "-q", "origin", "main")
    assert run_sync(world) == 0
    assert head(world["gitlab"], "refs/heads/main") == sha


def test_brings_gitlab_commits_back(world):
    assert run_sync(world) == 0
    other = world["tmp"] / "on-gitlab"
    git(world["tmp"], "clone", "-q", str(world["gitlab"]), str(other))
    sha = commit(other, "made on gitlab")
    git(other, "push", "-q", "origin", "main")
    assert run_sync(world) == 0
    assert head(world["github"], "refs/heads/main") == sha


def test_one_way_when_sync_back_off(world):
    assert run_sync(world) == 0
    other = world["tmp"] / "on-gitlab"
    git(world["tmp"], "clone", "-q", str(world["gitlab"]), str(other))
    commit(other, "made on gitlab")
    git(other, "push", "-q", "origin", "main")
    before = head(world["github"], "refs/heads/main")
    assert run_sync(world, sync_back=False) == 1
    assert head(world["github"], "refs/heads/main") == before


def test_diverged_branch_left_alone_and_fails(world, capsys):
    assert run_sync(world) == 0
    other = world["tmp"] / "on-gitlab"
    git(world["tmp"], "clone", "-q", str(world["gitlab"]), str(other))
    gl_sha = commit(other, "gitlab side")
    git(other, "push", "-q", "origin", "main")
    gh_sha = commit(world["work"], "github side")
    git(world["work"], "push", "-q", "origin", "main")
    assert run_sync(world) == 1
    assert head(world["gitlab"], "refs/heads/main") == gl_sha
    assert head(world["github"], "refs/heads/main") == gh_sha
    assert "different new commits" in capsys.readouterr().out


def test_gitlab_only_branch_not_copied_or_deleted(world):
    assert run_sync(world) == 0
    other = world["tmp"] / "on-gitlab"
    git(world["tmp"], "clone", "-q", str(world["gitlab"]), str(other))
    git(other, "checkout", "-q", "-b", "old-merged")
    sha = commit(other, "x")
    git(other, "push", "-q", "origin", "old-merged")
    assert run_sync(world) == 0
    assert head(world["github"], "refs/heads/old-merged") is None
    assert head(world["gitlab"], "refs/heads/old-merged") == sha


def test_moved_tag_fails_without_forcing(world):
    git(world["work"], "tag", "v1")
    git(world["work"], "push", "-q", "origin", "v1")
    assert run_sync(world) == 0
    old = head(world["gitlab"], "refs/tags/v1")
    commit(world["work"], "two")
    git(world["work"], "tag", "-f", "v1")
    git(world["work"], "push", "-q", "-f", "origin", "v1")
    assert run_sync(world) == 1
    assert head(world["gitlab"], "refs/tags/v1") == old


def test_not_set_up_is_a_quiet_no_op(monkeypatch, capsys):
    monkeypatch.delenv("GITLAB_URL", raising=False)
    monkeypatch.delenv("GITLAB_TOKEN", raising=False)
    assert gs.main() == 0
    assert "not set up" in capsys.readouterr().out


def test_auth_header_needs_https():
    args = gs.auth_args("https://gitlab.com/you/office.git", "tok")
    assert args[1].startswith("http.https://gitlab.com/.extraheader=Authorization: Basic ")
    assert "tok" not in args[1]
    with pytest.raises(SystemExit):
        gs.auth_args("http://gitlab.com/you/office.git", "tok")
