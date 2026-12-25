"""Upgrades the company controls: pin, rings, approval, window, rollback, audit."""
from __future__ import annotations

import dataclasses
import gzip
import hashlib
import io
import json
import sqlite3
import tarfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import make_brain_db  # noqa: E402

from office_os import __main__ as cli  # noqa: E402
from office_os import api, audit, auth, tenants, upgrades  # noqa: E402

NOON = 1_765_886_400.0   # 2025-12-16 12:00 UTC


def make_release(folder: Path, version: str, extra: dict | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"office-{version}.tar.gz"
    files = {f"office-{version}/VERSION": version, f"office-{version}/brain/run.py": "print(1)\n"}
    files.update(extra or {})
    # gzip stamps the time it was written; pin it, so the same release built twice (as
    # test_a_canary_rollback_holds_the_release_everywhere does) keeps the sha256 the feed lists
    # even when a second ticks over in between
    with open(out, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as gz, \
            tarfile.open(fileobj=gz, mode="w") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return out


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_feed(path: Path, releases: list) -> Path:
    path.write_text(json.dumps({"component": "office", "releases": releases}))
    return path


@pytest.fixture
def feed(tmp_path):
    rel = tmp_path / "rel"
    entries = []
    for v, ring in (("1.0.0", "general"), ("1.1.0", "general"), ("1.2.0", "canary")):
        a = make_release(rel, v)
        entries.append({"version": v, "url": str(a), "sha256": sha(a), "ring": ring})
    return write_feed(tmp_path / "feed.json", entries)


def tools(office):
    return [e["tool"] for e in map(json.loads, office.audit_log.read_text().splitlines())]


def live_version(settings):
    return (upgrades.root(settings) / "current" / "VERSION").read_text()


def test_versions_pins_and_windows():
    vs = ["1.10.0", "1.2", "1.2.1-rc1", "1.2.1", "1.9.9"]
    assert sorted(vs, key=upgrades.version_key) == ["1.2", "1.2.1-rc1", "1.2.1", "1.9.9", "1.10.0"]
    assert upgrades.within_pin("1.4.3", "1.4") and not upgrades.within_pin("1.40.0", "1.4")
    assert upgrades.within_pin("1.4.2", "1.4.2") and not upgrades.within_pin("1.4.3", "1.4.2")
    assert upgrades.in_window("02:00-05:00", NOON - 9 * 3600)          # 03:00
    assert not upgrades.in_window("02:00-05:00", NOON)
    assert upgrades.in_window("22:00-02:00", NOON + 11 * 3600)         # 23:00
    for bad in ("1.x", "", "../1", "1.2.3.4.5"):
        with pytest.raises(upgrades.UpgradeError):
            upgrades.check_version(bad)


def test_policy_is_checked_and_audited(office):
    assert upgrades.load_policy(office)["mode"] == "approve"
    pol = upgrades.set_policy(office, "admin@x", "cli", mode="auto", ring="canary", pin="1.4",
                              window="02:00-05:00", two_person=True, health_cmd="true --x")
    assert pol["health_cmd"] == ["true", "--x"] and pol["pin"] == "1.4"
    for bad in ({"mode": "yolo"}, {"ring": "beta"}, {"window": "2-5"}, {"pin": "x"},
                {"feed": "http://plain.example/feed.json"}, {"nope": 1}):
        with pytest.raises(upgrades.UpgradeError):
            upgrades.set_policy(office, "admin@x", "cli", **bad)
    assert oct((upgrades.root(office) / "policy.json").stat().st_mode & 0o777) == "0o600"
    assert "upgrade_policy" in tools(office)


def test_offer_approve_apply_rollback(office, feed):
    upgrades.set_policy(office, "admin", "cli", feed=str(feed))
    out = upgrades.check(office, now=NOON)
    # a general office skips the canary-only 1.2.0 and is offered 1.1.0
    assert out["offered"]["version"] == "1.1.0" and out["offered"]["status"] == "pending"
    assert out["held"][0]["version"] == "1.2.0"
    with pytest.raises(upgrades.UpgradeError, match="approved first"):
        upgrades.apply(office, "admin", pid=out["offered"]["id"], now=NOON)
    upgrades.decide(office, out["offered"]["id"], True, "approver@x", now=NOON)
    row = upgrades.apply(office, "admin", now=NOON)
    assert row["status"] == "applied" and live_version(office) == "1.1.0"
    assert upgrades.current_version(office) == "1.1.0"

    # pin to 1.1 then a 1.1.1 patch is offered but 1.2.0 (another line) is not
    upgrades.set_policy(office, "admin", "cli", ring="canary", pin="1.1")
    rel = feed.parent / "rel"
    a = make_release(rel, "1.1.1")
    data = json.loads(feed.read_text())
    data["releases"].append({"version": "1.1.1", "url": str(a), "sha256": sha(a), "ring": "canary"})
    feed.write_text(json.dumps(data))
    out = upgrades.check(office, now=NOON)
    assert out["offered"]["version"] == "1.1.1"
    upgrades.decide(office, out["offered"]["id"], True, "approver@x", now=NOON)
    upgrades.apply(office, "admin", now=NOON)
    assert live_version(office) == "1.1.1" and upgrades.previous_version(office) == "1.1.0"

    back = upgrades.rollback(office, "admin", reason="bad numbers", now=NOON)
    assert back == {"from": "1.1.1", "to": "1.1.0", "restarted": True}
    assert live_version(office) == "1.1.0"
    hist = upgrades.status(office)["history"]
    assert hist[0]["status"] == "rolled_back"
    for t in ("upgrade_check", "upgrade_offer", "upgrade_approve", "upgrade_apply",
              "upgrade_rollback"):
        assert t in tools(office)
    assert audit.verify(office)["ok"]
    # the rolled-back release is held: it isn't offered again
    assert upgrades.check(office, now=NOON)["offered"] is None


def test_refuse_and_two_person(office, tmp_path):
    a = make_release(tmp_path / "rel", "2.0.0")
    upgrades.set_policy(office, "admin", "cli", two_person=True)
    row = upgrades.stage(office, a, "2.0.0", "alice@x", now=NOON)
    with pytest.raises(upgrades.UpgradeError, match="second person"):
        upgrades.decide(office, row["id"], True, "alice@x", now=NOON)
    upgrades.decide(office, row["id"], False, "bob@x", note="not this week", now=NOON)
    with pytest.raises(upgrades.UpgradeError, match="refused"):
        upgrades.decide(office, row["id"], True, "bob@x", now=NOON)
    assert "upgrade_refuse" in tools(office)


def test_window_health_check_and_bad_archives(office, tmp_path):
    rel = tmp_path / "rel"
    upgrades.set_policy(office, "admin", "cli", window="02:00-05:00")
    row = upgrades.stage(office, make_release(rel, "1.0.0"), "1.0.0", "admin", now=NOON)
    upgrades.decide(office, row["id"], True, "boss", now=NOON)
    with pytest.raises(upgrades.UpgradeError, match="window"):
        upgrades.apply(office, "admin", now=NOON)
    assert upgrades.run(office, now=NOON)["waiting_for_window"] == "02:00-05:00"
    assert upgrades.run(office, now=NOON - 9 * 3600)["applied"]["version"] == "1.0.0"

    # a failing health check never goes live
    upgrades.set_policy(office, "admin", "cli", window=None, health_cmd=["sh", "-c", "exit 3"])
    row = upgrades.stage(office, make_release(rel, "1.0.1"), "1.0.1", "admin", now=NOON)
    upgrades.decide(office, row["id"], True, "boss", now=NOON)
    with pytest.raises(upgrades.UpgradeError, match="health check failed"):
        upgrades.apply(office, "admin", now=NOON)
    assert upgrades.current_version(office) == "1.0.0"

    # an archive that writes outside its folder is refused
    upgrades.set_policy(office, "admin", "cli", health_cmd=[])
    evil = make_release(rel / "evil", "1.0.2", {"../../escape.txt": "x"})
    row = upgrades.stage(office, evil, "1.0.2", "admin", now=NOON)
    upgrades.decide(office, row["id"], True, "boss", now=NOON)
    with pytest.raises(upgrades.UpgradeError, match="unsafe path"):
        upgrades.apply(office, "admin", now=NOON)
    assert not (upgrades.root(office) / "escape.txt").exists()
    assert upgrades.current_version(office) == "1.0.0"


def test_checksum_mismatch_is_refused(office, tmp_path):
    a = make_release(tmp_path / "rel", "3.0.0")
    feed = write_feed(tmp_path / "feed.json", [
        {"version": "3.0.0", "url": str(a), "sha256": "0" * 64, "ring": "general"}])
    upgrades.set_policy(office, "admin", "cli", feed=str(feed), mode="auto")
    out = upgrades.check(office, now=NOON)
    assert out["offered"]["status"] == "approved"      # auto mode approves by policy
    with pytest.raises(upgrades.UpgradeError, match="checksum"):
        upgrades.apply(office, now=NOON)
    assert upgrades.current_version(office) is None


def test_restart_failure_goes_back(office, tmp_path):
    rel = tmp_path / "rel"
    for v in ("1.0.0", "1.1.0"):
        row = upgrades.stage(office, make_release(rel, v), v, "admin", now=NOON)
        upgrades.decide(office, row["id"], True, "boss", now=NOON)
        if v == "1.1.0":
            upgrades.set_policy(office, "admin", "cli",
                                restart_cmd=["sh", "-c", 'test "$OFFICE_RELEASE" != 1.1.0'])
            with pytest.raises(upgrades.UpgradeError, match="went back to 1.0.0"):
                upgrades.apply(office, "admin", now=NOON)
        else:
            upgrades.apply(office, "admin", now=NOON)
    assert live_version(office) == "1.0.0"


def make_tree(root: Path) -> Path:
    tree = root / "office"
    (tree / "brain" / "inbox").mkdir(parents=True)
    (tree / "reports").mkdir()
    make_brain_db(tree / "brain" / "brain.db")
    return tree


def test_staged_rollout_across_tenants(office, tmp_path, feed):
    tenants.add(office, "canary", str(make_tree(tmp_path / "c")))
    tenants.add(office, "acme", str(make_tree(tmp_path / "a")))
    c = tenants.settings_for(office, "canary")
    a = tenants.settings_for(office, "acme")
    upgrades.set_policy(c, "admin", "cli", feed=str(feed), ring="canary", mode="auto")
    upgrades.set_policy(a, "admin", "cli", feed=str(feed), ring="general", mode="auto",
                        soak_hours=24)
    # the general office can't take canary-only 1.2.0 until a canary has run it for a day
    assert upgrades.run(a, now=NOON)["applied"]["version"] == "1.1.0"
    assert upgrades.run(c, now=NOON)["applied"]["version"] == "1.2.0"
    out = upgrades.check(a, now=NOON + 3600)
    assert out["offered"] is None and "soak" in out["held"][0]["why"]
    assert upgrades.run(a, now=NOON + 25 * 3600)["applied"]["version"] == "1.2.0"
    # each tenant has its own releases folder and audit log
    assert upgrades.root(a) != upgrades.root(c)
    assert "upgrade_apply" in [json.loads(x)["tool"] for x in a.audit_log.read_text().splitlines()]


def test_a_canary_rollback_holds_the_release_everywhere(office, tmp_path, feed):
    tenants.add(office, "canary", str(make_tree(tmp_path / "c")))
    tenants.add(office, "acme", str(make_tree(tmp_path / "a")))
    c = tenants.settings_for(office, "canary")
    a = tenants.settings_for(office, "acme")
    upgrades.set_policy(c, "admin", "cli", feed=str(feed), ring="canary", mode="auto")
    upgrades.set_policy(a, "admin", "cli", feed=str(feed), mode="auto", soak_hours=1)
    upgrades.run(c, now=NOON)                      # 1.2.0 straight to the canary
    row = upgrades.stage(c, make_release(tmp_path / "rel", "1.1.0"), "1.1.0", "x", now=NOON)
    # get an earlier release in place so the canary can roll back
    upgrades.decide(c, row["id"], True, "y", now=NOON)
    upgrades.run(a, now=NOON)
    assert upgrades.current_version(a) == "1.1.0"
    (upgrades.root(c) / "previous").write_text("1.1.0\n")
    (upgrades.root(c) / "releases" / "1.1.0").mkdir(parents=True)
    upgrades.rollback(c, "ops@canary", reason="errors", now=NOON + 60)
    out = upgrades.check(a, now=NOON + 10 * 3600)
    assert out["offered"] is None and "rolled back on canary" in out["held"][0]["why"]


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


def call(url, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def test_http_scopes(office, tmp_path, live):
    admin = auth.add_token(office, "admin", ["read", "submit", "approve", "admin"])
    approver = auth.add_token(office, "approver", ["read", "submit", "approve"])
    viewer = auth.add_token(office, "viewer", ["read"])
    row = upgrades.stage(office, make_release(tmp_path / "rel", "1.0.0"), "1.0.0", "admin", now=NOON)
    url = live(office)
    assert call(f"{url}/api/upgrades", token=viewer)[1]["waiting"][0]["id"] == row["id"]
    assert call(f"{url}/api/upgrades/policy", "POST", {"mode": "auto"}, approver)[0] == 403
    assert call(f"{url}/api/upgrades/{row['id']}/approve", "POST", {}, viewer)[0] == 403
    assert call(f"{url}/api/upgrades/{row['id']}/approve", "POST", {}, approver)[0] == 200
    assert call(f"{url}/api/upgrades/apply", "POST", {"ignore_window": True}, approver)[0] == 403
    status, body = call(f"{url}/api/upgrades/apply", "POST", {"ignore_window": True}, admin)
    assert status == 200 and body["version"] == "1.0.0"
    assert call(f"{url}/api/upgrades/rollback", "POST", {}, admin)[0] == 409   # nothing earlier
    entries = [json.loads(x) for x in office.audit_log.read_text().splitlines()]
    assert any(e["tool"] == "upgrade_approve" and e["who"] == "approver" for e in entries)
    assert any(e["tool"] == "upgrade_policy" and not e["ok"] for e in entries)


def test_cli(office, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(office.office_tree.parent))
    a = make_release(tmp_path / "rel", "1.0.0")
    assert cli.main(["upgrade", "policy", "--mode", "approve", "--window", "none", "--as", "ops"]) == 0
    assert cli.main(["upgrade", "stage", str(a), "--version", "1.0.0", "--as", "ops"]) == 0
    pid = capsys.readouterr().out.split(" as ")[1].split(";")[0]
    assert cli.main(["upgrade", "apply", "--now"]) == 2           # not approved yet
    assert cli.main(["upgrade", "approve", pid, "--as", "boss"]) == 0
    assert cli.main(["upgrade", "apply", "--now"]) == 0
    capsys.readouterr()
    assert cli.main(["upgrade", "status"]) == 0
    assert "live:      1.0.0" in capsys.readouterr().out
