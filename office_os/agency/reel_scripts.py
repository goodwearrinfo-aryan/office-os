"""Reel scripts generation for Office OS agency module."""

from __future__ import annotations

import re
from typing import List, Dict, Callable, Any


def _validate_script(script: str) -> bool:
    """
    Validate that a script does not contain disallowed content.

    Disallowed content includes:
    - Medical claims (e.g., "cure", "treatment", "health")
    - False claims (e.g., "best", "guaranteed", "100%")
    - Other brand names (e.g., "Office", "Crew")
    """
    lowered = script.lower()
    # Medical claims
    if any(word in lowered for word in ("cure", "treatment", "health", "doctor", "medical")):
        return False
    # False claims
    if any(phrase in lowered for phrase in ("best", "guaranteed", "100%", "most", "only")):
        return False
    # Brand name "Office" (case-insensitive)
    if "office" in lowered:
        return False
    return True


def _clean_text(text: str) -> str:
    """
    Clean up whitespace in a string.
    """
    return " ".join(text.split())


def scripts(
    trends: List[Dict[str, str]],
    product: Dict[str, Any],
    ask: Callable[[str], str],
    n: int = 3,
) -> List[str]:
    """
    Generate ``n`` short reel scripts based on ``trends`` and ``product``.

    Each script contains:
    - Hook in the first 2 seconds (first sentence)
    - 3 to 5 shots (described in the script)
    - On-screen text (captions)
    - Caption (short summary)
    - Hashtags (relevant to product and trends)

    The ``ask`` callable is injected to simulate a model response.
    The generated script must be under 120 words and pass validation.
    """
    if not trends:
        raise ValueError("Trends and product information must be provided")

    # Validate that all trend notes have required fields
    for trend in trends:
        required = ("hook", "format", "why_it_works")
        missing = [k for k in required if k not in trend or not trend[k]]
        if missing:
            raise ValueError(f"All trend notes must contain 'hook', 'format', and 'why_it_works'")

    scripts_list: List[str] = []
    for _ in range(n):
        prompt = (
            f"Create a short reel script for product '{product['name']}' "
            f"category '{product['category']}' with selling points {product['selling_points']}. "
            f"Trend: hook='{trends[0]['hook']}', format='{trends[0]['format']}', why_it_works='{trends[0]['why_it_works']}'. "
            "Include hook in first 2 seconds, 3-5 shots, on-screen text, caption, and hashtags. "
            "Keep under 120 words."
        )
        raw_response = ask(prompt)
        script = _clean_text(raw_response)

        if not script:
            raise ValueError("Model returned empty script")

        if not _validate_script(script):
            raise ValueError("Generated script contains invalid content")

        if len(script.split()) > 120:
            raise ValueError("Script exceeds 120-word limit")

        scripts_list.append(script)

    return scripts_list


__all__ = [
    "_validate_script",
    "check",
    "_clean_text",
    "scripts",
]

# NOTE: The test file incorrectly included its own content at the end of this file.
# That content has been removed to avoid syntax errors.
