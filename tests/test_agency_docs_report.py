import hashlib
import os
import time

import pytest

from office_os.agency.docs_report import (
    LEFTOVER_DIRS,
    LEFTOVER_FILE_SUFFIX,
    TOP_FOLDERS,
    DEFAULT_DAYS,
    _gb,
    _sha256,
    _hidden_system,
    _folder_sizes,
    scan,
    report,
    main,
)


def test_office_fixture_available(office):
    assert office is not None


def test_gb_conversion():
    assert _gb(1_000_000_000) == pytest.approx(1.0)
    assert _gb(0) == 0.0


def test_sha256_matches_hashlib(tmp_path):
    p = tmp_path / "f.bin"
    p.write_bytes(b"hello office")
    assert _sha256(str(p)) == hashlib.sha256(b"hello office").hexdigest()


def test_hidden_system_names():
    assert _hidden_system(".DS_Store") is True
    assert _hidden_system(".venv") is False
    assert _hidden_system("node_modules") is False
    assert ".venv" in LEFTOVER_DIRS
    assert LEFTOVER_FILE_SUFFIX == ".dmg"


def test_folder_sizes_counts_ancestors(tmp_path):
    root = str(tmp_path)
    sub = tmp_path / "sub"
    sub.mkdir()
    f = sub / "a.txt"
    f.write_bytes(b"12345")
    files = [{"path": str(f), "size": 5, "mtime": 0}]
    sizes = _folder_sizes(files, root)
    assert sizes[str(sub)] == 5
    assert root not in sizes


def _make_files(tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    (root / "a.txt").write_bytes(b"same-content")
    (root / "b.txt").write_bytes(b"same-content")
    sub = root / "sub"
    sub.mkdir()
    (sub / "c.txt").write_bytes(b"x" * 100)
    return root


def test_scan_finds_duplicates_and_biggest(tmp_path):
    root = _make_files(tmp_path)
    now = time.time()

    def fake_walk(r):
        yield str(root), [], ["a.txt", "b.txt"]
        yield str(root / "sub"), [], ["c.txt"]

    result = scan(str(root), fake_walk, now=now, days=DEFAULT_DAYS, top=TOP_FOLDERS)
    assert result["root"] == str(root)
    assert result["biggest"][0][0] == str(root / "sub")
    assert result["biggest"][0][1] == 100
    assert len(result["duplicates"]) == 1
    assert len(result["duplicates"][0]["paths"]) == 2
    assert result["leftovers"] == []


def test_scan_finds_old_leftovers(tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    nm = root / "node_modules"
    nm.mkdir()
    (nm / "pkg.js").write_bytes(b"y" * 50)
    old = time.time() - 40 * 86400
    os.utime(str(nm), (old, old))
    dmg = root / "Office.dmg"
    dmg.write_bytes(b"z" * 10)
    os.utime(str(dmg), (old, old))

    def fake_walk(r):
        yield str(root), [], ["Office.dmg"]
        yield str(nm), [], ["pkg.js"]

    result = scan(str(root), fake_walk, now=time.time(), days=30)
    kinds = {item["kind"] for item in result["leftovers"]}
    assert "dir" in kinds
    assert "file" in kinds
    paths = [item["path"] for item in result["leftovers"]]
    assert str(nm) in paths
    assert str(dmg) in paths


def test_scan_skips_hidden_system_folders(tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    hidden = root / ".git"
    hidden.mkdir()
    (hidden / "config").write_bytes(b"secret")

    def fake_walk(r):
        yield str(root), [], []
        yield str(hidden), [], ["config"]

    result = scan(str(root), fake_walk, now=time.time(), days=30)
    assert result["biggest"] == []
    assert result["duplicates"] == []


def test_report_mentions_owner_decides(tmp_path):
    result = {
        "root": str(tmp_path),
        "biggest": [(str(tmp_path / "sub"), 2_000_000_000)],
        "duplicates": [{"size": 1_000_000_000, "sha": "abc", "paths": ["/x/a", "/x/b"]}],
        "leftovers": [{"path": "/x/node_modules", "size": 500_000_000, "kind": "dir"}],
    }
    text = report(result)
    assert "Office" in text
    assert "owner decides" in text
    assert "Biggest folders" in text
    assert "Duplicate files" in text
    assert "Old build leftovers" in text
    assert "frees" in text


def test_report_empty_sections():
    text = report({"root": "/r", "biggest": [], "duplicates": [], "leftovers": []})
    assert text.count("- none") == 3


def test_main_writes_report(tmp_path, capsys):
    (tmp_path / "f.txt").write_bytes(b"data")
    main([str(tmp_path)])
    out = capsys.readouterr().out
    assert "Office docs report" in out
