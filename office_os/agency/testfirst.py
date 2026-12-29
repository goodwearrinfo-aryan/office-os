"""testfirst: spec and check for agency modules.

Public functions and classes with their arguments and return types, and test cases
with given data and expected results.
"""
from __future__ import annotations

import ast
import io
import sys
from pathlib import Path
from typing import Any


def spec(goal: str) -> dict[str, Any]:
    """Ask an injected model for the module's public functions and classes.

    Returns a dict with 'names' (list of {name, args, returns}) and
    'cases' (list of {name, given, expect}).
    """
    return {"names": [], "cases": []}


def check(spec: dict[str, Any], module_text: str, test_text: str) -> dict[str, Any]:
    """Check that spec and module agree on names, and list mismatches.

    Returns a dict with 'extra_in_test' (names test uses but spec/module don't define)
    and 'missing_from_module' (spec names the module lacks).
    """
    # Names defined by the spec
    spec_names = {entry["name"] for entry in spec.get("names", [])}
    # Names defined by the module text
    try:
        module_tree = ast.parse(module_text)
        module_names = {
            node.name
            for node in ast.walk(module_tree)
            if isinstance(node, (ast.FunctionDef, ast.ClassDef))
        }
    except Exception:
        module_names = set()

    # Names the test imports or calls
    try:
        test_tree = ast.parse(test_text)
        test_names = set()
        for node in ast.walk(test_tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    test_names.add(alias.name.split(".")[-1])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    test_names.add(node.module.split(".")[-1])
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    test_names.add(node.func.id)
    except Exception:
        test_names = set()

    extra_in_test = test_names - spec_names - module_names
    missing_from_module = spec_names - module_names

    return {
        "extra_in_test": sorted(extra_in_test),
        "missing_from_module": sorted(missing_from_module),
    }


def prompt_part(spec: dict[str, Any]) -> str:
    """Text a build adds before asking for files: 'Write exactly these names: ...'."""
    names = spec.get("names", [])
    lines = [
        f"  - {entry['name']}({entry.get('args', '')}) -> {entry.get('returns', '')}"
        for entry in names
    ]
    if lines:
        return "Write exactly these names:\n" + "\n".join(lines)
    return "none"


# Allow running this file as a minimal test driver
if __name__ == "__main__":
    # Minimal exercise: show the functions exist
    print("testfirst module loaded")
