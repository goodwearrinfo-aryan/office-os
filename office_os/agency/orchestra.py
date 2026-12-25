"""Put the free NIM models to work, and keep a live log of what each one does.

Jobs come from what Office already knows:
  upgrade   a gap against the agencies (or, for a piece that's ahead, the next
            upgrade): GLM Flash, the hard tier, writes a short build plan
  watch     new lines on an agency's page: Nemotron, the fast tier, says
            whether they're a new service and what it means for Office
  triage    checks waiting on a person: Nemotron sums up what's waiting and
            what looks risky

The models only write: plans, summaries and advice, kept with the job and
shown on the dashboard. They never send, book, merge or deploy anything.
Every call counts against the brain's daily cap, so a busy day stops cleanly.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import checks, comparison
from .brain import TIMED_OUT, BrainError, BudgetExceeded, redact
from .store import Store, agency_root

KINDS = {"upgrade": "hard", "watch": "fast", "triage": "fast"}
MAX_OUT = 4000
QUICK_TOKENS = 350  # the quick try: least thinking, so a small cap is plenty
QUICK_LIMIT = 120  # seconds for the quick try (NVIDIA's gateway cuts calls at about 5 minutes)
HARD_TOKENS = 400  # a 5-line plan fits; a smaller cap helps the hard model finish in time

PROMPTS = {
    "upgrade": ("You are Office's lead engineer. Office is an open-source automation suite (Python, standard "
                "library, NVIDIA NIM models). Write a build plan of at most 5 numbered steps, one line each, "
                "under 120 words in all, to {goal} in the {piece} piece. Name the files and tests to add. "
                "Plain words, no code. Answer straight away; don't think aloud."),
    "watch": ("An automation agency, {agency}, added these lines to its public page:\n{lines}\n"
              "In two sentences: is this a new service, and does Office's {piece} piece need an upgrade to match?"),
    "triage": ("These actions wait for the owner's yes:\n{items}\nIn three short lines: what is waiting, "
               "which one looks riskiest and why, and which can wait."),
}


def _jobs(settings) -> Store:
    return Store(agency_root(settings), "jobs")


def _log_path(settings) -> Path:
    return Path(agency_root(settings)) / "activity.jsonl"


def log(settings, job: Dict[str, Any], status: str, note: str, model: str = "") -> None:
    p = _log_path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a") as fh:
        fh.write(json.dumps({"ts": time.time(), "job": job.get("id"), "kind": job.get("kind"),
                             "model": model, "status": status, "note": note[:300]}) + "\n")


def activity(settings, limit: int = 50) -> List[Dict[str, Any]]:
    try:
        lines = _log_path(settings).read_text().splitlines()[-limit:]
    except OSError:
        return []
    out = []
    for ln in reversed(lines):
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def add(settings, kind: str, title: str, inputs: Dict[str, Any], ref: str) -> Optional[Dict[str, Any]]:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    store = _jobs(settings)
    if any(j.get("ref") == ref and j["status"] in ("queued", "running", "done") for j in store.all()):
        return None  # already planned or done
    job = store.add({"kind": kind, "title": title, "inputs": inputs, "ref": ref, "status": "queued",
                     "tier": KINDS[kind], "output": "", "model": "", "error": ""})
    log(settings, job, "queued", title)
    return job


def plan(settings, watch_results: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Queue the jobs Office should give the models now. Returns the new ones."""
    made = list(requeue_fallbacks(settings))
    for piece in comparison.THEIRS:
        s = comparison.score(piece, comparison.evidence_tests(piece))
        if s["gaps"]:
            for g in s["gaps"]:
                made.append(add(settings, "upgrade", f"Plan how {piece} gets {g['what']}",
                                {"piece": piece, "goal": f"add {g['what']} (offered by {g['who']})"},
                                ref=f"upgrade:{piece}:{g['feature']}"))
        else:
            made.append(add(settings, "upgrade", f"Plan the next upgrade for {piece}",
                            {"piece": piece, "goal": "add one feature none of the agencies offer yet, "
                             "that a small Indian business would pay for"},
                            ref=f"upgrade:{piece}:next:{time.strftime('%Y-%m-%d')}"))
    for w in watch_results or []:
        if w.get("new"):
            made.append(add(settings, "watch", f"Read what's new on {w['agency']}'s page",
                            {"agency": w["agency"], "lines": "\n".join(w["new"][:15]), "piece": "whole suite"},
                            ref=f"watch:{w['agency']}:{hash(tuple(w['new']))}"))
    waiting = checks.listing(settings, checks.PENDING)
    if waiting:
        made.append(add(settings, "triage", f"Sum up the {len(waiting)} check(s) waiting on you",
                        {"items": "\n".join(f"#{c['id']} ({c['risk']}): {c['summary'][:160]}" for c in waiting[:20])},
                        ref=f"triage:{','.join(str(c['id']) for c in waiting[:20])}"))
    return [m for m in made if m]


