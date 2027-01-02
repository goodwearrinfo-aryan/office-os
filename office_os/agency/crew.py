"""Office's crew: many free NIM workers at once, with one orchestrator handing out the jobs.

The orchestrator looks at each queued job's difficulty and gives it to a lane:
  fast lane   easy jobs (reading an agency's page, summing up checks, wording a reminder).
              One worker per chat model NIM serves to this key, Nemotron first.
  hard lane   build plans. One worker per hard model NIM serves (GLM Flash first, then
              Nemotron Ultra, DeepSeek, Qwen and the rest).
A hard worker with nothing hard to do helps with easy jobs, so no worker sits idle while
work waits. All workers share one rate gate kept under NVIDIA's free limit of about 40
calls a minute, and the brain's daily cap still stops a busy day cleanly.

A job that stops moving (its worker died, or the Space restarted mid-call) is found by
`reap` and put back in the queue for another worker. A hard job that gets stuck twice moves
to the fast lane; after MAX_TRIES it is marked failed. Every step goes into the live log
with the worker's name, so the dashboard shows who is doing what.

The workers only write plans, summaries and drafts. They never send, book, merge or deploy.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional

from . import orchestra
from .brain import BudgetExceeded, Brain, short_name

STALE_AFTER = 900  # seconds: a hard job takes at most about 9 minutes, so 15 means it's stuck
MAX_TRIES = 3
DEFAULT_FAST_WORKERS = 6
DEFAULT_HARD_WORKERS = 6
PLAN_EVERY = 900  # look for new work every 15 minutes
PACE_SLACK = 0.1  # the crew may run this share of the day's calls ahead of the clock
PACE_WAIT = 300   # seconds to wait when it's ahead
REFILL_EVERY = 120  # and every 2 minutes while the queue is empty, so workers don't sit idle
HELP_AFTER = 20  # seconds an easy job waits before a hard worker helps with it, so fast workers go first
LONG_INPUT = 2500  # characters: an "easy" job this long goes to a hard worker

_ROSTER: List[str] = []  # the workers of the last round, for the dashboard
_LIVE: Dict[str, float] = {}  # worker name -> when it last did something, in this process
_LIVE_LOCK = threading.Lock()


def _beat(worker: str) -> None:
    with _LIVE_LOCK:
        _LIVE[worker] = time.time()


def _done(worker: str) -> None:
    with _LIVE_LOCK:
        _LIVE.pop(worker, None)


def live_workers() -> List[str]:
    with _LIVE_LOCK:
        return sorted(_LIVE)


def difficulty(job: Dict[str, Any]) -> str:
    """fast or hard: the job's own mark if it has one, its kind's tier otherwise, and hard for
    an easy kind with a very long input."""
    mark = (job.get("inputs") or {}).get("difficulty")
    if mark in ("fast", "hard"):
        return mark
    tier = orchestra.KINDS.get(job.get("kind", ""), "fast")
    if tier == "fast" and sum(len(str(v)) for v in (job.get("inputs") or {}).values()) > LONG_INPUT:
        return "hard"
    return tier


def sort_queue(settings) -> int:
    """Give every queued job without a lane the lane its difficulty calls for. Returns how many moved."""
    store, moved = orchestra._jobs(settings), 0
    for j in store.all():
        if j["status"] == "queued" and not j.get("lane"):
            want = difficulty(j)
            store.update(j["id"], lambda x, w=want: dict(x, lane=w))
            if want != j["tier"]:
                orchestra.log(settings, j, "queued", f"Orchestrator: {j['title']} goes to the {want} lane")
            moved += 1
    return moved


def reap(settings, now: Optional[float] = None, stale_after: float = STALE_AFTER,
         restart: bool = False) -> List[Dict[str, Any]]:
    """Put stuck jobs back in the queue for another worker. A job counts as stuck when it has run
    longer than `stale_after` and its worker isn't alive in this process (a restart kills them all)."""
    now = time.time() if now is None else now
    alive, store, out = set(live_workers()), orchestra._jobs(settings), []
    for j in store.all():
        if j["status"] != "running" or j.get("worker") in alive:
            continue
        if now - float(j.get("started_at") or 0) < stale_after:
            continue
        tries, worker = int(j.get("tries", 1)), j.get("worker") or "a worker"
        if restart:  # the job did nothing wrong: give it back as it was
            new = store.update(j["id"], lambda x: dict(x, status="queued", worker="",
                                                     tries=max(0, int(x.get("tries", 1)) - 1)))
            out.append(new)
            continue
        if tries >= MAX_TRIES:
            new = store.update(j["id"], lambda x: dict(x, status="failed", finished_at=now,
                                                     error=f"stuck {tries} times; no worker finished it"))
            orchestra.log(settings, j, "failed", f"Orchestrator: {worker} got stuck again; gave up after {tries} tries")
        else:
            move = orchestra.lane(j) == "hard" and tries >= 2
            new = store.update(j["id"], lambda x: dict(x, status="queued", worker="",
                                                     lane="fast" if move else orchestra.lane(x)))
            where = "the fast lane" if move else "the next free worker"
            orchestra.log(settings, j, "queued", f"Orchestrator: {worker} stopped moving on #{j['id']}; "
                                                 f"reassigned to {where}")
        out.append(new)
    return out


