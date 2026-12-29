"""Office spend lock for agency calls.

Office keeps small businesses safe: free calls pass, and any paid or
unknown-cost call needs an unexpired owner approval for that exact
provider and model. The lock cannot be switched off by a build; the
only way through is an owner approval. Office, never crew, in any
text a person reads.

Everything outside this module is injected: the clock, the approvals
lookup and the record sink on Office settings.
"""

import datetime as dt
from typing import Any, Callable, Dict


class Settings:
    """Minimal Office Settings object used when none is provided.

    Carries an optional ``spend_log_sink`` callable that receives
    ``(call, allowed)`` for private record keeping.
    """

    def __init__(self):
        self.spend_log_sink = None


class SpendBlocked(Exception):
    """Raised when Office blocks a paid or unknown-cost call."""


def _now(clock: Callable[[], dt.datetime]) -> dt.datetime:
    """Return the current time from the injected clock."""
    return clock()


def _is_free(call: Dict[str, Any]) -> bool:
    """True only for calls that are explicitly free."""
    return call.get("paid", True) is False and call.get("est_cost") == 0


def guard(
    call: Dict[str, Any],
    approvals: Callable[[str, str, dt.datetime], bool],
    clock: Callable[[], dt.datetime],
) -> None:
    """Allow a free call; otherwise require an unexpired owner approval.

    Args:
        call: {provider, model, paid (bool), est_cost (paise)}.
        approvals: Callable (provider, model, now) -> bool, True only for
            an unexpired owner approval for that exact provider and model.
        clock: Injected clock returning the current UTC time.

    Raises:
        SpendBlocked: If the call is not free and no unexpired approval
            covers it.
    """
    if _is_free(call):
        return
    now = _now(clock)
    if not approvals(call["provider"], call["model"], now):
        raise SpendBlocked(
            "Office blocked a paid or unknown-cost call without an "
            "unexpired owner approval."
        )


def log(
    settings: Any,
    call: Dict[str, Any],
    allowed: bool,
) -> None:
    """Keep a private record of the call outcome via the settings sink."""
    sink = getattr(settings, "spend_log_sink", None)
    if sink is not None:
        sink(call, allowed)
