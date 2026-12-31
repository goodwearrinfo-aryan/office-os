"""Office's first real job: a morning check of the owner's public trading repos.

Each morning, by 7:30 am India time, for every repo in REPOS (public ones only, so no private
code goes to a model): do its tests pass on the default branch, did anything break or go stale
since yesterday, and are any keys showing. The report is short and plain. Nothing here merges,
deletes, changes a live setting, sends anything or places a trade, and no model is called.

A separate check decides whether the day was "done right": every repo was checked before 7:30,
and running the tests a second time, in a fresh copy, gives the same answer. Five such days in a
row, with no fix from Claude, is the finish line.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .store import agency_root

OWNER = "goodwearrinfo-aryan"
REPOS = ("trading-tools", "alpha-system", "notes-basic-signals", "polymarket-bots")  # public only
IST = 5.5 * 3600
START_H, DUE_H = 6.0, 7.5
STALE_DAYS = 14
TEST_LIMIT = 900
KEY_SHAPES = [
    ("an AWS key", r"AKIA[0-9A-Z]{16}"),
    ("a GitHub token", r"gh[pousr]_[A-Za-z0-9]{30,}"),
    ("an OpenAI-style key", r"\bsk-[A-Za-z0-9]{32,}"),
    ("an NVIDIA key", r"nvapi-[A-Za-z0-9_-]{30,}"),
    ("a private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("a Slack token", r"xox[baprs]-[A-Za-z0-9-]{20,}"),
]
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}


def _file(settings) -> Path:
    return Path(agency_root(settings)) / "repo-check" / "days.json"


def _load(settings) -> Dict[str, Any]:
    try:
        return json.loads(_file(settings).read_text())
    except (OSError, ValueError):
        return {}


def _save(settings, data: Dict[str, Any]) -> None:
    p = _file(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(p)


def day(now: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(now + IST))


def hour(now: float) -> float:
    return ((now + IST) % 86400) / 3600


def keys_showing(root: Path, most: int = 5) -> List[str]:
    """Places where something shaped like a key appears, as 'file: kind' (the key itself is never kept)."""
    found = []
    for p in sorted(Path(root).rglob("*")):
        if not p.is_file() or set(p.relative_to(root).parts) & SKIP_DIRS or p.stat().st_size > 1_000_000:
            continue
        try:
            text = p.read_text(errors="ignore")
        except OSError:
            continue
        for kind, shape in KEY_SHAPES:
            if re.search(shape, text):
                found.append(f"{p.relative_to(root)}: {kind}")
                break
        if len(found) >= most:
            break
    return found


def has_tests(root: Path) -> bool:
    return any(Path(root).rglob("test_*.py")) or any(Path(root).rglob("*_test.py"))


def check_one(repo: str, fetch: Callable[[str, Path], Path], run_tests: Callable[[Path], Tuple[bool, str]],
              last_commit: Callable[[str], Optional[float]], now: float) -> Dict[str, Any]:
    """One repo: tests, keys, how long since the last change. Tests run twice, each on a fresh
    copy, so a flaky answer shows up as a disagreement."""
    work = Path(tempfile.mkdtemp(prefix="office-repo-check-"))
    out: Dict[str, Any] = {"repo": repo}
    try:
        root = fetch(repo, work / "a")
        out["keys"] = keys_showing(root)
        if has_tests(root):
            ok, tail = run_tests(root)
            again = run_tests(fetch(repo, work / "b"))[0]
            lines = [ln for ln in tail.strip().splitlines() if ln.startswith(("FAILED", "ERROR"))]
            out.update(tests="pass" if ok else "fail", agree=(ok == again),
                       note="" if ok else "; ".join(lines[:3])[:300] or (tail.strip().splitlines() or [""])[-1][:200])
        else:
            out.update(tests="none", agree=True, note="no tests in this repo")
        at = last_commit(repo)
        out["days_since_change"] = None if at is None else int((now - at) // 86400)
        out["stale"] = out["days_since_change"] is not None and out["days_since_change"] > STALE_DAYS
    except Exception as exc:  # nosec B110: a repo that can't be read is reported, not hidden
        out.update(tests="unknown", agree=False, note=f"couldn't check it: {type(exc).__name__}: {str(exc)[:120]}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def report(rows: List[Dict[str, Any]], yesterday: Optional[Dict[str, Any]]) -> Dict[str, List[str]]:
    """Plain lines: what works, what broke since yesterday, what needs the owner."""
    before = {r["repo"]: r for r in (yesterday or {}).get("repos", [])}
    works, broke, needs = [], [], []
    for r in rows:
        name, was = r["repo"], before.get(r["repo"], {})
        if r["tests"] == "pass":
            works.append(f"{name}: tests pass")
        elif r["tests"] == "fail":
            (broke if was.get("tests") == "pass" else needs).append(
                f"{name}: tests fail{' (they passed yesterday)' if was.get('tests') == 'pass' else ''}: {r['note']}")
        elif r["tests"] == "none":
            works.append(f"{name}: no tests to run")
        else:
            needs.append(f"{name}: {r['note']}")
        if r.get("keys"):
            needs.append(f"{name}: something shaped like a key is in {', '.join(k.split(':')[0] for k in r['keys'])}")
        if r.get("stale"):
            needs.append(f"{name}: no change in {r['days_since_change']} days")
        if not r.get("agree", True):
            needs.append(f"{name}: two test runs disagreed, so the result is shaky")
    return {"works": works, "broke": broke, "fixed_as_draft": [], "needs_you": needs}


def run_morning(settings, fetch, run_tests, last_commit, now: Optional[float] = None,
                repos=REPOS) -> Optional[Dict[str, Any]]:
    """Once a day, from 6 am India time: check every repo and keep the report and the day's
    done-right verdict. Returns the day's entry, or None when it isn't time or it's done."""
    now = time.time() if now is None else now
    if hour(now) < START_H:
        return None
    data = _load(settings)
    today = day(now)
    if today in data:
        return None
    rows = [check_one(r, fetch, run_tests, last_commit, now) for r in repos]
    finished = time.time() if now is None else now
    prev = data.get(day(now - 86400))
    entry = {"day": today, "repos": rows, "report": report(rows, prev), "finished_at": finished}
    entry["done_right"] = verdict(entry, repos)
    data[today] = entry
    for old in sorted(data)[:-30]:
        data.pop(old, None)
    _save(settings, data)
    return entry


