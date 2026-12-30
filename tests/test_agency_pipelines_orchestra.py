from office_os.agency import checks, orchestra
from office_os.agency.brain import BrainError, ScriptedBrain


class Brainy(ScriptedBrain):
    models = {"fast": "nvidia/nemotron-3.5-lightning-30b-a3b", "hard": "moonshotai/kimi-k3.1-pro"}
    key = "nvapi" + "-" + "Zz9988776655"


def test_models_get_jobs_and_the_log_says_what_they_do(office):
    checks.ask(office, "whatsapp", "whatsapp.send", {}, "Reply to Priya: we open at 10", risk="low")
    made = orchestra.plan(office, [{"agency": "InfyOm Technologies", "new": ["New: voice AI receptionist"]}])
    kinds = [j["kind"] for j in made]
    assert "upgrade" in kinds and "watch" in kinds and "triage" in kinds
    assert orchestra.plan(office) == []  # nothing is planned twice
    assert "waiting for a model" in orchestra.now_line(office)
    answers = ["1. Add calls.py\n2. Test it"] * (len(made) * 3)
    brain = Brainy(answers)
    while orchestra.run_next(office, brain):
        pass
    tiers = {c["purpose"]: c["tier"] for c in brain.calls}
    assert tiers["orchestra:upgrade:step1"] == "hard" and tiers["orchestra:watch"] == "fast"
    log = orchestra.activity(office)
    assert log[0]["status"] == "done"
    assert any(a["model"] == "moonshotai/kimi-k3.1-pro" for a in log)
    assert any(a["model"] == "nvidia/nemotron-3.5-lightning-30b-a3b" for a in log)
    assert any("is working on" in a["note"] for a in log)
    assert all(j["status"] == "done" for j in orchestra.jobs(office))
    assert "idle" in orchestra.now_line(office)


def test_failed_job_is_logged_without_the_key(office):
    orchestra.add(office, "triage", "Sum up checks", {"items": "#1 x"}, ref="t1")
    brain = Brainy([BrainError("NIM answered 401 for " + Brainy.key, 401)])
    job = orchestra.run_next(office, brain)
    assert job["status"] == "failed" and Brainy.key not in job["error"]
    assert Brainy.key not in str(orchestra.activity(office))
    assert orchestra.run_next(office, brain) is None


def test_same_job_is_not_planned_twice(office):
    assert orchestra.add(office, "upgrade", "x", {"piece": "a", "goal": "b"}, ref="r")
    assert orchestra.add(office, "upgrade", "x", {"piece": "a", "goal": "b"}, ref="r") is None


def test_kimi_too_slow_falls_back_to_nemotron(office):
    orchestra.add(office, "upgrade", "Plan voice calls", {"piece": "whatsapp", "goal": "add calls"}, ref="u1")
    brain = Brainy([BrainError("the model took longer than allowed", 408), "1. Use the calling API"])
    job = orchestra.run_next(office, brain)
    assert job["status"] == "done" and job["model"] == Brainy.models["fast"]
    assert [c["tier"] for c in brain.calls] == ["hard", "fast"]  # no quick try unless it was still thinking
    assert any("is writing it instead" in a["note"] for a in orchestra.activity(office))


def test_budget_stop_does_not_fall_back(office):
    from office_os.agency.brain import BudgetExceeded
    orchestra.add(office, "upgrade", "Plan x", {"piece": "a", "goal": "b"}, ref="u2")
    brain = Brainy([BudgetExceeded("cap used")])
    assert orchestra.run_next(office, brain)["status"] == "failed" and len(brain.calls) == 1


def test_plans_nemotron_wrote_go_back_to_kimi(office):
    from office_os.agency import space
    orchestra.add(office, "upgrade", "Plan voice calls", {"piece": "whatsapp", "goal": "add calls"}, ref="u3")
    brain = Brainy([BrainError("the model took longer than allowed", 408), "1. Nemotron's plan"])
    job = orchestra.run_next(office, brain)
    assert job["fell_back"] is True and orchestra.wrote_by_fallback(job)
    assert "hard model didn't finish" in space.job_rows(office)[0][5]
    # the next round of planning sends it back to Kimi, keeping Nemotron's words meanwhile
    again = orchestra.plan(office)
    assert [j["ref"] for j in again if j["ref"] == "u3"] == ["u3"]
    row = space.job_rows(office)
    assert any("Waiting for GLM Flash" in r[5] and "Nemotron's plan" in r[5] for r in row)
    job = orchestra.run_next(office, Brainy(["1. Kimi's plan"]))
    assert job["status"] == "done" and job["model"] == Brainy.models["hard"] and job["output"] == "1. Kimi's plan"
    assert job["fell_back"] is False and not orchestra.requeue_fallbacks(office)


