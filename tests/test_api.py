import dataclasses
import json
import threading
import urllib.error
import urllib.request

import pytest

from office_os import api

TOKEN = "t" * 40


def test_route_reads(office):
    status, body = api.route(office, "GET", "/api/health", {}, None)
    assert status == 200 and body["service"] == "office-os"
    status, body = api.route(office, "GET", "/api/tasks", {"status": "DONE", "limit": "5"}, None)
    assert status == 200 and [t["task_id"] for t in body] == ["t-done"]
    assert api.route(office, "GET", "/api/tasks/t-done", {}, None)[1]["title"] == "Write report"
    assert api.route(office, "GET", "/api/tasks/nope", {}, None)[0] == 404
    assert api.route(office, "GET", "/api/tasks", {"status": "X"}, None)[0] == 400
    assert api.route(office, "GET", "/api/brief", {}, None)[1]["day"] == "2026-12-16"
    assert api.route(office, "GET", "/api/mini", {}, None)[1]["waiting"] == 0
    assert api.route(office, "GET", "/api/nope", {}, None)[0] == 404


def test_route_brain_missing_is_503(tmp_path):
    from office_os import config
    s = config.load({"HOME": str(tmp_path)})
    assert api.route(s, "GET", "/api/tasks", {}, None)[0] == 503


def test_check_settings(office):
    api.check_settings(office)
    with pytest.raises(api.ConfigError):
        api.check_settings(dataclasses.replace(office, host="0.0.0.0"))
    with pytest.raises(api.ConfigError):
        api.check_settings(dataclasses.replace(office, token="short"))
    api.check_settings(dataclasses.replace(office, host="0.0.0.0", token=TOKEN))


@pytest.fixture
def live(office):
    def start(settings):
        srv = api.make_server(dataclasses.replace(settings, port=0))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return f"http://127.0.0.1:{srv.server_port}"
    servers = []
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


def test_live_reads_and_dashboard(office, live):
    base = live(office)
    status, body, headers = call(base + "/")
    assert status == 200 and b"<title>Office OS</title>" in body
    assert headers["Content-Type"].startswith("text/html")
    status, body, _ = call(base + "/api/health")
    assert status == 200 and json.loads(body)["duet"]["pending_approvals"] == 1


def test_live_rejects_foreign_host(office, live):
    base = live(office)
    status, _, _ = call(base + "/api/health", headers={"Host": "evil.example:4747"})
    assert status == 403


def test_live_writes_off_without_token(office, live):
    base = live(office)
    status, body, _ = call(base + "/api/mini/tasks", "POST", {"prompt": "hi"})
    assert status == 403 and b"OFFICE_OS_TOKEN" in body
    assert not office.mini_inbox.exists()


def test_live_writes_need_right_token(office, live):
    base = live(dataclasses.replace(office, token=TOKEN))
    assert call(base + "/api/mini/tasks", "POST", {"prompt": "hi"})[0] == 401
    assert call(base + "/api/mini/tasks", "POST", {"prompt": "hi"},
                {"Authorization": "Bearer " + "x" * 40})[0] == 401
    auth = {"Authorization": "Bearer " + TOKEN}
    status, body, _ = call(base + "/api/mini/tasks", "POST", {"prompt": "hi", "priority": 1}, auth)
    assert status == 201
    tid = json.loads(body)["id"]
    assert (office.mini_inbox / f"{tid}.json").exists()
    status, body, _ = call(base + "/api/brain/tasks", "POST", {"title": "Do a thing"}, auth)
    assert status == 201 and len(list(office.brain_inbox.glob("*.md"))) == 1
    assert call(base + "/api/brain/tasks", "POST", {"title": ""}, auth)[0] == 400
    assert call(base + "/api/brain/tasks", "POST", {"title": "x", "evil": 1}, auth)[0] == 400
    assert call(base + "/api/tasks", "DELETE", None, auth)[0] == 405
