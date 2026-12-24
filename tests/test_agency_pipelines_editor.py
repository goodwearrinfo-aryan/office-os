import json
import shutil
import subprocess
from pathlib import Path

import pytest

from office_os.agency import checks
from office_os.agency.brain import ScriptedBrain
from office_os.agency.pipelines import EXAMPLES, Runner, Tool, validate

EDITOR = Path(__file__).resolve().parents[1] / "office_os" / "agency" / "editor"
HARNESS = """
const E = require(process.argv[1]);
const input = JSON.parse(process.argv[2]);
const out = input.pipeline ? E.toPipeline(E.fromPipeline(input.pipeline)) : E.toPipeline(input.graph);
process.stdout.write(JSON.stringify(out));
"""


def node(payload):
    if not shutil.which("node"):
        pytest.skip("node isn't installed")
    p = subprocess.run(["node", "-e", HARNESS, str(EDITOR / "editor.js"), json.dumps(payload)],
                       capture_output=True, text=True)
    if p.returncode:
        errors = [ln for ln in p.stderr.splitlines() if ln.startswith("Error")]
        raise AssertionError(errors[0] if errors else p.stderr.strip())
    return json.loads(p.stdout)


def tools(log):
    return {"send_message": Tool(lambda a, c: log.append(("send", a)), writes=True),
            "crm_note": Tool(lambda a, c: log.append(("note", a)))}


def test_visual_editor_round_trip(office):
    back = node({"pipeline": EXAMPLES["lead-followup"]})
    validate(back, tools([]))
    log = []
    r = Runner(office, ScriptedBrain([{"value": 8, "why": "bulk"}, {"text": "Hi!"}]), tools(log))
    run = r.start(back, {"lead": {"name": "Meena", "phone": "91"}})
    checks.decide(office, run["waiting_on"], True, "yes", "aryan")
    assert r.resume(run["id"])["status"] == "done"
    assert [k for k, _ in log] == ["send", "note"]  # same path as the original pipeline


def test_editor_builds_from_drawn_graph():
    graph = {"name": "drawn", "nodes": [
        {"id": "ask", "type": "approval", "x": 0, "y": 0, "props": {"summary": "Go?"}},
        {"id": "think", "type": "llm", "x": 0, "y": 100, "props": {"prompt": "hi"}},
        {"id": "loop", "type": "llm", "x": 200, "y": 200, "props": {"prompt": "x"}}],
        "edges": [{"from": "ask", "to": "think"}, {"from": "think", "to": "loop"}]}
    out = node({"graph": graph})
    assert [s["id"] for s in out["steps"]] == ["ask", "think", "loop"]
    validate(out, {})
    graph["edges"].append({"from": "loop", "to": "think"})
    with pytest.raises(AssertionError, match="start|loop"):
        node({"graph": graph})


def test_editor_page_is_packaged():
    html = (EDITOR / "index.html").read_text()
    assert 'src="editor.js"' in html and "Export JSON" in html
