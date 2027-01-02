"""A build passes only when its own files import and its own tests really ran."""
from office_os.agency import builder


def _put(root, files):
    for p, text in files.items():
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_text(text, encoding="utf-8")


def test_a_module_that_doesnt_import_fails(tmp_path):
    _put(tmp_path, {"office_os/__init__.py": "", "office_os/broken.py": "from office_os.nothing_here import x\n"})
    ok, why = builder.own_check(tmp_path, ["office_os/broken.py"])
    assert not ok and "doesn't import" in why


def test_own_tests_skipped_for_an_import_failure_fail(tmp_path):
    _put(tmp_path, {"office_os/__init__.py": "", "office_os/fine.py": "X = 1\n",
                    "tests/test_fine.py": "import pytest\nmissing = pytest.importorskip('office_os.not_there')\n"
                                          "def test_x():\n    assert missing\n"})
    ok, why = builder.own_check(tmp_path, ["office_os/fine.py", "tests/test_fine.py"])
    assert not ok and "skipped" in why


def test_a_good_build_passes_and_keeps_a_declared_skip(tmp_path):
    _put(tmp_path, {"office_os/__init__.py": "", "office_os/fine.py": "X = 1\n",
                    "tests/test_fine.py": "import pytest\nfrom office_os.fine import X\n"
                                          "def test_x():\n    assert X == 1\n"
                                          "@pytest.mark.skip(reason='needs a browser')\n"
                                          "def test_browser():\n    pass\n"})
    ok, note = builder.own_check(tmp_path, ["office_os/fine.py", "tests/test_fine.py"])
    assert ok and "needs a browser" in note


def test_own_tests_that_all_skip_fail(tmp_path):
    _put(tmp_path, {"office_os/__init__.py": "", "office_os/fine.py": "X = 1\n",
                    "tests/test_fine.py": "import pytest\npytestmark = pytest.mark.skip(reason='later')\n"
                                          "def test_x():\n    pass\n"})
    ok, why = builder.own_check(tmp_path, ["office_os/fine.py", "tests/test_fine.py"])
    assert not ok and "didn't run and pass" in why


def test_a_failed_build_keeps_test_names_and_one_scrubbed_line():
    tail = ("....F\nE   AssertionError: key nvapi-" + "a" * 20 + " for me@x.org\n"
            "FAILED tests/test_x.py::test_one - AssertionError: boom\nERROR tests/test_y.py - ImportError\n1 failed, 4 passed")
    note = builder.fail_note(tail)
    assert note["tests"] == ["tests/test_x.py::test_one", "tests/test_y.py"]
    assert "nvapi" not in note["error"] and "me@x.org" not in note["error"] and len(note["error"]) <= 240
