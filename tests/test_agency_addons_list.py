from __future__ import annotations

import io
import sys
import tarfile

import pytest

from office_os import agency
from office_os.agency import addons


ADDON_DEMO = (
    "from office_os.agency.addons import Addon, fingerprint\n"
    "ADDON = Addon('demo', 'Demo', 'A made-up tool', 'a/b', 'c1', '1', 'MIT', "
    "'Demo', ('a.txt',), fingerprint({'a.txt': b'one'}))\n"
)


@pytest.fixture
def demo_module(office, tmp_path, monkeypatch):
    """Write a fake addon module and make it importable."""
    (tmp_path / 'addon_demo.py').write_text(ADDON_DEMO)
    monkeypatch.setattr(agency, '__path__', list(agency.__path__) + [str(tmp_path)])
    monkeypatch.delitem(sys.modules, 'office_os.agency.addon_demo', raising=False)
    import importlib
    importlib.invalidate_caches()
    return office


def fake_get(content: bytes):
    """Return a get callable serving an in-memory tar.gz with one file."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tf:
        info = tarfile.TarInfo('b-1/a.txt')
        info.size = len(content)
        tf.addfile(info, io.BytesIO(content))
    data = buf.getvalue()

    def get(url: str) -> bytes:
        return data
    return get


def test_catalogue_contains_demo(demo_module):
    assert 'demo' in addons.catalogue()


def test_list_off(demo_module, capsys):
    assert addons.main(['list'], demo_module) == 0
    assert 'demo: A made-up tool (Off)' in capsys.readouterr().out


def test_add_with_correct_content(demo_module):
    assert addons.main(['add', 'demo'], demo_module, fake_get(b'one')) == 0
    rows = addons.tool(demo_module)['rows']
    assert ['Demo', 'A made-up tool', 'MIT', 'On'] in rows


def test_add_wrong_content(demo_module, capsys):
    assert addons.main(['add', 'demo'], demo_module, fake_get(b'two')) == 1
    assert capsys.readouterr().out.strip()


def test_add_unknown_key(demo_module, capsys):
    assert addons.main(['add', 'nope'], demo_module) == 1
    assert capsys.readouterr().out.strip()
