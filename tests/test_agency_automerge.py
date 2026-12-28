"""Office merges only its own workers' PRs, only when every rule holds, and logs why."""
from __future__ import annotations

from typing import Any, Dict, List

from office_os.agency import automerge as A
from office_os.agency import orchestra

HEAD = "a" * 40
ON = {"OFFICE_AUTO_MERGE": "on", "OFFICE_BUILD_TOKEN": "ghp_x"}


def built(office, number=101, commit=HEAD):
    store = orchestra._jobs(office)
    j = store.add({"kind": "build", "title": "Board", "inputs": {}, "ref": f"build:b{number}", "status": "done",
                   "tier": "hard", "output": "", "model": "", "error": "",
                   "pr": {"number": number, "commit": commit, "branch": f"crew/board-{number}"}})
    return j


def reviewed(office, number=101, head=HEAD, words=("PASS: fine", "PASS: ok"), parts=2):
    store = orchestra._jobs(office)
    for w in words:
        store.add({"kind": "pr_review", "title": "r", "ref": f"r:{number}:{w}", "status": "done", "tier": "fast",
                   "output": w, "model": "", "error": "",
                   "inputs": {"repo": A.REPO, "number": number, "head": head, "parts": parts, "diff": "+x = 1"}})


def pr(number=101, head=HEAD, ref="crew/board-101", base="claude/crew-builds", draft=True, fork=False):
    repo = {"full_name": "someone/office-os" if fork else A.REPO}
    return {"number": number, "state": "open", "draft": draft, "node_id": "PR_1", "title": "Board",
            "head": {"sha": head, "ref": ref, "repo": repo}, "base": {"ref": base, "repo": {"full_name": A.REPO}}}


GOOD_FILES = [{"filename": "office_os/agency/board.py", "status": "added"},
              {"filename": "tests/test_agency_board.py", "status": "added"}]
GREEN = [{"name": "pytest (3.12)", "status": "completed", "conclusion": "success"},
         {"name": "sync", "status": "completed", "conclusion": "skipped"}]


class GitHub:
    def __init__(self, prs, files=None, runs=None, merged=True):
        self.prs, self.merged = prs, merged
        self.files = GOOD_FILES if files is None else files
        self.runs = GREEN if runs is None else runs
        self.calls: List[tuple] = []

    def __call__(self, method, url, body=None):
        self.calls.append((method, url, body))
        if url.endswith("/pulls?state=open&per_page=50"):
            return self.prs
        if "/files" in url:
            return self.files
        if "/check-runs" in url:
            return {"check_runs": self.runs}
        if url.endswith("/graphql"):
            return {"data": {}}
        if method == "PUT":
            return {"merged": self.merged, "sha": "m" * 40}
        n = int(url.rsplit("/", 1)[1])
        return next(p for p in self.prs if p["number"] == n)

    def merges(self):
        return [c for c in self.calls if c[0] == "PUT"]


def test_off_by_default_and_the_stop_switch(office):
    built(office), reviewed(office)
    gh = GitHub([pr()])
    assert A.run(office, {"OFFICE_BUILD_TOKEN": "t"}, gh) == [] and gh.calls == []
    A.stop(office)
    assert A.run(office, ON, gh) == [] and gh.calls == []
    A.resume(office)
    assert A.enabled(office, ON)


def test_merges_a_passing_office_pr_at_that_exact_commit(office):
    built(office), reviewed(office)
    gh = GitHub([pr()])
    out = A.run(office, ON, gh)
    assert out[0]["merged"] is True and out[0]["why"] == []
    (_, url, body), = gh.merges()
    assert url.endswith("/pulls/101/merge") and body["sha"] == HEAD and body["merge_method"] == "squash"
    assert any(u.endswith("/graphql") for _, u, _ in gh.calls)  # a draft is marked ready first
    logged = A.history(office)[-1]
    assert logged["pr"] == 101 and logged["verdict"] == "PASS" and "pytest (3.12): success" in logged["checks"]


def test_missing_stale_or_failing_verdicts_never_merge(office):
    built(office)
    gh = GitHub([pr()])
    assert "verdict is missing" in " ".join(A.run(office, ON, gh)[0]["why"]) and not gh.merges()
    reviewed(office, head="b" * 40)
    assert "verdict is stale" in " ".join(A.run(office, ON, gh)[0]["why"])
    reviewed(office, words=("PASS: fine",))
    assert "verdict is waiting" in " ".join(A.run(office, ON, gh)[0]["why"])
    reviewed(office, words=("FAIL: breaks orders",))
    assert "verdict is FAIL" in " ".join(A.run(office, ON, gh)[0]["why"])
    assert not gh.merges()


