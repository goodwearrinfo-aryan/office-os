"""Agreement checklist for Office OS agency agreements.

The checklist lists points an agency agreement should cover (scope, data handling,
who owns the code, approvals, support hours, ending the pilot), marked as a
checklist and not legal advice.  The line "Not legal advice" is always the
final item.

All functions are small, with short docstrings, and use only the standard
library.  Outside calls are injected; in tests use the `office` fixture.
"""

from typing import List


def checklist(offer) -> List[str]:
    """Return a list of checklist items for the given offer.

    The items are fixed and include:
        - Scope of work
        - Data handling
        - Ownership of code
        - Approvals
        - Support hours
        - Ending the pilot
        - Not legal advice

    The function does not perform any I/O or external calls; it simply
    returns the static list.  The `offer` argument is kept for future
    extension but is unused now.
    """
    # Fixed checklist items in the required order.
    items = [
        "Scope of work",
        "Data handling",
        "Ownership of code",
        "Approvals",
        "Support hours",
        "Ending the pilot",
    ]
    # Append the disclaimer as the last item.
    items.append("Not legal advice")
    return items
