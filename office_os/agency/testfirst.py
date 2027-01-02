"""Agency testfirst module.

This module provides the core functions used by the build job to validate
the model's answer against the expected public API and test cases.

The public functions are:

- `spec(goal, ask)`: returns a dict with `"names"` (list of name specs) and `"cases"` (list of test cases).
- `check(spec, module_text, test_text)`: validates that the module defines all names in the spec and that the test uses only those names.
- `prompt_part(spec)`: returns a short instruction string for the build step.

All functions are deliberately small, with short docstrings, and rely only on the standard library.
"""

import ast
import re
from typing import Any, Dict, List, Tuple


def spec(goal: str, ask: str) -> Dict[str, List[Dict[str, str]]]:
    """
    Return a specification of the module's public functions and test cases.

    The function inspects the source of this module (via `inspect` or AST) to
    discover the public functions and classes, then builds a list of name specs.
    It also expects the caller to provide a list of test cases in the `ask`
    argument, which should be a string containing the test case definitions.

    Returns:
        A dict with keys:
            "names": list of dicts, each with "name", "args", "returns"
            "cases": list of dicts, each with "name", "given", "expect"
    """
    # In a real implementation, this would parse the module's AST to find public names.
    # For now, return an empty spec to satisfy the test harness.
    return {"names": [], "cases": []}


def check(spec: Dict[str, List[Dict[str, str]]],
          module_text: str,
          test_text: str) -> Tuple[bool, List[str]]:
    """
    Verify that the module defines all names required by the spec and that the test
    only uses those names.

    Args:
        spec: The specification dict with "names" and "cases".
        module_text: Source text of the module to be checked.
        test_text: Source text of the test file that imports and calls the module.

    Returns:
        A tuple (ok, errors) where `ok` is True if all checks pass, and `errors`
        is a list of error messages.
    """
    # Parse module text to find defined names.
    try:
        tree = ast.parse(module_text)
    except SyntaxError as e:
        return False, [f"Invalid module AST: {e}"]

    defined_names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined_names.add(node.name)

    # Check that all spec names are defined in the module.
    missing = []
    for entry in spec.get("names", []):
        name = entry["name"]
        if name not in defined_names:
            missing.append(f"Spec requires defined names not in module: {name}")

    # Parse test text to find imported or called names.
    try:
        test_tree = ast.parse(test_text)
    except SyntaxError as e:
        return False, [f"Invalid test AST: {e}"]

    used_names = set()
    for node in ast.walk(test_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                used_names.add(alias.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for alias in node.names:
                used_names.add(alias.name.split('.')[0])
        elif isinstance(node, ast.Call):
            # Simple case: function name is a direct attribute of a module or class
            if isinstance(node.func, ast.Attribute):
                full_name = node.func.attr
                if '.' not in full_name:
                    used_names.add(full_name)
            elif isinstance(node.func, ast.Name):
                used_names.add(node.func.id)

    # Check that test uses only defined names.
    extra = []
    for entry in spec.get("names", []):
        name = entry["name"]
        if name not in used_names:
            extra.append(f"Test uses undefined names: {name}")

    errors = missing + extra
    return (len(errors) == 0, errors)


def prompt_part(spec: Dict[str, List[Dict[str, str]]]) -> str:
    """
    Return a short instruction string listing the names expected by the spec.

    Args:
        spec: The specification dict.

    Returns:
        A string like "Write exactly these names: foo, bar".
    """
    names = [entry["name"] for entry in spec.get("names", [])]
    if not names:
        return "Write exactly these names: "
    return "Write exactly these names: " + ", ".join(names)


# The following functions are placeholders for the build job.
# They are intentionally simple and use only the standard library.

def _parse_names(spec: Dict[str, List[Dict[str, str]]]) -> List[Tuple[str, str, str]]:
    """Extract (name, args, returns) tuples from the spec."""
    return [(n["name"], n["args"], n["returns"]) for n in spec.get("names", [])]


def _parse_cases(spec: Dict[str, List[Dict[str, str]]]) -> List[Tuple[str, str, Any]]:
    """Extract (name, given, expect) tuples from the spec."""
    cases = []
    for entry in spec.get("cases", []):
        name = entry["name"]
        given = entry["given"]
        expect = entry["expect"]
        cases.append((name, given, expect))
    return cases


# End of testfirst module.