STEPS = 3  # a hard plan is written one step per call, so each call is small enough to finish
STEP_TOKENS = 300
STEP_LIMIT = 120  # seconds per step
STEP_PROMPT = ("You are Office's lead engineer. Office is an open-source automation suite (Python, standard "
               "library, NVIDIA NIM models). The goal: {goal} in the {piece} piece.\n{so_far}"
               "Write step {n} of {total} only: one line under 25 words that names the file or test to add. "
               "Plain words, no code, no other text.")


def plan_in_steps(settings, brain, job: Dict[str, Any], model: str) -> str:
    """Write a build plan one step per call. If a later step doesn't come back in time, the
    steps already written are kept; only a failed first step counts as a failure."""
    steps: List[str] = []
    for n in range(1, STEPS + 1):
        so_far = ("Steps so far:\n" + "\n".join(steps) + "\n") if steps else ""
        prompt = STEP_PROMPT.format(so_far=so_far, n=n, total=STEPS, **job["inputs"])
        t0 = time.time()
        try:
            line = brain.chat([{"role": "user", "content": prompt}], tier="hard",
                              purpose=f"orchestra:upgrade:step{n}", max_tokens=STEP_TOKENS, limit=STEP_LIMIT)
        except BrainError as exc:
            if not steps or isinstance(exc, BudgetExceeded):
                raise
            log(settings, job, "running", f"step {n} didn't come back ({redact(str(exc), getattr(brain, 'key', ''))}"
                f" after {time.time() - t0:.0f} s); keeping {len(steps)} step(s)", model)
            break
        text = " ".join(line.strip().splitlines()[:1]).strip() or "(no words)"
        text = re.sub(r"^\s*(step\s*)?\d+[.):]\s*", "", text, flags=re.I)
        steps.append(f"{n}. {text}")
        log(settings, job, "running", f"{getattr(brain, 'models', {}).get('hard', model)} wrote step {n} "
            f"in {time.time() - t0:.0f} s", model)
    return "\n".join(steps)


