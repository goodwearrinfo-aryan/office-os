"""Plain words for the Office app instead of machine lines."""
import json

import pytest

SLOW = "The model was too slow, so the job goes to the next worker."
FAILS = "The code didn't pass its tests yet."
BUSY = "The strong model was busy, so the quick one took over."
FAULT = "The strong model had a fault, so the quick one took over."

WHY = [
    ("the model took longer than allowed (60 s limit) after 80 s", SLOW),
    ("Nemotron Ultra #2 stopped (the model took longer than allowed (60 s limit) after 80 s); handing on", SLOW),
    ("the tests still fail: 1 failed, 36 skipped in 3.24s", FAILS),
    ("tests fail after try 2", FAILS),
    ("the hard model gave no file (every hard model was tried: nvidia/x-550b: NIM answered 429 ); the fast model", BUSY),
    ("the hard model gave no file (every hard model was tried: nvidia/x-550b: NIM answered 502 ); the fast model", FAULT),
    ("NIM answered 503", FAULT),
    ("planned the names and tests first", "planned the names and tests first"),
    ("wrote 429 lines", "wrote 429 lines"),
    ("", ""),
    (None, ""),
]


@pytest.fixture
def words():
    return pytest.importorskip("office_os.app_words", reason="app_words.py isn't written yet")


@pytest.mark.parametrize("raw,plain", WHY)
def test_why_is_a_plain_sentence(words, raw, plain):
    assert words.why(raw) == plain


@pytest.mark.parametrize("raw,plain", [
    ("Crew: idle workers pull the next open job themselves", "Idle workers pull the next open job themselves"),
    ("crew: a nightly backup", "A nightly backup"),
    ("Office app: a worker's changes, line by line", "Office app: a worker's changes, line by line"),
    ("Crewe station times", "Crewe station times"),
    ("  Crew:   tidy the board ", "Tidy the board"),
    ("Crew:", "Crew:"), ("", ""), (None, ""),
])
def test_title_drops_the_old_name(words, raw, plain):
    assert words.title(raw) == plain


def test_tidy_puts_the_changelog_lines_together(words):
    rows = [{"ref": "job:9", "name": "Changelog line for PR #207", "when": "1:17 AM"},
            {"ref": "job:8", "name": "Crew: a nightly backup", "when": "1:12 AM"},
            {"ref": "job:7", "name": "Changelog line for PR #207", "when": "1:10 AM"},
            {"ref": "job:6", "name": "Changelog line for PR #65", "when": "1:00 AM"}]
    kept = json.loads(json.dumps(rows))
    out = words.tidy(rows)
    assert rows == kept, "the rows it was given stay as they were"
    assert [r["ref"] for r in out] == ["job:9", "job:8"]
    assert out[0]["name"] == "Changelog lines for PR #207 and #65" and out[0]["when"] == "1:17 AM"
    assert out[1]["name"] == "A nightly backup"
    one = [{"ref": "job:1", "name": "Changelog line for PR #3", "when": "now"}]
    assert words.tidy(one) == one and words.tidy([]) == []
    many = [{"ref": f"job:{n}", "name": f"Changelog line for PR #{n}", "when": "now"} for n in (9, 8, 7, 6, 5)]
    assert [r["name"] for r in words.tidy(many)] == ["Changelog lines for PR #9, #8, #7 and 2 more"]
