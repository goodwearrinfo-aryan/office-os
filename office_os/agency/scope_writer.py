"""Scope writer for Office agency module.

The `scope` function asks an injected model for in‑scope items, out‑of‑scope items,
steps and what the client provides. The price is always a `[PRICE]` placeholder.
All external calls are injected; the function uses only the standard library.
"""

from typing import Callable, Dict, Any


def scope(
    request: str,
    ask: str,
    model: Callable[[str, str], Dict[str, Any]],
) -> Dict[str, Any]:
    """Return a scope description with a placeholder price.

    Args:
        request: Unused request identifier (kept for future compatibility).
        ask: Unused ask identifier (kept for future compatibility).
        model: Callable that receives ``request`` and ``ask`` and returns a dict
            containing the keys ``in_scope``, ``out_of_scope``, ``steps``,
            ``client_provides`` and ``price``. Missing keys are treated as empty
            lists; ``price`` is replaced with ``"[PRICE]"``.

    Returns:
        A dict with the same keys as the model output, where ``price`` is the
        literal string ``"[PRICE]"``.
    """
    result = model(request, ask)

    # Ensure all expected keys exist.
    in_scope = result.get("in_scope", [])
    out_of_scope = result.get("out_of_scope", [])
    steps = result.get("steps", [])
    client_provides = result.get("client_provides", [])
    price = "[PRICE]"  # placeholder, never changed by the model

    return {
        "in_scope": in_scope,
        "out_of_scope": out_of_scope,
        "steps": steps,
        "client_provides": client_provides,
        "price": price,
    }
