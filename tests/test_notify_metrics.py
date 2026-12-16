"""PR 9: desktop notices and /metrics."""
import dataclasses
import plistlib
import sqlite3
import time

from office_os import __main__ as cli
from office_os import auth, metrics, notify, service
from tests.test_api import call, live  # noqa: F401


def collect():
    sent = []
    return sent, (lambda title, text: sent.append((title, text)))


def test_items_cover_every_kind(office):
    keys = [i["key"] for i in notify.items(office)]
    assert keys[0] == "approval:1"
    assert any(k.startswith("failed:t-failed:") for k in keys)
    assert "stuck:t-stuck" in keys
    assert not any("t-failed-old" in k for k in keys)


def test_each_item_is_shown_once(office):
    sent, send = collect()
    fresh = notify.run_once(office, send)
    assert len(fresh) == 3 and len(sent) == 3
    assert sent[0][0] == "Duet request #1" and "Paper order on market X" in sent[0][1]
    assert (office.state / "notified.json").stat().st_mode & 0o777 == 0o600
    sent2, send2 = collect()
    assert notify.run_once(office, send2) == [] and sent2 == []
    # a new request shows up on the next run, alone
    conn = sqlite3.connect(office.brain_db)
    conn.execute("INSERT INTO approvals(kind,summary,requested_by,created_at) VALUES"
                 "('order','Second order','trader',?)", (time.time(),))
    conn.commit(); conn.close()
    sent3, send3 = collect()
    notify.run_once(office, send3)
    assert sent3 == [("Duet request #3", "Second order (asked by trader)")]


def test_dry_run_marks_nothing(office):
    sent, send = collect()
    assert len(notify.run_once(office, send, dry_run=True)) == 3 and sent == []
    assert not (office.state / "notified.json").exists()


def test_too_many_become_one_summary(office, monkeypatch):
    monkeypatch.setattr(notify, "MAX_PER_RUN", 1)
    sent, send = collect()
    notify.run_once(office, send)
    assert len(sent) == 2 and sent[-1][0] == "Office OS" and "2 more" in sent[-1][1]


def test_macos_sender_passes_text_as_arguments(monkeypatch):
    seen = {}
    monkeypatch.setattr(notify.subprocess, "run", lambda cmd, **kw: seen.setdefault("cmd", cmd))
    notify.macos_sender('Title "x"', 'do shell script "rm -rf ~"')
    cmd = seen["cmd"]
    assert cmd[0] == "osascript" and cmd[-2:] == ['Title "x"', 'do shell script "rm -rf ~"']
    assert all("rm -rf" not in part for part in cmd[:-2])


def test_metrics_text(office):
    text = metrics.render(office)
    assert "# TYPE office_os_up gauge" in text
    assert 'office_brain_tasks{status="FAILED"} 2' in text
    assert 'office_needs_you{kind="approvals"} 1' in text
    assert 'office_needs_you{kind="stuck"} 1' in text
    assert 'office_os_check{name="brain_db"} 1' in text
    assert "Paper order" not in text and "Model down" not in text  # numbers only
    for line in text.splitlines():
        assert line.startswith("#") or len(line.rsplit(" ", 1)) == 2


def test_metrics_without_brain(tmp_path):
    from office_os import config
    text = metrics.render(config.load({"HOME": str(tmp_path)}))
    assert "office_os_up 0" in text and 'office_os_check{name="brain_db"} 0' in text


def test_live_metrics(office, live):  # noqa: F811
    status, body, headers = call(live(office) + "/metrics")
    assert status == 200 and headers["Content-Type"].startswith("text/plain")
    assert b"office_os_up" in body


def test_live_metrics_need_token_beyond_loopback(office, live):  # noqa: F811
    tok = auth.add_token(office, "prom", "read")
    base = live(dataclasses.replace(office, host="0.0.0.0"))
    assert call(base + "/metrics")[0] == 401
    assert call(base + "/metrics", headers={"Authorization": "Bearer " + tok})[0] == 200


def test_notify_plist(tmp_path):
    p = plistlib.loads(service.render_notify(30, "/usr/bin/python3", home=tmp_path).encode())
    assert p["Label"] == "com.aryan.office-os.notify"
    assert p["ProgramArguments"][-1] == "notify" and p["StartInterval"] == 60


def test_cli_notify_and_metrics(office, capsys, monkeypatch):
    monkeypatch.setattr(cli.config, "load", lambda *a, **k: office)
    assert cli.main(["notify", "--dry-run"]) == 0
    assert "Duet request #1" in capsys.readouterr().out
    assert cli.main(["notify", "--print"]) == 0
    assert "Task stuck" in capsys.readouterr().out
    assert cli.main(["notify", "--print"]) == 0
    assert "Nothing new needs you." in capsys.readouterr().out
    assert cli.main(["metrics"]) == 0
    assert "office_os_up" in capsys.readouterr().out
