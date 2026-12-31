"""Office runs as a company: six teams, each with one head, one goal and one number.

The owner sits on top and Dost is his chief of staff. The rule file, the approval list and
Freeze (autonomy.py) sit above every head: nothing here can change them, and no team can send,
pay, delete or merge into main.

- Product: what gets built next, starting with the app. Number: app builds that passed.
- Engineering: builds finished. Number: builds that ended done.
- Quality: the share of builds that pass. It never reviews its own work.
- Operations: the server up, no stuck builds, nothing spent. Number: stuck builds (aim 0).
- Growth: agency pitches and marketing, drafts only. Number: drafts that passed.
- Training: practice scores. Number: held-out practice jobs passed.

Connected: there is one shared job list. A finished build goes to Quality, a failure goes back
to Engineering and to Training as a lesson; each handover has a plain "done" test.

Daily goals: each morning (9 am India time) every head sets its goal for the day from the
bigger goals file, with a number based on what the team really did the day before. Each
evening (9 pm) a scorecard says hit or missed and why, from Office's own records, never from a
model's opinion. A missed goal goes first the next day; missed two days running, it is reset
to what the team really managed, with that reason. The owner can change a day's goal.

No model calls: planning here is arithmetic on the job list, so it costs none of the minute's
36 calls that builds need.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .store import agency_root

IST = 5.5 * 3600
MORNING_H, EVENING_H = 9, 21   # India time
STUCK_AFTER = 3600
_LOCK = threading.Lock()

TEAMS: List[Dict[str, Any]] = [
    {"team": "Product", "goal": "what gets built next, starting with the app",
     "number": "app builds that passed", "serves": "app", "words": r"^app-|\bapp\b|screen|ui\b|dashboard"},
    {"team": "Engineering", "goal": "builds finished per day", "number": "builds finished", "serves": "pass",
     "words": r""},
    {"team": "Quality", "goal": "share of builds that pass", "number": "pass rate (%)", "serves": "pass",
     "words": r"review|check|test|verify|lint|security"},
    {"team": "Operations", "goal": "server up, no stuck builds, nothing spent", "number": "stuck builds",
     "serves": "pass", "words": r"watchdog|backup|disk|server|space|deploy|uptime|stall|ops\b"},
    {"team": "Growth", "goal": "agency pitches and marketing, drafts only", "number": "drafts that passed",
     "serves": "pilot", "words": r"landing|pitch|linkedin|offer|demo|reel|seo|market|agency|growth|post"},
    {"team": "Training", "goal": "practice scores for Dost and the workers", "number": "practice jobs passed",
     "serves": "dost", "words": r"practice|prompt|lesson|skill|train|gepa|eval"},
]
NAMES = [t["team"] for t in TEAMS]


# --- where things are kept ---
def _path(settings) -> Path:
    return Path(agency_root(settings)) / "company" / "days.json"


def _load(settings) -> Dict[str, Any]:
    try:
        data = json.loads(_path(settings).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(settings, data: Dict[str, Any]) -> None:
    p = _path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(p)


def day(now: float) -> str:
    """The date in India for a UTC timestamp."""
    return time.strftime("%Y-%m-%d", time.gmtime(now + IST))


def _span(d: str):
    start = time.mktime(time.strptime(d, "%Y-%m-%d")) - time.timezone - IST
    return start, start + 86400


def _hour(now: float) -> float:
    return ((now + IST) % 86400) / 3600


# --- who does what ---
def team_of(job: Dict[str, Any]) -> str:
    """The team a job belongs to, by its key and title. Anything else is Engineering's."""
    ref = str(job.get("ref") or "")
    key = str((job.get("inputs") or {}).get("branch") or (ref.split(":")[1] if ref.count(":") >= 1 else ""))
    text = f"{key} {job.get('title', '')}".lower()
    for t in TEAMS:
        if t["team"] in ("Engineering",) or not t["words"]:
            continue
        if re.search(t["words"], key.lower() if t["team"] == "Product" else text):
            return t["team"]
    return "Engineering"


def org(workers: Sequence[str]) -> List[Dict[str, Any]]:
    """Spread the workers over the teams: each team's first worker is its head, Engineering
    gets everyone left over. With fewer workers than teams, heads are shared in turn."""
    ws = sorted(dict.fromkeys(w for w in workers if w))
    out = []
    for i, t in enumerate(TEAMS):
        head = ws[i % len(ws)] if ws else ""
        out.append({"team": t["team"], "head": head, "goal": t["goal"], "number": t["number"], "workers": [head] if head else []})
    eng = next(o for o in out if o["team"] == "Engineering")
    eng["workers"] = sorted(set(eng["workers"]) | set(ws[len(TEAMS):]))
    return out


