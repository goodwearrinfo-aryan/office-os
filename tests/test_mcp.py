import io
import json
import os
import subprocess
import sys
from pathlib import Path

from office_os import mcp_server

ROOT = Path(__file__).resolve().parents[1]


def rpc(server, method, params=None, mid=1):
    msg = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    return server.handle(msg)


def test_initialize_and_list(office):
    s = mcp_server.Server(office)
    init = rpc(s, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                 "clientInfo": {"name": "t", "version": "0"}})
    assert init["result"]["protocolVersion"] == "2025-03-26"
    caps = init["result"]["capabilities"]
    assert set(caps) == {"tools", "resources", "prompts", "logging", "completions"}
    assert rpc(s, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] \
        == mcp_server.SUPPORTED_VERSIONS[0]
    assert s.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    names = [t["name"] for t in rpc(s, "tools/list")["result"]["tools"]]
    assert "office_health" in names and "submit_mini_task" in names


def test_read_only_hides_writes(office):
    s = mcp_server.Server(office, read_only=True)
    names = [t["name"] for t in rpc(s, "tools/list")["result"]["tools"]]
    assert "submit_mini_task" not in names and "submit_brain_task" not in names
    r = rpc(s, "tools/call", {"name": "submit_mini_task", "arguments": {"prompt": "x"}})
    assert r["error"]["code"] == mcp_server.INVALID_PARAMS
    assert not office.mini_inbox.exists()


def test_tool_calls(office):
    s = mcp_server.Server(office)
    r = rpc(s, "tools/call", {"name": "office_tasks", "arguments": {"status": "FAILED"}})
    assert r["result"]["isError"] is False
    assert {t["task_id"] for t in json.loads(r["result"]["content"][0]["text"])} == \
        {"t-failed", "t-failed-old"}
    bad = rpc(s, "tools/call", {"name": "submit_mini_task", "arguments": {"prompt": ""}})
    assert bad["result"]["isError"] is True
    extra = rpc(s, "tools/call", {"name": "office_brief", "arguments": {"rm": "-rf"}})
    assert extra["result"]["isError"] is True
    unknown = rpc(s, "tools/call", {"name": "approve", "arguments": {}})
    assert unknown["error"]["code"] == mcp_server.INVALID_PARAMS


def test_protocol_errors(office):
    s = mcp_server.Server(office)
    assert rpc(s, "sampling/createMessage")["error"]["code"] == mcp_server.METHOD_NOT_FOUND
    assert s.handle({"id": 1})["error"]["code"] == mcp_server.INVALID_REQUEST
    out = io.StringIO()
    mcp_server.serve(office, stdin=io.StringIO("not json\n\n" + json.dumps(
        {"jsonrpc": "2.0", "id": 7, "method": "ping"}) + "\n"), stdout=out)
    lines = [json.loads(x) for x in out.getvalue().splitlines()]
    assert lines[0]["error"]["code"] == mcp_server.PARSE_ERROR
    assert lines[1] == {"jsonrpc": "2.0", "id": 7, "result": {}}


def test_stdio_end_to_end(office, tmp_path):
    """Run the real process the way an MCP client does."""
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "office_health", "arguments": {}}},
    ]
    env = dict(os.environ, HOME=str(office.office_tree.parent), PYTHONPATH=str(ROOT))
    proc = subprocess.run([sys.executable, "-m", "office_os", "mcp", "--read-only"],
                          input="".join(json.dumps(m) + "\n" for m in msgs),
                          capture_output=True, text=True, env=env, timeout=30, cwd=tmp_path)
    out = [json.loads(x) for x in proc.stdout.splitlines()]
    assert [o["id"] for o in out] == [1, 2]
    health = json.loads(out[1]["result"]["content"][0]["text"])
    assert health["duet"]["pending_approvals"] == 1
