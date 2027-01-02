import json
import time
from pathlib import Path

from office_os.agency import crew, orchestra
from office_os.agency.brain import TIMED_OUT, Brain
from office_os.agency.store import agency_root

SERVED = ["nvidia/nemotron-3.5-lightning-30b-a3b", "google/gemma-3-12b-it", "z-ai/glm-5.3-flash",
          "moonshotai/kimi-k3.1-pro", "nvidia/nemotron-3-ultra-550b-a55b"]


def _brain(office, benched):
    root = Path(agency_root(office))
    root.mkdir(parents=True, exist_ok=True)
    (root / "nim-models.json").write_text(json.dumps({"ts": time.time(), "models": SERVED}))
    b = Brain(office, env={"NVIDIA_API_KEY": "nvapi-x"})
    b.benched_file.write_text(json.dumps(benched))
    return b


def test_a_slow_day_never_leaves_the_hard_lane_empty(office):
    b = _brain(office, {})
    today = b._day(b.clock())
    b.benched_file.write_text(json.dumps({
        "moonshotai/kimi-k3.1-pro": {"slow": 12, "slow_day": today},
        "z-ai/glm-5.3-flash": {"slow": 8, "slow_day": today},
        "nvidia/nemotron-3-ultra-550b-a55b": {"gone_at": time.time()}}))
    assert b.worker_models("hard") == ["z-ai/glm-5.3-flash"]   # the least slow one keeps the lane open
    assert [w["tier"] for w in crew.roster(b, fast=2, hard=2)].count("hard") == 2


def test_an_answer_clears_the_time_outs_in_a_row(office):
    b = _brain(office, {})
    b.bench_in_tests = True
    for _ in range(Brain.BENCH_SLOW_AFTER - 1):
        b._bench("z-ai/glm-5.3-flash", TIMED_OUT)
    assert "z-ai/glm-5.3-flash" not in b.benched()
    b._answered("z-ai/glm-5.3-flash")
    b._bench("z-ai/glm-5.3-flash", TIMED_OUT)
    assert "z-ai/glm-5.3-flash" not in b.benched()          # 1 in a row after an answer, not 4


class Fake:
    def __init__(self, env):
        self.models = {"fast": env.get("OFFICE_NIM_FAST_MODEL", "nemotron"),
                       "hard": env.get("OFFICE_NIM_HARD_MODEL", "glm")}
        self.key, self.used = "nvapi-test", []

    def chat(self, messages, tier="fast", **kw):
        Fake.seen.append((tier, self.models[tier]))
        return "1. Plan it\n2. Test it"


def test_with_no_hard_worker_fast_workers_take_hard_jobs(office):
    Fake.seen = []
    orchestra.add(office, "upgrade", "Plan a thing", {"piece": "x", "goal": "add it"}, ref="u1")
    out = crew.run(office, env={"NVIDIA_API_KEY": "nvapi-x", "OFFICE_CREW_PACE": "off"}, seconds=5,
                   brain_for=lambda e: Fake(e), fast=1, hard=0)
    assert out["ran"] == 1 and orchestra.jobs(office)[0]["status"] == "done"
    assert Fake.seen and all(m != "glm" for _, m in Fake.seen)      # its own fast model answered
    assert any("no hard model is working today" in a["note"] for a in orchestra.activity(office))


def test_a_404_model_never_comes_back_when_the_rest_are_slow(office):
    b = _brain(office, {})
    today = b._day(b.clock())
    b.benched_file.write_text(json.dumps({
        "moonshotai/kimi-k3.1-pro": {"slow": 8, "slow_day": today},
        "z-ai/glm-5.3-flash": {"slow": 12, "slow_day": today},
        "nvidia/nemotron-3-ultra-550b-a55b": {"gone_at": time.time()}}))
    chain = b.chain("hard")
    assert chain and "nvidia/nemotron-3-ultra-550b-a55b" not in chain
    assert b.gone() == ["nvidia/nemotron-3-ultra-550b-a55b"]
    assert b.ready("hard") is False and b.ready("fast") is True
    b.benched_file.write_text(json.dumps({}))
    assert b.ready("hard") is True


def test_a_model_that_refuses_plain_chat_sits_out_the_day(office):
    b = _brain(office, {})
    b.bench_in_tests = True
    for _ in range(Brain.BENCH_REFUSED_AFTER - 1):
        b._bench("nvidia/some-new-31b", 400)
    assert "nvidia/some-new-31b" not in b.benched()
    b._bench("nvidia/some-new-31b", 400)
    assert "nvidia/some-new-31b" in b.benched()


def test_calibration_models_never_get_a_worker(office):
    b = _brain(office, {})
    b.models_file.parent.mkdir(parents=True, exist_ok=True)
    b.models_file.write_text(json.dumps({"models": ["nvidia/ising-calibration-1.5-31b", "nvidia/nemotron-3-nano-30b"],
                                         "at": time.time()}))
    assert not any("ising" in m for m in b.worker_models("fast"))
