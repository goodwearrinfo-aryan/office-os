"""Roles, single sign-on through a proxy, token expiry, and the audit chain."""
import dataclasses
import json
import os
import threading
import urllib.error
import urllib.request

import pytest

from office_os import __main__ as cli
from office_os import api, audit, auth, config, identity

SECRET = "s" * 40
EMAIL_HDR = "X-Forwarded-Email"


def sso_settings(office, **kw):
    env = {"HOME": str(office.office_tree.parent), "OFFICE_OS_SSO": "proxy",
           "OFFICE_OS_SSO_SECRET": SECRET, **kw}
    return config.load(env)


# --- config -----------------------------------------------------------------

def test_sso_off_by_default(office):
    assert office.sso is None
    assert not auth.auth_configured(office)


def test_sso_needs_a_long_secret(office):
    with pytest.raises(ValueError):
        config.load({"HOME": "/x", "OFFICE_OS_SSO": "proxy", "OFFICE_OS_SSO_SECRET": "short"})
    with pytest.raises(ValueError):
        config.load({"HOME": "/x", "OFFICE_OS_SSO": "saml"})
    with pytest.raises(ValueError):
        config.load({"HOME": "/x", "OFFICE_OS_SSO": "proxy", "OFFICE_OS_SSO_SECRET": SECRET,
                     "OFFICE_OS_SSO_TRUSTED_PROXIES": "not-an-ip"})
    s = sso_settings(office, OFFICE_OS_SSO_TRUSTED_PROXIES="10.0.0.0/8, 127.0.0.1")
    assert s.sso.trusted_proxies == ("10.0.0.0/8", "127.0.0.1")
    assert auth.auth_configured(s)
    # SSO counts as sign-in, so listening beyond loopback is allowed with it
    api.check_settings(dataclasses.replace(s, host="0.0.0.0"))


# --- roles ------------------------------------------------------------------

def test_roles_file(office):
    identity.set_role(office, "user", "Alice@Corp.com", "admin")
    identity.set_role(office, "group", "office-ops", "operator")
    identity.set_role(office, "group", "office-viewers", "viewer")
    assert identity.role_for(office, "alice@corp.com", []) == "admin"
    assert identity.role_for(office, "bob@corp.com", ["office-viewers", "office-ops"]) == "operator"
    assert identity.role_for(office, "eve@corp.com", ["everyone"]) is None
    assert oct(os.stat(office.state / "roles.json").st_mode & 0o777) == "0o600"
    assert identity.remove_role(office, "user", "alice@corp.com")
    assert not identity.remove_role(office, "user", "alice@corp.com")
    with pytest.raises(identity.IdentityError):
        identity.set_role(office, "user", "not an email", "admin")
    with pytest.raises(identity.IdentityError):
        identity.set_role(office, "user", "a@b.com", "root")


def test_role_scopes():
    assert identity.ROLE_SCOPES["viewer"] == {auth.READ}
    assert auth.APPROVE not in identity.ROLE_SCOPES["operator"]
    assert auth.ADMIN not in identity.ROLE_SCOPES["approver"]
    assert identity.ROLE_SCOPES["admin"] == set(auth.SCOPES)


def test_sso_principal_checks(office):
    s = sso_settings(office)
    identity.set_role(s, "group", "eng", "operator")
    good = {EMAIL_HDR: "dev@corp.com", "X-Forwarded-Groups": "eng,other",
            "X-Office-OS-Proxy-Secret": SECRET}
    p, why = identity.sso_principal(s, good, "127.0.0.1")
    assert why is None and p.name == "sso:dev@corp.com" and p.via == "sso"
    assert p.scopes == {auth.READ, auth.SUBMIT}
    # not from a trusted proxy
    assert identity.sso_principal(s, good, "203.0.113.9")[0] is None
    # no secret, or the wrong one
    assert identity.sso_principal(s, {**good, "X-Office-OS-Proxy-Secret": "x" * 40}, "127.0.0.1")[0] is None
    nosecret = {k: v for k, v in good.items() if k != "X-Office-OS-Proxy-Secret"}
    assert identity.sso_principal(s, nosecret, "127.0.0.1")[0] is None
    # signed in, but no role
    p, why = identity.sso_principal(s, {**good, "X-Forwarded-Groups": "sales"}, "127.0.0.1")
    assert p is None and "no role" in why
    # not trying at all
    assert identity.sso_principal(s, {}, "127.0.0.1") == (None, None)
    # SSO off: headers mean nothing
    assert identity.sso_principal(office, good, "127.0.0.1") == (None, None)


