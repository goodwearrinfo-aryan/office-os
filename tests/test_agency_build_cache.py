import pytest
from pathlib import Path
from office_os.agency.build_cache import key, put, get, keep


def test_key_stable():
    h = key("a", "b", "c")
    assert key("a", "b", "c") == h


def test_key_different_goal():
    assert key("a", "b", "c") != key("a", "d", "c")


def test_key_different_base():
    assert key("a", "b", "c") != key("a", "b", "d")


def test_put_get_cycle(office, tmp_path):
    key_val = "k1"
    put(office, key_val, "data", True, tmp_path)
    text = get(office, key_val, tmp_path)
    assert text == "data"


def test_get_nonexistent(office, tmp_path):
    text = get(office, "non-existent", tmp_path)
    assert text is None


def test_keep_passed():
    files = ["f1", "f2"]
    results = {"f1": True, "f2": False}
    kept = keep(files, results)
    assert kept == ["f1"]


def test_keep_all_passed():
    files = ["f1", "f2"]
    results = {"f1": True, "f2": True}
    kept = keep(files, results)
    assert kept == ["f1", "f2"]


def test_keep_empty():
    files = []
    results = {}
    kept = keep(files, results)
    assert kept == []


def test_keep_filters_false():
    files = ["a", "b", "c"]
    results = {"a": True, "b": False, "c": True}
    kept = keep(files, results)
    assert kept == ["a", "c"]
