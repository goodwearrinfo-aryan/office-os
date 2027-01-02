"""Basic Office: one file to download, and a page that plays the sample on any web host. Fixed; skipped until it's written."""
import json
import re
import subprocess
import sys
import zipfile

import pytest

pack = pytest.importorskip("office_os.basic.pack")


@pytest.fixture
def source(tmp_path):
    d = tmp_path / "basic"
    (d / "__pycache__").mkdir(parents=True)
    (d / "__init__.py").write_text('"""x"""\n')
    (d / "__main__.py").write_text("import pkgutil, sys\nfrom . import helper\n\ndef main(argv=None):\n"
                                   "    print(helper.WORD, pkgutil.get_data(__package__, 'page.html').decode(), sys.argv[1:])\n    return 4\n")
    (d / "helper.py").write_text("WORD = 'hello'\n")
    (d / "page.html").write_text('<div id="office"></div><script src="view.js"></script><script src="draw.js"></script>')
    (d / "view.js").write_text("//v"), (d / "draw.js").write_text("//d")
    (d / "__pycache__" / "x.pyc").write_bytes(b"0"), (d / "notes.txt").write_text("private")
    return d


def test_one_file_that_runs_anywhere(source, tmp_path):
    f = pack.one_file(source, tmp_path / "out" / "office.pyz")
    r = subprocess.run([sys.executable, str(f), "a"], capture_output=True, text=True, cwd=str(tmp_path / "out"), timeout=30)
    assert r.returncode == 4 and r.stdout.startswith("hello <div") and "['a']" in r.stdout, r.stderr
    names = zipfile.ZipFile(f).namelist()
    assert not [n for n in names if n.endswith((".pyc", ".txt"))] and any(n.endswith("view.js") for n in names)
    assert f.read_bytes() == pack.one_file(source, tmp_path / "again.pyz").read_bytes()


def test_a_page_that_plays_by_itself(source, tmp_path):
    d = pack.site(source, tmp_path / "site", [{"title": "</script><b>", "at": 0}, {"title": "two", "at": 1}])
    assert sorted(p.name for p in d.iterdir()) == ["draw.js", "frames.js", "index.html", "view.js"]
    html = (d / "index.html").read_text(encoding="utf-8")
    assert re.findall(r'src="([^"]+)"', html) == ["frames.js", "view.js", "draw.js"]
    frames = (d / "frames.js").read_text(encoding="utf-8")
    assert frames.startswith("window.OFFICE_FRAMES = ") and "</script>" not in frames
    assert json.loads(frames[len("window.OFFICE_FRAMES = "):].rstrip().rstrip(";"))[1]["title"] == "two"
    with pytest.raises(ValueError):
        pack.site(source, tmp_path / "s2", [])