def test_ipv4_mapped_peer(office):
    s = sso_settings(office)
    assert identity.peer_trusted(s.sso, "::ffff:127.0.0.1")
    assert not identity.peer_trusted(s.sso, "garbage")


# --- tokens -----------------------------------------------------------------

def test_token_expiry_and_owner(office):
    tok = auth.add_token(office, "ci", "read", now=1000.0, expires_days=1, owner="ci@corp.com")
    assert auth.verify(office, tok, now=1000.0 + 3600).name == "ci"
    assert auth.verify(office, tok, now=1000.0 + 86400) is None
    row = auth.list_tokens(office)[0]
    assert row["owner"] == "ci@corp.com" and row["expires_at"] == 1000.0 + 86400
    with pytest.raises(auth.AuthError):
        auth.add_token(office, "bad", "read", expires_days=0)
    admin = auth.add_token(office, "boss", "admin")
    assert auth.verify(office, admin).scopes == {auth.ADMIN, auth.READ}


# --- audit chain ------------------------------------------------------------

def test_audit_chain_verifies_and_detects_edits(office):
    for i in range(5):
        audit.record(office, "ci", "http", "submit_brain_task", {"title": f"t{i}"}, True, now=100.0 + i)
    assert audit.verify(office) == {"ok": True, "entries": 5, "chained": 5, "legacy": 0}
    lines = office.audit_log.read_text().splitlines()
    # edit one line
    bad = json.loads(lines[2]); bad["who"] = "someone-else"
    office.audit_log.write_text("\n".join(lines[:2] + [json.dumps(bad)] + lines[3:]) + "\n")
    r = audit.verify(office)
    assert not r["ok"] and r["broken_at"] == 3 and "edited" in r["reason"]
    # delete one line
    office.audit_log.write_text("\n".join(lines[:1] + lines[2:]) + "\n")
    r = audit.verify(office)
    assert not r["ok"] and r["broken_at"] == 2 and "removed" in r["reason"]


def test_audit_chain_continues_after_legacy_lines(office):
    office.audit_log.parent.mkdir(parents=True, exist_ok=True)
    office.audit_log.write_text(json.dumps({"ts": 1, "who": "old", "tool": "x", "ok": True}) + "\n")
    audit.record(office, "ci", "http", "y", {}, True, now=2.0)
    r = audit.verify(office)
    assert r == {"ok": True, "entries": 2, "chained": 1, "legacy": 1}


def test_audit_rotation_keeps_chain_and_retention(office, monkeypatch):
    monkeypatch.setattr(audit, "MAX_BYTES", 300)
    s = dataclasses.replace(office, audit_retain_days=0)
    for i in range(12):
        audit.record(s, "ci", "http", "tool", {"i": i}, True, now=1000.0 + i)
    files = audit.files(s)
    assert len(files) > 2 and files[-1] == s.audit_log
    assert audit.verify(s)["ok"] and audit.verify(s)["chained"] == 12
    assert [e["args"]["i"] for e in audit.entries(s)] == list(range(12))
    # retention: archives older than N days go at the next rotation
    for f in files[:-1]:
        os.utime(f, (0, 0))
    s2 = dataclasses.replace(office, audit_retain_days=30)
    for i in range(6):
        audit.record(s2, "ci", "http", "tool", {"i": 100 + i}, True)
    r = audit.verify(s2)
    assert r["ok"] and "retention" in r.get("note", "")


def test_audit_export_formats_and_filters(office):
    audit.record(office, "a", "http", "t1", {"token": "nope", "title": "x"}, True, now=1000.0)
    audit.record(office, "b", "sso", "t2", {}, False, "denied", now=2000.0)
    rows = [json.loads(x) for x in audit.export(office, "jsonl").splitlines()]
    assert [r["who"] for r in rows] == ["a", "b"] and rows[0]["args"]["token"] == "[hidden]"
    assert [json.loads(x)["who"] for x in
            audit.export(office, "jsonl", since=1500.0).splitlines()] == ["b"]
    csv_text = audit.export(office, "csv", who="b")
    assert csv_text.splitlines()[0].startswith("time_utc,ts,who")
    assert "1970-01-01T00:33:20+00:00" in csv_text and "denied" in csv_text
    with pytest.raises(ValueError):
        audit.export(office, "xml")


def test_parse_time():
    assert api._parse_time("2026-12-16T00:00:00Z") == api._parse_time("2026-12-16")
    assert api._parse_time("12.5") == 12.5 and api._parse_time(None) is None
    with pytest.raises(ValueError):
        api._parse_time("yesterday")