def run_next(settings, brain) -> Optional[Dict[str, Any]]:
    """Give the oldest queued job to its model. Returns the finished job, or None if nothing waits."""
    store = _jobs(settings)
    queued = [j for j in store.all() if j["status"] == "queued"]
    if not queued:
        return None
    job = queued[0]
    model = getattr(brain, "models", {}).get(job["tier"], job["tier"])
    store.update(job["id"], lambda j: dict(j, status="running", started_at=time.time(), model=model))
    log(settings, job, "running", f"{model} is working on: {job['title']}", model)
    prompt = PROMPTS[job["kind"]].format(**{k: v for k, v in job["inputs"].items()})
    key = getattr(brain, "key", "")
    used_tier = job["tier"]
    started = time.time()

    def took() -> str:
        return f"{time.time() - started:.0f} s"
    failure: Optional[BrainError] = None
    try:
        if job["kind"] == "upgrade" and used_tier == "hard":
            out = plan_in_steps(settings, brain, job, model)
        else:
            out = brain.chat([{"role": "user", "content": prompt}], tier=used_tier,
                             purpose=f"orchestra:{job['kind']}",
                             max_tokens=HARD_TOKENS if used_tier == "hard" else 250)
    except BrainError as exc:
        out, failure = None, exc
    if failure is not None and used_tier == "hard" and failure.code == TIMED_OUT \
            and "still thinking" in str(failure) and not isinstance(failure, BudgetExceeded):
        # the hard model ran out of time while thinking: ask it again in quick mode, for a short plan
        log(settings, job, "running", f"{model} stopped after {took()} ({redact(str(failure), key)}); "
            f"asking {model} again for a quick plan without thinking first", model)
        started = time.time()
        try:
            out = brain.chat([{"role": "user", "content": prompt}], tier="hard", thinking=False,
                             purpose=f"orchestra:{job['kind']}:quick", max_tokens=QUICK_TOKENS, limit=QUICK_LIMIT)
            failure = None
        except BrainError as exc:
            failure = exc
    if failure is not None:
        err = redact(str(failure), key)
        if used_tier == "hard" and not isinstance(failure, BudgetExceeded):
            # the hard model took too long or failed: let Nemotron write a shorter version instead
            fast = getattr(brain, "models", {}).get("fast", "fast")
            log(settings, job, "running", f"{model} stopped after {took()} ({err}); {fast} is writing it instead",
                fast)
            used_tier, model = "fast", fast
            started = time.time()
            try:
                out = brain.chat([{"role": "user", "content": prompt}], tier="fast",
                                 purpose=f"orchestra:{job['kind']}:fallback", max_tokens=400)
            except BrainError as exc2:
                err = redact(f"{err}; then {exc2} after {took()}", key)
                done = store.update(job["id"], lambda j: dict(j, status="failed", error=err, finished_at=time.time()))
                log(settings, job, "failed", err, model)
                return done
        else:
            err = f"{err} after {took()}"
            done = store.update(job["id"], lambda j: dict(j, status="failed", error=err, finished_at=time.time()))
            log(settings, job, "failed", err, model)
            return done
    model = getattr(brain, "models", {}).get(used_tier, model)  # the model that answered
    text = redact(out.strip(), key)[:MAX_OUT]
    fell_back = used_tier != job["tier"]
    done = store.update(job["id"], lambda j: dict(
        j, status="done", output=text, model=model, finished_at=time.time(), fell_back=fell_back,
        hard_tries=int(j.get("hard_tries", 0)) + (1 if job["tier"] == "hard" else 0)))
    first = text.splitlines()[0] if text else "(no words)"
    log(settings, job, "done", f"{model} finished in {took()}: {first}", model)
    return done


MAX_HARD_TRIES = 3  # a plan Nemotron had to write goes back to the hard model at most this many times


def wrote_by_fallback(job: Dict[str, Any], fast_models=()) -> bool:
    """True if a hard job was finished by the fast tier instead. Jobs from before the
    fell_back mark are recognised by the model that answered."""
    if job.get("tier") != "hard" or job.get("status") != "done":
        return False
    if "fell_back" in job:
        return bool(job["fell_back"])
    from .brain import DEFAULT_FAST, DEFAULT_FAST_FALLBACKS
    return job.get("model", "") in set((DEFAULT_FAST,) + DEFAULT_FAST_FALLBACKS + tuple(fast_models))


def requeue_fallbacks(settings, fast_models=(), force: bool = False) -> List[Dict[str, Any]]:
    """Give plans that Nemotron wrote in the hard model's place back to the hard model.

    Nemotron's plan is kept (as `fallback_output`) and shown until the hard model's arrives.
    Without `force`, a plan goes back at most MAX_HARD_TRIES times, so a hard model that never
    finishes doesn't use up the day's calls; the dashboard's "Re-run with ..." button passes force."""
    store, again = _jobs(settings), []
    for job in store.all():
        if not wrote_by_fallback(job, fast_models):
            continue
        if not force and int(job.get("hard_tries", 1)) >= MAX_HARD_TRIES:
            continue
        j = store.update(job["id"], lambda j: dict(
            j, status="queued", fallback_output=j.get("output", ""), fell_back=False, error=""))
        log(settings, j, "queued", f"Back to {j['tier']} tier: {j['title']}")
        again.append(j)
    return again


def jobs(settings, limit: int = 30) -> List[Dict[str, Any]]:
    return list(reversed(_jobs(settings).all()))[:limit]


def now_line(settings) -> str:
    """One plain sentence on what the models are doing right now."""
    js = _jobs(settings).all()
    running = [j for j in js if j["status"] == "running"]
    queued = [j for j in js if j["status"] == "queued"]
    done = [j for j in js if j["status"] == "done"]
    if running:
        j = running[-1]
        return f"{j['model'] or j['tier']} is working on: {j['title']}. {len(queued)} more waiting, {len(done)} done."
    if queued:
        return f"{len(queued)} job(s) waiting for a model, {len(done)} done."
    return f"The models are idle. {len(done)} job(s) done so far."
