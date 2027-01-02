"""Acceptance test, written before the module. It is skipped until office_os/app_names.py exists."""
import pytest

names = pytest.importorskip("office_os.app_names")

W = [{"name": "GLM Flash #1", "team": "Product"}, {"name": "GLM Flash #2", "team": "Engineering"}, {"name": "Nemotron Ultra #1", "team": "Engineering"},
     {"name": "Nemotron Ultra #10", "team": "Engineering"}, {"name": "GLM Flash #3", "team": "Quality"}, {"name": "Nemotron #1", "team": "Operations"},
     {"name": "Nemotron #2", "team": "Growth"}, {"name": "Nemotron #3", "team": "Training"}, {"name": "repo-check", "team": "Helpers"}, {"name": "x", "team": None}]


def test_each_worker_gets_the_name_of_its_work():
    got = names.people(W)
    assert got == {"GLM Flash #1": "Planner", "GLM Flash #2": "Builder 1", "Nemotron Ultra #1": "Builder 2", "Nemotron Ultra #10": "Builder 3",
                   "GLM Flash #3": "Tester", "Nemotron #1": "Operator", "Nemotron #2": "Writer", "Nemotron #3": "Coach", "repo-check": "Helper 1", "x": "Helper 2"}
    assert names.people([]) == {}
    assert len(W) == 10 and W[0] == {"name": "GLM Flash #1", "team": "Product"}, "the given list stays as it was"


def test_a_worker_listed_twice_keeps_its_first_name():
    assert names.people([W[1], W[2], dict(W[1], team="Quality")]) == {"GLM Flash #2": "Builder 1", "Nemotron Ultra #1": "Builder 2"}


def test_the_model_behind_a_worker():
    assert names.model("Nemotron Ultra #3") == "Nemotron Ultra"
    assert names.model("gemma-3-12b-it #1") == "gemma-3-12b-it"
    assert names.model("repo-check") == "repo-check"
    assert names.model(None) == ""


def test_a_log_line_says_the_new_name():
    who = names.people(W)
    assert names.say("Nemotron Ultra #10 is building: a page", who) == "Builder 3 is building: a page"
    assert names.say("Nemotron Ultra #1: planned first, then GLM Flash #1 read it", who) == "Builder 2: planned first, then Planner read it"
    assert names.say("Nothing to change", who) == "Nothing to change"
    assert names.say("the word x stays in text", who) == "the word x stays in text", "only names with a # in them are replaced"
    assert names.say(None, who) == ""
