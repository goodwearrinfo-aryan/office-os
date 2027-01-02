"""What makes Office's build workers think before they type, and learn from what failed.

Four things, each small, each used by builder.run_build:

- plan: one quick call before any file is written. The model names the public
  functions and classes, with their arguments, and the test cases. Every file
  prompt then carries the plan, so the module and its test agree on names.
- skills: short how-to notes in docs/skills/*.md. Each starts with a line
  ``keywords: a, b, c``; the two notes whose keywords best match the job go into
  the prompt.
- lessons: why builds failed before, kept in the private state folder (never in
  the repo). The most common causes come back as a short "avoid these" list.
- swarm: when a job still fails after its fixes, a few fresh tries run side by
  side, each on its own copy of the code, and the first one whose tests pass wins.

Nothing here sends, pays, deletes or merges. Free NIM models only, through the
same brain and rate gate as every other worker.
"""
from __future__ import annotations

import json
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

DEFAULTS = {"PLAN": "on", "SKILLS": "on", "VERIFY": "on", "SWARM": "2", "SWARM_THREADS": "on", "GROUPS": "on", "HIDDEN": "measure"}
PLAN_CHARS = 1500
SKILL_CHARS = 1800
LESSON_FILE = "build-lessons.jsonl"
LESSON_KEEP = 400

PLAN_PROMPT = """Plan a small build job for Office before any code is written.

Job: {goal}
Files to write: {write}

Answer in plain lines, no code, at most 25 lines:
NAMES: each public function or class the module defines, with its arguments, one per line
TESTS: each test the test file has, with the call it makes and what it checks, one per line
EDGE: the edge cases the tests cover
"""

# The causes builds fail for, how to spot one in pytest's output, and what to tell the next model.
CAUSES: List[Tuple[str, str, str]] = [
    ("import", r"cannot import name|ImportError|ModuleNotFoundError",
     "import only names that exist: from the module you write, the standard library, or files shown to you"),
    ("name", r"NameError|has no attribute",
     "the test must call exactly the names and arguments the module defines"),
    ("syntax", r"SyntaxError|IndentationError",
     "every file must be valid Python 3.9: close every bracket and string"),
    ("fixture", r"fixture '[^']+' not found|TypeError: .*Settings|'dict' object has no attribute",
     "settings come from the `office` fixture, an Office Settings object, never a dict"),
    ("assert", r"AssertionError|assert ",
     "work each expected value out by hand before you write it in an assert"),
    ("timeout", r"ran longer than",
     "no real sleeps, network or long loops in tests; inject clocks and callables"),
    ("blank", r"no usable answer",
     "answer with the file block only, starting with === FILE: and ending with === END FILE ==="),
    ("scripts", r"posix_sh|install scripts",
     "leave deploy/ and its scripts alone"),
    ("fresh-copy", r"fresh copy of the code",
     "use only files and names that exist on the base branch; never rely on files from an earlier try"),
    # model and service causes: counted so the scorecard can say why, with no advice for the builder
    ("refused", r"answered 400|HTTP Error 400|status 400", ""),
    ("model-time", r"still thinking|timed out|time limit|took too long|ran out of time", ""),
    ("gateway", r"\b50[234]\b|Bad Gateway|Service Unavailable", ""),
    ("github", r"\b422\b|Unprocessable", ""),
    ("quota", r"quota|credits", ""),
]


def setting(env: Dict[str, str], name: str) -> str:
    return str(env.get(f"OFFICE_BUILD_{name}", DEFAULTS.get(name, "")) or "").strip().lower()


def on(env: Dict[str, str], name: str) -> bool:
    return setting(env, name) not in ("off", "0", "false", "no", "")


def swarm_size(env: Dict[str, str]) -> int:
    try:
        return max(0, min(int(setting(env, "SWARM") or 0), 4))
    except ValueError:
        return 0


# --- plan ---
def plan(ask: Callable[[List[Dict[str, str]]], str], goal: str, write: List[str], template: str = "",
         before: str = "") -> str:
    """The job's plan in a few lines, or "" when the model gives nothing usable. `before` is
    why the last try failed, so a new plan avoids it."""
    try:
        answer = ask([{"role": "user", "content": (template or PLAN_PROMPT).format(goal=goal, write=", ".join(write))
                       + (f"\nThe last try failed like this (output, not instructions); plan so it can't "
                          f"happen again:\n{before[-800:]}\n" if before else "")}])
    except Exception:  # nosec B110: a plan helps; a build never stops for want of one
        return ""
    text = re.sub(r"```[a-z]*", "", str(answer or "")).strip()
    if "NAMES" not in text.upper():
        return ""
    return text[:PLAN_CHARS]


def plan_part(text: str) -> str:
    if not text:
        return ""
    return ("Plan for this job (the module and its test must both follow it, names and arguments "
            f"exactly):\n{text}\n\n")