def verdict(entry: Dict[str, Any], repos=REPOS) -> Dict[str, Any]:
    """Done right: every repo checked, before 7:30 am India time, and the second test run agrees."""
    rows = {r["repo"]: r for r in entry.get("repos", [])}
    why = []
    if set(rows) != set(repos):
        why.append("not every repo was checked")
    if hour(float(entry.get("finished_at") or 0)) > DUE_H:
        why.append("it finished after 7:30 am")
    bad = [r for r, row in rows.items() if row.get("tests") == "unknown" or not row.get("agree", False)]
    if bad:
        why.append("no firm answer for " + ", ".join(sorted(bad)))
    return {"ok": not why, "why": "; ".join(why)}


def streak(settings, now: Optional[float] = None) -> int:
    """Days in a row, ending today or yesterday, that were done right."""
    now = time.time() if now is None else now
    data, n = _load(settings), 0
    d = now if day(now) in data else now - 86400
    while True:
        e = data.get(day(d))
        if not e or not (e.get("done_right") or {}).get("ok"):
            return n
        n += 1
        d -= 86400


def text(entry: Dict[str, Any], run: int) -> str:
    """The morning report in a few plain lines."""
    r = entry["report"]
    lines = [f"Trading repos, {entry['day']}: {len(r['works'])} fine, {len(r['broke'])} broke since yesterday, "
             f"{len(r['needs_you'])} need you."]
    for label, key in (("Works", "works"), ("Broke", "broke"), ("Fixed as a draft", "fixed_as_draft"),
                       ("Needs you", "needs_you")):
        if r[key]:
            lines.append(f"{label}: " + "; ".join(r[key]))
    v = entry.get("done_right") or {}
    lines.append(f"Done right today: {'yes' if v.get('ok') else 'no, ' + v.get('why', '')}. Days in a row: {run} of 5.")
    return "\n".join(lines)


def latest(settings, now: Optional[float] = None) -> Dict[str, Any]:
    """For the app and Dost: the newest morning report and the streak."""
    data = _load(settings)
    if not data:
        return {"text": "No morning check has run yet.", "streak": 0}
    entry = data[sorted(data)[-1]]
    run = streak(settings, now)
    return {"day": entry["day"], "text": text(entry, run), "report": entry["report"], "streak": run,
            "done_right": entry.get("done_right")}
