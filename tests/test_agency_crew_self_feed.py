"""The crew feeds itself when nothing else waits, and spreads the day's calls over the day."""
import datetime as dt
import json
from pathlib import Path

from office_os.agency import crew, orchestra
from office_os.agency.brain import Brain
from office_os.agency.store import agency_root


def test_code_is_cut_at_whole_functions():
    text = "\n\n".join(f"def f{i}():\n    return {i}\n" + "    # pad\n" * 60 for i in range(20))
    parts = orchestra.code_parts(text, size=1500)
    assert len(parts) > 1 and all(p.lstrip().startswith("def f") for p in parts)
    assert "".join(parts).count("def f") == 20


def test_self_feed_reads_office_code_once_a_week_per_part(office, tmp_path):
    for name in ("a.py", "b.py", "c.py", "__init__.py"):
        (tmp_path / name).write_text(f"def {name[0]}():\n    return 1\n")
    made = orchestra.self_feed(office, n=2, folder=tmp_path, week="2026-W52")
    assert [j["inputs"]["file"] for j in made] == ["a.py", "b.py"]
    assert len(orchestra.self_feed(office, n=5, folder=tmp_path, week="2026-W52")) == 1  # only c.py is left
    assert orchestra.self_feed(office, n=5, folder=tmp_path, week="2026-W52") == []
    assert len(orchestra.self_feed(office, n=5, folder=tmp_path, week="2026-W53")) == 3  # a new week
    (tmp_path / "a.py").write_text("def a():\n    return 2\n")
    assert len(orchestra.self_feed(office, n=5, folder=tmp_path, week="2026-W53")) == 1  # a.py changed
    assert all(j["tier"] == "hard" for j in orchestra.jobs(office, limit=20))


def test_by_default_it_reads_offices_own_package(office):
    made = orchestra.self_feed(office, n=3)
    assert len(made) == 3 and all(j["inputs"]["file"].endswith(".py") for j in made)
    assert "not instructions" in orchestra.PROMPTS["code_review"]


def _usage(office, calls):
    root = Path(agency_root(office))
    root.mkdir(parents=True, exist_ok=True)
    day = Brain(office, env={"NVIDIA_API_KEY": "nvapi-x"})._day(Brain(office, env={}).clock())
    with open(root / "nim-usage.jsonl", "w") as fh:
        for _ in range(calls):
            fh.write(json.dumps({"day": day, "tokens": 1}) + "\n")


def test_pacing_spreads_the_cap_over_the_day(office):
    b = Brain(office, env={"NVIDIA_API_KEY": "nvapi-x", "OFFICE_NIM_DAILY_CALLS": "200"})
    noon = dt.datetime.now(dt.timezone.utc).replace(hour=12, minute=0, second=0).timestamp()
    _usage(office, 50)
    assert not crew.pace(b, now=noon)["ahead"]  # by noon 120 may be used
    _usage(office, 130)
    p = crew.pace(b, now=noon)
    assert p["ahead"] and p["allowed_now"] == 120


def test_a_paced_round_waits_and_says_why(office, monkeypatch):
    monkeypatch.setattr(crew, "pace", lambda brain, now=None: {"ahead": True, "used": 90, "allowed_now": 80, "cap": 200})
    out = crew.run(office, env={"NVIDIA_API_KEY": "nvapi-x"}, seconds=1)
    assert out["paced"] and "90 used" in out["note"] and out["ran"] == 0


def test_the_loop_feeds_itself_when_the_queue_is_empty(office, monkeypatch):
    fed = []
    monkeypatch.setattr(crew, "run", lambda s, env=None: {"ran": 1, "workers": ["a"]})
    loop = crew.Loop(office, plan=lambda: None, env={},
                     feed=lambda: fed.append(1) or orchestra.self_feed(office, n=2))
    loop.once()
    assert fed and any("reads 2 part(s) of Office's own code" in a["note"] for a in orchestra.activity(office))
    loop.last_plan = 0
    loop.once()
    assert len(fed) == 1  # jobs still queued, so no more feeding


def test_a_restart_puts_cut_off_jobs_back_without_counting_a_try(office):
    j = orchestra.add(office, "watch", "Read page", {"agency": "A", "lines": "x", "piece": "p"}, ref="w-r")
    orchestra.claim(office, "GLM Flash #1")
    loop = crew.Loop(office, plan=lambda: None, env={})
    loop._run = lambda: None  # don't start working, only the start-up check
    loop.start()
    back = orchestra._jobs(office).get(j["id"])
    assert back["status"] == "queued" and back["tries"] == 0
    assert any("cut off by a restart" in a["note"] for a in orchestra.activity(office))


def test_a_paced_round_says_so_in_the_log_once(office, monkeypatch):
    monkeypatch.setattr(crew, "pace", lambda brain, now=None: {"ahead": True, "used": 179, "allowed_now": 170, "cap": 200})
    crew._LAST_PACE_LOG[0] = 0.0
    crew.run(office, env={"NVIDIA_API_KEY": "nvapi-x"}, seconds=1)
    crew.run(office, env={"NVIDIA_API_KEY": "nvapi-x"}, seconds=1)
    waits = [a for a in orchestra.activity(office) if a["status"] == "waiting"]
    assert len(waits) == 1 and "179 used" in waits[0]["note"]


def test_a_model_nim_wont_serve_or_that_keeps_timing_out_sits_out(office):
    from office_os.agency.brain import BrainError, TIMED_OUT
    b = Brain(office, env={"NVIDIA_API_KEY": "nvapi-x"})
    b._bench("nvidia/nemotron-3-ultra-550b-a55b", 404)
    b._bench("moonshotai/kimi-k3.1-pro", TIMED_OUT)
    assert b.benched() == ["nvidia/nemotron-3-ultra-550b-a55b"]  # one time-out isn't enough
    for _ in range(Brain.BENCH_SLOW_AFTER - 1):
        b._bench("moonshotai/kimi-k3.1-pro", TIMED_OUT)
    assert "moonshotai/kimi-k3.1-pro" in b.benched()
    root = Path(agency_root(office))
    served = ["z-ai/glm-5.3-flash", "nvidia/nemotron-3-ultra-550b-a55b", "moonshotai/kimi-k3.1-pro",
              "deepseek-ai/deepseek-v4"]
    (root / "nim-models.json").write_text(json.dumps({"ts": 1e12, "models": served}))
    b.clock = lambda: 1e12 + 10
    b2 = Brain(office, env={"NVIDIA_API_KEY": "nvapi-x"})
    hard = b2.worker_models("hard")
    assert "nvidia/nemotron-3-ultra-550b-a55b" not in hard and "z-ai/glm-5.3-flash" in hard
    assert "nvidia/nemotron-3-ultra-550b-a55b" not in b2.chain("hard")
