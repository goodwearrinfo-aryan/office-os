import subprocess
from urllib import error as urlerror

import pytest

from services import (git_status_manifest, llm_catalog, openalice_clone_manifest, ops_snapshot,
                      polymarket_health, polymarket_manifest, repo_status_manifest)


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "user.name", "t")
    (r / "a.txt").write_text("a")
    git(r, "add", "a.txt")
    git(r, "commit", "-qm", "init")
    return r


def test_git_status(repo, tmp_path):
    s = git_status_manifest.repo_git_status(repo)
    assert s["git_status"] == "ok" and s["branch"] == "main" and s["working_tree"] == "clean"
    (repo / "b.txt").write_text("b")
    assert git_status_manifest.repo_git_status(repo)["dirty"] is True
    missing = git_status_manifest.repo_git_status(tmp_path / "nope")
    assert missing["git_status"] == "unavailable" and missing["exists"] is False


def test_repo_parity(repo, tmp_path, monkeypatch):
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True)
    monkeypatch.setenv("OPENALICE_SOURCE_PATH", str(repo))
    monkeypatch.setenv("OPENALICE_CLONE_PATH", str(clone))
    m = repo_status_manifest.get_repo_status_manifest()
    assert m["in_sync"] is True and m["read_only"] is True
    c = openalice_clone_manifest.get_openalice_clone_manifest()
    assert c["git_status"] == "ok" and c["read_only"] is True


def test_polymarket_manifest_is_paper_only():
    m = polymarket_manifest.get_polymarket_manifest()
    assert m["mode"] == "paper_only" and m["execution_enabled"] is False
    assert m["verification"]["checks"]["live_orders"] is False
    assert {x["provider"] for x in m["models"]} == {r.provider for r in llm_catalog.CANONICAL_ROUTES}
    assert llm_catalog.route("local").wire_model == "qwen2.5:7b"


def test_ops_snapshot():
    s = ops_snapshot.read_ops_snapshot("not a dict", {"h": 1})
    assert s["config"] == {} and s["health"] == {"h": 1}


class FakeResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_polymarket_health_probes(monkeypatch):
    for probe in polymarket_health.PROVIDER_PROBES:
        if probe["key_env"]:
            monkeypatch.delenv(probe["key_env"], raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setattr(polymarket_health, "_load_env", lambda: None)

    def fake_urlopen(req, timeout):
        if "groq" in req.full_url:
            assert req.get_header("Authorization") == "Bearer k"
            return FakeResponse(200)
        raise urlerror.URLError(ConnectionRefusedError())

    monkeypatch.setattr(polymarket_health.urlrequest, "urlopen", fake_urlopen)
    h = polymarket_health.get_live_polymarket_health(force=True)
    p = h["providers"]
    assert p["groq"]["status"] == "connected"
    assert p["cerebras"]["status"] == "no_key"
    assert p["ollama"]["status"] == "unreachable"
    assert h["execution_enabled"] is False and h["data_access"] == "none"
    # cached copy is returned without probing again
    monkeypatch.setattr(polymarket_health.urlrequest, "urlopen",
                        lambda *a, **k: pytest.fail("probed again"))
    assert polymarket_health.get_live_polymarket_health()["providers"] == p


def test_polymarket_health_http_error(monkeypatch):
    def fake(req, timeout):
        raise urlerror.HTTPError(req.full_url, 402, "pay", {}, None)
    monkeypatch.setattr(polymarket_health.urlrequest, "urlopen", fake)
    r = polymarket_health._probe_provider({"name": "x", "url": "http://x", "key_env": None})
    assert r["status"] == "http_error" and r["http_status"] == 402
