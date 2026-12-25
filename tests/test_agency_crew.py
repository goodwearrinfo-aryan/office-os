"""Office's crew: many free NIM workers at once, handed jobs by difficulty."""
import json
import threading
import time
from pathlib import Path

from office_os.agency import brain as brain_mod, checks, crew, orchestra
from office_os.agency.brain import Brain, BrainError, RateGate, free_endpoint
from office_os.agency.store import agency_root


class Worker:
    """A thread-safe stand-in for the brain: answers by what the job asks, a little slowly."""
    calls = []
    lock = threading.Lock()

    def __init__(self, env, answer=None):
        self.models = {"fast": env.get("OFFICE_NIM_FAST_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b"),
                       "hard": env.get("OFFICE_NIM_HARD_MODEL", "z-ai/glm-5.3-flash")}
        self.key = "nvapi-test"
        self.answer = answer

    def chat(self, messages, tier="fast", purpose="", max_tokens=600, temperature=0.2, thinking=None, limit=None):
        time.sleep(0.02)
        with Worker.lock:
            Worker.calls.append({"purpose": purpose, "tier": tier, "model": self.models[tier],
                                 "thread": threading.current_thread().name})
        if self.answer:
            return self.answer(messages[0]["content"], self.models[tier])
        return "1. Add the file\n2. Test it"


def _queue(office, n_fast=6, n_hard=3):
    for i in range(n_fast):
        orchestra.add(office, "watch", f"Read page {i}", {"agency": f"A{i}", "lines": "new line", "piece": "x"},
                      ref=f"w{i}")
    for i in range(n_hard):
        orchestra.add(office, "upgrade", f"Plan {i}", {"piece": "whatsapp", "goal": f"add thing {i}"}, ref=f"u{i}")


def test_many_workers_share_the_queue_and_no_job_runs_twice(office):
    Worker.calls = []
    _queue(office)
    out = crew.run(office, env={}, seconds=30, brain_for=lambda e: Worker(e), fast=3, hard=2)
    jobs = orchestra.jobs(office, limit=100)
    assert out["ran"] == 9 and all(j["status"] == "done" for j in jobs)
    # each watch job is one call, each plan three (one per step): nothing ran twice
    assert sum(1 for c in Worker.calls if c["purpose"] == "orchestra:watch") == 6
    assert sum(1 for c in Worker.calls if c["purpose"].startswith("orchestra:upgrade")) == 9
    assert len({c["thread"] for c in Worker.calls}) > 1  # really in parallel
    assert len(out["workers"]) == 5 and len(out["by_worker"]) > 1
    log = orchestra.activity(office, limit=200)
    assert all(a.get("worker") for a in log if a["status"] in ("running", "done"))
    # plans went to hard workers, easy jobs to fast ones
    hard_workers = {w for w in out["workers"] if "GLM" in w}
    for j in jobs:
        if j["kind"] == "upgrade":
            assert j["worker"] in hard_workers


def test_a_hard_worker_with_no_hard_job_helps_with_easy_ones(office):
    Worker.calls = []
    _queue(office, n_fast=5, n_hard=0)
    out = crew.run(office, env={}, seconds=30, brain_for=lambda e: Worker(e), fast=0, hard=2)
    assert out["ran"] == 5
    assert all(c["tier"] == "fast" for c in Worker.calls)
    assert any("helps with this easy one" in a["note"] for a in orchestra.activity(office, limit=50))


