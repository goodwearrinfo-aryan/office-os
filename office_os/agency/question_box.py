from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

class QuestionBoxError(RuntimeError):
    """Raised when a question or choice is invalid."""
    pass

class QuestionBox:
    def __init__(
        self,
        settings,
        bot: Callable,
        folder: Path,
        clock: Callable[[], datetime] = datetime.utcnow,
    ) -> None:
        self.settings = settings
        self.bot = bot
        self.folder = folder
        self._clock = clock
        self._file = folder / "questions.json"
        self._questions: List[dict] = []
        self._load_questions()

    def _load_questions(self) -> None:
        if self._file.exists():
            try:
                data = json.loads(self._file.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self._questions = data
            except json.JSONDecodeError:
                self._questions = []

    def _save_questions(self) -> None:
        self._file.write_text(
            json.dumps(self._questions, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def ask(self, qid: str, question: str, options: List[str]) -> str:
        """Store the question if not already present and return its id."""
        for entry in self._questions:
            if entry["id"] == qid:
                return qid
        entry = {
            "id": qid,
            "question": question,
            "options": options,
            "answered": False,
            "answered_at": None,
            "choice": None,
            "created_at": self._clock().isoformat(),
        }
        self._questions.append(entry)
        self._save_questions()
        return qid

    def answered(self, qid: str, choice: str) -> None:
        """Record the owner's answer for a given id and choice."""
        entry = next((q for q in self._questions if q["id"] == qid), None)
        if entry is None:
            raise KeyError(f"Question {qid} not found")
        if entry["answered"]:
            raise QuestionBoxError(f"Question {qid} already answered")
        if choice not in entry["options"]:
            raise QuestionBoxError(f"Choice {choice} not in options")
        entry["answered"] = True
        entry["choice"] = choice
        entry["answered_at"] = self._clock().isoformat()
        self.bot(question=entry["question"], choice=choice, id=qid)
        self._save_questions()

    def open_questions(self) -> List[dict]:
        """List all questions in order of oldest first."""
        return sorted(self._questions, key=lambda q: q["created_at"])