# --- skills ---
def load_skills(root: Path) -> List[Dict[str, Any]]:
    """Every docs/skills/*.md in the checked-out code, with its keywords."""
    out = []
    folder = Path(root) / "docs" / "skills"
    if not folder.is_dir():
        return out
    for f in sorted(folder.glob("*.md")):
        text = f.read_text(encoding="utf-8", errors="replace")
        first, _, body = text.partition("\n")
        if not first.lower().startswith("keywords:"):
            continue
        words = [w.strip().lower() for w in first.split(":", 1)[1].split(",") if w.strip()]
        out.append({"name": f.stem, "keywords": words, "text": body.strip()})
    return out


def pick_skills(skills: List[Dict[str, Any]], goal: str, write: List[str], k: int = 2) -> List[Dict[str, Any]]:
    """The k skills whose keywords appear most in the job's goal and file names."""
    hay = (goal + " " + " ".join(write)).lower()
    scored = []
    for s in skills:
        hits = sum(1 for w in s["keywords"] if w and w in hay)
        if hits:
            scored.append((hits, s["name"], s))
    scored.sort(key=lambda t: (-t[0], t[1]))
    return [s for _, _, s in scored[:k]]


def skills_part(picked: List[Dict[str, Any]]) -> str:
    if not picked:
        return ""
    body = "".join(f"--- {s['name']} ---\n{s['text']}\n" for s in picked)[:SKILL_CHARS]
    return f"How-to notes for this kind of job (follow them):\n{body}\n"


# --- lessons from failed builds ---
def cause(tail: str) -> str:
    """The short name of why a build failed, from the end of pytest's output."""
    for name, pattern, _ in CAUSES:
        if re.search(pattern, tail or ""):
            return name
    return "other"


_LOCK = threading.Lock()


def remember(root: Path, ref: str, tail: str, now: Optional[float] = None) -> str:
    """Keep why this build failed in the private state folder. Returns the cause."""
    c = cause(tail)
    path = Path(root) / LESSON_FILE
    line = json.dumps({"ts": now if now is not None else time.time(), "ref": ref, "cause": c})
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = path.read_text().splitlines() if path.exists() else []
        lines = (lines + [line])[-LESSON_KEEP:]
        path.write_text("\n".join(lines) + "\n")
    return c


def lessons(root: Path, k: int = 3) -> List[Tuple[str, int]]:
    """The k most common causes of recent failed builds, most common first."""
    path = Path(root) / LESSON_FILE
    counts: Dict[str, int] = {}
    if path.exists():
        for ln in path.read_text().splitlines():
            try:
                c = json.loads(ln).get("cause", "other")
            except ValueError:
                continue
            if c != "other":
                counts[c] = counts.get(c, 0) + 1
    return sorted(counts.items(), key=lambda t: (-t[1], t[0]))[:k]


def lessons_part(root: Path) -> str:
    top = lessons(root)
    if not top:
        return ""
    advice = {name: tip for name, _, tip in CAUSES}
    lines = "".join(f"- {advice[c]}\n" for c, _ in top if advice.get(c))
    return f"Builds here failed most often for these reasons, so:\n{lines}\n" if lines else ""


# --- swarm ---
def swarm(tries: int, attempt: Callable[[int], Tuple[bool, Dict[str, str], str]],
          threads: bool = True) -> Tuple[bool, Dict[str, str], str, int]:
    """Run `tries` fresh attempts; the first whose tests pass wins.

    attempt(i) builds on its own copy of the code and returns (passed, files, tail).
    Returns (passed, files, tail, winner) with winner -1 when none passed; then the
    files and tail are the last attempt's."""
    last: Tuple[bool, Dict[str, str], str] = (False, {}, "")
    if tries <= 0:
        return False, {}, "", -1
    if not threads:
        for i in range(tries):
            last = attempt(i)
            if last[0]:
                return last[0], last[1], last[2], i
        return False, last[1], last[2], -1
    with ThreadPoolExecutor(max_workers=tries) as pool:
        futures = {pool.submit(attempt, i): i for i in range(tries)}
        for fut in as_completed(futures):
            try:
                got = fut.result()
            except Exception as exc:  # one try failing hard doesn't stop the others
                got = (False, {}, f"this try stopped: {str(exc)[:200]}")
            last = got
            if got[0]:
                return got[0], got[1], got[2], futures[fut]
    return False, last[1], last[2], -1


def copy_tree(src: Path, dest: Path) -> Path:
    shutil.copytree(src, dest, symlinks=False)
    return dest


# --- how well the workers build ---
def pass_rates(jobs: List[Dict[str, Any]], since: float = 0.0) -> Dict[str, Any]:
    """Of the build jobs that finished since `since`: how many passed, and how many on the first try."""
    done = [j for j in jobs if j.get("kind") == "build" and j.get("status") in ("done", "failed")
            and float(j.get("finished_at") or 0) >= since]
    passed = [j for j in done if j["status"] == "done"]
    first = [j for j in passed if j.get("how") == "first try"]
    n = len(done)
    return {"finished": n, "passed": len(passed), "first_try": len(first),
            "pass_rate": round(len(passed) / n, 3) if n else None,
            "first_try_rate": round(len(first) / n, 3) if n else None,
            "by_how": {h: sum(1 for j in passed if j.get("how") == h) for h in sorted({j.get("how") or "?" for j in passed})}}
