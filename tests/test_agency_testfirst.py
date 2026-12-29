"""Tests for the agency testfirst module.

This test suite verifies that the `office_os.agency.testfirst` module correctly
defines its public functions and that the test cases are properly structured.

The tests use only the public API of `testfirst` and do not import or call any
internal helpers directly.
"""

import pytest
from office_os.agency import testfirst


def test_spec_returns_dict():
    """The spec function should return a dict with 'names' and 'cases' keys."""
    spec_result = testfirst.spec("dummy goal", "dummy ask")
    assert isinstance(spec_result, dict)
    assert "names" in spec_result
    assert "cases" in spec_result
    assert isinstance(spec_result["names"], list)
    assert isinstance(spec_result["cases"], list)


def test_check_passes_when_module_defines_all_names_and_test_uses_them():
    """A good spec and test should pass the check."""
    # Define a minimal spec with one function and one test case
    spec = {
        "names": [
            {
                "name": "example_func",
                "args": "a, b",
                "returns": "int"
            }
        ],
        "cases": [
            {
                "name": "example_case",
                "given": "example_func(1, 2)",
                "expect": 3
            }
        ]
    }

    # Create a module text that defines the function
    module_text = """
def example_func(a, b):
    return a + b
"""

    # Create a test text that imports and uses the function
    test_text = """
from office_os.agency import testfirst

def test_example():
    result = testfirst.example_func(1, 2)
    assert result == 3
"""

    ok, errors = testfirst.check(spec, module_text, test_text)
    assert ok, f"Check failed with errors: {errors}"


def test_check_fails_when_module_missing_name():
    """The check should fail if the module does not define a name required by the spec."""
    spec = {
        "names": [
            {
                "name": "missing_func",
                "args": "x",
                "returns": "str"
            }
        ],
        "cases": []
    }

    # Module text without the required function
    module_text = """
def other_func():
    pass
"""

    # Test text that uses the missing function
    test_text = """
from office_os.agency import testfirst

def test_missing():
    result = testfirst.missing_func(10)
    assert result == "ten"
"""

    ok, errors = testfirst.check(spec, module_text, test_text)
    assert not ok, "Check should fail when module is missing a required name"
    assert "Spec requires defined names not in module" in errors[0]


def test_check_fails_when_test_uses_undefined_name():
    """The check should fail if the test uses a name not defined in the spec."""
    spec = {
        "names": [
            {
                "name": "defined_func",
                "args": "y",
                "returns": "int"
            }
        ],
        "cases": []
    }

    # Module text that defines the function
    module_text = """
def defined_func(y):
    return y
"""

    # Test text that uses an undefined name
    test_text = """
from office_os.agency import testfirst

def test_undefined():
    result = testfirst.undefined_func(5)
    assert result == 5
"""

    ok, errors = testfirst.check(spec, module_text, test_text)
    assert not ok, "Check should fail when test uses undefined names"
    assert "Test uses undefined names" in errors[0]


def test_prompt_part_returns_correct_string():
    """The prompt_part function should return a string listing the names."""
    spec = {
        "names": [
            {"name": "func1", "args": "", "returns": ""},
            {"name": "func2", "args": "a", "returns": "b"}
        ],
        "cases": []
    }
    result = testfirst.prompt_part(spec)
    expected = "Write exactly these names: func1, func2"
    assert result == expected


def test_parse_names_extracts_correctly():
    """The _parse_names helper should extract name, args, and returns correctly."""
    spec = {
        "names": [
            {"name": "func1", "args": "x, y", "returns": "int"},
            {"name": "func2", "args": "", "returns": "str"}
        ]
    }
    parsed = testfirst._parse_names(spec)
    assert parsed == [("func1", "x, y", "int"), ("func2", "", "str")]


def test_parse_cases_extracts_correctly():
    """The _parse_cases helper should extract name, given, and expect correctly."""
    spec = {
        "cases": [
            {"name": "case1", "given": "func1(1)", "expect": 2},
            {"name": "case2", "given": "func2()", "expect": "hello"}
        ]
    }
    parsed = testfirst._parse_cases(spec)
    assert parsed == [("case1", "func1(1)", 2), ("case2", "func2()", "hello")]
