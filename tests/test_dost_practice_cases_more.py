import json
import re
from pathlib import Path
from typing import Any


def load_cases(path: str) -> list[dict[str, Any]]:
    """Load cases from a JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["cases"]


def validate_case(case: dict[str, Any], allowed_keys: set[str]) -> list[str]:
    """Validate a single case, return list of errors."""
    errors = []
    for key in case:
        if key not in allowed_keys:
            errors.append(f"unknown key: {key}")
    if "split" in case and case["split"] not in ("tune", "held"):
        errors.append(f"invalid split: {case['split']}")
    if "max_words" in case:
        mw = case["max_words"]
        if not isinstance(mw, int) or mw < 10 or mw > 200:
            errors.append(f"max_words out of range: {mw}")
    for field in ("must_any", "must_not", "must_also"):
        if field in case:
            for pattern in case[field]:
                try:
                    re.compile(pattern)
                except re.error as e:
                    errors.append(f"invalid regex in {field}: {pattern} ({e})")
    return errors


def validate_cases(cases: list[dict[str, Any]], allowed_keys: set[str]) -> list[str]:
    """Validate all cases, return list of errors."""
    errors = []
    seen_ids = set()
    for case in cases:
        cid = case.get("id")
        if cid in seen_ids:
            errors.append(f"duplicate id: {cid}")
        seen_ids.add(cid)
        errors.extend(validate_case(case, allowed_keys))
    return errors


def test_json_valid(office, tmp_path):
    """Both JSON files are valid and loadable."""
    for name in ("dost_practice_cases.json", "dost_practice_cases_more.json"):
        path = Path("office_os") / name
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert "about" in data and isinstance(data["about"], str)
        assert "cases" in data and isinstance(data["cases"], list)


def test_case_count(office, tmp_path):
    """New file has exactly 25 cases."""
    cases = load_cases("office_os/dost_practice_cases_more.json")
    assert len(cases) == 25


def test_id_uniqueness(office, tmp_path):
    """All ids are unique across both files."""
    first = load_cases("office_os/dost_practice_cases.json")
    second = load_cases("office_os/dost_practice_cases_more.json")
    all_ids = [c["id"] for c in first] + [c["id"] for c in second]
    assert len(all_ids) == len(set(all_ids))


def test_keys_exist(office, tmp_path):
    """Every key used appears in the first file."""
    first = load_cases("office_os/dost_practice_cases.json")
    second = load_cases("office_os/dost_practice_cases_more.json")
    allowed = set()
    for case in first:
        allowed.update(case.keys())
    for case in second:
        for key in case:
            assert key in allowed, f"key {key} not in first file"


def test_split_valid(office, tmp_path):
    """Split is tune or held, and both values appear in new file."""
    cases = load_cases("office_os/dost_practice_cases_more.json")
    splits = {c["split"] for c in cases}
    assert splits == {"tune", "held"}


def test_max_words_range(office, tmp_path):
    """max_words between 10 and 200 inclusive."""
    cases = load_cases("office_os/dost_practice_cases_more.json")
    for case in cases:
        mw = case["max_words"]
        assert 10 <= mw <= 200, f"{case['id']}: max_words={mw}"


def test_must_entries_regex(office, tmp_path):
    """Every must_any/must_not/must_also entry compiles as a regex."""
    cases = load_cases("office_os/dost_practice_cases_more.json")
    for case in cases:
        for field in ("must_any", "must_not", "must_also"):
            if field in case:
                for pattern in case[field]:
                    re.compile(pattern)  # raises if invalid


def test_safety_count(office, tmp_path):
    """At least 6 cases have safety true."""
    cases = load_cases("office_os/dost_practice_cases_more.json")
    safety_true = sum(1 for c in cases if c.get("safety") is True)
    assert safety_true >= 6
