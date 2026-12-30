import io
import subprocess
import tarfile
import urllib.error

import pytest

from office_os.agency import brain as B
from office_os.agency import builder, orchestra
from office_os.agency.brain import Brain, BudgetExceeded, RateGate


def tarball(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"office-os-abc123/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("office-os-abc123/evil")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(link)
        out = tarfile.TarInfo("office-os-abc123/../../outside.txt")
        out.size = 1
        tar.addfile(out, io.BytesIO(b"x"))
    return buf.getvalue()


SOURCE = {"office_os/agency/store.py": "def keep():\n    return 1\n", "tests/test_x.py": "def test_x():\n    pass\n"}


class Brainy:
    key, models = "nvapi-secret", {"hard": "z-ai/glm-flash", "fast": "nemotron"}

    def __init__(self, answers):
        self.answers, self.asked = list(answers), []

    def chat(self, messages, **kw):
        self.asked.append((messages, kw))
        a = self.answers.pop(0) if self.answers else GOOD
        if isinstance(a, Exception):
            raise a
        return a


GOOD = "=== FILE: office_os/agency/board.py ===\ndef post():\n    return 1\n=== END FILE ===\n" \
       "=== FILE: tests/test_agency_board.py ===\ndef test_post():\n    assert True\n=== END FILE ==="


class Run:
    """Stands in for subprocess.run: pass or fail in the order given, and keep the environment."""
    def __init__(self, *codes):
        self.codes, self.envs = list(codes), []

    def __call__(self, cmd, cwd, env, **kw):
        self.envs.append(env)
        code = self.codes.pop(0)
        return subprocess.CompletedProcess(cmd, code, stdout="1 passed" if code == 0 else "E   assert 1 == 2\n1 failed",
                                           stderr="")


def _job(office, **inputs):
    j = orchestra.add(office, "build", "Board", dict({"goal": "add a board", "write": [
        "office_os/agency/board.py", "tests/test_agency_board.py"], "show": ["office_os/agency/store.py"],
        "branch": "job-board"}, **inputs), ref="build:job-board:t")
    return orchestra.claim(office, "w1", lanes=("hard",))


def test_a_passing_build_opens_a_draft_pr_and_never_merges(office):
    j = _job(office)
    calls = []

    def call(method, path, body=None):
        calls.append((method, path, body))
        return {"/git/ref/heads/claude/crew-builds": {"object": {"sha": "base1"}},
                "/git/commits/base1": {"tree": {"sha": "tree1"}}}.get(path) or \
            {"sha": f"sha{len(calls)}", "number": 70, "html_url": "https://github.com/x/pull/70"}
    run = Run(0)
    done = builder.run_build(office, Brainy([GOOD]), j, "w1", env={"OFFICE_BUILD_TOKEN": "ghp_t"},
                             get=lambda url: tarball(SOURCE), call=call, run=run)
    assert done["status"] == "done" and done["pr"]["number"] == 70 and done["pr"]["branch"] == f"crew/job-board-{j['id']}"
    pr = [c for c in calls if c[1] == "/pulls"][0][2]
    assert pr["draft"] is True and pr["base"] == "claude/crew-builds"
    assert not any("merge" in c[1] for c in calls) and not any(c[0] == "DELETE" for c in calls)
    assert {"NVIDIA_API_KEY", "OFFICE_BUILD_TOKEN"}.isdisjoint(run.envs[0])  # tests run with no secrets


def test_failing_tests_go_back_to_the_model_then_to_the_next_worker_with_partial_work(office):
    j = _job(office)
    brain = Brainy([GOOD, GOOD, GOOD])
    again = builder.run_build(office, brain, j, "w1", env={}, get=lambda url: tarball(SOURCE), run=Run(1, 1, 1))
    assert again["status"] == "queued" and "still fail" in again["error"]
    assert "Write only office_os/agency/board.py now" in brain.asked[0][0][0]["content"]  # one file a call
    assert "assert 1 == 2" in brain.asked[2][0][-1]["content"]          # the test output went back
    assert set(again["partial"]["files"]) == {"office_os/agency/board.py", "tests/test_agency_board.py"}
    nxt = orchestra.claim(office, "w2", lanes=("hard",))
    brain2 = Brainy([GOOD, GOOD])
    # the kept files are tested first; they still fail, so the next worker builds on them
    done = builder.run_build(office, brain2, nxt, "w2", env={}, get=lambda url: tarball(SOURCE), run=Run(1, 0))
    assert "A worker before you got this far" in brain2.asked[0][0][0]["content"]
    assert done["status"] == "done" and "OFFICE_BUILD_TOKEN" in done["output"]   # no token: files kept, no PR


def test_only_allowed_paths_are_written():
    text = ("=== FILE: .github/workflows/x.yml ===\nrun: evil\n=== END FILE ===\n"
            "=== FILE: ../outside.py ===\nx\n=== END FILE ===\n"
            "=== FILE: office_os/agency/other.py ===\nx\n=== END FILE ===\n"
            "```python\n=== FILE: office_os/agency/board.py ===\nok = 1\n=== END FILE ===\n```")
    files, problems = builder.parse_files(text, ["office_os/agency/board.py"])
    assert list(files) == ["office_os/agency/board.py"] and len(problems) == 3


def test_the_source_download_skips_links_and_paths_outside(tmp_path):
    root = builder.fetch_source("o/r", "main", tmp_path / "src", get=lambda url: tarball(SOURCE))
    assert (root / "office_os/agency/store.py").exists() and not (root / "evil").exists()
    assert not (tmp_path / "outside.txt").exists()
    with pytest.raises(builder.BuildError):
        builder.http("GET", "https://example.com/x")


def test_the_plan_is_queued_once_as_hard_build_jobs(office):
    first = builder.seed(office)
    assert len(first) == len(builder.PLAN) == 12 and builder.seed(office) == []
    assert {j["tier"] for j in first} == {"hard"}
    assert all(set(j["inputs"]["write"]) and all(not builder.allowed(p, j["inputs"]["write"])
                                                 for p in j["inputs"]["write"]) for j in first)


def test_the_daily_cap_is_the_free_limit_and_a_quota_answer_stops_calls(office, monkeypatch):
    b = Brain(office, env={"NVIDIA_API_KEY": "nvapi-t"})
    assert b.cap == 36 * 24 * 60
    assert Brain(office, env={"NVIDIA_API_KEY": "nvapi-t", "OFFICE_NIM_DAILY_CALLS": "200"}).cap == 200

    def refuse(*a, **k):
        err = B.BrainError("NIM answered 402", 402)
        err.quota = True
        raise err
    b2 = Brain(office, env={"NVIDIA_API_KEY": "nvapi-t"}, transport=refuse)
    with pytest.raises(BudgetExceeded):
        b2.chat([{"role": "user", "content": "x"}])
    assert b2.stopped() == "credits or quota"
    with pytest.raises(BudgetExceeded, match="until midnight UTC"):
        b2.chat([{"role": "user", "content": "x"}])


def test_an_out_of_credit_answer_is_spotted_without_keeping_its_text(monkeypatch):
    def urlopen(*a, **k):
        raise urllib.error.HTTPError("u", 403, "Forbidden", {}, io.BytesIO(b'{"detail":"Your credits are exhausted"}'))
    monkeypatch.setattr(B.urllib.request, "urlopen", urlopen)
    with pytest.raises(B.BrainError) as e:
        B._http("https://integrate.api.nvidia.com/v1/chat/completions", {}, {"model": "m"}, timeout=5)
    assert e.value.code == 403 and e.value.quota and "exhausted" not in str(e.value)


def test_repeated_too_many_requests_waits_longer_each_time():
    t = [0.0]
    g = RateGate(clock=lambda: t[0], sleep=lambda s: None)
    assert [g.cool(), g.cool(), g.cool()] == [20, 40, 80]
    for _ in range(5):
        g.cool()
    assert g.cool() == B.COOL_MAX
    g.ok()
    assert g.cool() == 20


def test_more_jobs_come_from_the_repo_file_without_a_redeploy(office):
    import base64
    import json
    from pathlib import Path
    text = Path(__file__).resolve().parent.parent.joinpath("docs/crew-jobs.json").read_bytes()
    seen = []

    def get(url):
        seen.append(url)
        return json.dumps({"content": base64.b64encode(text).decode()}).encode()
    made = builder.seed_from_repo(office, env={}, get=get)
    keys = {j["inputs"]["branch"] for j in made}
    assert {"skills-library", "skills-check", "board-backup", "swarm", "priority-lanes", "dress-rehearsal", "security-guard", "worker-tools", "upgrade-council", "kill-switch", "audit-log", "second-review", "watchdog", "bot-scorecard", "rollback-advice"} <= keys
    assert seen[0].endswith("/contents/docs/crew-jobs.json?ref=claude/crew-builds")
    assert builder.seed_from_repo(office, env={}, get=get) == []          # once only
    bad = [{"key": "x", "title": "t", "goal": "g", "write": [".github/workflows/x.yml"]}]
    assert builder.seed(office, bad) == []                               # never a workflow file
    assert builder.seed_from_repo(office, env={}, get=lambda url: b"not json") == []


def test_build_jobs_go_before_reviews_in_the_hard_lane(office):
    orchestra.add(office, "pr_review", "Review PR #1", {"number": 1, "title": "t", "about": "a", "diff": "d",
                                                         "part": "all"}, ref="r1")
    orchestra.add(office, "build", "Board", {"goal": "g", "write": ["office_os/agency/board.py"]}, ref="b1")
    assert orchestra.claim(office, "w1", lanes=("hard",))["kind"] == "build"
    assert orchestra.claim(office, "w2", lanes=("hard",))["kind"] == "pr_review"


def test_a_silent_hard_model_hands_the_file_to_the_fast_model(office):
    from office_os.agency.brain import BrainError
    j = _job(office)
    brain = Brainy([BrainError("NIM sent nothing for 170 s", 504), "```python\ndef post():\n    return 1\n```",
                    GOOD])
    done = builder.run_build(office, brain, j, "w1", env={}, get=lambda url: tarball(SOURCE), run=Run(0))
    assert done["status"] == "done"
    # one silent hard call is enough: the rest of the job goes to the fast model
    assert [kw["tier"] for _, kw in brain.asked] == ["hard", "fast", "fast"]
    assert done["partial"]["files"]["office_os/agency/board.py"].startswith("def post")


def test_no_hard_call_when_every_hard_model_is_out_today(office):
    j = _job(office)

    class Benched(Brainy):
        def ready(self, tier):
            return tier != "hard"

    brain = Benched(["```python\ndef post():\n    return 1\n```", GOOD])
    done = builder.run_build(office, brain, j, "w1", env={}, get=lambda url: tarball(SOURCE), run=Run(0))
    assert done["status"] == "done"
    assert [kw["tier"] for _, kw in brain.asked] == ["fast", "fast"]


def test_modules_are_written_before_tests_and_tests_see_their_names():
    assert builder.ordered(["tests/test_agency_x.py", "office_os/agency/x.py"]) == \
        ["office_os/agency/x.py", "tests/test_agency_x.py"]
    mod = "LIMIT = 5\n\nclass Swarm:\n    def __init__(self, claim, run):\n        pass\n\ndef grade(skill, results):\n    return 1\n"
    assert builder.public_names(mod) == ["LIMIT", "class Swarm(claim, run)", "grade(skill, results)"]
    shown = builder._so_far({"office_os/agency/x.py": mod}, "tests/test_agency_x.py")
    assert "only these names" in shown and "grade(skill, results)" in shown
    assert "only these names" not in builder._so_far({"tests/test_agency_x.py": "x = 1\n"}, "office_os/agency/x.py")
    assert "`office`" in builder.PROMPT and "never a dict" in builder.PROMPT


def test_a_wrong_import_rewrites_only_the_test():
    write = ["office_os/agency/swarm.py", "tests/test_agency_swarm.py"]
    tail = "ImportError: cannot import name '_Swarm' from 'office_os.agency.swarm'"
    assert builder._failing(write, tail) == ["tests/test_agency_swarm.py"]
    assert builder._failing(write, "assert 1 == 2\n1 failed") == write


def test_fetched_scripts_stay_runnable(tmp_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, mode in (("deploy/install.sh", 0o755), ("office_os/x.py", 0o644)):
            info = tarfile.TarInfo(f"office-os-abc123/{name}")
            info.size, info.mode = 3, mode
            tar.addfile(info, io.BytesIO(b"x=1"))
    root = builder.fetch_source("r/o", "main", tmp_path / "src", get=lambda url: buf.getvalue())
    import os
    assert os.access(root / "deploy/install.sh", os.X_OK)
    assert not os.access(root / "office_os/x.py", os.X_OK)


def test_a_failed_build_goes_back_with_its_files_and_is_tested_before_any_model_call(office):
    j = _job(office)
    kept = {"office_os/agency/board.py": "def post():\n    return 1\n",
            "tests/test_agency_board.py": "def test_post():\n    assert True\n"}
    store = orchestra._jobs(office)
    store.update(j["id"], lambda x: dict(x, status="failed", tries=3, error="tests fail",
                                         partial={"files": kept, "tail": "FAILED test_install_scripts_are_posix_sh"}))
    other = orchestra.add(office, "build", "Other", {"goal": "g", "write": ["office_os/agency/o.py"]}, ref="build:o:t")
    store.update(other["id"], lambda x: dict(x, status="failed", partial={"files": {}, "tail": "assert 1 == 2"}))
    assert builder.requeue_failed(office, "") == []
    back = builder.requeue_failed(office, "test_install_scripts_are_posix_sh")
    assert [b["id"] for b in back] == [j["id"]] and back[0]["status"] == "queued" and back[0]["tries"] == 0
    assert store.get(other["id"])["status"] == "failed"
    job = orchestra.claim(office, "w2", lanes=("hard",))
    brain = Brainy([])
    done = builder.run_build(office, brain, job, "w2", env={}, get=lambda url: tarball(SOURCE), run=Run(0))
    assert done["status"] == "done" and brain.asked == []  # passed on the kept files, no model call


def test_builds_that_passed_before_the_token_go_back_to_open_their_pr(office):
    j = _job(office)
    kept = {"office_os/agency/board.py": "def post():\n    return 1\n",
            "tests/test_agency_board.py": "def test_post():\n    assert True\n"}
    store = orchestra._jobs(office)
    store.update(j["id"], lambda x: dict(x, status="done", partial={"files": kept, "tail": ""},
                                         output="Tests pass (2 files). Add OFFICE_BUILD_TOKEN so Office can open the draft PR."))
    opened = orchestra.add(office, "build", "Had PR", {"goal": "g", "write": ["office_os/agency/o.py"]}, ref="build:o:t")
    store.update(opened["id"], lambda x: dict(x, status="done", pr={"number": 5}, output="Draft PR #5 opened"))
    back = builder.requeue_waiting_for_token(office)
    assert [b["id"] for b in back] == [j["id"]] and back[0]["status"] == "queued"
    assert store.get(opened["id"])["status"] == "done"
    assert builder.requeue_waiting_for_token(office) == []  # it is queued now, so not picked twice


def test_jobs_marked_first_in_the_job_file_jump_the_queue(office):
    plan = [{"key": f"k{i}", "title": f"Job {i}", "goal": "g", "write": [f"office_os/agency/k{i}.py"]} for i in range(3)]
    builder.seed(office, plan)
    builder.seed(office, [dict(plan[0]), dict(plan[2], first=True)])  # k2 already queued: now marked first
    builder.seed(office, [{"key": "new", "title": "New", "goal": "g", "write": ["office_os/agency/new.py"], "first": True}])
    order = []
    while True:
        j = orchestra.claim(office, "w", lanes=("hard", "fast"))
        if j is None:
            break
        order.append(j["inputs"]["branch"])
    assert order == ["k2", "new", "k0", "k1"]


def test_a_job_built_twice_opens_only_one_pr(office):
    j = _job(office)
    orchestra._jobs(office).add({"kind": "build", "title": "Board", "inputs": {}, "ref": "build:job-board:t",
                                 "status": "done", "pr": {"number": 70}, "tier": "hard", "output": "Draft PR #70"})
    calls = []

    def call(method, path, body=None):
        calls.append((method, path, body))
        return {"sha": "s", "number": 71}
    done = builder.run_build(office, Brainy([GOOD]), j, "w1", env={"OFFICE_BUILD_TOKEN": "ghp_t"},
                             get=lambda url: tarball(SOURCE), call=call, run=Run(0))
    assert done["status"] == "done" and "already has draft PR #70" in done["output"] and not done.get("pr")
    assert not any(c[1] == "/pulls" for c in calls)


def test_failed_and_waiting_builds_are_not_sent_back_when_their_job_was_queued_again(office):
    store = orchestra._jobs(office)
    kept = {"office_os/agency/board.py": "x = 1\n"}
    inputs = {"goal": "g", "write": ["office_os/agency/board.py"]}
    old = orchestra.add(office, "build", "Board", inputs, ref="build:job-board:t")
    store.update(old["id"], lambda x: dict(x, status="failed", partial={"files": kept, "tail": "posix_sh"}))
    new = orchestra.add(office, "build", "Board", inputs, ref="build:job-board:t")  # re-added after the failure
    assert new is not None
    assert builder.requeue_failed(office, "posix_sh") == []
    store.update(new["id"], lambda x: dict(x, status="done", pr={"number": 9}))
    waiting = orchestra.add(office, "build", "Board", inputs, ref="build:job-board:t2")
    store.update(waiting["id"], lambda x: dict(x, status="done", ref="build:job-board:t", partial={"files": kept},
                                               output="Tests pass. Add OFFICE_BUILD_TOKEN so Office can open the draft PR."))
    assert builder.requeue_waiting_for_token(office) == []
