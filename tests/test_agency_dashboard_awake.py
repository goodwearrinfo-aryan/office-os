import importlib.util
from pathlib import Path

from office_os.agency import approvers, checks

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    spec = importlib.util.spec_from_file_location("keep_awake", ROOT / ".github" / "scripts" / "keep_awake.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_keep_awake_script(monkeypatch, capsys):
    mod = load_script()
    assert mod.space_host("Aryan11142/office-os_dashboard") == "https://aryan11142-office-os-dashboard.hf.space"
    monkeypatch.delenv("HF_TOKEN", raising=False)
    assert mod.main() == 0 and "isn't set" in capsys.readouterr().out
    calls = []

    def fake(url, token, body=None, method="GET", timeout=60):
        calls.append((method, url))
        if url.endswith("/runtime"):
            return 200, '{"stage": "RUNNING"}'
        if url.endswith("/call/run_jobs"):
            return 200, '{"event_id": "e1"}'
        return 200, 'event: complete\ndata: [{"waiting": 2}]\n'
    monkeypatch.setattr(mod, "call", fake)
    monkeypatch.setenv("HF_TOKEN", "hf_secret")
    monkeypatch.setenv("SPACE_ID", "aryan11142/office-os-dashboard")
    assert mod.main() == 0
    out = capsys.readouterr().out
    assert "hf_secret" not in out and '"waiting": 2' in out
    assert calls[-1][1].endswith("/gradio_api/call/run_jobs/e1")


def test_workflow_is_free_and_waits_for_secrets():
    wf = (ROOT / ".github" / "workflows" / "keep-office-awake.yml").read_text()
    assert 'cron: "*/30 * * * *"' in wf and "runs-on: ubuntu-latest" in wf
    assert "secrets.HF_TOKEN" in wf and "vars.SPACE_ID" in wf and "contents: read" in wf


def test_run_due_notifies_and_counts(office):
    checks.ask(office, "whatsapp", "whatsapp.send", {}, "Reply", risk="low")
    told = []

    class Ch:
        def notify(self, c):
            told.append(c["id"])
    out = approvers.run_due(office, {"telegram": Ch()})
    assert out["waiting"] == 1 and out["notified"] == told and out["channels"] == ["telegram"]
    assert approvers.channels_from_env(office, {}) == {}


def test_space_sync_workflow_only_from_default_branch():
    wf = (ROOT / ".github" / "workflows" / "sync-hf-space.yml").read_text()
    assert "github.ref_name == github.event.repository.default_branch" in wf
    assert "secrets.HF_TOKEN" in wf and "vars.SPACE_ID" in wf and 'repo_type="space"' in wf
    assert "$GITHUB_SHA" in wf and "contents: read" in wf


def test_daily_compare_workflow_only_reads():
    wf = (ROOT / ".github" / "workflows" / "compare-daily.yml").read_text()
    assert "compare-all" in wf and "contents: read" in wf and "GITHUB_STEP_SUMMARY" in wf
