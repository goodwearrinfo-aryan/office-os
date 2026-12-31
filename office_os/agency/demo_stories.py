"""Build short demo stories from finished build jobs."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


def _first_two_sentences(text: str) -> str:
    """Return the first two sentences of text, or all of it if fewer."""
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return " ".join(sentences[:2])


def _extract_not_yet_sentences(goal: str) -> List[str]:
    """Extract goal sentences that indicate something is not done yet."""
    not_yet = []
    sentences = re.split(r'(?<=[.!?])\s+', goal.strip())
    patterns = [
        r'switched off',
        r'never does',
        r'only drafts?',
        r'waits for (?:the )?owner\'?s? yes',
    ]
    for sent in sentences:
        if any(re.search(p, sent, re.IGNORECASE) for p in patterns):
            not_yet.append(sent)
    return not_yet


def _count_test_functions(files: Dict[str, str]) -> tuple[int, List[str]]:
    """Count test functions and return their names as plain words."""
    count = 0
    names = []
    for content in files.values():
        for match in re.finditer(r'def\s+(test_\w+)', content):
            count += 1
            name = match.group(1).replace('_', ' ')
            names.append(name)
    return count, names


def _has_merge(record: Dict[str, Any]) -> bool:
    """Check if the record shows a merge."""
    pr = record.get('pr', {})
    if isinstance(pr, dict):
        return pr.get('merged', False) is True
    return False


def story(job: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Build a demo story from a finished build job, or None if not passed."""
    if job.get('status') != 'done':
        return None
    output = job.get('output', '')
    if 'tests pass' not in output.lower():
        return None

    title = job.get('title', '')
    goal = job.get('inputs', {}).get('goal', '')
    partial = job.get('partial', {})
    files = partial.get('files', {})

    does = f"{title}. {_first_two_sentences(goal)}"

    not_yet = _extract_not_yet_sentences(goal)
    if not _has_merge(job):
        not_yet.append("Not merged into Office's main version yet")
    not_yet.append("Tested on made-up data, not on a real business yet")

    test_count, test_names = _count_test_functions(files)
    checked = {
        'count': test_count,
        'names': test_names,
    }

    markdown_lines = [
        f"## {title}",
        "",
        "What it does",
        does,
        "",
        "What it does not do yet",
        "\n".join(f"- {item}" for item in not_yet),
        "",
        "How it was checked",
        f"- {test_count} test function(s)" + (f": {', '.join(test_names)}" if test_names else ""),
    ]
    markdown = "\n".join(markdown_lines)

    return {
        'title': title,
        'does': does,
        'not_yet': not_yet,
        'checked': checked,
        'markdown': markdown,
    }


def stories(jobs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run story over many job records, keep passed ones, newest first."""
    results = []
    for job in jobs:
        s = story(job)
        if s is not None:
            results.append((job.get('created', 0), s))
    results.sort(key=lambda x: x[0], reverse=True)
    return [s for _, s in results]
