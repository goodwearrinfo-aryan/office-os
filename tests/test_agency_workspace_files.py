import pytest
from pathlib import Path

from office_os.agency.workspace_files import Workspace, WorkspaceError


def test_write_read(office, tmp_path):
    """Write text and read it back."""
    w = Workspace(office, "job1")
    w.write("a.txt", "hello")
    assert w.read("a.txt") == "hello"


def test_size(office, tmp_path):
    """Check size returns bytes."""
    w = Workspace(office, "job1")
    w.write("a.txt", "hello")
    assert w.size() == 5


def test_list(office, tmp_path):
    """List files in workspace."""
    w = Workspace(office, "job1")
    w.write("a.txt", "hello")
    assert w.list() == ["a.txt"]


def test_log(office, tmp_path):
    """Log shows write operations."""
    w = Workspace(office, "job1")
    w.write("x", "y")
    assert w.log() == ["write x -> ok"]


def test_error_size(office, tmp_path):
    """Size raises error when folder full."""
    w = Workspace(office, "job1")
    big = "x" * (20 * 1024 * 1024 + 1)
    try:
        w.write("big.txt", big)
        assert False, "Should have raised WorkspaceError"
    except WorkspaceError as e:
        assert str(e) == "folder full"


def test_error_path(office, tmp_path):
    """Read raises error for path not allowed."""
    w = Workspace(office, "job1")
    try:
        w.read("../etc")
        assert False, "Should have raised WorkspaceError"
    except WorkspaceError as e:
        assert str(e) == "path not allowed"


def test_clear(office, tmp_path):
    """Clear removes job folder."""
    w = Workspace(office, "job1")
    w.write("a.txt", "hello")
    w.clear()
    assert w.list() == []