# --- the numbers, from records only ---
def numbers(jobs: Iterable[Dict[str, Any]], d: str, practice_passed: Optional[int] = None,
            now: Optional[float] = None) -> Dict[str, Optional[float]]:
    """Each team's number for day `d` (India time), from the job list alone."""
    start, end = _span(d)
    now = time.time() if now is None else now
    builds = [j for j in jobs if j.get("kind") == "build"]
    ended = [j for j in builds if start <= float(j.get("finished_at") or 0) < end and j.get("status") in ("done", "failed")]
    done = [j for j in ended if j["status"] == "done"]
    stuck = [j for j in builds if j.get("status") == "running" and now - float(j.get("started_at") or now) > STUCK_AFTER]
    return {
        "Product": float(sum(1 for j in done if team_of(j) == "Product")),
        "Engineering": float(len(done)),
        "Quality": round(100.0 * len(done) / len(ended), 1) if ended else None,
        "Operations": float(len(stuck)),
        "Growth": float(sum(1 for j in done if team_of(j) == "Growth")),
        "Training": float(practice_passed) if practice_passed is not None else None,
    }


def _why(jobs: Iterable[Dict[str, Any]], d: str, team: str) -> str:
    """One plain line of facts behind a team's number."""
    from . import smart
    start, end = _span(d)
    ended = [j for j in jobs if j.get("kind") == "build" and start <= float(j.get("finished_at") or 0) < end]
    failed = [j for j in ended if j.get("status") == "failed"]
    if team in ("Product", "Growth"):
        mine = [j for j in ended if team_of(j) == team]
        bad = [j for j in mine if j.get("status") == "failed"]
        return f"{len(mine)} of its builds ended, {len(bad)} failed; {len(ended)} builds ended in all"
    if team in ("Quality", "Engineering") and failed:
        causes: Dict[str, int] = {}
        for j in failed:
            c = smart.cause(str((j.get("partial") or {}).get("tail") or j.get("error") or ""))
            causes[c] = causes.get(c, 0) + 1
        top = ", ".join(f"{k} {v}" for k, v in sorted(causes.items(), key=lambda t: -t[1])[:3])
        return f"{len(failed)} of {len(ended)} builds failed ({top})"
    return f"{len(ended)} builds ended that day"


def target(team: str, yesterday: Optional[float], total: Optional[int] = None) -> Optional[float]:
    """Today's number to aim for, from what the team really did yesterday."""
    if team == "Operations":
        return 0.0
    if yesterday is None:
        return {"Quality": 50.0}.get(team)
    if team == "Quality":
        return min(95.0, max(50.0, yesterday) + 5.0)
    if team == "Training":
        return min(float(total), yesterday + 1) if total else yesterday + 1
    return float(max(yesterday + 1, math.ceil(yesterday * 1.1)))


def hit(team: str, got: Optional[float], aim: Optional[float]) -> Optional[bool]:
    if got is None or aim is None:
        return None
    return got <= aim if team == "Operations" else got >= aim


# --- the day ---
def _serves(team: Dict[str, Any], big: Sequence[str]) -> str:
    for g in big:
        if team["serves"] in g.lower():
            return g
    return big[0] if big else ""