def test_kimi_retries_are_capped_unless_asked(office):
    from office_os.agency import space
    orchestra.add(office, "upgrade", "Plan x", {"piece": "a", "goal": "b"}, ref="u4")
    for _ in range(orchestra.MAX_HARD_TRIES):
        orchestra.requeue_fallbacks(office)
        orchestra.run_next(office, Brainy([BrainError("slow", 408), "1. fast plan"]))
    assert orchestra.requeue_fallbacks(office) == []  # Kimi had its tries
    msg = space.rerun_with_kimi(office, env={"NVIDIA_API_KEY": ""})
    assert msg.startswith("Sent 1 plan(s) back to GLM Flash")
    assert space.rerun_hard(office, env={}).startswith("No plans")


def test_old_jobs_without_the_mark_are_recognised(office):
    j = orchestra.add(office, "upgrade", "Plan y", {"piece": "a", "goal": "b"}, ref="u5")
    orchestra._jobs(office).update(j["id"], lambda x: dict(x, status="done", model=Brainy.models["fast"]))
    assert len(orchestra.requeue_fallbacks(office)) == 1


def test_live_log_shows_how_long_each_call_took(office):
    orchestra.add(office, "upgrade", "Plan z", {"piece": "a", "goal": "b"}, ref="u6")
    orchestra.run_next(office, Brainy([BrainError("NIM sent nothing for 90 s", 408), "1. plan"]))
    notes = [a["note"] for a in orchestra.activity(office)]
    assert any("stopped after 0 s (NIM sent nothing for 90 s)" in n for n in notes)
    assert any("finished in 0 s: 1. plan" in n for n in notes)


def test_kimi_out_of_time_gets_a_quick_try_before_nemotron(office):
    orchestra.add(office, "upgrade", "Plan q", {"piece": "a", "goal": "b"}, ref="u7")
    brain = Brainy([BrainError("the model was still thinking when the limit passed", 408), "1. Kimi quick plan"])
    job = orchestra.run_next(office, brain)
    assert job["model"] == Brainy.models["hard"] and job["output"] == "1. Kimi quick plan"
    assert job["fell_back"] is False and [c["thinking"] for c in brain.calls] == [None, False]
    assert any("quick plan without thinking" in a["note"] for a in orchestra.activity(office))
    # a failure that isn't running out of time goes straight to Nemotron
    orchestra.add(office, "upgrade", "Plan r", {"piece": "a", "goal": "b"}, ref="u8")
    brain = Brainy([BrainError("NIM answered 500", 500), "1. fast"])
    assert orchestra.run_next(office, brain)["model"] == Brainy.models["fast"] and len(brain.calls) == 2


def test_hard_plans_are_written_one_step_per_call(office):
    orchestra.add(office, "upgrade", "Plan s", {"piece": "a", "goal": "b"}, ref="u9")
    brain = Brainy(["1. Add gstr3b.py", "Step 2: test the totals", BrainError("NIM answered 504", 504)])
    job = orchestra.run_next(office, brain)
    assert job["status"] == "done" and job["output"] == "1. Add gstr3b.py\n2. test the totals"
    assert [c["purpose"] for c in brain.calls] == ["orchestra:upgrade:step1", "orchestra:upgrade:step2",
                                                   "orchestra:upgrade:step3"]
    assert "Steps so far:\n1. Add gstr3b.py" in brain.calls[1]["messages"][0]["content"]
    notes = [a["note"] for a in orchestra.activity(office)]
    assert any("wrote step 2 in" in n for n in notes) and any("keeping 2 step(s)" in n for n in notes)


def test_dashboard_says_which_models_nim_serves(office):
    from office_os.agency import space
    env = {"NVIDIA_API_KEY": "nvapi" + "-" + "Zz9988776655"}
    msg = space.nim_models(office, env=env, lister=lambda: ["z-ai/glm-5.3-flash", "deepseek-ai/deepseek-v4-flash",
                                                             "nvidia/nemotron-3.5-lightning-30b-a3b"])
    assert msg.startswith("NIM serves 3 models") and "GLM Flash (z-ai/glm-5.3-flash), then" in msg
    assert "deepseek-ai/deepseek-v4-flash" in msg
    assert space.nim_models(office, env={}).startswith("No NVIDIA_API_KEY")
