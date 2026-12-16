import os
import subprocess
import sys
from pathlib import Path

import pytest

from office_os import api, config, digest
from office_os.brain import BrainReader

ROOT = Path(__file__).resolve().parents[1]


def test_search(office):
    br = BrainReader(office.brain_db)
    assert [t["task_id"] for t in br.search_tasks("sweeper")] == ["t-running"]
    assert {t["task_id"] for t in br.search_tasks("BOOM")} == {"t-failed", "t-failed-old"}
    assert br.search_tasks("100%") == []      # % is literal, not a wildcard
    assert br.search_tasks("a_b") == []       # _ is literal too
    with pytest.raises(ValueError):
        br.search_tasks("x")


def test_search_route(office):
    status, body = api.route(office, "GET", "/api/search", {"q": "report"}, None)
    assert status == 200 and body[0]["task_id"] == "t-done"
    assert api.route(office, "GET", "/api/search", {"q": ""}, None)[0] == 400


def test_digest_content(office):
    text = digest.build(office)
    assert text.startswith("# Office digest")
    assert "stuck_tasks" in text
    assert "Approval #1 (order): Paper order on market X" in text
    assert "Failed: Model down" in text and "Ancient failure" not in text
    assert "| librarian | 1 | 0 |" in text
    assert "## Mini worker" in text and "_Latest Duet brief: 2026-12-16._" in text


def test_digest_without_brain(tmp_path):
    text = digest.build(config.load({"HOME": str(tmp_path)}))
    assert "Can't read the brain database" in text and "## Mini worker" in text


def test_digest_cli_writes_file(office, tmp_path):
    out = tmp_path / "d.md"
    env = dict(os.environ, HOME=str(office.office_tree.parent), PYTHONPATH=str(ROOT))
    r = subprocess.run([sys.executable, "-m", "office_os", "digest", "--out", str(out)],
                       capture_output=True, text=True, env=env, timeout=30, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert out.read_text().startswith("# Office digest")
    r = subprocess.run([sys.executable, "-m", "office_os", "search", "x"],
                       capture_output=True, text=True, env=env, timeout=30, cwd=tmp_path)
    assert r.returncode == 2 and "at least 2" in r.stderr


def test_digest_route(office):
    status, body = api.route(office, "GET", "/api/digest", {"hours": "12"}, None)
    assert status == 200 and "## Last 12 hours" in body["markdown"]
