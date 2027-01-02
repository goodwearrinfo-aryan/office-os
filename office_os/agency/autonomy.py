"""Office working by itself: it finds its next jobs, heals stalls, and writes a daily summary.

One rule file, autonomy_rules.json, says what Office may do alone and what always waits for
the owner's own yes. Freeze (killswitch.py) stops everything at once. The level
("ask", "normal" or "most", from the dashboard's "How much Office does by itself" or
OFFICE_AUTONOMY) only moves things inside the "alone" list: nothing in "always_ask" ever
becomes allowed, whatever the level, the environment or a job says.

Each planning round, tick() does three things:
- finds work: when fewer than LOW build jobs wait, it adds up to the day's cap of its own
  jobs: first a fresh try of builds that failed for a known cause (with that cause as a
  hint), then tests for agency modules that have none. Duplicates are skipped by key.
- heals: when jobs wait but no build has finished for STALL_AFTER seconds, or the last
  builds failed with model refusals or "resource temporarily unavailable", it hands stuck
  jobs on, slows the crew down for a while, and records why.
- reports: one short summary of the day, kept in the state folder for the dashboard.
Nothing here sends to anyone, pays, deletes, merges into main or publishes.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

RULES_FILE = Path(__file__).with_name("autonomy_rules.json")
REPO = Path(__file__).resolve().parents[2]
LOW = 5               # fewer queued builds than this, and Office finds its own freely
SHARE = 10            # with a long queue, still one own job in every SHARE waiting ones
COUNCIL_EVERY = 3600  # the council proposes new jobs from the goals at most this often
GOALS = [  # the owner may change these in the app; customer names and prices stay in private data
    "Top goal: Office so good that strangers give it 20,000 real GitHub stars",
    "January: the morning trading check done right five days in a row, with no fix from Claude",
    "January: the Office app opens and works on the owner's phone",
    "January: builds that really pass, judged by hidden tests",
    "February: one agency on a free two-week pilot, on a model whose terms allow customers",
    "March: three agencies paying each month",
    "Assistant habits, each proved by a check: proof before done (no check means not checked); a handover note that the next worker finishes from; one question list with suggested answers, never asking twice; short reports, result first, under 40 words; honest about limits, passing to a stronger model after set failed tries; every fixed fault leaves a test that failed before; next job picked by the owner's goals and deadlines, with a one-line why; every change has a way back, and what can't be undone waits for the owner. Check what already exists first and propose jobs only for what is missing",
    "The 100 ideas are goals, not jobs: check each against what exists and the build list before proposing a job for the missing part only, starting with idea 1 (self-fix loop), 11 (try it in the browser), 21 (one goal in, finished work out), 31 (undo everything) and 41 (order to cash)",
]
QUALITY_GOAL = GOALS[3]
GOALS_VERSION = "2026-12-31-ideas"  # what retries and missing tests serve
REACHES_PEOPLE = re.compile(r"\b(send|sends|sending|post|posts|posting|publish|email|e-mail|whatsapp|sms|tweet|message (?:a|the) (?:client|customer|agency))\b", re.I)
STALL_AFTER = 3600    # jobs wait and nothing finished for an hour: a stall
SLOW_FOR = 1800       # how long the crew stays slowed after a stall
REFUSALS = re.compile(r"answered 4\d\d|Errno 11|Resource temporarily unavailable|every \w+ model was tried")


class NeedsYes(PermissionError):
    pass


def rules() -> Dict[str, Any]:
    return json.loads(RULES_FILE.read_text())


def level(settings, env: Optional[Dict[str, str]] = None) -> str:
    """The level the owner chose: the dashboard's setting first, then OFFICE_AUTONOMY."""
    r = rules()
    e = os.environ if env is None else env
    saved = _read(settings, "level.json").get("level")
    lv = str(saved or e.get("OFFICE_AUTONOMY") or r["default_level"]).strip().lower()
    return lv if lv in r["levels"] else r["default_level"]


