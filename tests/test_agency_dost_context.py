from __future__ import annotations

import pytest

from office_os.agency.dost_context import DostContext, DostContextError, Turn


class FakeStorage:
    def __init__(self) -> None:
        self._data: dict[str, list[dict]] = {}

    def get(self, user_id: str) -> list[dict] | None:
        return self._data.get(user_id)

    def set(self, user_id: str, value: list[dict]) -> None:
        self._data[user_id] = value


def test_append_turn_adds_turn_to_storage(office, tmp_path) -> None:
    storage = FakeStorage()
    ctx = DostContext(user_id="user-1", retention_hours=24, storage=storage)
    fixed_ts = 1_700_000_000.0

    ctx.append_turn("hello", timestamp=fixed_ts)

    saved = storage.get("user-1")
    assert saved is not None
    assert len(saved) == 1
    assert saved[0]["text"] == "hello"
    assert saved[0]["timestamp"] == fixed_ts


def test_summarize_context_respects_max_tokens(office, tmp_path) -> None:
    storage = FakeStorage()
    ctx = DostContext(user_id="user-2", retention_hours=24, storage=storage)
    # Add three turns
    ctx.append_turn("first turn", timestamp=1_700_000_000.0)
    ctx.append_turn("second turn", timestamp=1_700_000_001.0)
    ctx.append_turn("third turn", timestamp=1_700_000_002.0)

    # max_tokens=5 -> max_chars=20, only the last turn fits (len("third turn")=10)
    summary = ctx.summarize_context(max_tokens=5)
    assert summary == "third turn"

    # Empty context returns placeholder
    empty_ctx = DostContext(user_id="user-empty", retention_hours=24, storage=FakeStorage())
    assert empty_ctx.summarize_context() == "[no conversation history]"


def test_export_draft_contains_session_id_and_pending_approval(office, tmp_path) -> None:
    storage = FakeStorage()
    ctx = DostContext(user_id="user-3", retention_hours=12, storage=storage)
    ctx.append_turn("turn one", timestamp=1_700_000_000.0)
    ctx.append_turn("turn two", timestamp=1_700_000_001.0)

    draft = ctx.export_draft()

    assert draft["session_id"] == "user-3"
    assert draft["pending_approval"] is True
    assert draft["retention_hours"] == 12
    assert len(draft["turns"]) == 2
    assert draft["turns"][0]["text"] == "turn one"
    assert draft["turns"][1]["text"] == "turn two"


def test_retention_window_removes_expired_turns(office, tmp_path) -> None:
    storage = FakeStorage()
    ctx = DostContext(user_id="user-4", retention_hours=1, storage=storage)
    now = 1_700_000_000.0
    # Add one turn 2 hours ago (expired) and one 30 minutes ago (valid)
    ctx.append_turn("old turn", timestamp=now - 7200)  # 2 hours = 7200 seconds
    ctx.append_turn("recent turn", timestamp=now - 1800)  # 30 minutes = 1800 seconds

    removed = ctx.clear_expired(now=now)

    assert removed == 1
    remaining = storage.get("user-4")
    assert remaining is not None
    assert len(remaining) == 1
    assert remaining[0]["text"] == "recent turn"


def test_empty_user_id_raises_error(office, tmp_path) -> None:
    storage = FakeStorage()
    with pytest.raises(DostContextError, match="user_id cannot be empty"):
        DostContext(user_id="", retention_hours=24, storage=storage)


def test_non_positive_retention_raises_error(office, tmp_path) -> None:
    storage = FakeStorage()
    with pytest.raises(DostContextError, match="retention_hours must be positive"):
        DostContext(user_id="user-5", retention_hours=0, storage=storage)


def test_append_turn_empty_text_raises_error(office, tmp_path) -> None:
    storage = FakeStorage()
    ctx = DostContext(user_id="user-6", retention_hours=24, storage=storage)
    with pytest.raises(DostContextError, match="turn_text cannot be empty"):
        ctx.append_turn("")


def test_storage_get_raises_on_bad_user_id(office, tmp_path) -> None:
    class BadStorage:
        def get(self, user_id: str) -> list[dict] | None:
            if user_id == "bad":
                raise DostContextError("storage failure")
            return None

        def set(self, user_id: str, value: list[dict]) -> None:
            pass

    ctx = DostContext(user_id="bad", retention_hours=24, storage=BadStorage())
    with pytest.raises(DostContextError, match="storage failure"):
        ctx.append_turn("test", timestamp=1_700_000_000.0)
