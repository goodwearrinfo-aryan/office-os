import pytest

from office_os.agency import checks
from office_os.agency.brain import ScriptedBrain
from office_os.agency.pipelines import EXAMPLES, PipelineError, Runner, Tool, condition, render, validate

LEAD = {"lead": {"name": "Meena", "phone": "919800000000", "note": "wants 200 sports bras"}}


def tools(log):
    return {"send_message": Tool(lambda a, c: log.append(("send", a)) or {"ok": True}, writes=True),
            "crm_note": Tool(lambda a, c: log.append(("note", a)) or {"ok": True})}


def test_lead_pipeline_runs(office):
    log = []
    r = Runner(office, ScriptedBrain([{"value": 8, "why": "bulk"}, {"text": "Hi Meena!"}]), tools(log))
    run = r.start(EXAMPLES["lead-followup"], LEAD)
    assert run["status"] == "waiting" and log == []
    c = checks.get(office, run["waiting_on"])
    assert c["summary"] == "Send to Meena: Hi Meena!"
    checks.decide(office, c["id"], True, "yes send", "aryan")
    run = r.resume(run["id"])
    assert run["status"] == "done"
    assert log == [("send", {"to": "919800000000", "text": "Hi Meena!"}),
                   ("note", {"lead": "Meena", "note": "followed up, score 8"})]


def test_cold_lead_skips_message(office):
    log = []
    r = Runner(office, ScriptedBrain([{"value": 2, "why": "student"}]), tools(log))
    run = r.start(EXAMPLES["lead-followup"], LEAD)
    assert run["status"] == "done" and log == [("note", {"lead": "Meena", "note": "cold lead, score 2: student"})]


def test_pipeline_pauses_and_resumes(office):
    log = []
    r = Runner(office, ScriptedBrain([{"value": 9, "why": "x"}, {"text": "Hello"}]), tools(log))
    run = r.start(EXAMPLES["lead-followup"], LEAD)
    assert r.resume(run["id"])["status"] == "waiting"  # still pending
    fresh = Runner(office, ScriptedBrain([]), tools(log))  # a restart: new runner, same store
    checks.decide(office, run["waiting_on"], False, "no, not now", "aryan")
    assert fresh.resume(run["id"])["status"] == "declined" and log == []


def test_write_tool_needs_approval(office):
    bad = {"name": "x", "steps": [{"id": "s", "type": "tool", "tool": "send_message", "args": {}}]}
    with pytest.raises(PipelineError, match="writes"):
        validate(bad, tools([]))


def test_pipeline_budget(office):
    spec = {"name": "loop", "max_llm_calls": 2, "steps": [
        {"id": "a", "type": "llm", "prompt": "hi"},
        {"id": "b", "type": "llm", "prompt": "again"},
        {"id": "c", "type": "llm", "prompt": "third"}]}
    run = Runner(office, ScriptedBrain(["1", "2", "3"]), {}).start(spec, {})
    assert run["status"] == "failed" and "2 brain calls" in run["error"]


def test_branch_loop_is_stopped(office):
    spec = {"name": "loop", "steps": [{"id": "a", "type": "branch", "if": "input.x == 1", "then": "a"}]}
    run = Runner(office, ScriptedBrain([]), {}).start(spec, {"x": 1})
    assert run["status"] == "failed" and "loop" in run["error"]


def test_render_and_condition_never_eval():
    ctx = {"input": {"n": 3, "tags": ["a"]}}
    assert render("{input.n} items", ctx) == "3 items" and render("{input.n}", ctx) == 3
    assert condition("input.n >= 3", ctx) and not condition('input.n in [1, 2]', ctx)
    with pytest.raises(PipelineError):
        condition("__import__('os').system('x')", ctx)


def test_tool_retries(office):
    calls = {"n": 0}

    def flaky(a, c):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("timeout")
        return "ok"
    spec = {"name": "r", "steps": [{"id": "t", "type": "tool", "tool": "flaky", "retries": 2}]}
    run = Runner(office, ScriptedBrain([]), {"flaky": Tool(flaky)}).start(spec, {})
    assert run["status"] == "done" and run["ctx"]["t"] == "ok"
