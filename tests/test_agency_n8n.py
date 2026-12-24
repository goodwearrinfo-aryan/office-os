import json
import urllib.parse

import pytest

from office_os.agency import checks, n8n
from office_os.agency.brain import BrainError, ScriptedBrain

NOW = 1_798_000_000.0  # Dec 2026


def iso(ts):
    import datetime
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class FakeN8n:
    """Answers like n8n's public API, two items per page so paging is exercised."""

    def __init__(self, up=True):
        self.up = up
        self.calls = []
        self.workflows = {
            "1": {"id": "1", "name": "Orders to Sheet", "active": True,
                  "nodes": [{"name": "Shopify Trigger", "type": "n8n-nodes-base.shopifyTrigger",
                             "credentials": {"shopifyApi": {"id": "9", "name": "Shop login"}}},
                            {"name": "Sheet", "type": "n8n-nodes-base.googleSheets"}],
                  "connections": {}, "settings": {}},
            "2": {"id": "2", "name": "Lead reply", "active": True,
                  "nodes": [{"name": "Webhook", "type": "n8n-nodes-base.webhook"}], "connections": {}},
            "3": {"id": "3", "name": "Old report", "active": False,
                  "nodes": [{"name": "Schedule", "type": "n8n-nodes-base.scheduleTrigger"}], "connections": {}},
        }
        self.executions = []
        for i in range(12):
            self.executions.append({"id": 100 + i, "workflowId": "2", "status": "error",
                                    "stoppedAt": iso(NOW - 3600 * (i + 1)),
                                    "data": {"resultData": {"error": {"message": "401 Unauthorized",
                                                                      "node": {"name": "HTTP"}}}}})
        self.executions.append({"id": 90, "workflowId": "1", "status": "error",
                                "stoppedAt": iso(NOW - 86400 * 3)})  # outside the 24h window
        self.executions.append({"id": 80, "workflowId": "1", "status": "success", "stoppedAt": iso(NOW - 600)})

    def __call__(self, method, url, headers, body):
        u = urllib.parse.urlparse(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        self.calls.append((method, u.path, q, body, headers.get("X-N8N-API-KEY")))
        if u.path == "/healthz":
            return (200, {"status": "ok"}) if self.up else (503, {})
        if u.path.startswith("/api/v1/") and headers.get("X-N8N-API-KEY") != "k":
            return 401, {"message": "unauthorized"}
        if method == "GET" and u.path == "/api/v1/workflows":
            return 200, self._page(list(self.workflows.values()), q)
        if method == "GET" and u.path.startswith("/api/v1/workflows/"):
            return 200, self.workflows[u.path.rsplit("/", 1)[1]]
        if method == "GET" and u.path == "/api/v1/executions":
            rows = [e for e in self.executions if not q.get("status") or e["status"] == q["status"]]
            return 200, self._page(rows, q)
        if method == "POST" and u.path.endswith("/deactivate"):
            self.workflows[u.path.split("/")[4]]["active"] = False
            return 200, {"ok": True}
        if method == "POST" and u.path.endswith("/retry"):
            return 200, {"id": 999, "status": "success"}
        if method == "POST" and u.path == "/api/v1/workflows":
            assert set(body) == {"name", "nodes", "connections", "settings"}
            self.workflows["7"] = dict(body, id="7", active=False)
            return 200, self.workflows["7"]
        if method == "PUT":
            wid = u.path.rsplit("/", 1)[1]
            self.workflows[wid].update(body)
            return 200, self.workflows[wid]
        return 404, {"message": "no route"}

    def _page(self, rows, q):
        start = int(q.get("cursor") or 0)
        nxt = start + 2
        return {"data": rows[start:nxt], "nextCursor": str(nxt) if nxt < len(rows) else None}


def client(fake, key="k"):
    return n8n.N8nClient("https://n8n.example.in/", key, fake, clock=lambda: NOW)


def writes(fake):
    return [c for c in fake.calls if c[0] in ("POST", "PUT") and c[1] != "/api/v1/audit"]


def test_health_and_paging(office):
    fake = FakeN8n()
    c = client(fake)
    assert c.health()["ok"] is True
    assert [w["id"] for w in c.workflows()] == ["1", "2", "3"]  # two pages
    assert client(FakeN8n(up=False)).health()["ok"] is False
    with pytest.raises(n8n.N8nError, match="401"):
        client(fake, key="wrong").workflows()


def test_check_groups_failures_and_explains(office):
    fake = FakeN8n()
    brain = ScriptedBrain([{"cause": "The login for the HTTP step has expired.", "fix": "Sign in again."}])
    rep = n8n.check(office, client(fake), brain, window_hours=24, deactivate_after=10)
    assert rep["health"]["ok"] and rep["workflows"] == 3 and rep["active"] == 2
    [f] = rep["failures"]  # the old failure of workflow 1 is outside the window
    assert f["workflow"] == "Lead reply" and f["count"] == 12 and f["last_execution"] == 100
    assert f["last_error"] == "HTTP: 401 Unauthorized"
    assert f["cause"].startswith("The login") and len(brain.calls) == 1
    assert brain.calls[0]["tier"] == "fast"
    assert writes(fake) == []  # looking changes nothing
    assert n8n.latest_report(office)["id"] == rep["id"]


def test_monitoring_finds_stale_active_workflows(office):
    rep = n8n.check(office, client(FakeN8n()), None)
    stale = {s["workflow"] for s in rep["stale"]}
    assert stale == {"Lead reply"}  # active, never succeeded; Orders ran 10 min ago; Old report is off


def test_changes_need_yes(office):
    fake = FakeN8n()
    rep = n8n.check(office, client(fake), None, deactivate_after=10)
    asked = [checks.get(office, i) for i in rep["asked"]]
    assert {c["action"] for c in asked} == {"n8n_retry", "n8n_deactivate"}
    assert all(c["status"] == "pending" for c in asked)
    assert writes(fake) == []
    # asking again doesn't pile up the same checks
    rep2 = n8n.check(office, client(fake), None, deactivate_after=10)
    assert sorted(rep2["asked"]) == sorted(rep["asked"])
    off = next(c for c in asked if c["action"] == "n8n_deactivate")
    with pytest.raises(checks.CheckError):
        n8n.carry_out(office, client(fake), off["id"])  # not approved
    checks.decide(office, off["id"], True, "yes switch it off", "aryan")
    done = n8n.carry_out(office, client(fake), off["id"])
    assert done["status"] == "done" and fake.workflows["2"]["active"] is False
    with pytest.raises(checks.CheckError):
        n8n.carry_out(office, client(fake), off["id"])  # runs once


def test_error_retry_after_yes(office):
    fake = FakeN8n()
    rep = n8n.check(office, client(fake), None, deactivate_after=99)
    [retry] = [checks.get(office, i) for i in rep["asked"]]
    checks.decide(office, retry["id"], True, "yes retry it", "aryan")
    [out] = n8n.run_approved(office, client(fake))
    assert out["status"] == "done" and out["result"]["status"] == "success"
    assert writes(fake)[-1][:2] == ("POST", "/api/v1/executions/100/retry")


def test_brain_failure_does_not_stop_the_check(office):
    rep = n8n.check(office, client(FakeN8n()), ScriptedBrain([BrainError("cap reached")]))
    assert rep["failures"][0]["cause"] == "" and "cap reached" in rep["notes"][0]


def test_backup_and_change_tracking(office):
    fake = FakeN8n()
    first = n8n.backup(office, client(fake), now=NOW)
    assert first["workflows"] == 3
    saved = json.loads((n8n.backup_root(office) / n8n.backups(office)[0] / "1.json").read_text())
    assert saved["name"] == "Orders to Sheet" and "credentials" in saved["nodes"][0]
    assert "secret" not in json.dumps(saved).lower()
    fake.workflows["1"]["nodes"].append({"name": "Slack", "type": "n8n-nodes-base.slack"})
    fake.workflows["3"]["active"] = True
    del fake.workflows["2"]
    fake.workflows["5"] = {"id": "5", "name": "New one", "active": False, "nodes": [], "connections": {}}
    n8n.backup(office, client(fake), now=NOW + 60)
    a, b = [n8n.backup_root(office) / d for d in n8n.backups(office)]
    d = n8n.diff(a, b)
    assert [x["name"] for x in d["added"]] == ["New one"]
    assert [x["name"] for x in d["removed"]] == ["Lead reply"]
    changed = {x["name"]: x["what"] for x in d["changed"]}
    assert changed == {"Orders to Sheet": ["nodes added: Slack"], "Old report": ["switched on"]}


def test_backup_rotation_keeps_newest(office):
    fake = FakeN8n()
    for i in range(4):
        n8n.backup(office, client(fake), keep=2, now=NOW + i * 60)
    assert len(n8n.backups(office)) == 2


def test_restore_needs_yes(office):
    fake = FakeN8n()
    n8n.backup(office, client(fake), now=NOW)
    folder = n8n.backup_root(office) / n8n.backups(office)[0]
    fake.workflows["1"]["name"] = "Broken edit"
    c = n8n.ask_restore(office, folder, "1")
    assert c["risk"] == "high" and fake.workflows["1"]["name"] == "Broken edit"
    checks.decide(office, c["id"], True, "yes put it back", "aryan")
    n8n.carry_out(office, client(fake), c["id"])
    assert fake.workflows["1"]["name"] == "Orders to Sheet"


COMPOSE_WEAK = """
services:
  n8n:
    image: n8nio/n8n:latest
    ports:
      - "5678:5678"
    environment:
      - N8N_SECURE_COOKIE=false
      - N8N_BLOCK_ENV_ACCESS_IN_NODE=false
"""


def test_security_review_finds_weak_settings():
    found = n8n.security_review(COMPOSE_WEAK, "", {"Credentials Risk Report": {"sections": [
        {"title": "Credentials not used in any workflow", "recommendation": "Delete unused logins"}]}})
    text = " ".join(f["what"] for f in found)
    for bit in ("N8N_ENCRYPTION_KEY", "N8N_SECURE_COOKIE", "Port 5678", "'latest'", "SQLite",
                "never cleaned up", "GENERIC_TIMEZONE", "environment variables", "health check",
                "Credentials not used"):
        assert bit in text, bit
    assert {f["level"] for f in found} == {"high", "medium", "low"}


def test_setup_writes_a_safe_instance(tmp_path):
    files = n8n.setup(tmp_path / "n8n", "1.95.3", "flows.goodwearr.in")
    compose = (tmp_path / "n8n" / "docker-compose.yml").read_text()
    env = (tmp_path / "n8n" / ".env").read_text()
    assert len(files) == 2 and "127.0.0.1:5678:5678" in compose and "n8nio/n8n:1.95.3" in compose
    assert oct((tmp_path / "n8n" / ".env").stat().st_mode)[-3:] == "600"
    # what we write passes our own review, apart from nothing
    assert n8n.security_review(compose, env) == []
    with pytest.raises(n8n.N8nError, match="won't overwrite"):
        n8n.setup(tmp_path / "n8n", "1.95.3")
    with pytest.raises(n8n.N8nError, match="pin"):
        n8n.compose_file("latest")
    other = (tmp_path / "x")
    n8n.setup(other, "1.95.3")
    assert (other / ".env").read_text() != env  # a fresh key each time


def test_upgrade_waits_for_yes_and_backs_up_first(office, tmp_path):
    compose = tmp_path / "docker-compose.yml"
    compose.write_text(n8n.compose_file("1.90.0"))
    latest = n8n.latest_release(lambda m, u, h, b: (200, {"tag_name": "n8n@1.95.3"}))
    assert latest == "1.95.3"
    assert n8n.upgrade_plan(compose.read_text(), "1.90.0")["needed"] is False
    assert n8n.upgrade_plan(compose.read_text(), "2.0.0")["major"] is True
    c = n8n.ask_upgrade(office, compose, latest)
    assert "1.90.0" in compose.read_text() and c["status"] == "pending"
    checks.decide(office, c["id"], True, "yes upgrade", "aryan")
    fake = FakeN8n()
    done = n8n.carry_out(office, client(fake), c["id"])
    assert "n8nio/n8n:1.95.3" in compose.read_text()
    assert (tmp_path / "docker-compose.yml.before-1.95.3").is_file()
    assert done["result"]["backup"]["workflows"] == 3 and "docker compose pull" in done["result"]["next"]


def test_inventory_lists_triggers_and_logins():
    text = n8n.inventory(list(FakeN8n().workflows.values()))
    assert "## Orders to Sheet (on)" in text and "Starts from: Shopify Trigger" in text
    assert "Logins used: Shop login" in text and "## Old report (off)" in text
