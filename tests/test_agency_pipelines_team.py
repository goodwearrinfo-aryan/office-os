import pytest

from office_os import backup, doctor, upgrades
from office_os.agency import checks
from office_os.agency.brain import ScriptedBrain
from office_os.agency.pipelines import EXAMPLES, PipelineError, Runner, http_tool, validate


def test_team_of_agents(office):
    brain = ScriptedBrain(["facts", "risks", "plain words", "combined"])
    run = Runner(office, brain, {}).start(EXAMPLES["research-team"], {"job": "price the new leggings"})
    assert run["status"] == "done" and run["llm_calls"] == 4
    assert run["ctx"]["team"] == {"analyst": "facts", "critic": "risks", "writer": "plain words"}
    assert run["ctx"]["lead"] == "combined" and brain.calls[-1]["tier"] == "hard"
    assert brain.calls[1]["messages"][0]["content"] == "You look for what could go wrong."
    with pytest.raises(PipelineError, match="two agents"):
        validate({"name": "x", "steps": [{"id": "t", "type": "team", "agents": [{"name": "a", "prompt": "p"}]}]}, {})
    tight = dict(EXAMPLES["research-team"], max_llm_calls=2)
    assert Runner(office, ScriptedBrain([]), {}).start(tight, {"job": "x"})["status"] == "failed"


def test_webhook_tool_allow_list(office):
    posted = []
    tool = http_tool({"hooks.zapier.com"}, transport=lambda u, b: posted.append((u, b)) or {"ok": True})
    spec = {"name": "push", "steps": [
        {"id": "ok", "type": "approval", "summary": "Add {input.name} to the sheet"},
        {"id": "post", "type": "tool", "tool": "webhook", "requires": "ok",
         "args": {"url": "{input.url}", "json": {"name": "{input.name}"}}}]}
    with pytest.raises(PipelineError, match="writes"):
        validate({"name": "x", "steps": [spec["steps"][1]]}, {"webhook": tool})
    r = Runner(office, ScriptedBrain([]), {"webhook": tool})
    run = r.start(spec, {"name": "Meena", "url": "https://hooks.zapier.com/hooks/catch/1/abc"})
    checks.decide(office, run["waiting_on"], True, "yes add her", "aryan")
    assert r.resume(run["id"])["status"] == "done" and posted[0][1] == {"name": "Meena"}
    bad = r.start(spec, {"name": "M", "url": "https://evil.example/hook"})
    checks.decide(office, bad["waiting_on"], True, "yes", "aryan")
    out = r.resume(bad["id"])
    assert out["status"] == "failed" and "allowed" in out["error"] and len(posted) == 1


def test_upkeep_built_in(office, tmp_path):
    report = doctor.run(office, check_port=False)
    assert report["checks"]
    assert "current" in upgrades.status(office) or upgrades.status(office) is not None
    office.state.mkdir(parents=True, exist_ok=True)
    (office.state / "tokens.json").write_text("{}")
    assert backup.backup(office, tmp_path / "b")["files"] == ["tokens.json"]
