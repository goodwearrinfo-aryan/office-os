"""Office changes tab.

`changes(before, after)` takes two dicts of path to text and returns,
sorted by path, one dict per file that differs: {path, what, added, removed, lines}.
what is 'added', 'changed' or 'removed'. lines come from difflib.SequenceMatcher(None, a, b, autojunk=False) over splitlines(): each is {kind, old, new, text} where kind is same, del, add or gap, and old and new are 1-based line numbers or None. Around each change keep three unchanged lines before and after; every longer unchanged stretch, also at the start and end of the file, becomes one {kind: 'gap', old: None, new: None, text: ''}. In a replaced block the removed lines come before the added ones. Cut a line's text at 400 characters and stop a file after 2,000 lines with a last gap. Text is returned as it is, never as HTML.
"""
import difflib
from typing import List, Dict, Any, Tuple, Optional


MAX_LINE_LENGTH = 400
MAX_LINES_PER_FILE = 2000
CONTEXT_LINES = 3


def _truncate(text: str) -> str:
    """Cut text at 400 characters."""
    return text[:MAX_LINE_LENGTH]


def _to_lines(text: Any) -> List[str]:
    """Convert any value to a list of lines, truncating each."""
    if not isinstance(text, str):
        text = str(text)
    return [_truncate(line) for line in text.splitlines()]


def _build_flat_list(a_lines: List[str], b_lines: List[str]) -> List[Dict[str, Any]]:
    """Build flat list of line changes from SequenceMatcher opcodes."""
    matcher = difflib.SequenceMatcher(None, a_lines, b_lines, autojunk=False)
    flat: List[Dict[str, Any]] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                flat.append({
                    "kind": "same",
                    "old": i + 1,
                    "new": j + 1,
                    "text": a_lines[i]
                })
        elif tag == "replace":
            for i in range(i1, i2):
                flat.append({
                    "kind": "del",
                    "old": i + 1,
                    "new": None,
                    "text": a_lines[i]
                })
            for j in range(j1, j2):
                flat.append({
                    "kind": "add",
                    "old": None,
                    "new": j + 1,
                    "text": b_lines[j]
                })
        elif tag == "delete":
            for i in range(i1, i2):
                flat.append({
                    "kind": "del",
                    "old": i + 1,
                    "new": None,
                    "text": a_lines[i]
                })
        elif tag == "insert":
            for j in range(j1, j2):
                flat.append({
                    "kind": "add",
                    "old": None,
                    "new": j + 1,
                    "text": b_lines[j]
                })
    return flat


def _mark_context(flat: List[Dict[str, Any]]) -> List[bool]:
    """Mark which 'same' lines to keep as context (True) vs gap (False)."""
    n = len(flat)
    keep = [False] * n

    # Find indices of changes (del or add)
    change_indices = [i for i, entry in enumerate(flat) if entry["kind"] in ("del", "add")]

    for idx in change_indices:
        # Mark up to 3 same lines before
        count = 0
        for i in range(idx - 1, -1, -1):
            if flat[i]["kind"] == "same" and count < CONTEXT_LINES:
                keep[i] = True
                count += 1
            elif flat[i]["kind"] != "same":
                break

        # Mark up to 3 same lines after
        count = 0
        for i in range(idx + 1, n):
            if flat[i]["kind"] == "same" and count < CONTEXT_LINES:
                keep[i] = True
                count += 1
            elif flat[i]["kind"] != "same":
                break

    return keep


def _compress_with_gaps(flat: List[Dict[str, Any]], keep: List[bool]) -> List[Dict[str, Any]]:
    """Compress flat list by replacing unkept same lines with gap entries."""
    if not flat:
        return []

    result: List[Dict[str, Any]] = []
    i = 0
    n = len(flat)

    while i < n:
        entry = flat[i]
        if entry["kind"] == "same" and not keep[i]:
            # Start of a gap - consume all consecutive unkept same lines
            while i < n and flat[i]["kind"] == "same" and not keep[i]:
                i += 1
            # Add single gap entry
            result.append({"kind": "gap", "old": None, "new": None, "text": ""})
        else:
            result.append(entry)
            i += 1

    return result


def _apply_limits(lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Limit to 2000 lines, add trailing gap if truncated."""
    if len(lines) <= MAX_LINES_PER_FILE:
        return lines
    truncated = lines[:MAX_LINES_PER_FILE]
    # Ensure last entry is a gap
    if truncated[-1]["kind"] != "gap":
        truncated.append({"kind": "gap", "old": None, "new": None, "text": ""})
    return truncated


def _process_file(a_text: Any, b_text: Any) -> Tuple[str, int, int, List[Dict[str, Any]]]:
    """Process a single file, return (what, added, removed, lines)."""
    a_lines = _to_lines(a_text)
    b_lines = _to_lines(b_text)

    if not a_lines and not b_lines:
        return "changed", 0, 0, []

    flat = _build_flat_list(a_lines, b_lines)
    if not flat:
        return "changed", 0, 0, []

    keep = _mark_context(flat)
    compressed = _compress_with_gaps(flat, keep)
    limited = _apply_limits(compressed)

    added = sum(1 for e in limited if e["kind"] == "add")
    removed = sum(1 for e in limited if e["kind"] == "del")

    if not a_lines:
        what = "added"
    elif not b_lines:
        what = "removed"
    else:
        what = "changed"

    return what, added, removed, limited


def changes(before: Dict[Any, Any], after: Dict[Any, Any]) -> List[Dict[str, Any]]:
    """Return sorted list of file changes between before and after dicts."""
    all_paths = set(before.keys()) | set(after.keys())
    result: List[Dict[str, Any]] = []

    for path in sorted(all_paths):
        in_before = path in before
        in_after = path in after

        if in_before and in_after:
            # File exists in both - check if content differs
            if before[path] == after[path]:
                continue  # No change, skip
            what, added, removed, lines = _process_file(before[path], after[path])
        elif in_before:
            # File only in before - removed
            what, added, removed, lines = _process_file(before[path], "")
        else:
            # File only in after - added
            what, added, removed, lines = _process_file("", after[path])

        result.append({
            "path": path,
            "what": what,
            "added": added,
            "removed": removed,
            "lines": lines
        })

    return result
