"""The full MCP server: scopes, sign-in tokens, approvals through Duet, resources,
prompts, logging, completion, the audit log and MCP over HTTP."""
import dataclasses
import io
import json
import os
import sqlite3
import stat
import sys
import textwrap

import pytest

from office_os import api, approvals, audit, auth, mcp_server, resources, tools
from office_os.__main__ import main

from test_api import call, live  # noqa: F401  (fixture)

FAKE_DUET = textwrap.dedent('''
    """Stand-in for brain/duet.py: approve|decline ID NOTE, same table, same rules."""
    import os, sqlite3, sys, time
    cmd, n, note = sys.argv[1], int(sys.argv[2]), " ".join(sys.argv[3:])
    db = os.path.join(os.path.dirname(os.path.abspath(__file__)), "brain.db")
    conn = sqlite3.connect(db)
    status = "APPROVED" if cmd == "approve" else "DECLINED"
    cur = conn.execute("UPDATE approvals SET status=?, decided_at=?, note=? "
                       "WHERE id=? AND status='PENDING'", (status, time.time(), note, n))
    conn.commit()
    if not cur.rowcount:
        print(f"approval {n} is not pending", file=sys.stderr)
        sys.exit(1)
    print(f"#{n} {status.lower()}")
''')


@pytest.fixture
def duet_office(office):
    (office.office_tree / "brain" / "duet.py").write_text(FAKE_DUET)
    return dataclasses.replace(office, duet_python=sys.executable)


def rpc(server, method, params=None, mid=1):
    msg = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    return server.handle(msg)


def principal(*scopes):
    return auth.Principal("tester", auth.parse_scopes(scopes), "http")


def status_of(settings, n):
    conn = sqlite3.connect(settings.brain_db)
    try:
        return conn.execute("SELECT status, note FROM approvals WHERE id=?", (n,)).fetchone()
    finally:
        conn.close()


# --- scopes and tokens -----------------------------------------------------------

def test_parse_scopes():
    assert auth.parse_scopes("submit") == {"read", "submit"}
    assert auth.parse_scopes(" Read ") == {"read"}
    with pytest.raises(auth.AuthError):
        auth.parse_scopes("read,root")
    with pytest.raises(auth.AuthError):
        auth.parse_scopes("")


def test_tokens_are_hashed_and_private(office):
    token = auth.add_token(office, "phone", "read,approve")
    assert token.startswith("oos_") and len(token) > 40
    raw = office.tokens_file.read_text()
    assert token not in raw and "sha256" in raw
    assert stat.S_IMODE(office.tokens_file.stat().st_mode) == 0o600
    who = auth.verify(office, token)
    assert who.name == "phone" and who.scopes == {"read", "approve"}
    assert auth.verify(office, token + "x") is None
    assert auth.verify(office, None) is None
    with pytest.raises(auth.AuthError):
        auth.add_token(office, "phone", "read")
    with pytest.raises(auth.AuthError):
        auth.add_token(office, "../evil", "read")
    assert [t["name"] for t in auth.list_tokens(office)] == ["phone"]
    assert auth.revoke_token(office, "phone") and auth.verify(office, token) is None
    assert not auth.revoke_token(office, "phone")


def test_legacy_token_never_approves(office):
    s = dataclasses.replace(office, token="L" * 40)
    who = auth.verify(s, "L" * 40)
    assert who.name == "owner-token" and not who.can(auth.APPROVE) and who.can(auth.SUBMIT)


def test_rate_limiter():
    rl = auth.RateLimiter(limit=2, window=60)
    assert rl.allow("a", 0) and rl.allow("a", 1) and not rl.allow("a", 2)
    assert rl.allow("b", 2) and rl.allow("a", 61)


def test_scope_decides_tools(office):
    read = mcp_server.Server(office, principal("read"))
    names = {t["name"] for t in rpc(read, "tools/list")["result"]["tools"]}
    assert "office_health" in names and "submit_mini_task" not in names
    assert "approve_request" not in names
    r = rpc(read, "tools/call", {"name": "approve_request", "arguments": {"id": 1, "owner_said": "yes"}})
    assert r["error"]["code"] == mcp_server.INVALID_PARAMS and "approve" in r["error"]["message"]
    full = mcp_server.Server(office, principal("read", "submit", "approve"))
    names = {t["name"] for t in rpc(full, "tools/list")["result"]["tools"]}
    assert {"approve_request", "decline_request", "submit_brain_task"} <= names
    # stdio default: read and submit, no approve
    names = {t["name"] for t in rpc(mcp_server.Server(office), "tools/list")["result"]["tools"]}
    assert "submit_mini_task" in names and "approve_request" not in names