def pace(brain, now: Optional[float] = None) -> Dict[str, Any]:
    """Spread the day's calls over the day: by this hour of the UTC day, at most that share of the
    cap (plus a little slack) may be used, so the crew keeps working until midnight."""
    import datetime as dt
    now = time.time() if now is None else now
    t = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    share = (t.hour * 3600 + t.minute * 60 + t.second) / 86400
    used, cap = brain.usage_today()["calls"], max(1, int(getattr(brain, "cap", 200)))
    allowed = int(cap * min(1.0, share + PACE_SLACK))
    return {"ahead": used >= allowed, "used": used, "allowed_now": allowed, "cap": cap}


_LAST_PACE_LOG = [0.0]


def _log_pace(settings, note: str, every: float = 1800) -> None:
    """Say in the live log that the crew is waiting, at most every half hour."""
    if time.time() - _LAST_PACE_LOG[0] >= every:
        _LAST_PACE_LOG[0] = time.time()
        orchestra.log(settings, {"kind": "crew"}, "waiting", note)


def roster(brain: Brain, fast: int, hard: int) -> List[Dict[str, str]]:
    """One worker per model, fast lane then hard lane, named after the model."""
    crew: List[Dict[str, str]] = []
    seen: Dict[str, int] = {}
    for tier, n in (("hard", hard), ("fast", fast)):
        models = brain.worker_models(tier, most=max(n, 1)) if n > 0 else []
        for i in range(n):
            if not models:
                break
            m = models[i % len(models)]
            base = short_name(m)
            seen[base] = seen.get(base, 0) + 1
            crew.append({"name": f"{base} #{seen[base]}", "tier": tier, "model": m})
    return crew


def _sizes(env: Dict[str, str]) -> Dict[str, int]:
    def num(k: str, d: int) -> int:
        try:
            return max(0, min(int(env.get(k, d)), 24))
        except ValueError:
            return d
    return {"fast": num("OFFICE_CREW_FAST", DEFAULT_FAST_WORKERS), "hard": num("OFFICE_CREW_HARD", DEFAULT_HARD_WORKERS)}


