"""Shape analysis and fake data generation for Office agency job fixtures."""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .store import agency_root


# Made-up words for generating fake text
_WORDS = [
    "alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel",
    "india", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa",
    "quebec", "romeo", "sierra", "tango", "uniform", "victor", "whiskey",
    "xray", "yankee", "zulu", "apple", "banana", "cherry", "date", "elder",
    "fig", "grape", "honey", "ivy", "jack", "kiwi", "lemon", "mango",
    "nectar", "olive", "peach", "quince", "rose", "sage", "thyme", "umber",
    "vine", "willow", "xenia", "yarrow", "zinnia"
]


def _type_name(value: Any) -> str:
    """Return the type name of a value."""
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "dict"
    if value is None:
        return "none"
    return type(value).__name__


def _update_sizes(sizes: Dict[str, List[int]], key: str, length: int) -> None:
    """Update min/max length for a field."""
    if key not in sizes:
        sizes[key] = [length, length]
    else:
        sizes[key][0] = min(sizes[key][0], length)
        sizes[key][1] = max(sizes[key][1], length)


def _flatten_for_sizes(obj: Any, prefix: str, sizes: Dict[str, List[int]]) -> None:
    """Recursively collect string lengths from nested structures."""
    if isinstance(obj, str):
        _update_sizes(sizes, prefix, len(obj))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _flatten_for_sizes(v, f"{prefix}.{k}" if prefix else k, sizes)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _flatten_for_sizes(v, f"{prefix}[{i}]", sizes)


def shape(jobs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Analyze job records and return a shape with field types, counts, and sizes.

    Never stores actual values from the input jobs.
    """
    fields: Dict[str, str] = {}
    kinds: Dict[str, int] = {}
    statuses: Dict[str, int] = {}
    tiers: Dict[str, int] = {}
    sizes: Dict[str, List[int]] = {}
    refs: List[str] = []

    for job in jobs:
        # Collect field names and types (from top-level keys)
        for key, value in job.items():
            if key not in fields:
                fields[key] = _type_name(value)

        # Collect kind, status, tier counts
        if "kind" in job:
            kinds[job["kind"]] = kinds.get(job["kind"], 0) + 1
        if "status" in job:
            statuses[job["status"]] = statuses.get(job["status"], 0) + 1
        if "tier" in job:
            tiers[job["tier"]] = tiers.get(job["tier"], 0) + 1

        # Collect refs (unique)
        if "ref" in job and job["ref"] not in refs:
            refs.append(job["ref"])

        # Collect string sizes from all string values in the job
        _flatten_for_sizes(job, "", sizes)

    return {
        "fields": fields,
        "kinds": kinds,
        "statuses": statuses,
        "tiers": tiers,
        "sizes": sizes,
        "refs": refs,
    }


def _weighted_choice(rng: random.Random, counts: Dict[str, int]) -> str:
    """Pick a key from counts weighted by its count."""
    if not counts:
        return ""
    total = sum(counts.values())
    r = rng.randint(1, total)
    cum = 0
    for key, count in counts.items():
        cum += count
        if r <= cum:
            return key
    return next(iter(counts))


def _fake_string(rng: random.Random, min_len: int, max_len: int) -> str:
    """Generate a fake string of length between min_len and max_len."""
    target_len = rng.randint(min_len, max_len)
    words = []
    current_len = 0
    while current_len < target_len:
        word = rng.choice(_WORDS)
        if current_len + len(word) + (1 if words else 0) > target_len:
            # Truncate the last word to fit
            remaining = target_len - current_len - (1 if words else 0)
            if remaining > 0:
                words.append(word[:remaining])
            break
        words.append(word)
        current_len += len(word) + (1 if len(words) > 1 else 0)
    return " ".join(words)[:target_len]


def _fake_value(rng: random.Random, type_name: str, field_path: str, sizes: Dict[str, List[int]]) -> Any:
    """Generate a fake value for a given type."""
    if type_name == "str":
        min_len, max_len = sizes.get(field_path, [1, 10])
        return _fake_string(rng, min_len, max_len)
    if type_name == "int":
        return rng.randint(1, 1000)
    if type_name == "float":
        return round(rng.uniform(1.0, 1000.0), 2)
    if type_name == "bool":
        return rng.choice([True, False])
    if type_name == "list":
        return [_fake_value(rng, "str", f"{field_path}[0]", sizes) for _ in range(rng.randint(0, 3))]
    if type_name == "dict":
        return {f"key{rng.randint(1, 100)}": _fake_value(rng, "str", f"{field_path}.key", sizes) for _ in range(rng.randint(0, 2))}
    if type_name == "none":
        return None
    return None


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
    refs = shape["refs"]

    out = []
    base_time = 1_700_000_000  # Fixed start timestamp

    for i in range(n):
        job: Dict[str, Any] = {"id": i + 1}

        # Assign kind, status, tier based on shares
        job["kind"] = _weighted_choice(rng, kinds) or "upgrade"
        job["status"] = _weighted_choice(rng, statuses) or "queued"
        job["tier"] = _weighted_choice(rng, tiers) or "hard"

        # Generate ref
        if refs:
            # Use pattern build:fake-<n>:v1
            job["ref"] = f"build:fake-{i + 1}:v1"
        else:
            job["ref"] = ""

        # Generate other fields
        for field_name, type_name in fields.items():
            if field_name in job:
                continue  # Already set (kind, status, tier, ref, id)
            job[field_name] = _fake_value(rng, type_name, field_name, sizes)

        # Timestamp: fixed start, an hour apart
        job["ts"] = base_time + i * 3600

        out.append(job)

    return out


def _shape_path(settings) -> Path:
    """Path to the fixture shape file."""
    return Path(agency_root(settings)) / "fixture-shape.json"


def save_shape(settings, shape: Dict[str, Any]) -> None:
    """Save shape to fixture-shape.json atomically."""
    path = _shape_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(shape, separators=(",", ":")))
    tmp.replace(path)


def load_shape(settings) -> Dict[str, Any]:
    """Load shape from fixture-shape.json."""
    path = _shape_path(settings)
    if not path.exists():
        return {
            "fields": {},
            "kinds": {},
            "statuses": {},
            "tiers": {},
            "sizes": {},
            "refs": [],
        }
    return json.loads(path.read_text())


def main(argv: List[str]) -> int:
    """CLI entry point.

    Usage:
      fixtures shape OUT.json
      fixtures fake SHAPE.json N
    """
    if len(argv) < 2:
        print("usage: fixtures shape OUT.json | fixtures fake SHAPE.json N", file=sys.stderr)
        return 1

    cmd = argv[1]

    if cmd == "shape":
        if len(argv) != 3:
            print("usage: fixtures shape OUT.json", file=sys.stderr)
            return 1
        out_path = Path(argv[2])
        # Import here to avoid circular dependency
        from .orchestra import _jobs
        from .settings import Settings

        # We need a settings object; create a minimal one for the current directory
        # This is a limitation - the CLI expects to be run in an Office context
        settings = Settings(office_tree=Path.cwd())
        jobs = _jobs(settings).all()
        sh = shape(jobs)
        out_path.write_text(json.dumps(sh, indent=2))
        return 0

    if cmd == "fake":
        if len(argv) != 4:
            print("usage: fixtures fake SHAPE.json N", file=sys.stderr)
            return 1
        shape_path = Path(argv[2])
        n = int(argv[3])
        sh = json.loads(shape_path.read_text())
        jobs = fake(sh, n)
        print(json.dumps(jobs, indent=2))
        return 0

    print(f"unknown command: {cmd}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
