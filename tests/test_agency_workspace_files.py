import pytest
from pathlib import Path

from office_os.agency.workspace_files import (
    Workspace,
    WorkspaceError,
    _validate_path,
)


def _make_workspace(office, tmp_path: Path, job_id: str = "job1") -> Workspace:
    def root_getter(settings: object) -> Path:
        return tmp_path
    return Workspace(office, job_id, agency_root_getter=root_getter)


def test_write_valid(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    ws.write("test.txt", "hello")
    assert ws.read("test.txt") == "hello"
    assert ws.log() == ["write test.txt -> ok", "read test.txt -> ok"]


def test_write_too_large(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    large_text = "x" * (Workspace.MAX_FILE_SIZE + 1)
    with pytest.raises(WorkspaceError, match="file too large"):
        ws.write("big.txt", large_text)
    assert ws.log() == ["write big.txt -> file too large"]


def test_read_missing(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    with pytest.raises(WorkspaceError, match="not found"):
        ws.read("missing.txt")
    assert ws.log() == ["read missing.txt -> not found"]


def test_list_empty(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    assert ws.list() == []
    assert ws.log() == ["list  -> ok"]


def test_size_zero(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    assert ws.size() == 0
    assert ws.log() == ["size  -> ok"]


def test_clear(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    ws.write("a.txt", "data")
    ws.clear()
    with pytest.raises(WorkspaceError, match="not found"):
        ws.read("a.txt")
    assert "clear  -> ok" in ws.log()


def test_log_returns_lines(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    ws.write("f1.txt", "one")
    ws.write("f2.txt", "two")
    ws.read("f1.txt")
    ws.list()
    ws.size()
    ws.clear()
    logs = ws.log()
    assert logs[0] == "write f1.txt -> ok"
    assert logs[1] == "write f2.txt -> ok"
    assert logs[2] == "read f1.txt -> ok"
    assert logs[3] == "list  -> ok"
    assert logs[4] == "size  -> ok"
    assert logs[5] == "clear  -> ok"


def test_invalid_path_traversal(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    with pytest.raises(WorkspaceError, match="parent traversal"):
        ws.write("../evil.txt", "x")
    with pytest.raises(WorkspaceError, match="parent traversal"):
        ws.read("../evil.txt")
    assert ws.log() == [
        "write ../evil.txt -> parent traversal",
        "read ../evil.txt -> parent traversal",
    ]


def test_invalid_path_absolute(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    abs_path = str(tmp_path / "abs.txt")
    with pytest.raises(WorkspaceError, match="absolute"):
        ws.write(abs_path, "x")
    assert ws.log() == ["write " + abs_path + " -> absolute"]


def test_file_exactly_1mb_accepted(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    text = "a" * Workspace.MAX_FILE_SIZE
    ws.write("exact.txt", text)
    assert ws.read("exact.txt") == text
    assert ws.log()[-2:] == ["write exact.txt -> ok", "read exact.txt -> ok"]


def test_file_1mb_plus_1_rejected(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    text = "a" * (Workspace.MAX_FILE_SIZE + 1)
    with pytest.raises(WorkspaceError, match="file too large"):
        ws.write("big.txt", text)
    assert ws.log() == ["write big.txt -> file too large"]


def test_folder_exactly_20mb_accepted(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    # Write files summing to exactly 20MB
    chunk = "b" * 1_048_576  # 1MB
    for i in range(20):
        ws.write(f"part{i}.txt", chunk)
    assert ws.size() == Workspace.MAX_FOLDER_SIZE
    assert ws.log()[-1] == "size  -> ok"


def test_folder_20mb_plus_1_rejected(office, tmp_path: Path) -> None:
    ws = _make_workspace(office, tmp_path)
    chunk = "b" * 1_048_576  # 1MB
    for i in range(20):
        ws.write(f"part{i}.txt", chunk)
    # Next write should exceed folder limit
    with pytest.raises(WorkspaceError, match="folder too large"):
        ws.write("extra.txt", "x")
    assert ws.log()[-1] == "write extra.txt -> folder too large"


def test_clear_only_affects_current_job(office, tmp_path: Path) -> None:
    ws1 = _make_workspace(office, tmp_path, "job1")
    ws2 = _make_workspace(office, tmp_path, "job2")
    ws1.write("a.txt", "data1")
    ws2.write("b.txt", "data2")
    ws1.clear()
    # job1 folder cleared
    with pytest.raises(WorkspaceError, match="not found"):
        ws1.read("a.txt")
    # job2 folder intact
    assert ws2.read("b.txt") == "data2"
    assert ws2.list() == ["b.txt"]
