"""Several customers on one Office OS, each with its own office, people and audit log."""
import dataclasses
import json
import sqlite3
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import make_brain_db  # noqa: E402

from office_os import __main__ as cli  # noqa: E402
from office_os import api, audit, auth, config, identity, tenants  # noqa: E402

SECRET = "s" * 40


def make_tree(root: Path, marker: str) -> Path:
    tree = root / "office"
    (tree / "brain" / "inbox").mkdir(parents=True)
    (tree / "reports").mkdir()
    make_brain_db(tree / "brain" / "brain.db")
    with sqlite3.connect(tree / "brain" / "brain.db") as c:
        c.execute("INSERT INTO tasks(task_id,title,body,category,status,created_at,updated_at)"
                  " VALUES(?,?,?,?,?,?,?)", (f"t-{marker}", f"only {marker}", "x", "general",
                                              "QUEUED", 1.0, 1.0))
    return tree


@pytest.fixture
def base(office, tmp_path):
    tenants.add(office, "acme", str(make_tree(tmp_path / "acme", "acme")), "Acme Ltd")
    tenants.add(office, "globex", str(make_tree(tmp_path / "globex", "globex")))
    return office


def test_registry_and_ids(base, tmp_path):
    assert [t["id"] for t in tenants.list_all(base)] == ["acme", "globex"]
    assert oct(tenants.registry_file(base).stat().st_mode & 0o777) == "0o600"
    for bad in ("", "Acme", "../x", "a" * 41, "a b", "-x"):
        with pytest.raises(tenants.TenantError):
            tenants.add(base, bad, str(tmp_path))
    with pytest.raises(tenants.TenantError):
        tenants.add(base, "acme", str(tmp_path))
    assert tenants.settings_for(base, "nope") is None
    assert tenants.settings_for(base, "../acme") is None
    assert tenants.remove(base, "globex") and not tenants.remove(base, "globex")
    assert tenants.state_dir(base, "globex").exists()   # kept for the record


def test_tenant_settings_are_apart(base):
    a = tenants.settings_for(base, "acme")
    g = tenants.settings_for(base, "globex")
    assert a.tenant == "acme" and a.token is None
    assert a.brain_db != g.brain_db and a.state != g.state != base.state
    assert a.tokens_file.parent == tenants.state_dir(base, "acme")
    # a token or role made for one tenant does not exist in the other
    tok = auth.add_token(a, "ci", ["read"])
    identity.set_role(a, "user", "boss@acme.example", "admin")
    assert auth.verify(a, tok).name == "ci"
    assert auth.verify(g, tok) is None
    assert auth.verify(base, tok) is None
    assert identity.role_for(g, "boss@acme.example", []) is None


def test_split_path():
    assert tenants.split_path("/t/acme/api/tasks") == ("acme", "/api/tasks")
    assert tenants.split_path("/t/acme") == ("acme", "/")
    assert tenants.split_path("/api/tasks") == (None, "/api/tasks")


@pytest.fixture
def live():
    servers = []

    def start(settings):
        srv = api.make_server(dataclasses.replace(settings, port=0))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return f"http://127.0.0.1:{srv.server_port}"
    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


