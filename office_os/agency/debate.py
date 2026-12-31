from __future__ import annotations

from typing import Any


def debate(
    question: str,
    options: list[str],
    ask: Any,
    models: list[str],
    rounds: int = 2,
) -> dict[str, Any]:
    """Ask two models for cases, then pick; stop early if both agree.

    Returns a dict with keys: pick, rounds_used, history.
    Never takes an action itself; all outside calls are injected.
    """
    history: list[str] = []
    used_rounds = 0

    for r in range(rounds):
        used_rounds = r + 1
        # Ask each model for a case for each option
        for opt in options:
            for mdl in models:
                resp = ask(mdl, question)
                history.append(resp)

        # Ask each model to pick
        picks: list[str] = []
        for mdl in models:
            prompt = f"pick one: {', '.join(options)}"
            resp = ask(mdl, prompt)
            history.append(resp)
            picks.append(resp)

        # Check if both picks are identical -> stop early
        if picks[0] == picks[1]:
            return {
                "pick": picks[0],
                "rounds_used": used_rounds,
                "history": history,
            }

    # Exhausted rounds without agreement
    return {
        "pick": None,
        "rounds_used": rounds,
        "history": history,
    }