def run(settings, env: Optional[Dict[str, str]] = None, seconds: float = 50.0,
        brain_for: Optional[Callable[[Dict[str, str]], Any]] = None, fast: Optional[int] = None,
        hard: Optional[int] = None) -> Dict[str, Any]:
    """One round: sort the queue, free stuck jobs, then let every worker take jobs until the
    queue is empty or `seconds` have passed (a job already started is finished). Returns a summary."""
    import os
    env = dict(os.environ if env is None else env)
    probe = Brain(settings, env=env)
    if not probe.key and brain_for is None:
        return {"ran": 0, "workers": [], "note": "No NVIDIA_API_KEY yet, so the workers can't start."}
    reap(settings)  # free jobs a dead worker left running, even when this round waits
    if brain_for is None and env.get("OFFICE_CREW_PACE", "on").lower() not in ("off", "0", "false"):
        p = pace(probe)
        if p["ahead"]:
            note = (f"Pacing the day's calls: {p['used']} used, {p['allowed_now']} allowed by now "
                    f"(cap {p['cap']}). The crew goes on in a few minutes.")
            _log_pace(settings, note)
            return {"ran": 0, "workers": [], "paced": True, "note": note}
    sizes = _sizes(env)
    crew = roster(probe, sizes["fast"] if fast is None else fast, sizes["hard"] if hard is None else hard)
    sort_queue(settings)
    deadline = time.time() + seconds
    stop = threading.Event()
    counts: Dict[str, int] = {}

    def work(w: Dict[str, str]) -> None:
        wenv = dict(env)
        wenv[f"OFFICE_NIM_{w['tier'].upper()}_MODEL"] = w["model"]
        brain = (brain_for or (lambda e: Brain(settings, env=e)))(wenv)
        has_fast = any(x["tier"] == "fast" for x in crew)
        has_hard = any(x["tier"] == "hard" for x in crew)
        try:
            while not stop.is_set() and time.time() < deadline:
                _beat(w["name"])
                if w["tier"] == "fast":
                    job = orchestra.claim(settings, w["name"], ("fast",))
                    if job is None and not has_hard:  # no hard model works today: fast workers take hard jobs
                        job = orchestra.claim(settings, w["name"], ("hard",))
                else:
                    job = orchestra.claim(settings, w["name"], ("hard",))
                    if job is None:  # nothing hard: help with an easy job the fast workers haven't reached
                        job = orchestra.claim(settings, w["name"], ("fast",),
                                              older_than=HELP_AFTER if has_fast else 0)
                if job is None:
                    return
                if orchestra.lane(job) != w["tier"] and w["tier"] == "fast":
                    orchestra.log(settings, job, "running", f"Orchestrator: no hard model is working today, "
                                                            f"so {w['name']} takes this hard job")
                    tier_env = dict(wenv)
                    tier_env["OFFICE_NIM_HARD_MODEL"] = w["model"]  # its own model answers the hard call
                    brain_now = (brain_for or (lambda e: Brain(settings, env=e)))(tier_env)
                elif orchestra.lane(job) != w["tier"]:
                    orchestra.log(settings, job, "running", f"Orchestrator: {w['name']} had no hard job, "
                                                            f"so it helps with this easy one")
                    tier_env = dict(wenv)
                    tier_env["OFFICE_NIM_FAST_MODEL"] = probe.models["fast"]
                    brain_now = (brain_for or (lambda e: Brain(settings, env=e)))(tier_env)
                else:
                    brain_now = brain
                done = orchestra.run_job(settings, brain_now, job, w["name"])
                counts[w["name"]] = counts.get(w["name"], 0) + 1
                if done.get("status") == "failed" and "cap" in done.get("error", ""):
                    stop.set()  # the day's calls are used up: every worker stops
        except BudgetExceeded:
            stop.set()
        finally:
            _done(w["name"])

    _ROSTER[:] = [w["name"] for w in crew]
    if crew:
        with ThreadPoolExecutor(max_workers=len(crew), thread_name_prefix="office-crew") as pool:
            list(pool.map(work, crew))
    ran = sum(counts.values())
    return {"ran": ran, "workers": [w["name"] for w in crew], "by_worker": counts,
            "stopped_at_cap": stop.is_set(),
            "note": f"{len(crew)} worker(s) ran {ran} job(s). " + orchestra.now_line(settings)}