def test_only_office_built_prs_untouched_since(office):
    reviewed(office)
    gh = GitHub([pr()])
    assert "don't show a worker building it" in " ".join(A.run(office, ON, gh)[0]["why"])
    built(office, commit="c" * 40)
    assert "commits were added" in " ".join(A.run(office, ON, gh)[0]["why"])
    hand = GitHub([pr(ref="claude/netsuite-sage")])
    assert A.run(office, ON, hand) == []  # hand-built PRs are never even looked at
    fork = GitHub([pr(fork=True)])
    assert "isn't a branch of office-os" in " ".join(A.run(office, ON, fork)[0]["why"])
    other_base = GitHub([pr(base="agent/github-admin/github-repo-1794861049-001")])
    assert "doesn't go into" in " ".join(A.run(office, ON, other_base)[0]["why"])
    assert not (gh.merges() or fork.merges() or other_base.merges())


def test_never_its_own_rules_tests_or_a_delete(office):
    built(office), reviewed(office)
    for files, word in [
        ([{"filename": "office_os/agency/automerge.py", "status": "modified"}], "only the owner"),
        ([{"filename": "office_os/agency/orchestra.py", "status": "modified"}], "only the owner"),
        ([{"filename": ".github/workflows/ci.yml", "status": "added"}], "only the owner"),
        ([{"filename": "tests/test_agency_books.py", "status": "modified"}], "existing test"),
        ([{"filename": "office_os/agency/board.py", "status": "removed"}], "deletes"),
        ([{"filename": "office_os/x.py", "status": "renamed", "previous_filename": "office_os/agency/builder.py"}],
         "only the owner"),
    ]:
        gh = GitHub([pr()], files=files)
        why = " ".join(A.run(office, ON, gh)[0]["why"])
        assert word in why and not gh.merges(), files


def test_red_or_unfinished_checks_never_merge(office):
    built(office), reviewed(office)
    for runs, word in [([], "no checks"), ([{"name": "pytest (3.9)", "status": "in_progress"}], "hasn't finished"),
                       ([{"name": "pytest (3.9)", "status": "completed", "conclusion": "failure"}], "ended failure"),
                       ([{"name": "bandit", "status": "completed", "conclusion": "success"}], "no pytest")]:
        gh = GitHub([pr()], runs=runs)
        assert word in " ".join(A.run(office, ON, gh)[0]["why"]) and not gh.merges()


def test_one_merge_per_round_and_no_token_no_merge(office):
    for n in (101, 102):
        built(office, n), reviewed(office, n)
    gh = GitHub([pr(101), pr(102, ref="crew/board-102")])
    out = A.run(office, ON, gh)
    assert [o.get("merged") for o in out] == [True, None] and len(gh.merges()) == 1
    assert "next round" in out[1]["why"][0]
    assert A.run(office, {"OFFICE_AUTO_MERGE": "on"})[0]["why"] == ["OFFICE_BUILD_TOKEN isn't set"]


def test_a_refused_merge_is_logged_not_retried_around(office):
    built(office), reviewed(office)

    class Refuses(GitHub):
        def __call__(self, method, url, body=None):
            if method == "PUT":
                raise RuntimeError("Head branch was modified")
            return super().__call__(method, url, body)

    out = A.run(office, ON, Refuses([pr()]))
    assert out[0]["merged"] is False and "modified" in out[0]["error"]


def test_checks_are_read_without_the_token_and_a_refused_read_never_merges(office):
    built(office), reviewed(office)
    gh = GitHub([pr()])
    public = GitHub([pr()])
    out = A.run(office, ON, gh, read=public)
    assert out[0]["merged"] is True
    assert any("/check-runs" in u for _, u, _ in public.calls)
    assert not any("/check-runs" in u for _, u, _ in gh.calls)

    def refused(method, url, body=None):
        raise RuntimeError("403 Resource not accessible by personal access token")

    built(office, 102), reviewed(office, 102)
    gh2 = GitHub([pr(102, ref="crew/board-102")])
    out2 = A.run(office, ON, gh2, read=refused)
    assert "no checks ran" in " ".join(out2[0]["why"]) and not gh2.merges()
