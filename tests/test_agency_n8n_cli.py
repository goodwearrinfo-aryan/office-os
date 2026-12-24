import json

from office_os.agency import __main__ as cli
from office_os.agency import checks, space

from test_agency_n8n_migrate import MAKE, ZAPIER


def test_cli_migrate_writes_workflows_and_asks(office, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("OFFICE_OS_STATE", str(office.state))
    src = tmp_path / "zaps.json"
    src.write_text(json.dumps(ZAPIER))
    assert cli.main(["migrate", str(src), "--out", str(tmp_path / "out"), "--ask"]) == 0
    [item] = json.loads(capsys.readouterr().out)
    wf = json.loads((tmp_path / "out" / "Form-lead-to-Gmail.json").read_text())
    assert wf["name"] == "Form lead to Gmail" and item["report"]["source"] == "zapier"


def test_cli_setup_and_security(tmp_path, capsys):
    assert cli.main(["n8n-setup", str(tmp_path / "n"), "--version", "1.95.3"]) == 0
    capsys.readouterr()
    assert cli.main(["n8n-security", str(tmp_path / "n" / "docker-compose.yml"),
                     "--env", str(tmp_path / "n" / ".env")]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert cli.main(["n8n-setup", str(tmp_path / "n"), "--version", "1.95.3"]) == 1


def test_cli_check_without_n8n_says_so(monkeypatch, capsys):
    monkeypatch.delenv("N8N_URL", raising=False)
    assert cli.main(["n8n-check"]) == 1
    assert "N8N_URL" in capsys.readouterr().err


def test_dashboard_shows_n8n_and_converts(office, tmp_path, monkeypatch):
    monkeypatch.delenv("N8N_URL", raising=False)
    assert "N8N_URL" in space.n8n_check_now(office)["error"]
    assert space.n8n_summary(office)["backups"] == []
    f = tmp_path / "make.json"
    f.write_text(json.dumps(MAKE))
    out = space.migrate_file(office, str(f), ask=True)
    [item] = out["workflows"]
    assert checks.get(office, item["check"])["action"] == "n8n_import"
    assert space.n8n_summary(office)["waiting_on_you"][0].startswith("Import ")
    bad = tmp_path / "bad.json"
    bad.write_text("[1]")
    assert "error" in space.migrate_file(office, str(bad))
