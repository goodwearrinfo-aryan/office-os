import pytest

from office_os import auth, mcp_server, tools
from office_os.agency import orchestra

READER = auth.Principal("chatgpt", frozenset({auth.READ}), "http")
SUBMITTER = auth.Principal("codex", frozenset({auth.READ, auth.SUBMIT}), "http")
GOAL = "Add office_os/agency/hello.py with greet(name) -> 'Hello, name' and a test for it."


def test_any_client_can_queue_a_build_and_follow_it(office):
    out = tools.call(office, "crew_queue_job", {"kind": "build", "title": "Hello helper", "goal": GOAL,
                                                 "write": ["office_os/agency/hello.py", "tests/test_hello.py"]},
                     SUBMITTER)
    assert out["queued"] and out["kind"] == "build"
    again = tools.call(office, "crew_queue_job", {"kind": "build", "title": "Hello helper", "goal": GOAL,
                                                   "write": ["office_os/agency/hello.py", "tests/test_hello.py"]},
                       SUBMITTER)
    assert again["queued"] is False                                     # the same job isn't queued twice
    listed = tools.call(office, "crew_jobs", {"kind": "build"}, READER)
    assert listed[0]["id"] == out["id"] and listed[0]["status"] == "queued"
    one = tools.call(office, "crew_job", {"id": out["id"]}, READER)
    assert one["writes"] == ["office_os/agency/hello.py", "tests/test_hello.py"]
    st = tools.call(office, "crew_status", {}, READER)
    assert st["jobs"]["build"]["queued"] == 1 and "Crew" in st["line"]


def test_queueing_needs_the_submit_scope_and_safe_paths(office):
    with pytest.raises(tools.Forbidden):
        tools.call(office, "crew_queue_job", {"kind": "upgrade", "title": "Plan it", "goal": GOAL}, READER)
    with pytest.raises(ValueError):
        tools.call(office, "crew_queue_job", {"kind": "build", "title": "Sneaky", "goal": GOAL,
                                              "write": [".github/workflows/x.yml"]}, SUBMITTER)
    with pytest.raises(ValueError):
        tools.call(office, "crew_queue_job", {"kind": "build", "title": "No files", "goal": GOAL}, SUBMITTER)
    assert not [j for j in orchestra.jobs(office) if j["kind"] == "build"]


def test_the_mcp_server_lists_the_crew_tools_and_hides_queueing_when_read_only(office):
    names = [t["name"] for t in mcp_server.Server(office).handle(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]
    assert {"crew_status", "crew_jobs", "crew_job", "crew_queue_job"} <= set(names)
    ro = [t["name"] for t in mcp_server.Server(office, read_only=True).handle(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]
    assert "crew_status" in ro and "crew_queue_job" not in ro
