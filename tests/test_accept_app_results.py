"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import pytest

app_results = pytest.importorskip("office_os.app_results")

JOBS = [{"id": 4, "kind": "build", "title": "Bank match", "status": "done", "worker": "Nemotron #2", "finished_at": 300.0,
         "pr": {"number": 9, "url": "https://github.com/example/repo/pull/9"}, "output": "Draft PR #9 opened"},
        {"id": 5, "kind": "changelog", "title": "One line", "status": "done", "worker": "Nemotron #1",
         "finished_at": 100.0, "output": "Adds a bank match"},
        {"id": 6, "kind": "build", "title": "Broken", "status": "failed", "finished_at": 400.0}]
DOCS = [{"name": "dt-0a1b2c3d-courier-prices.csv", "title": "Courier prices", "created_at": 200.0, "text": "name,price\nA,40\nB,55"},
        {"name": "dt-0a1b2c3d-weekly-note.md", "title": "Weekly note", "created_at": 250.0, "text": "# Week\nAll fine."}]
TABLE, PAGE = "doc:" + DOCS[0]["name"], "doc:" + DOCS[1]["name"]


def test_one_list_newest_first_without_failures():
    rows = app_results.listing(JOBS, DOCS)
    assert [r["ref"] for r in rows] == ["job:4", PAGE, TABLE, "job:5"]
    assert [r["type"] for r in rows] == ["Code", "Page", "Table", "Note"]
    assert rows[0] == {"ref": "job:4", "type": "Code", "title": "Bank match", "by": "Nemotron #2", "at": 300.0,
                       "link": "https://github.com/example/repo/pull/9"}
    assert rows[1]["by"] == "Dost" and rows[1]["link"] == ""
    assert app_results.listing([], []) == []


def test_links_only_to_github_over_https():
    for bad in ("javascript:alert(1)", "http://github.com/x", "https://github.com.evil.example/x", ""):
        job = dict(JOBS[0], pr={"number": 9, "url": bad})
        assert app_results.listing([job], [])[0]["link"] == ""


def test_open_a_table():
    r = app_results.detail(TABLE, JOBS, DOCS)
    assert r["head"] == ["name", "price"] and r["rows"] == [["A", "40"], ["B", "55"]] and r["text"] == ""


def test_open_a_page_and_a_note():
    assert app_results.detail(PAGE, JOBS, DOCS)["text"] == "# Week\nAll fine."
    assert app_results.detail("job:5", JOBS, DOCS)["text"] == "Adds a bank match"


@pytest.mark.parametrize("ref", ["doc:none.md", "job:6", "file:../../etc/passwd", "", "job:x"])
def test_anything_else_is_not_found(ref):
    assert app_results.detail(ref, JOBS, DOCS) is None
