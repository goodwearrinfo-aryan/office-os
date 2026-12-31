import pytest
from office_os.agency.lintstep import (
    tidy,
    lint,
    _check_syntax,
    _check_unused_imports,
    _check_undefined_names,
    _check_bare_except,
    _check_print_in_library,
)


def test_lint_syntax_error(office, tmp_path):
    problems = lint("bad.py", "x =")
    assert any("SyntaxError" in p for p in problems)
    assert any(":1:" in p for p in problems)


def test_lint_unused_import(office, tmp_path):
    problems = lint("mod.py", "import os\nprint(1)")
    assert any("unused import os" in p for p in problems)


def test_lint_undefined_name(office, tmp_path):
    problems = lint("mod.py", "x = undefined")
    assert any("undefined name undefined" in p for p in problems)


def test_lint_bare_except(office, tmp_path):
    problems = lint("mod.py", "try: pass\nexcept: pass")
    assert any("bare except" in p for p in problems)


def test_lint_print_in_library(office, tmp_path):
    problems = lint("lib.py", "def f(): print('hi')")
    assert any("print left in library code" in p for p in problems)


def test_tidy_trailing(office, tmp_path):
    assert tidy("a b \n") == "a b\n"


def test_tidy_newline(office, tmp_path):
    assert tidy("hi") == "hi\n"


def test_tidy_tabs(office, tmp_path):
    assert tidy("a\tb") == "a    b\n"


def test_tidy_empty(office, tmp_path):
    assert tidy("") == "\n"


def test_tidy_whitespace_only(office, tmp_path):
    assert tidy("   \n\t  \n") == "\n"


def test_lint_multiple_syntax_errors_reports_first(office, tmp_path):
    problems = lint("bad.py", "x =\ny =")
    assert any("SyntaxError" in p for p in problems)
    assert any(":1:" in p for p in problems)


def test_lint_bare_except_colon_only(office, tmp_path):
    problems = lint("mod.py", "try:\n    pass\nexcept:\n    pass")
    assert any("bare except" in p for p in problems)
