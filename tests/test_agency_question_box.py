import pytest
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Callable

from office_os.agency.question_box import QuestionBox, QuestionBoxError


class FakeBot:
    """Fake bot that records calls but does nothing."""

    def __init__(self):
        self.calls: List[tuple] = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))


class FixedClock:
    """Clock that returns a fixed time and can be advanced."""

    def __init__(self, start: datetime):
        self.current = start

    def __call__(self) -> datetime:
        return self.current

    def advance(self, delta: timedelta):
        self.current += delta


@pytest.fixture
def question_folder(tmp_path: Path) -> Path:
    """Provide a temporary folder for question storage."""
    folder = tmp_path / "questions"
    folder.mkdir()
    return folder


def test_ask_stores_question_and_dedupes(office, question_folder):
    """ask stores the question and does not store duplicates."""
    bot = FakeBot()
    clock = FixedClock(datetime(2024, 1, 1, 12, 0, 0))
    box = QuestionBox(office, bot, question_folder, clock)

    qid1 = box.ask("q1", "Is the sky blue?", ["Yes", "No"])
    qid2 = box.ask("q1", "Is the sky blue?", ["Yes", "No"])

    assert qid1 == "q1"
    assert qid2 == "q1"
    open_qs = box.open_questions()
    assert len(open_qs) == 1
    entry = open_qs[0]
    assert entry["id"] == "q1"
    assert entry["question"] == "Is the sky blue?"
    assert entry["options"] == ["Yes", "No"]
    assert entry["answered"] is False
    assert entry["answered_at"] is None
    assert entry["choice"] is None
    assert bot.calls == []


def test_answer_records_owner_choice(office, question_folder):
    """answered records the owner's answer for a given id and choice."""
    bot = FakeBot()
    clock = FixedClock(datetime(2024, 1, 1, 12, 0, 0))
    box = QuestionBox(office, bot, question_folder, clock)

    box.ask("q1", "Preferred payment?", ["Cash", "Card"])
    clock.advance(timedelta(seconds=10))
    box.answered("q1", "Cash")

    open_qs = box.open_questions()
    assert len(open_qs) == 1
    entry = open_qs[0]
    assert entry["answered"] is True
    assert entry["choice"] == "Cash"
    assert entry["answered_at"] == clock.current.isoformat()
    # bot called with question, choice, id
    assert len(bot.calls) == 1
    args, kwargs = bot.calls[0]
    assert kwargs["question"] == "Preferred payment?"
    assert kwargs["choice"] == "Cash"
    assert kwargs["id"] == "q1"


def test_open_questions_oldest_first(office, question_folder):
    """open_questions lists questions in order of oldest first."""
    bot = FakeBot()
    clock = FixedClock(datetime(2024, 1, 1, 12, 0, 0))
    box = QuestionBox(office, bot, question_folder, clock)

    box.ask("q1", "First?", ["A"])
    clock.advance(timedelta(minutes=5))
    box.ask("q2", "Second?", ["B"])

    open_qs = box.open_questions()
    assert len(open_qs) == 2
    assert open_qs[0]["id"] == "q1"
    assert open_qs[1]["id"] == "q2"


def test_ask_dedupes_same_qid(office, question_folder):
    """ask called again with same qid does not create new entry."""
    bot = FakeBot()
    clock = FixedClock(datetime(2024, 1, 1, 12, 0, 0))
    box = QuestionBox(office, bot, question_folder, clock)

    box.ask("q1", "Question?", ["X"])
    box.ask("q1", "Different question?", ["Y"])  # should be ignored

    open_qs = box.open_questions()
    assert len(open_qs) == 1
    assert open_qs[0]["question"] == "Question?"
    assert open_qs[0]["options"] == ["X"]


def test_ask_with_empty_options(office, question_folder):
    """ask with [] options still stores question."""
    bot = FakeBot()
    clock = FixedClock(datetime(2024, 1, 1, 12, 0, 0))
    box = QuestionBox(office, bot, question_folder, clock)

    qid = box.ask("q1", "No choices?", [])
    assert qid == "q1"
    open_qs = box.open_questions()
    assert len(open_qs) == 1
    assert open_qs[0]["options"] == []


def test_answered_before_ask_raises_keyerror(office, question_folder):
    """answered on non-existent qid raises KeyError."""
    bot = FakeBot()
    clock = FixedClock(datetime(2024, 1, 1, 12, 0, 0))
    box = QuestionBox(office, bot, question_folder, clock)

    with pytest.raises(KeyError, match="Question q1 not found"):
        box.answered("q1", "A")


def test_open_questions_on_no_questions(office, question_folder):
    """open_questions returns empty list when no questions."""
    bot = FakeBot()
    clock = FixedClock(datetime(2024, 1, 1, 12, 0, 0))
    box = QuestionBox(office, bot, question_folder, clock)

    open_qs = box.open_questions()
    assert open_qs == []


def test_answered_with_invalid_choice_raises(office, question_folder):
    """answered with choice not in options raises QuestionBoxError."""
    bot = FakeBot()
    clock = FixedClock(datetime(2024, 1, 1, 12, 0, 0))
    box = QuestionBox(office, bot, question_folder, clock)

    box.ask("q1", "Choice?", ["A", "B"])
    with pytest.raises(QuestionBoxError, match="Choice C not in options"):
        box.answered("q1", "C")
    # answer not recorded
    open_qs = box.open_questions()
    assert open_qs[0]["answered"] is False


def test_answered_twice_raises(office, question_folder):
    """answered on already answered question raises QuestionBoxError."""
    bot = FakeBot()
    clock = FixedClock(datetime(2024, 1, 1, 12, 0, 0))
    box = QuestionBox(office, bot, question_folder, clock)

    box.ask("q1", "Question?", ["A"])
    box.answered("q1", "A")
    with pytest.raises(QuestionBoxError, match="Question q1 already answered"):
        box.answered("q1", "A")
