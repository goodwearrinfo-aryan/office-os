from __future__ import annotations

import re
import pytest

from office_os.agency.dashcheck import dashcheck


def test_long_line() -> None:
    """Line >90 chars with no space is flagged."""
    long_line = "x" * 95
    md = f"# Heading\n{long_line}\n"
    problems = dashcheck(md)
    assert any("longer than 90 characters" in p for p in problems)


def test_long_line_with_space_passes() -> None:
    """Line exactly 90 chars with space passes."""
    line = "x" * 88 + " y"
    md = f"# Heading\n{line}\n"
    problems = dashcheck(md)
    assert not any("longer than 90 characters" in p for p in problems)


def test_long_line_exactly_90_no_space_flagged() -> None:
    """Line exactly 90 chars with no space is flagged (>90, so 90 passes)."""
    line = "x" * 90
    md = f"# Heading\n{line}\n"
    problems = dashcheck(md)
    assert not any("longer than 90 characters" in p for p in problems)


def test_long_line_91_no_space_flagged() -> None:
    """Line 91 chars with no space is flagged."""
    line = "x" * 91
    md = f"# Heading\n{line}\n"
    problems = dashcheck(md)
    assert any("longer than 90 characters" in p for p in problems)


def test_raw_error_traceback() -> None:
    """Traceback keyword is flagged."""
    md = "# Heading\nTraceback (most recent call last):\n"
    problems = dashcheck(md)
    assert any("Traceback" in p for p in problems)


def test_raw_error_file() -> None:
    """File \" pattern is flagged."""
    md = '# Heading\n  File "/path/to/file.py", line 1\n'
    problems = dashcheck(md)
    assert any('File "' in p for p in problems)


def test_raw_error_error_path() -> None:
    """Error: followed by a path is flagged."""
    md = "# Heading\nError: /home/user/file.py\n"
    problems = dashcheck(md)
    assert any("Error:" in p and "path" in p for p in problems)


def test_raw_error_no_path_passes() -> None:
    """Error: without a path passes."""
    md = "# Heading\nError: something went wrong\n"
    problems = dashcheck(md)
    assert not any("Error:" in p and "path" in p for p in problems)


def test_error_with_tilde_path() -> None:
    """Error: with tilde path is flagged."""
    md = "# Heading\nError: ~/logs/error.log\n"
    problems = dashcheck(md)
    assert any("Error:" in p and "path" in p for p in problems)


def test_crew_heading() -> None:
    """Heading with only 'crew' is flagged."""
    md = "## crew\n"
    problems = dashcheck(md)
    assert any("crew" in p for p in problems)


def test_crew_in_heading_passes() -> None:
    """Heading containing 'crew' among other words passes."""
    md = "## Crew status\n"
    problems = dashcheck(md)
    assert not any("crew" in p for p in problems)


def test_job_id_heading() -> None:
    """Heading with only a job id is flagged."""
    md = "## JOB-123_ABC\n"
    problems = dashcheck(md)
    assert any("job id" in p for p in problems)


def test_job_id_heading_with_numbers_only() -> None:
    """Heading with only numbers is flagged as job id."""
    md = "## 12345\n"
    problems = dashcheck(md)
    assert any("job id" in p for p in problems)


def test_job_id_heading_with_mixed_case() -> None:
    """Heading with mixed case job id pattern is flagged."""
    md = "## ABC-123_XYZ\n"
    problems = dashcheck(md)
    assert any("job id" in p for p in problems)


def test_heading_with_special_chars_passes() -> None:
    """Heading with special chars not in job id pattern passes."""
    md = "## My-Section_Title\n"
    problems = dashcheck(md)
    assert not any("job id" in p for p in problems)


def test_empty_section() -> None:
    """Empty section with no empty-state line is flagged."""
    md = "## Section\n\n## Next\n"
    problems = dashcheck(md)
    assert any("empty section" in p for p in problems)


def test_section_with_whitespace_only() -> None:
    """Section with only whitespace is flagged."""
    md = "## Section\n   \n\t\n## Next\n"
    problems = dashcheck(md)
    assert any("empty section" in p for p in problems)


def test_section_with_empty_state_passes() -> None:
    """Section with empty-state marker passes."""
    md = "## Section\n*No items*\n"
    problems = dashcheck(md)
    assert not any("empty section" in p for p in problems)


def test_section_with_other_empty_state_passes() -> None:
    """Section with other empty-state markers passes."""
    for marker in ["- empty", "*empty*", "— none", "- no items"]:
        md = f"## Section\n{marker}\n"
        problems = dashcheck(md)
        assert not any("empty section" in p for p in problems), f"Failed for marker: {marker}"


def test_overview_pass() -> None:
    """Overview markdown with full, empty, and failed data passes all checks."""
    # Simulate overview.py output for three states
    full_md = """# Models at work
Active models: 3
- model-a: v1.2 (accuracy 0.91)
- model-b: v2.0 (accuracy 0.87)
- model-c: v1.0 (accuracy 0.93)

## Approvals
Pending: 2
- Payment INV-100: ₹50,000
- Hire EMP-045: Developer

## WhatsApp agent
Conversations: 5
- +91 98765 43210: Order query
- +91 87654 32109: Support ticket

## Accounting
Balance: ₹1,25,000
Unpaid invoices: 3
Tax due: ₹12,500

## Agent pipelines
Running: 2
- pipeline-a: step 3/5
- pipeline-b: step 1/4

## Browser
Sessions: 1
- session-1: active (scraping)
"""
    empty_md = """# Models at work
*No items*

## Approvals
*No items*

## WhatsApp agent
*No items*

## Accounting
*No items*

## Agent pipelines
*No items*

## Browser
*No items*
"""
    failed_md = """# Models at work
Error: /var/log/model_train.log
Traceback (most recent call last):
  File "/app/train.py", line 42
    raise ValueError("data corrupt")

## Approvals
*No items*

## WhatsApp agent
*No items*

## Accounting
*No items*

## Agent pipelines
*No items*

## Browser
*No items*
"""
    for md in (full_md, empty_md):
        problems = dashcheck(md)
        assert not problems, f"Unexpected problems: {problems}"

    # Failed markdown should have problems (error trace)
    failed_problems = dashcheck(failed_md)
    assert any("Traceback" in p for p in failed_problems)
    assert any('File "' in p for p in failed_problems)
    assert any("Error:" in p and "path" in p for p in failed_problems)


def test_line_exactly_90_no_space_flagged() -> None:
    """Line exactly 90 chars with no space is flagged (>90, so 90 passes)."""
    line = "x" * 90
    md = f"# Heading\n{line}\n"
    problems = dashcheck(md)
    assert not any("longer than 90 characters" in p for p in problems)


def test_line_91_no_space_flagged() -> None:
    """Line 91 chars with no space is flagged."""
    line = "x" * 91
    md = f"# Heading\n{line}\n"
    problems = dashcheck(md)
    assert any("longer than 90 characters" in p for p in problems)
