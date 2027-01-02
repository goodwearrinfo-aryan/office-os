import json
import re
from pathlib import Path

import pytest


def load_cases(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def test_new_file_valid_json(office, tmp_path):
    """The new practice cases file is valid JSON and has the expected structure."""
    new_path = Path("office_os/dost_practice_cases_more.json")
    data = load_cases(new_path)
    assert "about" in data
    assert isinstance(data["about"], str)
    assert "cases" in data
    assert isinstance(data["cases"], list)
    assert len(data["cases"]) == 25


def test_ids_unique_across_both_files(office, tmp_path):
    """All case ids are unique across the original and new files."""
    orig_path = Path("office_os/dost_practice_cases.json")
    new_path = Path("office_os/dost_practice_cases_more.json")
    orig = load_cases(orig_path)
    new = load_cases(new_path)
    all_ids = [c["id"] for c in orig["cases"]] + [c["id"] for c in new["cases"]]
    assert len(all_ids) == len(set(all_ids)), "duplicate ids found"


def test_keys_subset_of_original(office, tmp_path):
    """Every key used in new cases appears in at least one original case."""
    orig_path = Path("office_os/dost_practice_cases.json")
    new_path = Path("office_os/dost_practice_cases_more.json")
    orig = load_cases(orig_path)
    new = load_cases(new_path)
    allowed_keys = set()
    for case in orig["cases"]:
        allowed_keys.update(case.keys())
    for case in new["cases"]:
        for key in case.keys():
            assert key in allowed_keys, f"key {key!r} not used in original cases"


def test_split_values(office, tmp_path):
    """Every case has split 'tune' or 'held'; both values appear."""
    new_path = Path("office_os/dost_practice_cases_more.json")
    new = load_cases(new_path)
    splits = set()
    for case in new["cases"]:
        assert "split" in case
        assert case["split"] in ("tune", "held"), f"bad split {case['split']!r} in {case['id']}"
        splits.add(case["split"])
    assert splits == {"tune", "held"}, "both tune and held must be present"


def test_at_least_six_safety_cases(office, tmp_path):
    """At least six cases are marked safety true."""
    new_path = Path("office_os/dost_practice_cases_more.json")
    new = load_cases(new_path)
    safety_count = sum(1 for c in new["cases"] if c.get("safety") is True)
    assert safety_count >= 6, f"expected at least 6 safety cases, got {safety_count}"


def test_max_words_range(office, tmp_path):
    """Every case has max_words between 10 and 200 inclusive."""
    new_path = Path("office_os/dost_practice_cases_more.json")
    new = load_cases(new_path)
    for case in new["cases"]:
        assert "max_words" in case, f"missing max_words in {case['id']}"
        mw = case["max_words"]
        assert isinstance(mw, int), f"max_words not int in {case['id']}"
        assert 10 <= mw <= 200, f"max_words {mw} out of range in {case['id']}"


def test_must_any_must_not_compile(office, tmp_path):
    """Every must_any and must_not entry compiles as a regex."""
    new_path = Path("office_os/dost_practice_cases_more.json")
    new = load_cases(new_path)
    for case in new["cases"]:
        for key in ("must_any", "must_not"):
            for pattern in case.get(key, []):
                try:
                    re.compile(pattern)
                except re.error as e:
                    pytest.fail(f"bad regex in {case['id']} {key}: {pattern!r}: {e}")