def call(url, method="GET", body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_http_each_tenant_sees_only_its_office(base, live):
    a = tenants.settings_for(base, "acme")
    g = tenants.settings_for(base, "globex")
    ta = auth.add_token(a, "acme-ops", ["read", "submit"])
    tg = auth.add_token(g, "globex-ops", ["read"])
    url = live(base)

    # reads under a tenant always need that tenant's sign-in, even on loopback
    assert call(url + "/t/acme/api/tasks")[0] == 401
    status, body = call(url + "/t/acme/api/tasks?status=QUEUED", headers=bearer(ta))
    titles = json.dumps(json.loads(body))
    assert status == 200 and "only acme" in titles and "only globex" not in titles
    # acme's token means nothing to globex
    assert call(url + "/t/globex/api/tasks", headers=bearer(ta))[0] == 401
    assert call(url + "/t/globex/api/tasks", headers=bearer(tg))[0] == 200
    # unknown tenants look the same as hidden ones
    assert call(url + "/t/nobody/api/tasks", headers=bearer(ta))[0] == 404
    assert call(url + "/t/ACME/api/tasks", headers=bearer(ta))[0] == 404
    # the dashboard is served under the prefix
    status, html = call(url + "/t/acme/")
    assert status == 200 and b"const BASE" in html

    # a write lands in acme's inbox only, and in acme's audit log only
    status, _ = call(url + "/t/acme/api/brain/tasks", "POST", {"title": "Quarterly audit"},
                     headers=bearer(ta))
    assert status in (200, 201)
    assert list(Path(a.brain_inbox).iterdir())
    assert not list(Path(g.brain_inbox).iterdir())
    assert any(e["who"] == "acme-ops" for e in audit.entries(a))
    assert not any(e["who"] == "acme-ops" for e in audit.entries(g))
    assert not any(e["who"] == "acme-ops" for e in audit.entries(base))


def test_http_sso_roles_are_per_tenant(base, live, office):
    s = config.load({"HOME": str(office.office_tree.parent), "OFFICE_OS_SSO": "proxy",
                     "OFFICE_OS_SSO_SECRET": SECRET})
    identity.set_role(tenants.settings_for(s, "acme"), "group", "acme-staff", "viewer")
    url = live(s)
    who = {"X-Office-OS-Proxy-Secret": SECRET, "X-Forwarded-Email": "pat@acme.example",
           "X-Forwarded-Groups": "acme-staff"}
    assert call(url + "/t/acme/api/tasks", headers=who)[0] == 200
    # no role at globex: refused there (and the refusal is in globex's log)
    assert call(url + "/t/globex/api/tasks", headers=who)[0] == 401
    g = tenants.settings_for(s, "globex")
    assert any(e["tool"] == "sign_in" and not e["ok"] for e in audit.entries(g))


def test_mcp_session_stays_in_its_tenant(base, live):
    a = tenants.settings_for(base, "acme")
    tok = auth.add_token(a, "agent", ["read"])
    auth.add_token(base, "agent", ["read"])  # same name in the base office
    url = live(base)
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "t", "version": "1"}}}
    req = urllib.request.Request(url + "/t/acme/mcp", data=json.dumps(init).encode(), method="POST",
                                 headers={**bearer(tok), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        sid = r.headers["Mcp-Session-Id"]
    ping = {"jsonrpc": "2.0", "id": 2, "method": "ping"}
    hdr = {**bearer(tok), "Mcp-Session-Id": sid}
    assert call(url + "/t/acme/mcp", "POST", ping, hdr)[0] == 200
    assert call(url + "/mcp", "POST", ping, hdr)[0] in (401, 404)


def test_tenants_only_switches_off_the_default_office(base, live):
    url = live(dataclasses.replace(base, tenants_only=True))
    assert call(url + "/api/health")[0] == 404
    assert call(url + "/")[0] == 404
    assert call(url + "/healthz")[0] == 200
    assert config.load({"HOME": "/x", "OFFICE_OS_TENANTS_ONLY": "1"}).tenants_only


def test_cli(office, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(office.office_tree.parent))
    tree = make_tree(tmp_path / "initech", "initech")
    assert cli.main(["tenant", "add", "initech", "--tree", str(tree), "--name", "Initech"]) == 0
    assert cli.main(["tenant", "list"]) == 0
    assert "initech" in capsys.readouterr().out
    assert cli.main(["--tenant", "initech", "token", "add", "bot", "--scopes", "read"]) == 0
    t = tenants.settings_for(office, "initech")
    assert [x["name"] for x in auth.list_tokens(t)] == ["bot"]
    assert auth.list_tokens(office) == []
    assert cli.main(["--tenant", "initech", "tasks", "--json"]) == 0
    assert "only initech" in capsys.readouterr().out
    assert cli.main(["--tenant", "nope", "status"]) == 2
    assert cli.main(["--tenant", "initech", "serve"]) == 2
    assert any(e["tool"] == "tenant_add" for e in audit.entries(office))
    assert cli.main(["tenant", "remove", "initech"]) == 0
