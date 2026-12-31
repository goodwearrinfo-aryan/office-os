from __future__ import annotations

import ast
from typing import List


class LintError(RuntimeError):
    """Raised when linting finds a problem."""


def tidy(text: str) -> str:
    """Strip trailing spaces, ensure one trailing newline, expand tabs to 4 spaces."""
    lines = text.splitlines()
    cleaned = [line.rstrip().replace("\t", "    ") for line in lines]
    # Remove trailing empty lines
    while cleaned and cleaned[-1] == "":
        cleaned.pop()
    return "\n".join(cleaned) + "\n"


def _check_syntax(path: str, text: str) -> List[str]:
    problems = []
    try:
        compile(text, path, "exec")
    except SyntaxError as e:
        line = e.lineno or 1
        problems.append(f"{path}:{line}: SyntaxError: {e.msg}")
    return problems


def _check_unused_imports(path: str, text: str) -> List[str]:
    problems = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return problems

    imported_names = set()
    used_names = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                imported_names.add((name, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                name = alias.asname or alias.name
                imported_names.add((name, node.lineno))
        elif isinstance(node, ast.Name):
            used_names.add(node.id)
        elif isinstance(node, ast.Attribute):
            used_names.add(node.attr)

    for name, lineno in imported_names:
        if name not in used_names:
            problems.append(f"{path}:{lineno}: unused import {name}")

    return problems


def _check_undefined_names(path: str, text: str) -> List[str]:
    problems = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return problems

    defined_names = set()
    used_names = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined_names.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            defined_names.add(node.id)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used_names.append((node.id, node.lineno))

    builtins = set(dir(__builtins__))
    for name, lineno in used_names:
        if name not in defined_names and name not in builtins:
            problems.append(f"{path}:{lineno}: undefined name {name}")

    return problems


def _check_bare_except(path: str, text: str) -> List[str]:
    problems = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return problems

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            problems.append(f"{path}:{node.lineno}: bare except")

    return problems


def _check_print_in_library(path: str, text: str) -> List[str]:
    problems = []
    if not path.endswith(".py"):
        return problems

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return problems

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id == "print":
                problems.append(f"{path}:{node.lineno}: print left in library code")

    return problems


def lint(path: str, text: str) -> List[str]:
    """Return a list of lint problems for the given file text."""
    problems = []
    problems.extend(_check_syntax(path, text))
    problems.extend(_check_unused_imports(path, text))
    problems.extend(_check_undefined_names(path, text))
    problems.extend(_check_bare_except(path, text))
    problems.extend(_check_print_in_library(path, text))
    return problems