def set_level(settings, lv: str, by: str) -> str:
    r = rules()
    if lv not in r["levels"]:
        raise ValueError(f"the level must be one of {', '.join(r['levels'])}")
    _write(settings, "level.json", {"level": lv, "by": by, "at": time.time()})
    return lv


def switch(settings):
    from .killswitch import Switch
    return Switch(str(_root(settings) / "freeze.json"))


def frozen(settings) -> bool:
    return switch(settings).frozen()


def may(settings, action: str, env: Optional[Dict[str, str]] = None) -> bool:
    """May Office do `action` by itself right now? Never for anything in always_ask, never while frozen."""
    r = rules()
    if action in r["always_ask"] or action not in r["alone"] or frozen(settings):
        return False
    return r["levels"][level(settings, env)].get(action, True) is not False


def require(settings, action: str, env: Optional[Dict[str, str]] = None) -> None:
    if not may(settings, action, env):
        raise NeedsYes(f"{action} waits for the owner's own yes")


# --- state ---
def _root(settings) -> Path:
    from .store import agency_root
    p = Path(agency_root(settings)) / "autonomy"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _read(settings, name: str) -> Dict[str, Any]:
    try:
        return json.loads((_root(settings) / name).read_text())
    except (OSError, ValueError):
        return {}


def _write(settings, name: str, data: Dict[str, Any]) -> None:
    path = _root(settings) / name
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, path)


def _day(now: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(now))


# --- finding work ---
def _key(job: Dict[str, Any]) -> str:
    parts = str(job.get("ref") or "").split(":")
    return parts[1] if len(parts) > 2 and parts[0] == "build" else ""


def ideas(jobs: List[Dict[str, Any]], modules: List[str], tests: List[str]) -> List[Dict[str, Any]]:
    """Office's own next build jobs, best first, with nothing that repeats work already planned."""
    from . import smart
    live = {_key(j) for j in jobs if j.get("kind") == "build" and j["status"] in ("queued", "running")}
    passed = {_key(j) for j in jobs if j.get("kind") == "build" and j["status"] == "done"}
    out, seen = [], set()
    failed = sorted((j for j in jobs if j.get("kind") == "build" and j["status"] == "failed"),
                    key=lambda j: -float(j.get("finished_at") or 0))
    advice = {name: tip for name, _, tip in smart.CAUSES}
    for j in failed:
        if j.get("stop"):  # the owner stopped it, so it isn't Office's to start again
            continue
        k = _key(j)
        tail = str((j.get("partial") or {}).get("tail") or j.get("error") or "")
        c = smart.cause(tail)
        if not k or k in live or k in passed or k in seen or c not in advice or c == "scripts":
            continue
        inp = j.get("inputs") or {}
        if not inp.get("goal") or not inp.get("write"):
            continue
        seen.add(k)
        out.append({"key": k, "title": str(j.get("title") or k)[:110], "why": f"failed before ({c}); goal: {QUALITY_GOAL}",
                    "write": list(inp["write"]), "show": list(inp.get("show") or []),
                    "goal": (str(inp["goal"]) + f" An earlier try failed because of this, so: {advice[c]}.")[:4000]})
    tested = {Path(t).stem[len("test_agency_"):] for t in tests if Path(t).name.startswith("test_agency_")}
    for m in modules:
        name = Path(m).stem
        if name.startswith("_") or any(name in t for t in tested) or f"tests-{name}" in live | passed | seen:
            continue
        seen.add(f"tests-{name}")
        out.append({"key": f"tests-{name}", "title": f"Tests for {name}.py, which has none", "why": f"no tests; goal: {QUALITY_GOAL}",
                    "write": [f"tests/test_agency_{name}_auto.py"], "show": [m],
                    "goal": (f"Write tests/test_agency_{name}_auto.py: 3 to 6 pytest tests for the public functions "
                             f"of {m}, which has no tests yet. Read the module shown; test only what it really "
                             "does, with made-up data and fake callables. Don't change the module.")})
    return out


