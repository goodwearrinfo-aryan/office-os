"""This repo is public: the firms Office was compared with are never named in it.

Kept as hashes, so the list itself names nobody. To add one:
python3 -c "import hashlib; print(hashlib.sha256(b'the name in lower case').hexdigest()[:16])"
"""
import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRMS = {
    "c6cc5358ce7ba718",
    "ee227b786fdf1361",
    "73ac4be9d7248d12",
    "97d164ff3d3cdc9b",
    "2fed02a7a756a640",
    "977e91dd634b20c9",
}


def firms_in(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    grams = set(words) | {" ".join(p) for p in zip(words, words[1:])}
    return {g for g in grams if hashlib.sha256(g.encode()).hexdigest()[:16] in FIRMS}


def test_no_firm_is_named_anywhere_in_the_repo():
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT,
                           capture_output=True, text=True).stdout.splitlines()
    if not files:  # a copy without git (a tarball, as Office's workers use): look at every file
        skip = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"}
        files = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
                 if p.is_file() and not skip & set(p.relative_to(ROOT).parts)]
    named = [f for f in files if (ROOT / f).is_file() and (ROOT / f).suffix != ".whl"
             and firms_in((ROOT / f).read_text(errors="ignore"))]
    assert files and named == [], "names a firm: " + ", ".join(named)


def test_the_check_finds_a_name(monkeypatch):
    monkeypatch.setitem(globals(), "FIRMS", {hashlib.sha256(b"acme works").hexdigest()[:16]})
    assert firms_in("Ask Acme-Works first") == {"acme works"} and not firms_in("Ask Acme first")