# --- over HTTP --------------------------------------------------------------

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
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def test_http_sso_reads_writes_and_refusals(office, live):
    s = sso_settings(office, OFFICE_OS_ALLOWED_HOSTS="office.corp.example")
    identity.set_role(s, "user", "ops@corp.example", "operator")
    identity.set_role(s, "user", "viewer@corp.example", "viewer")
    base = live(s)
    proxy = {"X-Office-OS-Proxy-Secret": SECRET, "Host": "office.corp.example"}

    # with SSO on, reads need sign-in even on loopback
    assert call(base + "/api/health")[0] == 401
    st, body, _ = call(base + "/api/me", headers={**proxy, EMAIL_HDR: "ops@corp.example"})
    assert st == 200 and json.loads(body) == {"name": "sso:ops@corp.example", "via": "sso",
                                              "scopes": ["read", "submit"]}
    # a forged header without the proxy's secret gets nothing
    assert call(base + "/api/me", headers={EMAIL_HDR: "ops@corp.example"})[0] == 401
    # a viewer can't queue work; an operator can, from the proxied origin
    origin = {"Origin": "https://office.corp.example"}
    st, _, _ = call(base + "/api/brain/tasks", "POST", {"title": "x", "body": "y"},
                    headers={**proxy, **origin, EMAIL_HDR: "viewer@corp.example"})
    assert st == 403
    st, body, _ = call(base + "/api/brain/tasks", "POST", {"title": "Check the screener", "body": "y"},
                       headers={**proxy, **origin, EMAIL_HDR: "ops@corp.example"})
    assert st == 201, body
    # a signed-in browser POST without Origin is refused (CSRF guard)
    assert call(base + "/api/brain/tasks", "POST", {"title": "x"},
                headers={**proxy, EMAIL_HDR: "ops@corp.example"})[0] == 403
    # an unknown Host is refused
    assert call(base + "/api/me", headers={**proxy, EMAIL_HDR: "ops@corp.example",
                                           "Host": "evil.example"})[0] == 403
    # the refused sign-in and the task are in the audit log, under the email
    whos = {(e["who"], e["tool"], e["ok"]) for e in audit.entries(s)}
    assert ("sso:ops@corp.example", "submit_brain_task", True) in whos
    assert any(w == "anonymous" and t == "sign_in" and not ok for w, t, ok in whos)


def test_http_audit_export_needs_admin(office, live):
    s = sso_settings(office)
    identity.set_role(s, "user", "boss@corp.example", "admin")
    identity.set_role(s, "user", "ops@corp.example", "approver")
    audit.record(s, "ci", "http", "submit_brain_task", {}, True)
    base = live(s)
    proxy = {"X-Office-OS-Proxy-Secret": SECRET}
    st, _, _ = call(base + "/api/audit/export", headers={**proxy, EMAIL_HDR: "ops@corp.example"})
    assert st == 403
    st, body, h = call(base + "/api/audit/export?format=csv",
                       headers={**proxy, EMAIL_HDR: "boss@corp.example"})
    assert st == 200 and h["Content-Type"].startswith("text/csv") and b"submit_brain_task" in body
    st, body, _ = call(base + "/api/audit/verify", headers={**proxy, EMAIL_HDR: "boss@corp.example"})
    assert st == 200 and json.loads(body)["ok"]
    assert any(e["tool"] == "audit_export" and e["who"] == "sso:boss@corp.example"
               for e in audit.entries(s))


# --- CLI ----------------------------------------------------------------------

def test_cli_roles_and_audit(office, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("HOME", str(office.office_tree.parent))
    for k in list(os.environ):
        if k.startswith("OFFICE_"):
            monkeypatch.delenv(k, raising=False)
    assert cli.main(["role", "set", "user", "a@corp.com", "admin"]) == 0
    assert cli.main(["role", "list", "--json"]) == 0
    out = capsys.readouterr().out
    assert '"a@corp.com"' in out
    audit.record(office, "x", "http", "t", {}, True)
    assert cli.main(["audit", "verify"]) == 0
    dest = tmp_path / "out.csv"
    assert cli.main(["audit", "export", "--format", "csv", "--out", str(dest)]) == 0
    assert dest.read_text().startswith("time_utc")
    assert cli.main(["token", "add", "temp", "--scopes", "read", "--expires-days", "7",
                     "--owner", "a@corp.com"]) == 0
    capsys.readouterr()
    assert cli.main(["token", "list"]) == 0
    assert "for a@corp.com" in capsys.readouterr().out
