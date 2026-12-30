from __future__ import annotations

import ast
import re
import sys
from pathlib import Path


class ModuleNotAllowedError(RuntimeError):
    """Raised when an import is not permitted."""


def _extract_imports(source: str) -> set[str]:
    """Return the top-level module names imported in *source*."""
    try:
        tree = ast.parse(source)
    except IndentationError:
        # Fallback: extract imports with regex for malformed try/except blocks
        modules: set[str] = set()
        for line in source.splitlines():
            stripped = line.strip()
            if stripped.startswith("import "):
                for part in stripped[7:].split(","):
                    mod = part.strip().split(".")[0]
                    if mod:
                        modules.add(mod)
            elif stripped.startswith("from "):
                match = re.match(r"from\s+(\S+)\s+import", stripped)
                if match:
                    mod = match.group(1).split(".")[0]
                    modules.add(mod)
        return modules

    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name.split(".")[0]
                modules.add(mod)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mod = node.module.split(".")[0]
                modules.add(mod)
    return modules


def _has_license_text(source: str) -> bool:
    """Return True if *source* looks like a copied licence/copyright notice."""
    lower = source.lower()
    if re.search(r"copyright|licence|license|stack overflow", lower):
        return True
    lines = source.splitlines()
    if lines and lines[0].strip().startswith("#"):
        if any(kw in lower for kw in ("copyright", "permission")):
            return True
    return False


def _stdlib_names() -> set[str]:
    """Return the set of standard-library module names for this interpreter."""
    if hasattr(sys, "stdlib_module_names"):
        return set(sys.stdlib_module_names)
    # Fallback for older Python versions
    return {
        "os", "sys", "json", "collections", "pathlib", "re", "ast",
        "math", "random", "datetime", "itertools", "functools", "typing",
        "decimal", "fractions", "statistics", "string", "textwrap", "unicodedata",
        "hashlib", "hmac", "secrets", "uuid", "base64", "binascii", "quopri",
        "uu", "email", "mailbox", "mimetypes", "html", "xml", "csv", "configparser",
        "argparse", "getopt", "logging", "traceback", "inspect", "dis", "ast",
        "symtable", "tokenize", "keyword", "token", "tabnanny", "pyclbr", "py_compile",
        "compileall", "dis", "pickle", "copyreg", "shelve", "marshal", "dbm", "sqlite3",
        "zlib", "gzip", "bz2", "lzma", "zipfile", "tarfile", "csv", "plistlib",
        "subprocess", "threading", "multiprocessing", "concurrent", "asyncio",
        "socket", "ssl", "select", "selectors", "signal", "mmap", "ctypes",
        "platform", "errno", "resource", "sysconfig", "os", "io", "time", "calendar",
        "locale", "gettext", "codecs", "encodings", "typing", "dataclasses", "enum",
        "collections", "heapq", "bisect", "array", "weakref", "types", "copy", "pprint",
        "reprlib", "numbers", "fractions", "decimal", "math", "cmath", "random",
        "statistics", "itertools", "functools", "operator", "contextlib", "abc",
        "importlib", "pkgutil", "modulefinder", "runpy", "importlib.metadata",
        "importlib.resources", "importlib.abc", "importlib.machinery", "importlib.util",
        "warnings", "dataclasses", "contextvars", "asyncio", "tracemalloc", "gc",
        "sys", "builtins", "__main__", "__future__",
    }


def depcheck(
    imports: list[str],
    files: list[str],
    allowlist: list[str],
) -> None:
    """Check that every import in *imports* is standard library or allowed.

    Parameters
    ----------
    imports:
        List of import strings (may be full dotted paths or try/except blocks).
    files:
        List of file paths that were scanned (used for licence checking).
    allowlist:
        Module names that are permitted as third-party (case-insensitive).

    Raises
    ------
    ModuleNotAllowedError
        If any import is not part of the standard library and not in *allowlist*,
        or if a file contains a licence/copyright header.
    """
    stdlib = {name.lower() for name in _stdlib_names()}
    allowed = {name.lower() for name in allowlist}

    for imp in imports:
        clean = imp.strip()
        if not clean:
            continue
        if clean.lower().startswith("try:"):
            inner = _extract_imports(clean)
            for mod in inner:
                top = mod.split(".")[0].lower()
                if top not in stdlib and top not in allowed:
                    raise ModuleNotAllowedError(mod)
            continue

        top = clean.split(".")[0].lower()
        if top not in stdlib and top not in allowed:
            raise ModuleNotAllowedError(clean)

    for filepath in files:
        p = Path(filepath)
        if not p.exists():
            continue
        source = p.read_text(encoding="utf-8")
        if _has_license_text(source):
            raise ModuleNotAllowedError("licence_header")