# --- goals and the council ---
def goals(settings) -> List[str]:
    """The owner's goals for Office, as he wrote them in the app (or the starting list)."""
    data = _read(settings, "goals.json")
    got = data.get("goals")
    if data.get("by") != "owner" and data.get("version") != GOALS_VERSION:
        return list(GOALS)  # goals not written by the owner give way to a newer starting list
    return [str(g).strip() for g in got if str(g).strip()][:12] if isinstance(got, list) else list(GOALS)


def set_goals(settings, lines: List[str], by: str = "owner") -> List[str]:
    clean = [str(g).strip()[:200] for g in lines if str(g).strip()][:12]
    _write(settings, "goals.json", {"goals": clean, "by": by, "at": time.time(), "version": GOALS_VERSION})
    return clean


COUNCIL_PROMPT = """You are Office's council. Office is an open-source automation suite for small Indian businesses,
built by free worker models. Propose up to 2 small build jobs that move these goals forward, the top goal first:
{goals}

Speak for each of Office's teams (Product, Engineering, Quality, Operations, Growth, Training) and keep only the
best: work that a stranger trying Office for the first time would notice, in their first ten minutes. Quality
comes first: today most builds fail, so prefer one small job that will surely pass over two big ones. In each
job's "goal", say in one sentence how it helps that stranger.

Modules that exist: {modules}
Jobs already planned or done (don't repeat them): {planned}

Each job writes at most 2 new files (one module under office_os/agency/ and its test under tests/), standard
library only, testable with fake data. Nothing may send, post, publish, pay or delete: anything that would reach a
person is a draft that waits for the owner's yes. Answer with JSON only, a list of objects:
[{{"key": "short-kebab-name", "title": "...", "goal_served": "one goal from the list", "write": ["office_os/agency/x.py", "tests/test_agency_x.py"], "goal": "what to build and what the tests check"}}]
"""

CHECK_PROMPT = """You check a proposed build job for Office before it is queued. Answer with one line starting
OK or NO and the reason. Say NO if it repeats planned work, isn't useful for the goal it names, can't be tested with
fake data, or would send, post, publish, pay or delete anything rather than make a draft.

Goal it serves: {served}
Job: {title}
Files: {write}
What to build: {goal}
Already planned: {planned}"""


def council(settings, propose: Callable[[str], str], check: Callable[[str], str], jobs: List[Dict[str, Any]],
            modules: List[str], now: float) -> List[Dict[str, Any]]:
    """Ask the council for jobs against the goals; a second, different model checks each one."""
    from . import builder
    from .automerge import PROTECTED
    last = float(_read(settings, "council.json").get("at") or 0)
    if now - last < COUNCIL_EVERY:
        return []
    _write(settings, "council.json", {"at": now})
    planned = sorted({_key(j) for j in jobs if _key(j)})
    gl = goals(settings)
    try:
        raw = propose(COUNCIL_PROMPT.format(goals="\n".join(f"- {g}" for g in gl),
                                            modules=", ".join(Path(m).stem for m in modules)[:3000],
                                            planned=", ".join(planned)[:3000]))
        m = re.search(r"\[.*\]", raw or "", re.S)
        items = json.loads(m.group(0)) if m else []
    except Exception:  # nosec B110: no proposals this round
        return []
    out = []
    for it in items[:2] if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        key = re.sub(r"[^a-z0-9-]+", "-", str(it.get("key") or "").lower()).strip("-")[:40]
        job = {"key": key, "title": str(it.get("title") or key)[:110], "goal": str(it.get("goal") or "")[:3500],
               "write": [str(w) for w in (it.get("write") or [])][:2], "show": [],
               "served": str(it.get("goal_served") or "")[:200]}
        if (not key or key in planned or not builder._ok_job(job) or job["served"] not in gl
                or any(not (w.startswith("office_os/agency/") or w.startswith("tests/test_")) for w in job["write"])
                or any(w in PROTECTED or (REPO / w).exists() for w in job["write"])  # new files only
                or REACHES_PEOPLE.search(job["goal"]) and "draft" not in job["goal"].lower()):
            continue
        try:
            verdict = str(check(CHECK_PROMPT.format(served=job["served"], title=job["title"], write=", ".join(job["write"]),
                                                    goal=job["goal"], planned=", ".join(planned)[:2000])) or "")
        except Exception:  # nosec B110: an unchecked job is never queued
            continue
        if not verdict.strip().upper().startswith("OK"):
            continue
        job["goal"] += (" Anything that would reach a person is only a draft that waits for the owner's yes. "
                        "Standard library only, every outside call injected, made-up data in tests, say Office, never crew.")
        job["why"] = f"goal: {job['served']}"
        out.append(job)
        planned.append(key)
    return out


