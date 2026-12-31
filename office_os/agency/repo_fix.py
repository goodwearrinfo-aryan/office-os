"""Office agency module: propose a fix for failing repo tests, keep it as a patch.

When the morning check finds a repo's tests failing, this module writes one fix
and keeps it as a patch; it never pushes, merges or opens anything.
"""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

UNSAFE_WORDS = (
    "order", "trade", "exchange", "broker", "buy", "sell", "position", "live",
    "key", "secret", "token", "password", ".env", "credential",
    "config", "settings", ".github", "deploy", "dockerfile",
)


def safe_path(path: Path, text: str, root: Path) -> bool:
    """Return False if path is outside root, or if path or text touches unsafe topics."""
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    low_path = str(path).lower()
    low_text = text.lower()
    for w in UNSAFE_WORDS:
        if w in low_path or w in low_text:
            return False
    return True


def _extract_files_from_tail(tail: str, root: Path, max_files: int = 3) -> List[Path]:
    """Extract up to max_files test file paths mentioned in the pytest tail."""
    files: List[Path] = []
    seen = set()
    for line in tail.splitlines():
        m = re.search(r"(test_[^\s:]+|[^\s:]+_test\.py)", line)
        if m:
            name = m.group(1)
            p = (root / name).resolve()
            try:
                p.relative_to(root.resolve())
            except ValueError:
                continue
            if p not in seen and p.exists():
                seen.add(p)
                files.append(p)
                if len(files) >= max_files:
                    break
    return files


def _read_file_safely(path: Path, limit: int = 6000) -> str:
    """Read file text up to limit characters."""
    try:
        text = path.read_text(errors="ignore")
    except OSError:
        return ""
    return text[:limit]


def _parse_model_response(response: str) -> Dict[str, str]:
    """Parse model response into {path: text} dict."""
    files: Dict[str, str] = {}
    pattern = re.compile(r"=== FILE: (.+?) ===\n(.*?)\n=== END FILE ===", re.DOTALL)
    for m in pattern.finditer(response):
        path = m.group(1).strip()
        content = m.group(2)
        files[path] = content
    return files


def propose(
    root: Path,
    tail: str,
    ask: Callable[[str], str],
    most_files: int = 3,
) -> Optional[Dict[str, Any]]:
    """Propose a fix for failing tests.

    Returns {'files': {path: text}, 'why': str} or None if nothing safe or too many files.
    """
    # Get files mentioned in tail (up to most_files)
    tail_files = _extract_files_from_tail(tail, root, max_files=most_files)

    # Build prompt with tail and file contents
    prompt_parts = ["The tests failed. Here is the tail of the pytest output:\n", tail]
    for f in tail_files:
        prompt_parts.append(f"\n=== FILE: {f.relative_to(root)} ===")
        prompt_parts.append(_read_file_safely(f))
        prompt_parts.append("=== END FILE ===")
    prompt_parts.append("\nPropose a fix. Return only FILE blocks.")
    prompt = "".join(prompt_parts)

    # Call model
    response = ask(prompt)
    proposed = _parse_model_response(response)

    # Filter safe files
    safe_files: Dict[str, str] = {}
    for rel_path, content in proposed.items():
        abs_path = (root / rel_path).resolve()
        if safe_path(abs_path, content, root):
            safe_files[rel_path] = content

    # Drop if too many files would change
    if len(safe_files) > most_files or not safe_files:
        return None

    return {"files": safe_files, "why": "fix failing tests"}


def patch(root: Path, files: Dict[str, str]) -> str:
    """Build a unified diff for the given files."""
    diffs: List[str] = []
    for rel_path, new_text in files.items():
        abs_path = root / rel_path
        try:
            old_text = abs_path.read_text(errors="ignore")
        except OSError:
            old_text = ""
        old_lines = old_text.splitlines(keepends=True)
        new_lines = new_text.splitlines(keepends=True)
        diff = difflib.unified_diff(
            old_lines, new_lines,
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            lineterm="",
        )
        diffs.extend(diff)
    return "\n".join(diffs)


def keep(
    state_dir: Path,
    repo: str,
    day: str,
    files: Dict[str, str],
    why: str,
    ok: bool,
) -> Dict[str, Any]:
    """Write a fix record to state_dir/repo-fix/<repo>-<day>.json and return it."""
    fix_dir = state_dir / "repo-fix"
    fix_dir.mkdir(parents=True, exist_ok=True)
    diff_text = patch(Path("."), files)  # root doesn't matter for diff content
    record = {
        "repo": repo,
        "day": day,
        "why": why,
        "ok": ok,
        "patch": diff_text,
    }
    out_file = fix_dir / f"{repo}-{day}.json"
    tmp = out_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=1))
    tmp.replace(out_file)
    return record


def latest(state_dir: Path, day: str) -> List[Dict[str, Any]]:
    """List that day's kept fixes that passed (ok=True)."""
    fix_dir = state_dir / "repo-fix"
    if not fix_dir.exists():
        return []
    results: List[Dict[str, Any]] = []
    for p in sorted(fix_dir.glob(f"*-{day}.json")):
        try:
            data = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if data.get("ok") is True:
            results.append(data)
    return results
