from office_os.agency.folder_inbox import (
    NOTE_SUFFIXES,
    FLAG_PHRASES,
    scan,
    is_flagged,
    to_job,
    done,
)


def test_scan_finds_new_notes(office, tmp_path):
    assert office is not None
    (tmp_path / "a.md").write_text("one", encoding="utf-8")
    (tmp_path / "b.txt").write_text("two", encoding="utf-8")
    (tmp_path / "c.csv").write_text("three", encoding="utf-8")
    found = scan(tmp_path, set())
    assert [p.name for p in found] == ["a.md", "b.txt"]


def test_scan_excludes_seen_and_missing_folder(office, tmp_path):
    assert office is not None
    (tmp_path / "a.md").write_text("one", encoding="utf-8")
    (tmp_path / "b.txt").write_text("two", encoding="utf-8")
    found = scan(tmp_path, {"a.md"})
    assert [p.name for p in found] == ["b.txt"]
    assert scan(tmp_path / "nope", set()) == []


def test_is_flagged_detects_risky_phrases(office):
    assert office is not None
    assert is_flagged("Please pay the invoice")
    assert is_flagged("Please send money now")
    assert is_flagged("Please delete the file")
    assert is_flagged("Please share this with the team")
    assert not is_flagged("Draft a summary of the meeting")


def test_to_job_uses_first_line_as_title(office, tmp_path):
    assert office is not None
    note = tmp_path / "note.md"
    note.write_text("Quarterly review\nDraft the summary\nList open items", encoding="utf-8")
    job = to_job(note)
    assert job["title"] == "Quarterly review"
    assert job["goal"] == "Draft the summary\nList open items"
    assert job["quoted"] is True
    assert job["instruction"] is False
    assert job["source"] == "note.md"
    assert job["flagged"] is False


def test_to_job_flags_risky_note(office, tmp_path):
    assert office is not None
    note = tmp_path / "risky.txt"
    note.write_text("Pay vendor\nSend money to the supplier", encoding="utf-8")
    job = to_job(note)
    assert job["flagged"] is True
    assert job["quoted"] is True


def test_done_moves_note_into_handled(office, tmp_path):
    assert office is not None
    note = tmp_path / "note.md"
    note.write_text("Title\nGoal", encoding="utf-8")
    dst = done(tmp_path, "note.md")
    assert dst == tmp_path / "handled" / "note.md"
    assert dst.is_file()
    assert not (tmp_path / "note.md").exists()


def test_constants_are_plain(office):
    assert office is not None
    assert ".md" in NOTE_SUFFIXES and ".txt" in NOTE_SUFFIXES
    assert "pay" in FLAG_PHRASES
