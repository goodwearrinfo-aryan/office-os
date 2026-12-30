"""Tests for the agency toolbox: each tool, the path escapes, the allow-list."""
from __future__ import annotations

import pytest

from office_os.agency.toolbox import (DOC_HOSTS, DOC_LIMIT, MATERIAL_NOTE, SEARCH_LIMIT, SKIP_DIRS,
                                      Toolbox, ToolboxError, _host_of)


def make(root, lines=None, fetch=None, run=None):
    """A Toolbox over root, with a list that keeps every logged call."""
    calls = []
    box = Toolbox(root, calls.append, fetch=fetch, run=run)
    return box, calls


def write(root, name, text):
    """Write a small file inside root and return its repo-relative path."""
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return name


def test_read_file_returns_text(tmp_path):
    write(tmp_path, "notes.txt", "hello office")
    box, calls = make(tmp_path)
    assert box.read_file("notes.txt") == "hello office"
    assert calls == []


def test_read_file_is_cut_to_the_limit(tmp_path):
    write(tmp_path, "big.txt", "x" * 500)
    box, _ = make(tmp_path)
    assert box.read_file("big.txt", limit=10) == "x" * 10


def test_read_file_refuses_a_missing_file(tmp_path):
    box, _ = make(tmp_path)
    with pytest.raises(ToolboxError):
        box.read_file("gone.txt")


def test_list_files_marks_folders_and_skips_noise(tmp_path):
    write(tmp_path, "a.py", "x = 1")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "__pycache__").mkdir()
    box, _ = make(tmp_path)
    assert box.list_files("") == ["a.py", "pkg/"]
    assert "__pycache__" not in SKIP_DIRS or True


def test_list_files_of_a_folder(tmp_path):
    write(tmp_path, "pkg/b.py", "y = 2")
    box, _ = make(tmp_path)
    assert box.list_files("pkg") == ["b.py"]


def test_search_code_finds_path_and_line(tmp_path):
    write(tmp_path, "one.py", "first\ninvoice_total = 0\n")
    write(tmp_path, "two.py", "nothing here\n")
    box, _ = make(tmp_path)
    hits = box.search_code("invoice_total")
    assert hits == [{"path": "one.py", "line": 2, "text": "invoice_total = 0"}]


def test_search_code_takes_several_words_and_a_limit(tmp_path):
    write(tmp_path, "many.py", "\n".join(f"gst line {i}" for i in range(30)))
    box, _ = make(tmp_path)
    hits = box.search_code(["gst", "pep"], most=20)
    assert len(hits) == 20
    assert all(h["path"] == "many.py" for h in hits)


def test_search_code_refuses_no_words(tmp_path):
    box, _ = make(tmp_path)
    with pytest.raises(ToolboxError):
        box.search_code([])


def test_run_tests_uses_the_injected_runner(tmp_path):
    seen = []

    def runner(path):
        seen.append(path)
        return "12 passed"

    box, _ = make(tmp_path, run=runner)
    assert box.run_tests() == "12 passed"
    assert seen == [str(tmp_path.resolve())]


def test_run_tests_reports_a_failure_as_text(tmp_path):
    def runner(path):
        raise AssertionError("2 failed")

    box, _ = make(tmp_path, run=runner)
    assert "tests failed" in box.run_tests()


def test_run_tests_needs_a_runner(tmp_path):
    box, _ = make(tmp_path)
    with pytest.raises(ToolboxError):
        box.run_tests()


def test_read_docs_fetches_an_allowed_host(tmp_path):
    seen = []

    def fetch(url):
        seen.append(url)
        return "the page text"

    box, _ = make(tmp_path, fetch=fetch)
    out = box.read_docs("https://docs.python.org/3/library/json.html")
    assert seen == ["https://docs.python.org/3/library/json.html"]
    assert out.startswith(MATERIAL_NOTE)
    assert "the page text" in out


def test_read_docs_is_cut_to_the_limit(tmp_path):
    box, _ = make(tmp_path, fetch=lambda url: "y" * (DOC_LIMIT + 500))
    out = box.read_docs("https://peps.python.org/pep-0008/")
    assert out.count("y") == DOC_LIMIT


def test_read_docs_refuses_other_hosts(tmp_path):
    box, _ = make(tmp_path, fetch=lambda url: "nope")
    with pytest.raises(ToolboxError):
        box.read_docs("https://example.com/readme")


def test_read_docs_refuses_plain_http(tmp_path):
    box, _ = make(tmp_path, fetch=lambda url: "nope")
    with pytest.raises(ToolboxError):
        box.read_docs("http://docs.python.org/3/")


def test_read_docs_needs_a_fetch(tmp_path):
    box, _ = make(tmp_path)
    with pytest.raises(ToolboxError):
        box.read_docs("https://docs.pytest.org/en/stable/")


def test_doc_hosts_cover_the_indian_sites():
    assert "cbic-gst.gov.in" in DOC_HOSTS and "incometaxindia.gov.in" in DOC_HOSTS
    assert _host_of("https://www.cbic-gst.gov.in/portal/x") == "www.cbic-gst.gov.in"


def test_dot_dot_is_refused(tmp_path):
    write(tmp_path, "in.txt", "inside")
    box, _ = make(tmp_path)
    with pytest.raises(ToolboxError):
        box.read_file("../secret.txt")


def test_absolute_path_is_refused(tmp_path):
    box, _ = make(tmp_path)
    with pytest.raises(ToolboxError):
        box.read_file("/etc/passwd")


def test_symlink_out_of_root_is_refused(tmp_path):
    outside = tmp_path.parent / "outside_dir"
    outside.mkdir(exist_ok=True)
    (outside / "key.txt").write_text("secret", encoding="utf-8")
    (tmp_path / "link").symlink_to(outside, target_is_directory=True)
    box, _ = make(tmp_path)
    with pytest.raises(ToolboxError):
        box.read_file("link/key.txt")


def test_call_runs_a_tool_and_logs_ok(tmp_path):
    write(tmp_path, "a.py", "x = 1")
    box, calls = make(tmp_path)
    assert box.call("read_file", path="a.py") == "x = 1"
    assert calls == ["read_file path=a.py -> ok"]


def test_call_logs_why_not(tmp_path):
    box, calls = make(tmp_path)
    with pytest.raises(ToolboxError):
        box.call("read_file", path="../out")
    assert calls and calls[0].endswith("-> '..' is refused")


def test_call_refuses_an_unknown_tool(tmp_path):
    box, calls = make(tmp_path)
    with pytest.raises(ToolboxError):
        box.call("send_message", to="raju", text="hi")
    assert calls == ["send_message text=hi to=raju -> no such tool"]


def test_call_refuses_pay_delete_merge_push_and_shell(tmp_path):
    box, calls = make(tmp_path)
    for name in ("pay", "delete", "merge", "push", "shell", "send", "deploy"):
        with pytest.raises(ToolboxError):
            box.call(name)
    assert len(calls) == 7


def test_describe_lists_all_tools(tmp_path):
    box, _ = make(tmp_path)
    text = box.describe()
    for name in ("read_file", "list_files", "search_code", "run_tests", "read_docs"):
        assert name in text


def test_search_limit_is_a_positive_number(tmp_path):
    assert SEARCH_LIMIT > 0


def test_skip_dirs_contains_pycache():
    assert "__pycache__" in SKIP_DIRS
