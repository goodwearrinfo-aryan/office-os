"""The way of thinking: one written guide that Dost and Office's crew add to their prompts.

Aryan's rule: the free NIM models do the work, and Claude gives them the way of thinking
instead of doing the thinking for them. The guide lives in ``way_of_thinking.md`` so it can be
read and changed in one place. ``full()`` is for model calls that plan, write or decide;
``short()`` (the eight headlines) is for quick chat replies, where every token counts.
"""
from __future__ import annotations

import functools
import re
from importlib import resources
from typing import List

FILE = "way_of_thinking.md"


@functools.lru_cache(maxsize=1)
def full() -> str:
    """The whole guide, as written."""
    return resources.files("office_os").joinpath(FILE).read_text(encoding="utf-8").strip()


def points() -> List[str]:
    """The numbered points, in order, each as written."""
    return [m.group(1).strip() for m in re.finditer(r"^\d+\. (.+)$", full(), re.M)]


def short() -> str:
    """Just the headlines: one line each, for prompts that must stay small."""
    heads = [re.sub(r"\*\*(.+?)\*\*.*", r"\1", p) for p in points()]
    return "How to think: " + " ".join(f"{i}. {h}" for i, h in enumerate(heads, 1))


def system(base: str, deep: bool = True) -> str:
    """A system prompt with the guide added: the whole of it for deep work, the headlines otherwise."""
    guide = full() if deep else short()
    return f"{base.rstrip()}\n\n{guide}" if base else guide