class Loop:
    """Keeps the crew working in the background of a long-running process (the Space): looks
    for work every PLAN_EVERY seconds, starts due pipelines, and runs rounds back to back."""

    def __init__(self, settings, plan: Callable[[], Any], pipelines: Optional[Callable[[], Any]] = None,
                 env: Optional[Dict[str, str]] = None, idle_wait: float = 30.0,
                 after: Optional[Callable[[Dict[str, Any]], Any]] = None,
                 feed: Optional[Callable[[], Any]] = None):
        self.s, self.plan, self.pipelines, self.env, self.after = settings, plan, pipelines, env, after
        self.feed = feed  # work of its own when the queue is empty, so the crew never sits idle
        self.idle_wait, self.last_plan, self.last = idle_wait, 0.0, {}
        self.thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    def start(self) -> bool:
        if self.thread and self.thread.is_alive():
            return False
        # a fresh process has no live workers: anything still marked running was cut off by a restart
        from . import health
        health.fresh_start(self.s)  # a fresh server has room: no count of full moments carries over
        back = reap(self.s, stale_after=0, restart=True)
        if back:
            orchestra.log(self.s, {"kind": "crew"}, "queued",
                          f"Orchestrator: {len(back)} job(s) were cut off by a restart; back in the queue")
        self._stop.clear()
        self.thread = threading.Thread(target=self._run, name="office-crew-loop", daemon=True)
        self.thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def once(self) -> Dict[str, Any]:
        since = time.time() - self.last_plan
        if since >= PLAN_EVERY or (not self._queued() and since >= REFILL_EVERY):
            try:
                self.plan()
                if self.feed and not self._queued():
                    made = self.feed() or []
                    if made:
                        orchestra.log(self.s, {"kind": "crew"}, "queued",
                                      f"Orchestrator: nothing else waits, so the crew reads {len(made)} part(s) "
                                      "of Office's own code for bugs")
            finally:
                self.last_plan = time.time()
        if self.pipelines:
            try:
                self.pipelines()
            except Exception as exc:  # a broken pipeline never stops the crew
                orchestra.log(self.s, {"kind": "pipeline"}, "failed", f"Scheduled pipelines: {type(exc).__name__}")
        from . import autonomy
        if autonomy.frozen(self.s):  # Freeze: no new work of any kind starts
            self.last = {"ran": 0, "frozen": True, "note": "Office is frozen."}
            return self.last
        from . import health
        try:  # room to work: close leftovers and take fewer jobs when it's tight, restart once if that fails
            health.tick(self.s, dict(self.env), save=(lambda: self.after({"ran": 0, "reason": "restart"}))
                        if self.after else (lambda: None))
        except Exception:  # nosec B110: a failed look never stops the crew
            pass
        if autonomy.slowed(self.s) or health.fewer(self.s):  # after a stall, or while the server is nearly full
            self.last = run(self.s, env=self.env, fast=1, hard=1)
        else:
            self.last = run(self.s, env=self.env)
        if self.after and self.last.get("ran"):
            try:
                self.after(self.last)  # e.g. save the Space's state after work was done
            except Exception:
                pass
        return self.last

    def _queued(self) -> int:
        return sum(1 for j in orchestra._jobs(self.s).all() if j["status"] == "queued")

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                out = self.once()
            except Exception as exc:  # keep going; say what kind of error, never its contents
                orchestra.log(self.s, {"kind": "crew"}, "failed", f"Crew round stopped: {type(exc).__name__}")
                out = {"ran": 0}
            if out.get("paced"):
                self._stop.wait(PACE_WAIT)
            elif out.get("stopped_at_cap"):
                self._stop.wait(1800)  # the day's calls are used up: check again in half an hour
            elif not out.get("ran"):
                self._stop.wait(self.idle_wait)


def status(settings, loop: Optional[Loop] = None) -> str:
    js = orchestra._jobs(settings).all()
    run_ = [j for j in js if j["status"] == "running"]
    q = [j for j in js if j["status"] == "queued"]
    lanes = {t: sum(1 for j in q if orchestra.lane(j) == t) for t in ("fast", "hard")}
    on = "running in the background" if loop and loop.running() else "not running"
    who = ", ".join(f"{j.get('worker') or j.get('model')} on #{j['id']}" for j in run_[:8]) or "nobody"
    team = f"{len(_ROSTER)} workers: {', '.join(_ROSTER)}. " if _ROSTER else ""
    from . import health
    room = health.line(settings)
    return (f"Crew {on}. {team}Busy now: {who}. Waiting: {lanes['hard']} hard, {lanes['fast']} easy. "
            f"Done: {sum(1 for j in js if j['status'] == 'done')}." + (f" {room}" if room else ""))
