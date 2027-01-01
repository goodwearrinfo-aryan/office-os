"""Turn one big goal into a checked list of small tasks."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable


@dataclass
class Task:
    """A single task in a plan."""
    key: str
    title: str
    goal: str
    team: str = ''
    needs: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    state: str = 'waiting'
    tries: int = 0
    note: str = ''
    parent: str = ''


class PlanError(ValueError):
    """Raised when a plan cannot be validated after retry."""
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__('\n'.join(problems))


_KEY_RE = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')


def check_plan(tasks: list[Task]) -> list[str]:
    """Return a list of plain problem strings, empty when the plan is good."""
    problems: list[str] = []
    keys = [t.key for t in tasks]
    key_set = set(keys)

    # duplicate keys
    seen: set[str] = set()
    for k in keys:
        if k in seen:
            problems.append(f'duplicate key: {k}')
        seen.add(k)

    # key format
    for k in keys:
        if not _KEY_RE.match(k):
            problems.append(f'bad key: {k}')

    # unknown needs
    for t in tasks:
        for n in t.needs:
            if n not in key_set:
                problems.append(f'unknown need: {n}')

    # circular needs
    if not problems:  # only check cycles if graph is well-formed
        adj = {k: [] for k in keys}
        for t in tasks:
            for n in t.needs:
                adj[t.key].append(n)

        visited: set[str] = set()
        on_stack: set[str] = set()

        def dfs(u: str) -> bool:
            visited.add(u)
            on_stack.add(u)
            for v in adj[u]:
                if v not in visited:
                    if dfs(v):
                        return True
                elif v in on_stack:
                    return True
            on_stack.remove(u)
            return False

        for k in keys:
            if k not in visited:
                if dfs(k):
                    problems.append('circle in needs')
                    break

    # shared files without needs between them
    file_to_tasks: dict[str, list[str]] = {}
    for t in tasks:
        for f in t.files:
            file_to_tasks.setdefault(f, []).append(t.key)

    for f, ks in file_to_tasks.items():
        if len(ks) > 1:
            # check if any pair has a needs relationship either way
            ok = False
            for i in range(len(ks)):
                for j in range(i + 1, len(ks)):
                    a, b = ks[i], ks[j]
                    # find tasks
                    ta = next(t for t in tasks if t.key == a)
                    tb = next(t for t in tasks if t.key == b)
                    if b in ta.needs or a in tb.needs:
                        ok = True
                        break
                if ok:
                    break
            if not ok:
                problems.append(f'shared file without needs: {f}')

    # empty goal
    for t in tasks:
        if not t.goal:
            problems.append('empty goal')
            break

    return problems


def parse(text: str, goal: str) -> list[Task]:
    """Extract tasks from the first JSON object in text; return [] on failure."""
    # find first { ... } that parses as JSON with a "tasks" list
    start = text.find('{')
    while start != -1:
        end = text.find('}', start)
        while end != -1:
            candidate = text[start:end + 1]
            try:
                data = json.loads(candidate)
            except json.JSONDecodeError:
                end = text.find('}', end + 1)
                continue
            if isinstance(data, dict) and isinstance(data.get('tasks'), list):
                tasks: list[Task] = []
                for item in data['tasks']:
                    if not isinstance(item, dict):
                        return []
                    try:
                        key = str(item.get('key', ''))
                        title = str(item.get('title', ''))
                        g = str(item.get('goal', ''))
                        team = str(item.get('team', ''))
                        needs = tuple(str(x) for x in item.get('needs', []))
                        files = tuple(str(x) for x in item.get('files', []))
                    except Exception:
                        return []
                    if not (key and title and g):
                        return []
                    tasks.append(Task(
                        key=key,
                        title=title,
                        goal=g,
                        team=team,
                        needs=needs,
                        files=files,
                        parent=goal,
                    ))
                return tasks
            end = text.find('}', end + 1)
        start = text.find('{', start + 1)
    return []


def _build_prompt(goal: str, most: int, problems: list[str] | None = None) -> str:
    """Build the prompt for the model."""
    lines = [
        f'Goal: {goal}',
        f'Return a JSON object with a "tasks" list of 2 to {most} tasks.',
        'Each task: key (lowercase words with hyphens), title, goal, team, needs (list of keys), files (list of paths).',
        'No two tasks may list the same file unless one needs the other.',
        'Tasks must be small enough for one worker.',
    ]
    if problems:
        lines.append('Previous problems:')
        for p in problems:
            lines.append(f'  - {p}')
        lines.append('Fix them and return a new plan.')
    lines.append('Output only the JSON object.')
    return '\n'.join(lines)


def plan(goal: str, ask: Callable[[list[dict[str, str]]], str], most: int = 12) -> list[Task]:
    """Ask for a plan, validate, retry once, then raise PlanError."""
    if most < 2:
        most = 2

    # first attempt
    prompt = _build_prompt(goal, most)
    text = ask([{'role': 'user', 'content': prompt}])
    tasks = parse(text, goal)

    if len(tasks) < 2 or len(tasks) > most:
        problems = [f'need 2 to {most} tasks, got {len(tasks)}']
    else:
        problems = check_plan(tasks)

    if not problems:
        return tasks

    # second attempt with problems
    prompt = _build_prompt(goal, most, problems)
    text = ask([{'role': 'user', 'content': prompt}])
    tasks = parse(text, goal)

    if len(tasks) < 2 or len(tasks) > most:
        problems = [f'need 2 to {most} tasks, got {len(tasks)}']
    else:
        problems = check_plan(tasks)

    if not problems:
        return tasks

    raise PlanError(problems)