def test_tool_annotations(office):
    s = mcp_server.Server(office, principal("read", "submit", "approve"))
    rpc(s, "initialize", {"protocolVersion": "2025-06-18"})
    listed = {t["name"]: t for t in rpc(s, "tools/list")["result"]["tools"]}
    assert listed["office_health"]["annotations"]["readOnlyHint"] is True
    assert listed["approve_request"]["annotations"]["readOnlyHint"] is False
    assert listed["approve_request"]["annotations"]["idempotentHint"] is False
    old = mcp_server.Server(office)
    rpc(old, "initialize", {"protocolVersion": "2024-11-05"})
    assert "annotations" not in rpc(old, "tools/list")["result"]["tools"][0]


def test_structured_content(office):
    s = mcp_server.Server(office)
    rpc(s, "initialize", {"protocolVersion": "2025-06-18"})
    r = rpc(s, "tools/call", {"name": "office_health", "arguments": {}})["result"]
    assert r["structuredContent"]["service"] == "office-os"
    assert json.loads(r["content"][0]["text"]) == r["structuredContent"]


# --- approvals -----------------------------------------------------------------

def test_approve_through_duet(duet_office):
    s = mcp_server.Server(duet_office, principal("approve"))
    r = rpc(s, "tools/call", {"name": "approve_request",
                              "arguments": {"id": 1, "owner_said": "yes, approve the paper order"}})
    assert r["result"]["isError"] is False, r
    out = r["result"]["structuredContent"] if "structuredContent" in r["result"] else \
        json.loads(r["result"]["content"][0]["text"])
    assert out["status"] == "APPROVED"
    st, note = status_of(duet_office, 1)
    assert st == "APPROVED" and "owner said: yes, approve the paper order" in note
    assert "tester" in note
    again = rpc(s, "tools/call", {"name": "decline_request",
                                  "arguments": {"id": 1, "owner_said": "no"}})
    assert again["result"]["isError"] is True and "already approved" in again["result"]["content"][0]["text"]
    logged = audit.recent(duet_office, 10, "approve_request")
    assert logged[0]["ok"] is True and logged[0]["who"] == "tester"


def test_approve_needs_owner_words_and_valid_id(duet_office):
    p = principal("approve")
    with pytest.raises(Exception, match="owner_said"):
        tools.call(duet_office, "approve_request", {"id": 1, "owner_said": " "}, p)
    with pytest.raises(Exception, match="missing"):
        tools.call(duet_office, "approve_request", {"id": 1}, p)
    for bad in (True, -1, "1; rm", 1.5):
        with pytest.raises(Exception):
            tools.call(duet_office, "approve_request", {"id": bad, "owner_said": "yes"}, p)
    with pytest.raises(Exception, match="no approval"):
        tools.call(duet_office, "decline_request", {"id": 99, "owner_said": "no"}, p)
    assert status_of(duet_office, 1)[0] == "PENDING"


def test_approve_without_scope_is_refused_and_logged(duet_office):
    with pytest.raises(tools.Forbidden):
        tools.call(duet_office, "approve_request", {"id": 1, "owner_said": "yes"},
                   principal("submit"))
    assert status_of(duet_office, 1)[0] == "PENDING"
    assert audit.recent(duet_office, 5)[0]["ok"] is False


def test_missing_duet_cli(office):
    with pytest.raises(Exception, match="Duet CLI not found"):
        approvals.decide(office, 1, True, "yes")


def test_read_approvals_and_rules(office):
    conn = sqlite3.connect(office.brain_db)
    conn.execute("INSERT INTO owner_prefs VALUES('trading','paper only',0)")
    conn.commit(); conn.close()
    v = tools.call(office, "office_approvals", {})
    assert [a["id"] for a in v["pending"]] == [1] and [a["id"] for a in v["recent"]] == [2]
    assert tools.call(office, "office_approval", {"id": 2})["status"] == "DECLINED"
    assert tools.call(office, "office_rules", {}) == {"trading": "paper only"}


# --- resources, prompts, logging, completion ---------------------------------------

def test_resources(office):
    s = mcp_server.Server(office)
    listed = {r["uri"] for r in rpc(s, "resources/list")["result"]["resources"]}
    assert {"office://health", "office://brief/latest", "office://digest"} <= listed
    templates = rpc(s, "resources/templates/list")["result"]["resourceTemplates"]
    assert any(t["uriTemplate"] == "office://tasks/{task_id}" for t in templates)
    brief = rpc(s, "resources/read", {"uri": "office://brief/latest"})["result"]["contents"][0]
    assert brief["mimeType"] == "text/markdown" and "All quiet" in brief["text"]
    task = rpc(s, "resources/read", {"uri": "office://tasks/t-done"})["result"]["contents"][0]
    assert json.loads(task["text"])["title"] == "Write report"
    appr = rpc(s, "resources/read", {"uri": "office://approvals/1"})["result"]["contents"][0]
    assert json.loads(appr["text"])["kind"] == "order"
    for bad in ("office://tasks/nope", "office://nope", "file:///etc/passwd",
                "office://tasks/../../etc"):
        assert rpc(s, "resources/read", {"uri": bad})["error"]["code"] == mcp_server.RESOURCE_NOT_FOUND


