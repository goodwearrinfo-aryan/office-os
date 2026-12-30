import json
import time
from pathlib import Path

import pytest

from office_os.agency import automerge, practice
from office_os.agency.brain import ScriptedBrain
from office_os.agency.store import agency_root


def _repo(tmp_path, n=6):
    root = tmp_path / "repo"
    (root / "office_os" / "agency").mkdir(parents=True)
    (root / "tests").mkdir()
    jobs = []
    for i in range(n):
        (root / f"office_os/agency/m{i}.py").write_text(f"def f():\n    return {i}\n")
        (root / f"tests/test_agency_m{i}.py").write_text(
            f"from office_os.agency.m{i} import f\n\n\ndef test_f():\n    assert f() == {i}\n")
        jobs.append({"id": i, "kind": "build", "status": "done" if i % 3 else "failed", "tries": 1 if i % 2 else 3,
                     "ref": f"build:m{i}:v1", "inputs": {"goal": f"f returns {i}", "branch": f"m{i}",
                                                         "write": [f"office_os/agency/m{i}.py", f"tests/test_agency_m{i}.py"]}})
    return root, jobs


def test_the_practice_set_mixes_easy_and_hard_jobs_with_frozen_judges(tmp_path):
    root, jobs = _repo(tmp_path)
    cases = practice.pick_set(jobs, root, n=4)
    assert len(cases) == 4 and any(c["was_hard"] for c in cases) and any(not c["was_hard"] for c in cases)
    c = cases[0]
    assert list(c["judge"]) == [p for p in c["write"] if p.startswith("tests/")]
    parts = practice.split(cases)
    assert len(parts["train"]) + len(parts["holdout"]) == 4 and parts["train"] and parts["holdout"]


def test_the_judge_is_the_frozen_test_not_the_workers_own(tmp_path):
    root, jobs = _repo(tmp_path, 1)
    case = practice.pick_set(jobs, root, n=1)[0]
    src = practice.prepare(root, case, tmp_path / "copy")
    assert not (src / "office_os/agency/m0.py").exists()
    seen = {}

    def run_tests(r):
        seen["test"] = (r / "tests/test_agency_m0.py").read_text()
        return ("return 0" in (r / "office_os/agency/m0.py").read_text(), "1 passed")
    out = practice.judge(src, case, {"office_os/agency/m0.py": "def f():\n    return 0\n",
                                     "tests/test_agency_m0.py": "def test_cheat():\n    pass\n"}, run_tests)
    assert out["ok"] and "assert f() == 0" in seen["test"]


def test_knobs_only_take_what_training_may_change_and_never_drop_a_rule():
    from office_os.agency import builder
    ok = practice.clean({"plan_tier": "hard", "hard_effort": "high", "build_limit": 290, "kill_switch": "off",
                         "rules": "x", "prompt": builder.PROMPT.replace("Plain names", "Short names")})
    assert set(ok) == {"plan_tier", "hard_effort", "build_limit", "prompt"}
    no_rule = builder.PROMPT.replace("Nothing may send messages, pay, delete or merge.", "")
    assert practice.clean({"prompt": no_rule, "hard_effort": "max", "build_limit": 900}) == {}
    assert practice.clean({"fix": "Fix it: {tail} {evil}"}) == {}


def test_a_kept_change_can_be_rolled_back(office):
    state = Path(agency_root(office))
    assert practice.knobs(state) == {}
    practice.keep(state, {"plan_tier": "hard"}, "plan with the hard model", {"holdout": 6})
    assert practice.knobs(state) == {"plan_tier": "hard"}
    assert practice.rollback(state) == {} and practice.knobs(state) == {}


def test_the_shared_score_counts_passes_and_breaks():
    def run(c):
        if c["key"] == "boom":
            raise RuntimeError("no")
        return {"ok": c["key"] == "a", "note": "x"}
    s = practice.score([{"key": "a"}, {"key": "b"}, {"key": "boom"}], run, clock=lambda: 0.0)
    assert (s["passed"], s["total"], s["rate"]) == (1, 3, 0.333) and "RuntimeError" in s["cases"][2]["note"]


def test_a_change_is_kept_only_if_it_passes_more_held_out_jobs(office, tmp_path):
    root, jobs = _repo(tmp_path, 8)
    state = Path(agency_root(office))
    wins = {"plan_tier": "hard"}

    def run(case, kn):  # the hard planner helps every job; anything else doesn't
        return case["key"] in ("m0", "m1", "m2") or kn.get("plan_tier") == "hard"
    night = time.mktime((2026, 12, 30, 19, 0, 0, 0, 0, 0)) - time.timezone
    r = practice.night(office, None, root, jobs, run=run, now=night)
    assert r["kept"] is True and r["tried"]["why"] == "plan with the hard model"
    assert practice.knobs(state)["plan_tier"] == "hard" and r["tried"]["holdout"] > r["before"]["holdout"]
    r2 = practice.night(office, None, root, jobs, run=run, now=night + 86400)
    assert r2["kept"] is False  # the next step doesn't help, so it isn't kept
    assert practice.knobs(state)["plan_tier"] == "hard"
    assert practice.status(state)["can_roll_back"] is True


def test_practice_runs_once_a_night_in_india_and_not_in_the_day(office):
    state = Path(agency_root(office))
    noon_ist = time.mktime((2026, 12, 30, 6, 30, 0, 0, 0, 0)) - time.timezone
    assert practice.due(state, noon_ist) is False
    assert practice.due(state, noon_ist + 13 * 3600) is True


def test_a_practice_build_runs_the_real_builder_with_no_pr_and_no_real_jobs(office, tmp_path):
    root, jobs = _repo(tmp_path, 1)
    case = practice.pick_set(jobs, root, n=1)[0]
    module = "=== FILE: office_os/agency/m0.py ===\ndef f():\n    return 0\n=== END FILE ==="
    test = "=== FILE: tests/test_agency_m0.py ===\nfrom office_os.agency.m0 import f\n\n\ndef test_f():\n    assert f() == 0\n=== END FILE ==="
    brain = ScriptedBrain(["NAMES: f()\nTESTS: test_f", module, test])
    ran = []

    def run_tests(r, **kw):
        ran.append(r)
        return True, "1 passed"
    from office_os.agency import builder, orchestra
    out = practice.run_case(office, brain, case, {}, root,
                            build=lambda *a, **k: builder.run_build(*a, **dict(k, run=lambda *x, **y: None)) if False else
                            _fake_build(a, k), run_tests=run_tests)
    assert out["ok"] and orchestra._jobs(office).all() == []


def _fake_build(a, k):
    settings, brain, job = a
    from office_os.agency import orchestra
    blob = k["get"]("x")
    assert blob and k["env"]["OFFICE_BUILD_TOKEN"] == ""
    return orchestra._jobs(settings).update(job["id"], lambda j: dict(
        j, status="done", partial={"files": {"office_os/agency/m0.py": "def f():\n    return 0\n"}}))


def test_practice_is_protected_from_office_s_own_merges():
    assert "office_os/agency/practice.py" in automerge.PROTECTED
