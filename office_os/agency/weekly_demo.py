"""Office weekly demo script generator for small Indian businesses.

This module provides functions to generate a Markdown script summarizing
the last 7 days' finished builds and merged or opened PRs.
"""

import datetime
from typing import Callable, List, Tuple

def _default_jobs(start: int, end: int) -> List[Tuple[str, int]]:
    """Return a list of dummy jobs for the given time range."""
    return [("Job", 100)]  # One job taking 100 paise (1 rupee) as dummy data

def _default_prs(start: int, end: int) -> List[Tuple[str, bool, bool]]:
    """Return a list of dummy PRs for the given time range."""
    return [("PR", True, False)]  # One merged PR

def _inject_dependencies(
    jobs: Callable[[int, int], List[Tuple[str, int]]],
    prs: Callable[[int, int], List[Tuple[str, bool, bool]]],
) -> Tuple[Callable[[int, int], List[Tuple[str, int]]], Callable[[int, int], List[Tuple[str, bool, bool]]]]:
    """Swap default jobs and PRs with custom ones if provided."""
    return jobs, prs

def _format_date(d: datetime.datetime) -> str:
    """Format a datetime as YYYY-MM-DD."""
    return d.strftime("%Y-%m-%d")

def week(
    jobs: Callable[[int, int], List[Tuple[str, int]]],
    prs: Callable[[int, int], List[Tuple[str, bool, bool]]],
    now: Callable[[], datetime.datetime],
) -> List[str]:
    """Collect the last 7 days' finished builds and merged or opened PRs.

    Args:
        jobs: Callable that takes start and end seconds and returns a list of
            (job_name, duration_in_paise) tuples.
        prs: Callable that takes start and end seconds and returns a list of
            (pr_title, is_merged, is_opened) tuples.
        now: Callable returning the current datetime.

    Returns:
        A list of Markdown lines for the weekly demo script.
    """
    # Calculate the start of the week (7 days before 'now')
    start_of_week = now() - datetime.timedelta(days=7)
    start_seconds = int(start_of_week.timestamp())
    end_seconds = int(now().timestamp())

    # Get jobs and PRs that finished/opened in the last 7 days
    job_list = jobs(start_seconds, end_seconds)
    pr_list = prs(start_seconds, end_seconds)

    # Filter jobs that are finished (duration > 0)
    finished_jobs = [job for job in job_list if job[1] > 0]

    # Filter PRs that are merged or opened
    relevant_prs = [
        pr for pr in pr_list if pr[1] or pr[2]
    ]  # merged or opened

    # Build the script lines
    lines = [
        "# Office Weekly Demo",
        "",
        "## This week:",
    ]

    # Add scenes for finished jobs (max 8 scenes total)
    scene_count = 0
    for job_name, duration in finished_jobs[:8]:
        lines.append(f"- {job_name} (took {duration} seconds)")
        scene_count += 1
        if scene_count >= 8:
            break

    # Add scenes for PRs if we have space (max 8 scenes total)
    if scene_count < 8:
        for pr_title, is_merged, is_opened in relevant_prs[: 8 - scene_count]:
            if is_merged:
                lines.append(f"- {pr_title} (merged)")
            elif is_opened:
                lines.append(f"- {pr_title} (opened)")

    # Add learning notes
    lines.extend(
        [
            "Office learned this week:",
            "- improved",
            "- stopped repeating errors",
            "- built passed after failing",
        ]
    )

    # Closing line
    lines.append("That's all for this week!")

    return lines


def generate_script(
    jobs: Callable[[int, int], List[Tuple[str, int]]],
    prs: Callable[[int, int], List[Tuple[str, bool, bool]]],
    now: Callable[[], datetime.datetime],
) -> str:
    """Generate the Markdown script from the given data.

    Args:
        jobs: Callable that takes start and end seconds and returns a list of
            (job_name, duration_in_paise) tuples.
        prs: Callable that takes start and end seconds and returns a list of
            (pr_title, is_merged, is_opened) tuples.
        now: Callable returning the current datetime.

    Returns:
        A string containing the Markdown script.
    """
    lines = week(jobs, prs, now)
    return "\n".join(lines)


# The following functions are for testing and are not used in production.
def _default_jobs(start: int, end: int) -> List[Tuple[str, int]]:
    """Return a list of dummy jobs for the given time range."""
    return [("Job", 100)]  # One job taking 100 paise (1 rupee) as dummy data

def _default_prs(start: int, end: int) -> List[Tuple[str, bool, bool]]:
    """Return a list of dummy PRs for the given time range."""
    return [("PR", True, False)]  # One merged PR

def _inject_dependencies(
    jobs: Callable[[int, int], List[Tuple[str, int]]],
    prs: Callable[[int, int], List[Tuple[str, bool, bool]]],
) -> Tuple[Callable[[int, int], List[Tuple[str, int]]], Callable[[int, int], List[Tuple[str, bool, bool]]]]:
    """Swap default jobs and PRs with custom ones if provided."""
    return jobs, prs

def _format_date(d: datetime.datetime) -> str:
    """Format a datetime as YYYY-MM-DD."""
    return d.strftime("%Y-%m-%d")

