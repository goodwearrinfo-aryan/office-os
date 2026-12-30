"""Tests for office_os/agency/demo_stories.py, on made-up job records only."""
from __future__ import annotations

from office_os.agency.demo_stories import (
    NOT_MERGED,
    NOT_REAL,
    CAUTION_WORDS,
    PASS_MARKS,
    _text,
    _sentences,
    _passed,
    _merged,
    _caution_sentences,
    _file_texts,
    _test_names,
    _does,
    _markdown,
    story,
    stories,
)


def make_job(**over):
    """A made-up finished build job that passed its tests."""
    job = {
        "title": "Invoice reminder drafts",
        "ts": 100,
        "status": "done",
        "inputs": {
            "goal": ("It drafts a reminder for a late invoice. It never sends anything. "
                     "It is switched off until the owner's yes. It only drafts text."),
            "write": "",
        },
        "output": "3 passed, all tests pass.",
        "partial": {"files": {"tests/test_x.py": (
            "def test_draft_is_polite():\n    pass\n\n\n"
            "def test_keeps_invoice_number():\n    pass\n")}},
        "pr": {},
    }
    job.update(over)
    return job


def test_text_and_sentences(office):
    """_text keeps strings only; _sentences splits on end marks."""
    assert office is not None
    assert _text("hi") == "hi"
    assert _text(None) == ""
    assert _text(5) == ""
    assert _sentences("One. Two! Three?") == ["One.", "Two!", "Three?"]
    assert _sentences("") == []


def test_passed_needs_pass_words(office):
    """_passed is true only when the output says the tests pass."""
    assert _passed({"output": "all tests pass"})
    assert _passed({"output": "Tests Passed"})
    assert not _passed({"output": "tests failed"})
    assert not _passed({"output": ""})
    assert "tests pass" in PASS_MARKS


def test_merged_reads_pr(office):
    """_merged sees a merged flag or a merged status, and nothing else."""
    assert _merged({"pr": {"merged": True}})
    assert _merged({"pr": {"status": "merged"}})
    assert not _merged({"pr": {"status": "open"}})
    assert not _merged({"pr": "not a dict"})
    assert not _merged({})


def test_caution_sentences(office):
    """Only goal sentences with a caution word are kept."""
    goal = "It drafts text. It never sends. It is fast."
    assert _caution_sentences(goal) == ["It never sends."]
    assert _caution_sentences("Nothing here.") == []
    assert any(w in "It is switched off." for w in CAUTION_WORDS)


def test_file_texts_and_test_names(office):
    """Test names come from def test_ lines, in plain words."""
    job = make_job()
    assert len(_file_texts(job)) == 1
    names = _test_names(job)
    assert names == ["draft is polite", "keeps invoice number"]
    list_files = {"files": [{"content": "def test_one_two():\n    pass\n"}]}
    assert _test_names({"partial": list_files}) == ["one two"]
    assert _test_names({"partial": {"files": {"a.py": "def helper():\n    pass\n"}}}) == []


def test_does_is_title_plus_two_sentences(office):
    """does repeats the title and the first two goal sentences, nothing added."""
    does = _does(make_job())
    assert does.startswith("Invoice reminder drafts.")
    assert "It drafts a reminder for a late invoice." in does
    assert "It never sends anything." in does
    assert "switched off" not in does


def test_story_none_when_not_done_or_failing(office):
    """No story unless the job is done and its output says tests pass."""
    assert story(make_job(status="running")) is None
    assert story(make_job(status="failed")) is None
    assert story(make_job(output="tests failed")) is None
    assert story(make_job(output="")) is None


def test_story_full_record(office):
    """A passed job gives title, does, not_yet, checked and markdown."""
    s = story(make_job())
    assert s is not None
    assert s["title"] == "Invoice reminder drafts"
    assert "It never sends anything." in s["not_yet"]
    assert "It is switched off until the owner's yes." in s["not_yet"]
    assert "It only drafts text." in s["not_yet"]
    assert NOT_MERGED in s["not_yet"]
    assert NOT_REAL in s["not_yet"]
    assert s["checked"]["count"] == 2
    assert s["checked"]["names"] == ["draft is polite", "keeps invoice number"]


def test_story_merged_record_drops_not_merged(office):
    """A record that shows a merge does not claim it is unmerged."""
    s = story(make_job(pr={"merged": True}))
    assert s is not None
    assert NOT_MERGED not in s["not_yet"]
    assert NOT_REAL in s["not_yet"]


def test_markdown_sections(office, tmp_path):
    """Markdown has the title and the three sections, and can be saved."""
    s = story(make_job())
    md = s["markdown"]
    assert md.startswith("## Invoice reminder drafts\n")
    assert "What it does" in md
    assert "What it does not do yet" in md
    assert "How it was checked" in md
    assert "2 test function(s): draft is polite, keeks invoice number." in md or \
           "2 test function(s): draft is polite, keeps invoice number." in md
    path = tmp_path / "story.md"
    path.write_text(md)
    assert path.read_text() == md


def test_markdown_without_test_names(office):
    """With no test functions the checked line says none named."""
    md = _markdown("T", "D.", ["x"], {"count": 0, "names": []})
    assert "0 test function(s): none named." in md


def test_stories_filters_and_sorts(office):
    """stories keeps only passed jobs, newest first."""
    old = make_job(ts=10, title="Old")
    new = make_job(ts=20, title="New")
    mid = make_job(ts=15, title="Mid")
    bad = make_job(ts=30, title="Bad", status="running")
    out = stories([old, bad, new, mid])
    assert [s["title"] for s in out] == ["New", "Mid", "Old"]
    assert stories([]) == []
    assert stories([bad]) == []


def test_no_extra_claims_in_markdown(office):
    """The story repeats the record only: no speed, money or user claims."""
    s = story(make_job())
    md = s["markdown"].lower()
    for word in ("faster", "rupees", "saved", "users", "customers", "review", "logo"):
        assert word not in md
