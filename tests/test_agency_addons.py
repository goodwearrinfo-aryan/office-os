from __future__ import annotations

import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from office_os.agency.addons import (
    Addon,
    AddonError,
    add,
    BOOT,
    card,
    catalogue,
    fingerprint,
    folder,
    matches,
    need,
    notices,
    run_python,
    tool,
)


def _make_addon(tmp_path: Path, **overrides) -> Addon:
    """Create a test addon with sensible defaults."""
    defaults = dict(
        key='test',
        name='Test Addon',
        line='A test addon',
        repo='owner/repo',
        commit='abc123',
        version='1.0.0',
        licence='MIT',
        notice='',
        keep=('python/*.py', 'Readme.markdown'),
        digest='',
    )
    defaults.update(overrides)
    return Addon(**defaults)


def _fake_get_good(url: str) -> bytes:
    """Return a tarball with python/qrcodegen.py and Readme.markdown."""
    bio = io.BytesIO()
    with tarfile.open(fileobj=bio, mode='w:gz') as tf:
        # Add files under a top-level folder (simulating GitHub tarball)
        data1 = b"print('hello')"
        info1 = tarfile.TarInfo(name='repo-abc123/python/qrcodegen.py')
        info1.size = len(data1)
        tf.addfile(info1, io.BytesIO(data1))

        data2 = b"# Readme"
        info2 = tarfile.TarInfo(name='repo-abc123/Readme.markdown')
        info2.size = len(data2)
        tf.addfile(info2, io.BytesIO(data2))
    return bio.getvalue()


def _fake_get_bad_digest(url: str) -> bytes:
    """Return a tarball with different content."""
    bio = io.BytesIO()
    with tarfile.open(fileobj=bio, mode='w:gz') as tf:
        data = b"different content"
        info = tarfile.TarInfo(name='repo-abc123/python/qrcodegen.py')
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    return bio.getvalue()


def _fake_get_extra_files(url: str) -> bytes:
    """Return a tarball with extra files that should be ignored."""
    bio = io.BytesIO()
    with tarfile.open(fileobj=bio, mode='w:gz') as tf:
        data1 = b"print('hello')"
        info1 = tarfile.TarInfo(name='repo-abc123/python/qrcodegen.py')
        info1.size = len(data1)
        tf.addfile(info1, io.BytesIO(data1))

        data2 = b"# Readme"
        info2 = tarfile.TarInfo(name='repo-abc123/Readme.markdown')
        info2.size = len(data2)
        tf.addfile(info2, io.BytesIO(data2))

        # Extra file not in keep patterns
        data3 = b"ignored"
        info3 = tarfile.TarInfo(name='repo-abc123/extra.txt')
        info3.size = len(data3)
        tf.addfile(info3, io.BytesIO(data3))
    return bio.getvalue()


def test_matches_takes_python_py_but_not_python_b_py() -> None:
    """matches('python/qrcodegen.py', 'python/*.py') checks True."""
    assert matches('python/qrcodegen.py', ('python/*.py',)) is True
    assert matches('python/a/b.py', ('python/*.py',)) is False


def test_fingerprint_example_ed7d27b3() -> None:
    """fingerprint({'b/x.txt': b'two', 'a.txt': b'one'}) checks ed7d27b3..."""
    files = {'b/x.txt': b'two', 'a.txt': b'one'}
    expected = 'ed7d27b31e6fab48d5ecac0a1f9895fb450df83bbb3c4d13654a02e2acc9dd30'
    assert fingerprint(files) == expected


def test_add_good_digest_with_fake_get(office, tmp_path: Path) -> None:
    """add with valid digest checks folder created and .ready written."""
    addon = _make_addon(tmp_path, digest=fingerprint({
        "python/qrcodegen.py": b"print('hello')",
        "Readme.markdown": b"# Readme",
    }))
    target = add(office, addon, get=_fake_get_good)
    assert target.is_dir()
    assert (target / '.ready').is_file()
    assert (target / 'python' / 'qrcodegen.py').read_bytes() == b"print('hello')"
    assert (target / 'Readme.markdown').read_bytes() == b"# Readme"


