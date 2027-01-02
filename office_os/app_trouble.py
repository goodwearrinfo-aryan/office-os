"""Plain words for a machine's error, and job titles split into their area.

Office shows a person plain words instead of a raw error, and splits a
job's title into its area and the rest. Money and records are untouched.
"""


def plain(text):
    """Return one plain sentence for a machine's error, else the text unchanged."""
    if not text:
        return ""
    low = text.lower()
    if "no space left" in low:
        return "The server's disk was full, so this try stopped."
    if ("resource temporarily unavailable" in low or "start new thread" in low
            or "cannot allocate memory" in low):
        return "The server was full, so this try stopped."
    if "timed out" in low or "timeouterror" in low:
        return "It took too long, so this try stopped."
    if ("connection" in low or "name or service not known" in low
            or "urlopen error" in low) and ("errno" in low or "error" in low):
        return "The connection dropped, so this try stopped."
    if "errno" in low or "traceback" in low or _error_name_colon(text):
        return "Something broke on the server, so this try stopped."
    return text


def _error_name_colon(text):
    """Say whether the text starts with a Python error's name and a colon."""
    head = text.split(":", 1)[0].strip()
    return bool(head) and " " not in head and (
        head.endswith("Error") or head.endswith("Exception"))


def area(title):
    """Split a job's title into its area and the rest at the first ': '."""
    if not title:
        return ("", "")
    if ": " in title:
        head, rest = title.split(": ", 1)
        if 1 <= len(head) <= 24 and not any(c.isdigit() or c == "#" for c in head) and rest.strip():
            return (head, rest[:1].upper() + rest[1:])
    return ("", title.strip())