def test_prompts(office):
    s = mcp_server.Server(office)
    names = [p["name"] for p in rpc(s, "prompts/list")["result"]["prompts"]]
    assert names == ["morning_review", "triage_failures", "decide_approval", "weekly_report"]
    msgs = rpc(s, "prompts/get", {"name": "morning_review"})["result"]["messages"]
    assert msgs[0]["content"]["type"] == "resource" and "Don't approve" in msgs[-1]["content"]["text"]
    d = rpc(s, "prompts/get", {"name": "decide_approval", "arguments": {"id": "1"}})["result"]
    assert "owner_said" in d["messages"][-1]["content"]["text"]
    assert rpc(s, "prompts/get", {"name": "decide_approval"})["error"]["code"] == mcp_server.INVALID_PARAMS
    tri = rpc(s, "prompts/get", {"name": "triage_failures", "arguments": {"hours": "24"}})["result"]
    text = tri["messages"][0]["content"]["text"]
    assert "t-failed" in text and "t-failed-old" not in text
    assert rpc(s, "prompts/get", {"name": "nope"})["error"]["code"] == mcp_server.INVALID_PARAMS


def test_logging_and_completion(office):
    sent = []
    s = mcp_server.Server(office, principal("submit"), notify=sent.append)
    assert rpc(s, "logging/setLevel", {"level": "loud"})["error"]["code"] == mcp_server.INVALID_PARAMS
    rpc(s, "logging/setLevel", {"level": "notice"})
    rpc(s, "tools/call", {"name": "office_health", "arguments": {}})
    assert sent == []  # reads log at debug
    rpc(s, "tools/call", {"name": "submit_mini_task", "arguments": {"prompt": "hello"}})
    assert sent[-1]["method"] == "notifications/message"
    assert sent[-1]["params"]["data"]["tool"] == "submit_mini_task"
    c = rpc(s, "completion/complete", {"ref": {"type": "ref/prompt", "name": "decide_approval"},
                                       "argument": {"name": "id", "value": ""}})
    assert c["result"]["completion"]["values"] == ["1"]
    c = rpc(s, "completion/complete", {"ref": {"type": "ref/resource",
                                               "uri": "office://tasks/{task_id}"},
                                       "argument": {"name": "task_id", "value": "t-fa"}})
    assert set(c["result"]["completion"]["values"]) == {"t-failed", "t-failed-old"}


def test_stdio_scopes_and_notifications(office):
    out = io.StringIO()
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 2, "method": "logging/setLevel", "params": {"level": "debug"}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "office_rules", "arguments": {}}}]
    mcp_server.serve(office, stdin=io.StringIO("\n".join(json.dumps(m) for m in msgs) + "\n"),
                     stdout=out, scopes=frozenset({"read"}))
    lines = [json.loads(x) for x in out.getvalue().splitlines()]
    tools_listed = {t["name"] for t in lines[0]["result"]["tools"]}
    assert "submit_mini_task" not in tools_listed
    assert any(m.get("method") == "notifications/message" for m in lines)


def test_audit_trims_and_hides(office):
    audit.record(office, "x", "http", "t", {"token": "secret", "text": "a" * 500}, True, now=1)
    e = audit.recent(office, 1)[0]
    assert e["args"]["token"] == "[hidden]" and len(e["args"]["text"]) < 210
    assert stat.S_IMODE(office.audit_log.stat().st_mode) == 0o600


# --- MCP over HTTP -----------------------------------------------------------------

def _mcp(base, body, token, sid=None, extra=None):
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json, text/event-stream"}
    if sid:
        headers["Mcp-Session-Id"] = sid
    headers.update(extra or {})
    return call(base + "/mcp", "POST", body, headers)


