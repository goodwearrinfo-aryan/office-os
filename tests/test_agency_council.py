# tests/test_agency_council.py
import pytest
from office_os.agency.council import (
    Idea,
    _category_from_fact,
    _is_path_allowed,
    propose,
    pick,
    as_jobs,
    brief,
)


def test_propose_limit_and_categories(office):
    """Propose up to two ideas, each with a title that starts with the category word."""
    facts = [
        "Failed job due to missing config",          # fix
        "Security vulnerability in login module",   # security
        "New feature request for invoicing",        # feature
    ]
    ideas = propose(office, "billing", facts, lambda _: "")
    assert len(ideas) <= 2

    # each title must start with the capitalised category word
    for idea in ideas:
        cat_word = idea.title.split()[0]  # first word after "Fix"/"Security"/"Feature"
        assert cat_word in {"Fix", "Security", "Feature"}

    # no duplicate titles
    titles = {i.title for i in ideas}
    assert len(titles) == len(ideas)


def test_propose_duplicate_titles(office):
    """Two facts of the same category and area should yield only one idea."""
    facts = [
        "Failed job due to missing config",
        "Another failed job",
    ]
    ideas = propose(office, "payments", facts, lambda _: "")
    assert len(ideas) == 1
    assert ideas[0].title == "Fix for payments"


def test_propose_write_paths(office):
    """Written files must be inside allowed directories."""
    facts = ["Failed job"]
    ideas = propose(office, "inventory", facts, lambda _: "")
    write_paths = set()
    for idea in ideas:
        for p in idea.write:
            assert _is_path_allowed(p), f"Disallowed path {p}"
            write_paths.add(p)

    # both office_os/ and tests/ must be represented
    assert "office_os/agency/ideas.txt" in write_paths
    assert "tests/agency/council_test.py" in write_paths


def test_pick_ordering_and_scores(office):
    """pick orders by score (high → low) then by priority (fix < security < feature)."""
    ideas = [
        Idea(
            title="Fix for billing",
            why="Address fix issue in billing using the supplied facts.",
            write=["office_os/agency/ideas.txt"],
            goal="",
        ),
        Idea(
            title="Security for billing",
            why="Address security issue in billing using the supplied facts.",
            write=["office_os/agency/ideas.txt"],
            goal="",
        ),
        Idea(
            title="Feature for billing",
            why="Address feature issue in billing using the supplied facts.",
            write=["office_os/agency/ideas.txt"],
            goal="",
        ),
    ]
    scores = {
        "Fix for billing": 10,
        "Security for billing": 5,
        "Feature for billing": 1,
    }
    selected = pick(ideas, scores, most=2)
    titles = {i.title for i in selected}
    assert titles == {"Fix for billing", "Security for billing"}
    assert selected[0].title == "Fix for billing"
    assert selected[1].title == "Security for billing"


def test_pick_filter_disallowed_paths(office):
    """Ideas whose write list touches disallowed paths are removed."""
    ideas = [
        Idea(
            title="Fix for billing",
            why="Address fix issue in billing using the supplied facts.",
            write=["office_os/agency/ideas.txt", ".github/workflow.yml"],
            goal="",
        ),
        Idea(
            title="Security for billing",
            why="Address security issue in billing using the supplied facts.",
            write=["office_os/agency/ideas.txt"],
            goal="",
        ),
    ]
    scores = {"Fix for billing": 8, "Security for billing": 3}
    selected = pick(ideas, scores, most=2)
    titles = {i.title for i in selected}
    assert titles == {"Security for billing"}  # disallowed idea filtered out


def test_as_jobs_shape(office):
    """Convert ideas to the JSON‑compatible job shape."""
    ideas = [
        Idea(
            title="Test idea",
            why="Address fix issue in billing using the supplied facts.",
            write=["office_os/agency/ideas.txt"],
            goal="improve",
        )
    ]
    jobs = as_jobs(ideas, version="v1.0")
    assert len(jobs) == 1
    job = jobs[0]
    assert job["key"] == "Test idea"
    assert job["version"] == "v1.0"
    assert job["title"] == "Test idea"
    assert job["write"] == ["office_os/agency/ideas.txt"]
    assert job["show"] == ["office_os/agency/ideas.txt"]
    assert job["goal"] == "improve"


def test_brief_format(office):
    """One‑line brief strings: Title – Goal."""
    ideas = [
        Idea(title="Fix billing", why="fix", write=[], goal="improve billing"),
        Idea(title="Secure login", why="security", write=[], goal="secure login"),
    ]
    brief_lines = brief(ideas)
    assert len(brief_lines) == 2
    assert "Fix billing – improve billing" in brief_lines
    assert "Secure login – secure login" in brief_lines
