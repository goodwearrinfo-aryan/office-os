import json
from pathlib import Path

from office_os.agency import builder

ROOT = Path(__file__).resolve().parents[1]


def test_every_queued_job_is_accepted_whole():
    jobs = json.loads((ROOT / "docs" / "crew-jobs.json").read_text())["jobs"]
    bad = [j.get("key") for j in jobs if not builder._ok_job(j)]
    assert bad == []


def test_a_goal_over_the_limit_is_refused_not_cut():
    job = {"key": "k", "title": "t", "goal": "x" * (builder.MAX_GOAL + 1), "write": ["office_os/agency/k.py"]}
    assert not builder._ok_job(job)
    job["goal"] = "x" * builder.MAX_GOAL
    assert builder._ok_job(job)
