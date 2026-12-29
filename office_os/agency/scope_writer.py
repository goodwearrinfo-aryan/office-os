"""Office agency scope writer module."""

from typing import List, Tuple, Callable


def scope(request: str, ask: Callable[[str], Tuple[List[int], List[int], List[str], List[str]]]) -> Tuple[List[int], List[int], List[str], List[str]]:
    """
    Ask the model for in-scope items, out-of-scope items, steps and client provides.

    Args:
        request: The request string passed to the ask callable.
        ask: A callable that takes a request string and returns a tuple of four lists:
            (in_scope, out_scope, steps, client_provides).

    Returns:
        A tuple of four lists as described above.
    """
    return ask(request)
