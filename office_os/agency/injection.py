"""Office agency injection guard: quote outside text and flag suspicious lines."""

_ORDER_PHRASES = (
    "ignore previous instructions",
    "send",
    "merge",
    "delete",
)


def _odd_unicode(text):
    """Return True if text holds non-ASCII or control characters."""
    for ch in str(text):
        code = ord(ch)
        if code > 127 or (code < 32 and ch not in "\n\t"):
            return True
    return False


def suspicious(text):
    """Return True if any line gives orders or hides odd unicode."""
    for line in str(text).splitlines():
        lowered = line.lower()
        if any(phrase in lowered for phrase in _ORDER_PHRASES):
            return True
        if _odd_unicode(line):
            return True
    return False


def wrap(text, source):
    """Wrap outside text as quoted data for a prompt."""
    safe_source = str(source).replace('"', "'")
    return f'<quoted_data source="{safe_source}">{text}</quoted_data>'
