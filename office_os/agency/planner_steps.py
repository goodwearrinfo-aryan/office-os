"""Turn one idea into checked build steps for Office's workers."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, List, Optional, Tuple


def slug(title: str) -> str:
    """Lowercase words joined by hyphens, 40 characters at most."""
    words = re.findall(r"[a-z0-9]+", title.lower())
    s = "-".join(words)
    return s[:40]


def _extract_json(text: str) -> List[dict]:
    """Extract first JSON array from text, ignoring surrounding text."""
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return []
    try:
        data = json.loads(text[start:end + 1])
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _reaches_people(text: str) -> bool:
    """Check if text contains words that reach people (send, post, publish, pay, delete, merge, deploy)."""
    from .autonomy import REACHES_PEOPLE
    if REACHES_PEOPLE.search(text):
        return True
    extra = re.compile(r"\b(pay|delete|merge|deploy)\b", re.I)
    return bool(extra.search(text))


def _default_ok_job(step: dict) -> bool:
    """Default ok_job using builder._ok_job."""
    from . import builder
    return builder._ok_job(step)


def plan_one(
    idea: dict,
    planned: List[str],
    modules: List[str],
    ask: Callable[[str], str],
    check: Callable[[str], str],
    exists: Callable[[str], bool] = os.path.exists,
    ok_job: Optional[Callable[[dict], bool]] = None,
) -> Tuple[List[dict], List[str]]:
    """Turn one idea into checked build steps. Returns (plans, problems)."""
    if ok_job is None:
        ok_job = _default_ok_job

    prompt = (
        f"Idea: {json.dumps(idea)}\n"
        f"Rule: Work must help a stranger in the first ten minutes.\n"
        f"Modules: {json.dumps(modules)}\n"
        f"Planned keys: {json.dumps(planned)}\n"
        "Return a JSON list of 1 to 4 steps with keys: key, title, goal, write, needs."
    )

    try:
        answer = ask(prompt)
    except Exception:
        return [], ["ask raised an exception"]

    steps = _extract_json(answer)
    if not steps:
        return [], ["no JSON list in answer"]

    plans: List[dict] = []
    problems: List[str] = []
    seen_keys = set(planned)
    written_paths = set()

    for step in steps:
        if not isinstance(step, dict):
            problems.append("step is not an object")
            continue

        key = step.get("key", "")
        title = step.get("title", "")
        goal = step.get("goal", "")
        write = step.get("write", [])
        needs = step.get("needs", [])

        if not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", key):
            problems.append(f"invalid key: {key}")
            continue
        if key in seen_keys:
            problems.append(f"duplicate key: {key}")
            continue

        if not all(n in seen_keys for n in needs):
            problems.append(f"missing need in {key}")
            continue

        if not isinstance(write, list) or len(write) != 2:
            problems.append(f"write must have 2 paths in {key}")
            continue
        mod_path, test_path = write[0], write[1]
        if not (mod_path.startswith("office_os/agency/") and test_path.startswith("tests/test_")):
            problems.append(f"write paths wrong in {key}")
            continue
        if exists(mod_path) or exists(test_path):
            problems.append(f"file exists in {key}")
            continue
        if mod_path in written_paths or test_path in written_paths:
            problems.append(f"file shared in {key}")
            continue

        if not (80 <= len(goal) <= 3000):
            problems.append(f"goal length invalid in {key}")
            continue

        if not ok_job(step):
            problems.append(f"ok_job false for {key}")
            continue

        try:
            check_result = check(json.dumps(step))
        except Exception:
            problems.append(f"check raised for {key}")
            continue
        if not check_result.strip().startswith("OK"):
            problems.append(f"check not OK for {key}")
            continue

        step_text = json.dumps(step)
        if _reaches_people(step_text) and "draft" not in goal.lower():
            problems.append(f"reaches people without draft in {key}")
            continue

        seen_keys.add(key)
        written_paths.add(mod_path)
        written_paths.add(test_path)
        plans.append(step)

    return plans, problems