def week(
    jobs: Callable[[int, int], List[Tuple[str, int]]],
    prs: Callable[[int, int], List[Tuple[str, bool, bool]]],
    now: Callable[[], datetime.datetime],
) -> List[str]:
    """Collect the last 7 days' finished builds and merged or opened PRs.

    Args:
        jobs: Callable that takes start and end seconds and returns a list of
            (job_name, duration_in_paise) tuples.
        prs: Callable that takes start and end seconds and returns a list of
            (pr_title, is_merged, is_opened) tuples.
        now: Callable returning the current datetime.

    Returns:
        A list of Markdown lines for the weekly demo script.
    """
    # Calculate the start of the week (7 days before 'now')
    start_of_week = now() - datetime.timedelta(days=7)
    start_seconds = int(start_of_week.timestamp())
    end_seconds = int(now().timestamp())

    # Get jobs and PRs that finished/opened in the last 7 days
    job_list = jobs(start_seconds, end_seconds)
    pr_list = prs(start_seconds, end_seconds)

    # Filter jobs that are finished (duration > 0)
    finished_jobs = [job for job in job_list if job[1] > 0]

    # Filter PRs that are merged or opened
    relevant_prs = [
        pr for pr in pr_list if pr[1] or pr[2]
    ]  # merged or opened

    # Build the script lines
    lines = [
        "# Office Weekly Demo",
        "",
        "## This week:",
    ]

    # Add scenes for finished jobs (max 8 scenes total)
    scene_count = 0
    for job_name, duration in finished_jobs[:8]:
        lines.append(f"- {job_name} (took {duration} seconds)")
        scene_count += 1
        if scene_count >= 8:
            break

    # Add scenes for PRs if we have space (max 8 scenes total)
    if scene_count < 8:
        for pr_title, is_merged, is_opened in relevant_prs[: 8 - scene_count]:
            if is_merged:
                lines.append(f"- {pr_title} (merged)")
            elif is_opened:
                lines.append(f"- {pr_title} (opened)")

    # Add learning notes
    lines.extend(
        [
            "Office learned this week:",
            "- improved",
            "- stopped repeating errors",
            "- built passed after failing",
        ]
    )

    # Closing line
    lines.append("That's all for this week!")

    return lines


def _default_jobs(start: int, end: int) -> List[Tuple[str, int]]:
    """Return a list of dummy jobs for the given time range."""
    return [("Job", 100)]  # One job taking 100 paise (1 rupee) as dummy data

def _default_prs(start: int, end: int) -> List[Tuple[str, bool, bool]]:
    """Return a list of dummy PRs for the given time range."""
    return [("PR", True, False)]  # One merged PR

def _inject_dependencies(
    jobs: Callable[[int, int], List[Tuple[str, int]]],
    prs: Callable[[int, int], List[Tuple[str, bool, bool]]],
) -> Tuple[Callable[[int, int], List[Tuple[str, int]]], Callable[[int, int], List[Tuple[str, bool, bool]]]]:
    """Swap default jobs and PRs with custom ones if provided."""
    return jobs, prs

def _format_date(d: datetime.datetime) -> str:
    """Format a datetime as YYYY-MM-DD."""
    return d.strftime("%Y-%m-%d")

def week(
    jobs: Callable[[int, int], List[Tuple[str, int]]],
    prs: Callable[[int, int], List[Tuple[str, bool, bool]]],
    now: Callable[[], datetime.datetime],
) -> List[str]:
    """Collect the last 7 days' finished builds and merged or opened PRs.

    Args:
        jobs: Callable that takes start and end seconds and returns a list of
            (job_name, duration_in_paise) tuples.
        prs: Callable that takes start and end seconds and returns a list of
            (pr_title, is_merged, is_opened) tuples.
        now: Callable returning the current datetime.

    Returns:
        A list of Markdown lines for the weekly demo script.
    """
    # Calculate the start of the week (7 days before 'now')
    start_of_week = now() - datetime.timedelta(days=7)
    start_seconds = int(start_of_week.timestamp())
    end_seconds = int(now().timestamp())

    # Get jobs and PRs that finished/opened in the last 7 days
    job_list = jobs(start_seconds, end_seconds)
    pr_list = prs(start_seconds, end_seconds)

    # Filter jobs that are finished (duration > 0)
    finished_jobs = [job for job in job_list if job[1] > 0]

    # Filter PRs that are merged or opened
    relevant_prs = [
        pr for pr in pr_list if pr[1] or pr[2]
    ]  # merged or opened

    # Build the script lines
    lines = [
        "# Office Weekly Demo",
        "",
        "## This week:",
    ]

    # Add scenes for finished jobs (max 8 scenes total)
    scene_count = 0
    for job_name, duration in finished_jobs[:8]:
        lines.append(f"- {job_name} (took {duration} seconds)")
        scene_count += 1
        if scene_count >= 8:
            break

    # Add scenes for PRs if we have space (max 8 scenes total)
    if scene_count < 8:
        for pr_title, is_merged, is_opened in relevant_prs[: 8 - scene_count]:
            if is_merged:
                lines.append(f"- {pr_title} (merged)")
            elif is_opened:
                lines.append(f"- {pr_title} (opened)")

    # Add learning notes
    lines.extend(
        [
            "Office learned this week:",
            "- improved",
            "- stopped repeating errors",
            "- built passed after failing",
        ]
    )

    # Closing line
    lines.append("That's all for this week!")

    return lines


def generate_script(
    jobs: Callable[[int, int], List[Tuple[str, int]]],
    prs: Callable[[int, int], List[Tuple[str, bool, bool]]],
    now: Callable[[], datetime.datetime],
) -> str:
    """Generate the Markdown script from the given data.

    Args:
        jobs: Callable that takes start and end seconds and returns a list of
            (job_name, duration_in_paise) tuples.
        prs: Callable that takes start and end seconds and returns a list of
            (pr_title, is_merged, is_opened) tuples.
        now: Callable returning the current datetime.

    Returns:
        A string containing the Markdown script.
    """
    lines = week(jobs, prs, now)
    return "\n".join(lines)
