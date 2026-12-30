"""Agreement checklist for Office agency agreements.

The checklist lists points an agency agreement should cover (scope, data handling,
who owns the code, approvals, support hours, ending the pilot), marked as a
checklist and not legal advice.  The function is pure and uses only the
standard library; all external calls are injected.
"""

from typing import List


def checklist(offer) -> List[str]:
    """Return a list of checklist items for an agency agreement.

    The list always ends with the exact phrase "Not legal advice".  The items
    are short, plain strings that cover the required topics.

    Args:
        offer: An Office Settings object (provided by the caller).  The function
            does not inspect it; it only uses the fact that the object exists.

    Returns:
        A list of strings representing the checklist items.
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