def test_http_mcp_session(duet_office, live):  # noqa: F811
    token = auth.add_token(duet_office, "phone", "read,approve")
    base = live(duet_office)
    assert call(base + "/healthz")[0] == 200
    assert call(base + "/mcp", "POST", {"jsonrpc": "2.0", "id": 1, "method": "ping"})[0] == 401
    assert _mcp(base, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, "wrong" * 10)[0] == 401
    assert _mcp(base, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, token)[0] == 400  # no session

    st, body, headers = _mcp(base, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                    "params": {"protocolVersion": "2025-06-18"}}, token)
    assert st == 200 and json.loads(body)["result"]["serverInfo"]["name"] == "office-os"
    sid = headers["Mcp-Session-Id"]
    st, body, _ = _mcp(base, {"jsonrpc": "2.0", "method": "notifications/initialized"}, token, sid)
    assert st == 202 and body == b""
    st, body, _ = _mcp(base, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, token, sid)
    names = {t["name"] for t in json.loads(body)["result"]["tools"]}
    assert "approve_request" in names and "submit_mini_task" not in names
    st, body, _ = _mcp(base, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
        "name": "decline_request", "arguments": {"id": 1, "owner_said": "no, decline it"}}},
        token, sid)
    assert json.loads(body)["result"]["isError"] is False
    assert status_of(duet_office, 1)[0] == "DECLINED"
    assert audit.recent(duet_office, 5, "decline_request")[0]["via"] == "http"

    # a session belongs to its token
    other = auth.add_token(duet_office, "laptop", "read")
    assert _mcp(base, {"jsonrpc": "2.0", "id": 4, "method": "ping"}, other, sid)[0] == 404
    # bad protocol header, foreign origin, GET
    assert _mcp(base, {"jsonrpc": "2.0", "id": 5, "method": "ping"}, token, sid,
                {"MCP-Protocol-Version": "1999-01-01"})[0] == 400
    assert _mcp(base, {"jsonrpc": "2.0", "id": 6, "method": "ping"}, token, sid,
                {"Origin": "https://evil.example"})[0] == 403
    assert _mcp(base, {"jsonrpc": "2.0", "id": 7, "method": "ping"}, token, sid,
                {"Origin": "http://localhost:3000"})[0] == 200
    assert call(base + "/mcp")[0] == 405
    # revoking the token ends its access at once
    auth.revoke_token(duet_office, "phone")
    assert _mcp(base, {"jsonrpc": "2.0", "id": 8, "method": "ping"}, token, sid)[0] == 401
    # ending a session
    t2 = auth.add_token(duet_office, "t2", "read")
    _, _, h = _mcp(base, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, t2)
    sid2 = h["Mcp-Session-Id"]
    assert call(base + "/mcp", "DELETE", None, {"Authorization": "Bearer " + t2,
                                                "Mcp-Session-Id": sid2})[0] == 204
    assert _mcp(base, {"jsonrpc": "2.0", "id": 2, "method": "ping"}, t2, sid2)[0] == 404


def test_http_write_scopes(office, live):  # noqa: F811
    reader = auth.add_token(office, "reader", "read")
    writer = auth.add_token(office, "writer", "submit")
    base = live(office)
    h = lambda t: {"Authorization": "Bearer " + t}  # noqa: E731
    assert call(base + "/api/mini/tasks", "POST", {"prompt": "hi"}, h(reader))[0] == 403
    assert call(base + "/api/mini/tasks", "POST", {"prompt": "hi"}, h(writer))[0] == 201
    assert call(base + "/api/mini/tasks", "POST", {"prompt": "hi"},
                {**h(writer), "Origin": "https://evil.example"})[0] == 403


def test_non_loopback_needs_some_token(office):
    with pytest.raises(api.ConfigError):
        api.check_settings(dataclasses.replace(office, host="0.0.0.0"))
    auth.add_token(office, "x", "read")
    api.check_settings(dataclasses.replace(office, host="0.0.0.0"))


# --- CLI ---------------------------------------------------------------------------

def test_cli_tokens_and_config(office, capsys, monkeypatch):
    monkeypatch.setenv("HOME", str(office.office_tree.parent))
    assert main(["token", "add", "desk", "--scopes", "read,submit"]) == 0
    token = capsys.readouterr().out.strip()
    assert auth.verify(office, token).name == "desk"
    assert main(["token", "list"]) == 0 and "desk" in capsys.readouterr().out
    assert main(["token", "add", "bad", "--scopes", "root"]) == 2
    capsys.readouterr()
    assert main(["token", "revoke", "desk"]) == 0
    assert main(["approvals"]) == 0 and "#1" in capsys.readouterr().out
    assert main(["mcp-config"]) == 0
    cfg = capsys.readouterr().out
    assert "claude mcp add office-os" in cfg and '"mcpServers"' in cfg
    assert main(["mcp-config", "--http"]) == 0 and "/mcp" in capsys.readouterr().out
    assert main(["audit"]) == 0


def test_docs_list_every_tool_and_resource():
    from pathlib import Path
    doc = (Path(__file__).resolve().parents[1] / "docs" / "MCP.md").read_text()
    for t in tools.TOOLS:
        assert f"`{t.name}`" in doc, t.name
    for r in resources.RESOURCES:
        assert f"`{r.uri}`" in doc, r.uri
    for p in resources.PROMPTS:
        assert f"`{p.name}`" in doc, p.name
