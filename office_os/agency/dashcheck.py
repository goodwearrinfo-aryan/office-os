from __future__ import annotations

import re
from typing import List


def dashcheck(markdown: str) -> List[str]:
    """Check markdown for dashboard doc problems."""
    problems: List[str] = []
    lines = markdown.splitlines()

    # Check 1: Lines longer than 90 chars with no space to wrap
    for i, line in enumerate(lines, 1):
        if len(line) > 90 and " " not in line:
            problems.append(f"Line {i}: longer than 90 characters with no space to wrap")

    # Check 2: Raw error traces
    for i, line in enumerate(lines, 1):
        if "Traceback" in line:
            problems.append(f"Line {i}: contains raw error trace ('Traceback')")
        if 'File "' in line:
            problems.append(f"Line {i}: contains raw error trace ('File \"')")
        # Error: followed by a path (starts with / or ~ or contains /)
        if re.search(r"Error:\s*(?:[~/]|.*/)", line):
            problems.append(f"Line {i}: contains raw error trace ('Error:' followed by a path)")

    # Check 3: Headings with only 'crew' or job id
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            heading_text = stripped.lstrip("#").strip()
            if heading_text.lower() == "crew":
                problems.append(f"Line {i}: heading contains only 'crew'")
            # Job id pattern: uppercase letters, numbers, hyphens, underscores
            if re.fullmatch(r"[A-Z0-9_-]+", heading_text) and heading_text:
                problems.append(f"Line {i}: heading contains only a job id")

    # Check 4: Empty sections with no empty-state line
    heading_indices = [i for i, line in enumerate(lines) if line.strip().startswith("#")]
    for idx, h_idx in enumerate(heading_indices):
        next_h_idx = heading_indices[idx + 1] if idx + 1 < len(heading_indices) else len(lines)
        section_lines = lines[h_idx + 1:next_h_idx]
        # Check if section has any non-whitespace content
        has_content = any(line.strip() for line in section_lines)
        if not has_content:
            problems.append(f"Line {h_idx + 1}: empty section with no empty-state line")
        else:
            # Check if the only content is an empty-state marker
            non_empty_lines = [line for line in section_lines if line.strip()]
            if len(non_empty_lines) == 1:
                content = non_empty_lines[0].strip()
                # Empty state markers: *No items*, - empty, *empty*, — none, - no items, etc.
                empty_state_patterns = [
                    r"^\*No items\*$",
                    r"^- empty$",
                    r"^\*empty\*$",
                    r"^— none$",
                    r"^- no items$",
                ]
                is_empty_state = any(re.match(p, content, re.IGNORECASE) for p in empty_state_patterns)
                if not is_empty_state:
                    # Has content but not recognized as empty-state - this is fine, it's real content
                    pass

    return problems