def morning(settings, jobs: Sequence[Dict[str, Any]], big: Sequence[str], now: float,
            practice: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    """Set today's goals once: one per team, a missed one first and carried over."""
    with _LOCK:
        data = _load(settings)
        today = day(now)
        if today in data:
            return data[today]
        prev = day(now - 86400)
        before = data.get(prev) or {}
        if before and not before.get("scored"):
            _score_into(before, jobs, prev, practice, now)
        got = numbers(jobs, prev, (practice or {}).get("passed_yesterday"), now)
        goals = []
        for t in TEAMS:
            name = t["team"]
            last = next((g for g in before.get("goals", []) if g["team"] == name), None)
            aim = target(name, got[name], (practice or {}).get("total"))
            carried, note = False, ""
            if last and last.get("hit") is False:
                misses = int(last.get("misses", 0)) + 1
                if misses >= 2:
                    note = f"missed two days running; reset to what {name} really did ({got[name]})"
                    aim, misses = target(name, got[name], (practice or {}).get("total")), 0
                else:
                    aim, carried = last.get("target"), True
                    note = "missed yesterday, so it goes first today"
            else:
                misses = 0
            goals.append({"team": name, "goal": t["goal"], "number": t["number"], "target": aim,
                          "yesterday": got[name], "serves": _serves(t, big), "carried": carried,
                          "misses": misses, "note": note, "set_by": "head"})
        goals.sort(key=lambda g: (not g["carried"], NAMES.index(g["team"])))
        data[today] = {"day": today, "goals": goals, "scored": False, "set_at": now}
        for old in sorted(data)[:-14]:
            data.pop(old, None)
        _save(settings, data)
        return data[today]


def _score_into(entry: Dict[str, Any], jobs, d: str, practice, now: float) -> None:
    got = numbers(jobs, d, (practice or {}).get("passed_today"), now)
    for g in entry.get("goals", []):
        g["actual"] = got[g["team"]]
        g["hit"] = hit(g["team"], g["actual"], g.get("target"))
        g["why"] = _why(jobs, d, g["team"]) if g["hit"] is False else ""
    entry["scored"], entry["scored_at"] = True, now


def evening(settings, jobs: Sequence[Dict[str, Any]], now: float, practice: Optional[Dict[str, int]] = None) -> Optional[Dict[str, Any]]:
    """The day's scorecard: hit or missed and why, from the records."""
    with _LOCK:
        data = _load(settings)
        today = day(now)
        entry = data.get(today)
        if not entry:
            return None
        _score_into(entry, jobs, today, practice, now)
        _save(settings, data)
        return entry


def set_goal(settings, team: str, aim: float, by: str = "owner", now: Optional[float] = None) -> Dict[str, Any]:
    """The owner changes one team's number for today."""
    if team not in NAMES:
        raise ValueError(f"no team called {team}; the teams are {', '.join(NAMES)}")
    now = time.time() if now is None else now
    with _LOCK:
        data = _load(settings)
        entry = data.setdefault(day(now), {"day": day(now), "goals": [], "scored": False, "set_at": now})
        g = next((x for x in entry["goals"] if x["team"] == team), None)
        if g is None:
            t = next(x for x in TEAMS if x["team"] == team)
            g = {"team": team, "goal": t["goal"], "number": t["number"], "misses": 0, "carried": False, "note": ""}
            entry["goals"].append(g)
        g.update(target=float(aim), set_by=by, note=f"changed by the {by}")
        _save(settings, data)
        return entry


def tick(settings, jobs: Sequence[Dict[str, Any]], big: Sequence[str], now: Optional[float] = None,
         practice: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    """Run from every planning round: set the morning goals, write the evening scorecard."""
    now = time.time() if now is None else now
    out: Dict[str, Any] = {}
    if _hour(now) >= MORNING_H:
        out["goals"] = morning(settings, jobs, big, now, practice)
    if _hour(now) >= EVENING_H:
        entry = _load(settings).get(day(now)) or {}
        if entry and not entry.get("scored"):
            out["scorecard"] = evening(settings, jobs, now, practice)
    return out


# --- what the app and Dost show ---
def handovers(jobs: Iterable[Dict[str, Any]], most: int = 10) -> List[Dict[str, Any]]:
    """The latest handovers between teams, each with the test that says it is done."""
    rows = []
    for j in jobs:
        if j.get("kind") != "build" or not j.get("finished_at"):
            continue
        if j.get("status") == "done" and isinstance(j.get("pr"), dict):
            rows.append({"at": j["finished_at"], "job": j.get("id"), "title": j.get("title", ""),
                         "from": "Engineering", "to": "Quality",
                         "done_when": f"draft PR #{j['pr'].get('number')} passes CI and reviewers"})
        elif j.get("status") == "failed":
            rows.append({"at": j["finished_at"], "job": j.get("id"), "title": j.get("title", ""),
                         "from": "Quality", "to": "Engineering and Training",
                         "done_when": "a retry passes, and the failure's cause is a lesson"})
    return sorted(rows, key=lambda r: -float(r["at"]))[:most]


def status(settings, jobs: Sequence[Dict[str, Any]], workers: Sequence[str], now: Optional[float] = None) -> Dict[str, Any]:
    """Teams, heads, workers, current jobs, handovers, today's goals and scores."""
    now = time.time() if now is None else now
    teams = org(workers)
    live = [j for j in jobs if j.get("kind") == "build" and j.get("status") in ("running", "queued")]
    for t in teams:
        mine = [j for j in live if team_of(j) == t["team"]]
        t["running"] = [{"id": j.get("id"), "title": j.get("title", ""), "worker": j.get("worker", "")}
                        for j in mine if j["status"] == "running"][:8]
        t["waiting"] = sum(1 for j in mine if j["status"] == "queued")
    entry = _load(settings).get(day(now)) or {}
    return {"owner": "Owner", "chief_of_staff": "Dost", "above_every_head": "the rule file, the approval list and Freeze",
            "teams": teams, "handovers": handovers(jobs), "today": entry.get("goals", []),
            "scored": bool(entry.get("scored")), "day": day(now)}
