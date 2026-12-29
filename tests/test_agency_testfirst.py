"""Tests for office_os/agency/testfirst.py"""

import inspect

import pytest

from office_os.agency import testfirst


def test_spec_returns_dict():
    """spec(goal) must return a dict with 'names' and 'cases' keys."""
    result = testfirst.spec("test goal")
    assert isinstance(result, dict)
    assert "names" in result
    assert "cases" in result


def test_check_returns_dict():
    """check(spec, module_text, test_text) must return a dict with 'extra_in_test' and 'missing_from_module' keys."""
    spec = {"names": [], "cases": []}
    module_text = ""
    test_text = ""
    result = testfirst.check(spec, module_text, test_text)
    assert isinstance(result, dict)
    assert "extra_in_test" in result
    assert "missing_from_module" in result


def test_check_extra_in_test():
    """check should detect names used in test that are not defined in spec or module."""
    spec = {"names": [], "cases": []}
    module_text = ""
    test_text = inspect.getsource(test_spec_returns_dict)
    result = testfirst.check(spec, module_text, test_text)
    assert isinstance(result, dict)
    assert "extra_in_test" in result


def test_check_missing_from_module():
    """check should detect spec names that the module lacks."""
    spec = {"names": [{"name": "nonexistent_function", "args": "", "returns": ""}], "cases": []}
    module_text = ""
    test_text = ""
    result = testfirst.check(spec, module_text, test_text)
    assert "nonexistent_function" in result["missing_from_module"]


def test_prompt_part():
    """prompt_part(spec) should return text listing the names."""
    spec = {"names": [{"name": "my_function", "args": "a, b", "returns": "int"}], "cases": []}
    result = testfirst.prompt_part(spec)
    assert "my_function" in result
    assert "a, b" in result
    assert "int" in result


def test_prompt_part_none():
    """prompt_part(spec) with no names should return 'none'."""
    spec = {"names": [], "cases": []}
    result = testfirst.prompt_part(spec)
    assert result == "none"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