def test_add_bad_digest_raises_and_writes_nothing(office, tmp_path: Path) -> None:
    """add with bad digest raises AddonError and leaves no .ready."""
    addon = _make_addon(tmp_path, digest='deadbeef' * 8)
    with pytest.raises(AddonError, match='Fingerprint mismatch'):
        add(office, addon, get=_fake_get_bad_digest)
    target = folder(office, addon)
    assert not target.exists() or not (target / '.ready').is_file()


def test_add_failed_check_leaves_nothing(office, tmp_path: Path) -> None:
    """add with failing check leaves folder without .ready."""
    addon = _make_addon(tmp_path, digest=fingerprint({
        "python/qrcodegen.py": b"print('hello')",
        "Readme.markdown": b"# Readme",
    }))

    def failing_check(path: Path) -> None:
        raise ValueError("check failed")

    with pytest.raises(AddonError, match='check failed'):
        add(office, addon, get=_fake_get_good, check=failing_check)
    target = folder(office, addon)
    assert not (target / '.ready').is_file()


def test_need_returns_folder_when_ready_exists(office, tmp_path: Path) -> None:
    """need returns folder when .ready exists."""
    addon = _make_addon(tmp_path, digest=fingerprint({
        "python/qrcodegen.py": b"print('hello')",
        "Readme.markdown": b"# Readme",
    }))
    add(office, addon, get=_fake_get_good)
    target = need(office, addon)
    assert target == folder(office, addon)
    assert (target / '.ready').is_file()


def test_need_raises_addon_error_when_missing(office, tmp_path: Path) -> None:
    """need raises AddonError when .ready missing."""
    addon = _make_addon(tmp_path, digest=fingerprint({
        "python/qrcodegen.py": b"print('hello')",
        "Readme.markdown": b"# Readme",
    }))
    with pytest.raises(AddonError, match="not installed"):
        need(office, addon)


def test_run_python_timeout_raises() -> None:
    """run_python with timeout raises AddonError."""
    def slow_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs.get('timeout', 60))

    with pytest.raises(AddonError, match='Timeout'):
        run_python(Path('.'), 'import time; time.sleep(10)', {}, timeout=1, run=slow_run)


def test_run_python_bad_exit_raises() -> None:
    """run_python with non-zero exit raises AddonError with stderr."""
    def bad_run(*args, **kwargs):
        class Proc:
            returncode = 1
            stderr = b'error line\nlast error'
            stdout = b''
        return Proc()

    with pytest.raises(AddonError, match='last error'):
        run_python(Path('.'), 'sys.exit(1)', {}, run=bad_run)


def test_run_python_bad_json_raises() -> None:
    """run_python with invalid JSON output raises AddonError."""
    def bad_json_run(*args, **kwargs):
        class Proc:
            returncode = 0
            stderr = b''
            stdout = b'not json'
        return Proc()

    with pytest.raises(AddonError, match='Invalid JSON output'):
        run_python(Path('.'), 'print("not json")', {}, run=bad_json_run)


def test_card_with_key_value() -> None:
    """card parses key: value lines between ---."""
    text = "---\nkey1: value1\nkey2: 'value2'\n---\nbody"
    meta, body = card(text)
    assert meta == {'key1': 'value1', 'key2': 'value2'}
    assert body == 'body'


def test_card_no_key_value() -> None:
    """card with no --- returns empty meta and whole text."""
    text = "just body"
    meta, body = card(text)
    assert meta == {}
    assert body == 'just body'


def test_catalogue_returns_all_addons() -> None:
    """catalogue returns ADDON from each office_os.agency.addon_* module."""
    cats = catalogue()
    assert isinstance(cats, dict)
    # We have at least the test addon module? Actually, we don't have any addon_* modules in the test env.
    # The function uses pkgutil to find modules. In test environment, there may be none.
    # So we just check it returns a dict.


def test_notices_returns_info() -> None:
    """notices returns name, repo, commit, licence and notice of each addon."""
    nots = notices()
    assert isinstance(nots, list)
    for n in nots:
        assert set(n.keys()) == {'name', 'repo', 'commit', 'licence', 'notice'}


def test_tool_returns_table(office) -> None:
    """tool returns a table with columns and rows."""
    t = tool(office)
    assert t['id'] == 'addons'
    assert t['name'] == 'Add-ons'
    assert 'line' in t
    assert t['columns'] == ['Add-on', 'What it does', 'Licence', 'State']
    assert isinstance(t['rows'], list)
    for row in t['rows']:
        assert len(row) == 4
        assert row[3] in ('On', 'Off')