def find_work(settings, env: Optional[Dict[str, str]] = None, now: Optional[float] = None,
              modules: Optional[List[str]] = None, tests: Optional[List[str]] = None,
              propose: Optional[Callable[[str], str]] = None,
              check: Optional[Callable[[str], str]] = None) -> List[Dict[str, Any]]:
    """Add Office's own jobs, up to the day's cap: freely when few wait, and with a long queue one own job
    for every SHARE waiting ones, so Office starts on its own work today. Returns the jobs added."""
    from . import builder, orchestra
    now = time.time() if now is None else now
    if not may(settings, "queue_own_jobs", env):
        return []
    jobs = orchestra._jobs(settings).all()
    waiting = sum(1 for j in jobs if j.get("kind") == "build" and j["status"] == "queued")
    own_live = sum(1 for j in jobs if j.get("own") and j["status"] in ("queued", "running"))
    room = LOW - waiting if waiting < LOW else max(1, waiting // SHARE) - own_live
    if room <= 0:
        return []
    cap = int(rules()["levels"][level(settings, env)].get("own_jobs_a_day", 0))
    day = _read(settings, "own-jobs.json")
    used = int(day.get("count", 0)) if day.get("day") == _day(now) else 0
    if used >= cap:
        return []
    here = Path(__file__).parent
    modules = modules if modules is not None else sorted(
        f"office_os/agency/{p.name}" for p in here.glob("*.py") if p.name != "__init__.py")
    tests = tests if tests is not None else sorted(p.name for p in (here.parents[1] / "tests").glob("test_*.py"))
    made = []
    picks = (council(settings, propose, check, jobs, modules, now) if propose and check else [])
    picks += ideas(jobs, modules, tests)
    for idea in picks[: min(cap - used, room)]:
        plan = [{"key": idea["key"], "title": idea["title"], "goal": idea["goal"], "write": idea["write"],
                 "show": idea["show"], "version": f"auto-{_day(now)}", "first": True}]
        got = builder.seed(settings, plan)
        for j in got:
            orchestra._jobs(settings).update(j["id"], lambda x: dict(x, own=True, why=idea["why"], first=True))
            orchestra.log(settings, j, "queued", f"Office picked this itself ({idea['why']})")
        made += got
    if made:
        _write(settings, "own-jobs.json", {"day": _day(now), "count": used + len(made)})
    return made


# --- healing ---
def heal(settings, now: Optional[float] = None, reap: Optional[Callable[[], List[Any]]] = None) -> List[str]:
    """Notice a stall or a run of refusals, hand stuck jobs on, slow down for a while, and say why."""
    from . import orchestra
    now = time.time() if now is None else now
    jobs = [j for j in orchestra._jobs(settings).all() if j.get("kind") == "build"]
    waiting = any(j["status"] == "queued" for j in jobs)
    # any finished build, passed or failed, shows the workers are moving
    last_done = max((float(j.get("finished_at") or 0) for j in jobs if j["status"] in ("done", "failed")), default=0.0)
    old = _read(settings, "heal.json")
    started = float(old.get("watching_since") or now)
    last_heal = float(old.get("at") or 0)  # a stall counts once an hour, not again on every tick
    recent = sorted((j for j in jobs if j["status"] in ("done", "failed") and j.get("finished_at")),
                    key=lambda j: -float(j["finished_at"]))[:6]
    refused = [j for j in recent if j["status"] == "failed" and REFUSALS.search(str(j.get("error") or ""))]
    why = []
    stalled = waiting and now - max(last_done, started, last_heal) >= STALL_AFTER
    if stalled:
        why.append("jobs wait but no build has finished for an hour")
    refusing = len(recent) >= 4 and len(refused) >= len(recent) - 1
    if refusing:
        why.append("the last builds stopped on model refusals or a full server")
    state = {"watching_since": started}
    if why:
        back = (reap or (lambda: []))()
        state.update(last=why, at=now)
        # only refusals slow the workers down; a stall just hands stuck jobs on, because fewer
        # workers would make the next stall more likely
        if refusing:
            state["slow_until"] = now + SLOW_FOR
        elif old.get("slow_until"):
            state["slow_until"] = old["slow_until"]
        log = _read(settings, "heal-log.json").get("events", [])[-49:]
        log.append({"at": now, "why": why, "handed_on": len(back)})
        _write(settings, "heal-log.json", {"events": log})
        orchestra.log(settings, {"kind": "crew"}, "running",
                      "Watchdog: " + "; ".join(why) + f". Handed on {len(back)} stuck job(s)"
                      + (" and slowed down for 30 minutes." if refusing else "."))
    else:
        if old.get("at"):
            state.update(last=old.get("last"), at=old["at"])
        if old.get("slow_until"):
            state["slow_until"] = old["slow_until"]
    _write(settings, "heal.json", state)
    return why


def slowed(settings, now: Optional[float] = None) -> bool:
    now = time.time() if now is None else now
    return float(_read(settings, "heal.json").get("slow_until") or 0) > now


# --- the daily summary ---
def summary(settings, now: Optional[float] = None) -> Dict[str, Any]:
    """What finished today, what failed and why, and what waits for the owner's yes."""
    from . import checks, orchestra, smart
    now = time.time() if now is None else now
    start = time.mktime(time.strptime(_day(now), "%Y-%m-%d")) - time.timezone
    jobs = [j for j in orchestra._jobs(settings).all() if j.get("kind") == "build"]
    today = [j for j in jobs if float(j.get("finished_at") or 0) >= start]
    done = [j for j in today if j["status"] == "done"]
    failed = [j for j in today if j["status"] == "failed"]
    causes: Dict[str, int] = {}
    for j in failed:
        c = smart.cause(str((j.get("partial") or {}).get("tail") or j.get("error") or ""))
        causes[c] = causes.get(c, 0) + 1
    waiting_yes = len(checks.listing(settings, "pending"))
    own = [j for j in done if j.get("own")]
    lines = [f"Today Office finished {len(done)} build(s) and {len(failed)} failed."]
    if own:
        lines.append(f"{len(own)} of the finished ones Office picked by itself.")
    if causes:
        lines.append("Failures: " + ", ".join(f"{k} {v}" for k, v in sorted(causes.items(), key=lambda t: -t[1])) + ".")
    lines.append(f"{waiting_yes} thing(s) wait for your yes." if waiting_yes else "Nothing waits for your yes.")
    if frozen(settings):
        lines.append("Office is frozen: nothing new starts until you unfreeze it.")
    out = {"day": _day(now), "finished": len(done), "failed": len(failed), "own": len(own),
           "prs": [j["pr"].get("number") for j in done if isinstance(j.get("pr"), dict)],
           "causes": causes, "waiting_for_yes": waiting_yes, "text": " ".join(lines)}
    _write(settings, "summary.json", out)
    return out


def tick(settings, env: Optional[Dict[str, str]] = None, now: Optional[float] = None,
         reap: Optional[Callable[[], List[Any]]] = None, propose: Optional[Callable[[str], str]] = None,
         check: Optional[Callable[[str], str]] = None) -> Dict[str, Any]:
    """One planning round of working alone. Frozen: nothing at all."""
    if frozen(settings):
        return {"frozen": True}
    healed = heal(settings, now=now, reap=reap)
    made = [] if healed else find_work(settings, env, now=now, propose=propose, check=check)
    return {"healed": healed, "own_jobs": [j["id"] for j in made], "summary": summary(settings, now)["text"]}
