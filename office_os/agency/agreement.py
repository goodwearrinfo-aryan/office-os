"""Agreement checklist for Office OS agency contracts.

The checklist lists points an agency agreement should cover (scope,
data handling, who owns the code, approvals, support hours, ending the
pilot).  It is marked as a checklist and always ends with the
disclaimer "Not legal advice".  This module uses only the Python
standard library.
"""

from typing import List


def checklist(offer) -> List[str]:
    """Return a checklist of items an agency agreement should cover.

    Args:
        offer: An Office Settings object (not used in this simple
            implementation).  The function does not read any external
            state, keeping it pure and testable.

    Returns:
        A list of strings, each a checklist item, ending with the
        disclaimer "Not legal advice".
    """
    items = [
        "Scope of work",
        "Data handling",
        "Who owns the code",
        "Approvals",
        "Support hours",
        "Ending the pilot",
    ]
    items.append("Not legal advice")
    return items
