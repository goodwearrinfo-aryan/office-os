"""Fixtures for Office agency tests: shape extraction and fake job generation."""
from __future__ import annotations

import json
import random
import tempfile
import os
from pathlib import Path
from typing import Any, Dict, List

from .store import agency_root


def shape(jobs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Return a shape dict with field types, kind/status/tier counts, and string length ranges."""
    if not jobs:
        return {"fields": {}, "kinds": {}, "statuses": {}, "tiers": {}, "sizes": {}}

    fields: Dict[str, str] = {}
    kinds: Dict[str, int] = {}
    statuses: Dict[str, int] = {}
    tiers: Dict[str, int] = {}
    sizes: Dict[str, List[int]] = {}  # field -> [min_len, max_len]

    for job in jobs:
        for key, value in job.items():
            type_name = type(value).__name__
            if key not in fields:
                fields[key] = type_name
            # track string lengths
            if isinstance(value, str):
                length = len(value)
                if key not in sizes:
                    sizes[key] = [length, length]
                else:
                    if length < sizes[key][0]:
                        sizes[key][0] = length
                    if length > sizes[key][1]:
                        sizes[key][1] = length

        kind = job.get("kind")
        if kind is not None:
            kinds[kind] = kinds.get(kind, 0) + 1

        status = job.get("status")
        if status is not None:
            statuses[status] = statuses.get(status, 0) + 1

        tier = job.get("tier")
        if tier is not None:
            tiers[tier] = tiers.get(tier, 0) + 1

    return {
        "fields": fields,
        "kinds": kinds,
        "statuses": statuses,
        "tiers": tiers,
        "sizes": sizes,
    }


def _made_up_words() -> List[str]:
    """Return a list of plain made-up words for generating fake text."""
    return [
        "alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel",
        "india", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa",
        "quebec", "romeo", "sierra", "tango", "uniform", "victor", "whiskey",
        "xray", "yankee", "zulu", "apple", "banana", "cherry", "date", "elder",
        "fig", "grape", "honey", "ivy", "jack", "kiwi", "lemon", "mango",
        "nectar", "olive", "peach", "quince", "rasp", "straw", "tomato", "ugli",
        "vanilla", "walnut", "xigua", "yam", "zest"
    ]


def _fake_text(rng: random.Random, min_len: int, max_len: int) -> str:
    """Generate a fake string of length between min_len and max_len using made-up words."""
    words = _made_up_words()
    target_len = rng.randint(min_len, max_len)
    result = []
    current_len = 0
    while current_len < target_len:
        word = rng.choice(words)
        if current_len + len(word) + (1 if result else 0) > target_len:
            # truncate word to fit
            remaining = target_len - current_len - (1 if result else 0)
            if remaining > 0:
                result.append(word[:remaining])
            break
        result.append(word)
        current_len += len(word) + (1 if result else 0)
    return " ".join(result)


def _allocate_counts(counts: Dict[str, int], n: int, rng: random.Random) -> List[str]:
    """Return a list of length n with items drawn from counts in the same proportions, shuffled."""
    total = sum(counts.values())
    if total == 0:
        return []
    # Compute target counts using largest remainder method
    targets = {}
    remainders = {}
    for k, v in counts.items():
        exact = n * v / total
        base = int(exact)
        targets[k] = base
        remainders[k] = exact - base
    allocated = sum(targets.values())
    remaining = n - allocated
    # Distribute remaining to largest remainders
    for k in sorted(remainders, key=remainders.get, reverse=True):
        if remaining <= 0:
            break
        targets[k] += 1
        remaining -= 1
    # Build list
    items = []
    for k, v in targets.items():
        items.extend([k] * v)
    rng.shuffle(items)
    return items


def fake(shape: Dict[str, Any], n: int, seed: int = 0) -> List[Dict[str, Any]]:
    """Generate n fake job dicts matching the given shape."""
    if n <= 0 or not shape.get("fields"):
        return []

    rng = random.Random(seed)
    fields = shape["fields"]
    kinds = shape["kinds"]
    statuses = shape["statuses"]
    tiers = shape["tiers"]
    sizes = shape["sizes"]

    # Prepare exact-proportion lists for categorical fields
    kind_list = _allocate_counts(kinds, n, rng)
    status_list = _allocate_counts(statuses, n, rng)
    tier_list = _allocate_counts(tiers, n, rng)

    jobs = []
    base_time = 1_700_000_000  # fixed start timestamp
    for i in range(1, n + 1):
        job: Dict[str, Any] = {"id": i}
        for field, type_name in fields.items():
            if field in ("id", "kind", "status", "tier"):
                continue  # will set below
            if type_name == "str":
                min_len, max_len = sizes.get(field, [0, 0])
                job[field] = _fake_text(rng, min_len, max_len)
            elif type_name == "int":
                job[field] = rng.randint(0, 1000)
            elif type_name == "float":
                job[field] = rng.random() * 1000
            elif type_name == "bool":
                job[field] = rng.choice([True, False])
            elif type_name == "list":
                job[field] = []
            elif type_name == "dict":
                job[field] = {}
            else:
                job[field] = None

        job["kind"] = kind_list[i - 1] if kind_list else "upgrade"
        job["status"] = status_list[i - 1] if status_list else "queued"
        job["tier"] = tier_list[i - 1] if tier_list else "hard"
        job["ts"] = base_time + (i - 1) * 3600  # one hour apart
        job["ref"] = f"build:fake-{i}:v1"

        jobs.append(job)

    return jobs


def _shape_path(settings: Any) -> Path:
    return Path(agency_root(settings)) / "fixture-shape.json"


def save_shape(settings: Any, shape: Dict[str, Any]) -> None:
    """Save shape to private state as fixture-shape.json (atomic write)."""
    path = _shape_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        json.dump(shape, tmp)
        tmp_name = tmp.name
    os.replace(tmp_name, path)


def load_shape(settings: Any) -> Dict[str, Any]:
    """Load shape from private state."""
    path = _shape_path(settings)
    try:
        with open(path, "r") as f:
            return json.load(f)
    except OSError:
        return {"fields": {}, "kinds": {}, "statuses": {}, "tiers": {}, "sizes": {}}


def main(argv: List[str]) -> None:
    """CLI: shape OUT.json reads live jobs; fake SHAPE.json N prints JSON."""
    if len(argv) < 2:
        print("usage: fixtures.py shape OUT.json | fake SHAPE.json N")
        return
    cmd = argv[1]
    if cmd == "shape":
        if len(argv) != 3:
            print("usage: fixtures.py shape OUT.json")
            return
        # Import here to avoid circular import
        from .orchestra import _jobs
        settings = __import__("office_os.settings", fromlist=["Settings"]).Settings()
        jobs = _jobs(settings).all()
        sh = shape(jobs)
        with open(argv[2], "w") as f:
            json.dump(sh, f, indent=2)
    elif cmd == "fake":
        if len(argv) != 4:
            print("usage: fixtures.py fake SHAPE.json N")
            return
        with open(argv[2], "r") as f:
            sh = json.load(f)
        n = int(argv[3])
        generated = fake(sh, n)
        print(json.dumps(generated, indent=2))
    else:
        print(f"unknown command: {cmd}")