def test_claims_never_hand_one_job_to_two_workers(office):
    _queue(office, n_fast=20, n_hard=0)
    got, lock = [], threading.Lock()

    def grab(name):
        while True:
            j = orchestra.claim(office, name)
            if j is None:
                return
            with lock:
                got.append(j["id"])
    ts = [threading.Thread(target=grab, args=(f"w{i}",)) for i in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(got) == sorted(set(got)) and len(got) == 20


def test_difficulty_sends_long_or_marked_jobs_to_the_hard_lane():
    assert crew.difficulty({"kind": "watch", "inputs": {"lines": "short"}}) == "fast"
    assert crew.difficulty({"kind": "watch", "inputs": {"lines": "x" * 3000}}) == "hard"
    assert crew.difficulty({"kind": "upgrade", "inputs": {}}) == "hard"
    assert crew.difficulty({"kind": "upgrade", "inputs": {"difficulty": "fast"}}) == "fast"


def test_stuck_jobs_go_to_another_worker_then_the_fast_lane_then_fail(office):
    _queue(office, n_fast=0, n_hard=1)
    j = orchestra.claim(office, "GLM Flash #1")
    later = time.time() + crew.STALE_AFTER + 5
    back = crew.reap(office, now=later)
    assert back[0]["status"] == "queued" and back[0]["lane"] == "hard"  # first time: another hard worker
    assert "reassigned to the next free worker" in orchestra.activity(office)[0]["note"]
    orchestra.claim(office, "GLM Flash #2")
    back = crew.reap(office, now=later)
    assert back[0]["lane"] == "fast"  # stuck twice on hard: the fast lane writes it
    orchestra.claim(office, "Nemotron #1")
    back = crew.reap(office, now=later)
    assert back[0]["status"] == "failed" and "stuck 3 times" in back[0]["error"]
    assert orchestra._jobs(office).get(j["id"])["status"] == "failed"


def test_a_job_whose_worker_is_alive_is_not_taken_away(office):
    _queue(office, n_fast=1, n_hard=0)
    orchestra.claim(office, "Nemotron #9")
    crew._beat("Nemotron #9")
    try:
        assert crew.reap(office, now=time.time() + crew.STALE_AFTER + 5) == []
    finally:
        crew._done("Nemotron #9")


def test_a_reminder_draft_that_changes_the_amount_is_never_kept(office):
    checks.ask(office, "accounting:aging", "reminder.draft",
               {"party": "Mehta Traders", "invoice": "INV-7",
                "text": "Hi, a friendly reminder that invoice INV-7 for ₹12,500.00 was due on 2026-12-01."},
               "Remind Mehta Traders about invoice INV-7 (₹12,500.00, 24 days late)", ref="remind:INV-7")
    made = orchestra.plan(office)
    draft = [j for j in made if j["kind"] == "draft"][0]
    assert draft["inputs"]["amount"] == "₹12,500.00" and draft["inputs"]["days"] == "24"

    def wrong(prompt, model):
        return "Dear Mehta Traders, please pay ₹12,000 for INV-7 soon."
    crew.run(office, env={}, seconds=20, brain_for=lambda e: Worker(e, wrong), fast=2, hard=0)
    j = orchestra._jobs(office).get(draft["id"])
    assert j["status"] == "done" and "₹12,500.00" in j["output"]  # the original wording was kept
    assert j["tries"] == 2
    assert any("handing it to another worker" in a["note"] for a in orchestra.activity(office, limit=50))


def test_a_good_reminder_draft_is_kept(office):
    checks.ask(office, "accounting:aging", "reminder.draft",
               {"party": "Rao & Sons", "invoice": "B-12", "text": "Invoice B-12 for ₹900.00 was due."},
               "Remind Rao & Sons about invoice B-12 (₹900.00, 3 days late)", ref="remind:B-12")
    orchestra.plan(office)
    crew.run(office, env={}, seconds=20, fast=1, hard=0,
             brain_for=lambda e: Worker(e, lambda p, m: "Hi Rao & Sons, a gentle note that B-12 for ₹900.00 is now due."))
    d = [j for j in orchestra.jobs(office) if j["kind"] == "draft"][0]
    assert d["status"] == "done" and d["output"].startswith("Hi Rao & Sons")


def test_finished_plans_get_a_second_opinion(office):
    _queue(office, n_fast=0, n_hard=1)
    crew.run(office, env={}, seconds=20, brain_for=lambda e: Worker(e), fast=1, hard=1)
    made = orchestra.plan(office)
    rev = [j for j in made if j["kind"] == "review"]
    assert len(rev) == 1 and "Add the file" in rev[0]["inputs"]["plan"]
    assert not [j for j in orchestra.plan(office) if j["kind"] == "review"]  # once per plan


def test_one_worker_per_model_nim_serves(office):
    root = Path(agency_root(office))
    root.mkdir(parents=True, exist_ok=True)
    served = ["nvidia/nemotron-3.5-lightning-30b-a3b", "qwen/qwen3-next-80b", "z-ai/glm-5.3-flash",
              "deepseek-ai/deepseek-v4", "meta/llama-3.1-8b-instruct", "nvidia/nv-embed-v2",
              "google/gemma-4-27b", "mistralai/mistral-small-4"]
    (root / "nim-models.json").write_text(json.dumps({"ts": time.time(), "models": served}))
    b = Brain(office, env={"NVIDIA_API_KEY": "nvapi-x"})
    fast = b.worker_models("fast", most=12)
    assert "nvidia/nv-embed-v2" not in fast  # not a chat model
    assert fast[0] == "nvidia/nemotron-3.5-lightning-30b-a3b" and "mistralai/mistral-small-4" in fast
    hard = b.worker_models("hard", most=12)
    assert hard[0] == "z-ai/glm-5.3-flash" and "deepseek-ai/deepseek-v4" in hard
    names = [w["name"] for w in crew.roster(b, fast=4, hard=2)]
    assert len(names) == len(set(names)) == 6


def test_the_brain_only_calls_free_nvidia_models():
    assert free_endpoint("https://integrate.api.nvidia.com/v1/chat/completions")[1] == ""
    assert free_endpoint("http://localhost:8000/v1/chat/completions")[1] == ""
    use, refused = free_endpoint("https://api.openai.com/v1/chat/completions")
    assert use == brain_mod.ENDPOINT and refused == "api.openai.com"
    assert free_endpoint("http://integrate.api.nvidia.com/v1/chat/completions")[1]  # not over https
    assert free_endpoint("https://integrate.api.nvidia.com.evil.example/v1")[1]


def test_a_paid_endpoint_in_the_settings_is_ignored(office):
    b = Brain(office, env={"NVIDIA_API_KEY": "nvapi-x", "OFFICE_NIM_ENDPOINT": "https://api.openai.com/v1/chat/completions"})
    assert b.endpoint == brain_mod.ENDPOINT and b.endpoint_refused == "api.openai.com"


def test_the_rate_gate_keeps_every_worker_under_the_free_limit():
    now = [0.0]
    slept = []

    def sleep(s):
        slept.append(s)
        now[0] += s
    g = RateGate(clock=lambda: now[0], sleep=sleep)
    assert g.wait(2) == 0 and g.wait(2) == 0
    assert g.wait(2) > 59  # the third call in a minute waits for the first to age out
    g.cool(20)
    t0 = now[0]
    g.wait(100)
    assert now[0] - t0 >= 20  # after a 429, everyone pauses


def test_the_background_loop_plans_runs_and_saves(office, monkeypatch):
    saved = []
    monkeypatch.setattr(crew, "run", lambda s, env=None: {"ran": 2, "workers": ["a"]})
    loop = crew.Loop(office, plan=lambda: _queue(office, 1, 0), pipelines=lambda: None, env={},
                     after=lambda r: saved.append(r))
    out = loop.once()
    assert out["ran"] == 2 and saved and orchestra.jobs(office)
    assert "not running" in crew.status(office, loop)


def test_fast_workers_get_fresh_easy_jobs_first_and_the_status_names_the_crew(office):
    Worker.calls = []
    _queue(office, n_fast=4, n_hard=0)
    out = crew.run(office, env={}, seconds=20, brain_for=lambda e: Worker(e), fast=2, hard=2)
    jobs = orchestra.jobs(office, limit=50)
    assert out["ran"] == 4 and all("GLM" not in j["worker"] for j in jobs)  # hard workers left them alone
    line = crew.status(office)
    assert "4 workers:" in line and "GLM Flash #1" in line and "Nemotron" in line
